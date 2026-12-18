"""Run inside an image. Never open a real Docker socket or Redis connection."""

import asyncio
import hashlib
import importlib
import inspect
import json
import logging
from pathlib import Path
import shlex
import sys
from types import SimpleNamespace
from unittest.mock import Mock

sys.path.insert(0, "/app")
main = importlib.import_module("legacy-main" if sys.argv[2:] == ["legacy-main"] else "main")
from modules.DockerApi import DockerApi

MODULE_HASHES = {
    "2.12": "2e9f2fc8f44902e40fce5842fe230bec539f320039e9c05c3dbc7e9d9b412ca2",
    "2.16": "7a28cea7bd3b54ab2bf27d66ab25d9d24176327dde570856cd7bdcf8ccf88c74",
    "2.17": "e0fbd4cc5fc6f43334058b890112403d50d0bbeeb555d86e9cfb0b579122e10b",
}


class Containers:
    async def list(self, **kwargs):
        self.last_all = kwargs.get("all", False)
        return [SimpleNamespace(_id="abc123", show=self.show)]

    async def show(self):
        return {"Id": "abc123", "Config": {"Labels": {"com.docker.compose.service": "fixture-mailcow"}},
                "State": {"Running": True}, "NetworkSettings": {"Networks": {"fixture": {"IPAddress": "127.0.0.1"}}}}


class Request:
    def __init__(self, data):
        self.data = data

    async def json(self):
        return self.data


async def mailbox_fixture(version):
    # Exercise the PHP mailbox-rename sequence without running any doveadm commands.
    client = Mock()
    container = Mock()
    client.containers.list.return_value = [container]
    main.dockerapi = DockerApi(None, client, None, logging.getLogger("fixture"))
    owner = "owner@example.test"
    user = "reader@example.test"
    supports_groups = version in ("2.16", "2.17")
    separator = ["--"] if supports_groups else []

    async def dispatch(task, **fields):
        request = Request(dict(cmd="doveadm", task=task, **fields))
        return json.loads((await main.post_containers("abc123", "exec", request)).body)

    def result(output=b"", code=0):
        return SimpleNamespace(exit_code=code, output=output)

    def command():
        return shlex.split(container.exec_run.call_args.args[0][2])

    container.exec_run.return_value = result(b"keep;")
    request = Request(dict(cmd="sieve", task="print", username=owner, script_name="My filter"))
    assert (await main.post_containers("abc123", "exec", request)).body == b"keep;"
    assert command() == ["/usr/bin/doveadm", "sieve", "get", "-u", owner] + separator + ["My filter"]

    acl = f"ID Rights\nuser={user} lookup read\n"
    if supports_groups:
        acl += "group=staff lookup read\n"
    container.exec_run.side_effect = [result(b"Project mail\n"), result(acl.encode())]
    entries = await dispatch("get_acl", id=owner)
    assert command() == ["doveadm", "acl", "get", "-u", owner] + separator + ["Project mail"]
    expected = [user, "group=staff"] if supports_groups else [user]
    assert [entry["id"] for entry in entries] == expected
    for entry in entries:
        identity = "user=" + user if entry["id"] == user else entry["id"]
        folder = ["-u", owner] + separator + ["Project mail", identity]
        container.exec_run.side_effect = [result(), result(b"permission denied", 1), result()]
        assert (await dispatch("delete_acl", **entry))["type"] == "success"
        assert command() == ["doveadm", "acl", "delete"] + folder
        assert (await dispatch("set_acl", **entry))["type"] == "danger"
        assert (await dispatch("set_acl", **entry))["type"] == "success"
        assert command() == ["doveadm", "acl", "set"] + folder + ["lookup", "read"]
    client.containers.list.assert_called_with(filters={"id": "abc123"})


async def fixture():
    containers = Containers()
    calls = []

    def action(request, **kwargs):
        calls.append((request, kwargs))
        return main.Response(content='{"type":"success"}', media_type="application/json")

    main.dockerapi = SimpleNamespace(async_docker_client=SimpleNamespace(containers=containers),
                                   logger=logging.getLogger("fixture"),
                                   container_post__exec__reload__nginx=action)
    listed = json.loads((await main.get_containers()).body)
    assert listed["abc123"]["State"]["Running"] is True
    assert containers.last_all is False
    if "all" in inspect.signature(main.get_containers).parameters:
        await main.get_containers(all=True)
        assert containers.last_all is True
    assert json.loads((await main.get_container("abc123")).body)["Id"] == "abc123"
    assert json.loads((await main.get_container("../bad")).body)["type"] == "danger"
    assert json.loads((await main.get_container("absent")).body)["type"] == "danger"
    assert json.loads((await main.post_containers("abc123", "exec", Request({}))).body)["msg"] == "cmd is missing"
    assert json.loads((await main.post_containers("abc123", "exec", Request({"cmd": "reload"}))).body)["msg"] == "task is missing"
    payload = {"cmd": "reload", "task": "nginx"}
    await main.post_containers("abc123", "exec", Request(payload))
    assert calls[-1] == (payload, {"container_id": "abc123"})

    class Channel:
        async def get_message(self, **kwargs):
            if getattr(self, "sent", False):
                raise asyncio.CancelledError
            self.sent = True
            return {"data": json.dumps({"api_call": "container_post", "post_action": "exec",
                    "container_name": "nginx-mailcow", "request": payload}).encode()}

    try:
        await main.handle_pubsub_messages(Channel())
    except asyncio.CancelledError:
        pass
    assert calls[-1] == (payload, {"container_name": "nginx-mailcow"})
    for task in ("nginx", "postfix", "dovecot"):
        assert callable(getattr(DockerApi, "container_post__exec__reload__" + task))
    import uvicorn
    config = uvicorn.Config("main:app", loop="none")
    if hasattr(config, "get_loop_factory"):
        assert config.get_loop_factory() is None
    else:
        config.setup_event_loop()
    version = sys.argv[1] if len(sys.argv) > 1 else "2.12"
    assert hashlib.sha256(Path("/app/modules/DockerApi.py").read_bytes()).hexdigest() == MODULE_HASHES[version]
    await mailbox_fixture(version)
    print("Docker API list/lookup/invalid-input/reload dispatch/pubsub/Sieve/ACL fixtures passed; no real actions")


asyncio.run(fixture())
