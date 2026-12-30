"""Only for test_redis_reconnect_and_shutdown's private loopback Redis. No Docker socket."""

import asyncio
import importlib
import json
import logging
import os
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from redis import asyncio as redis
from redis.exceptions import ConnectionError

main = importlib.import_module("legacy-main")


async def backoff():
    delays = []
    channel = AsyncMock()
    channel.__aenter__.return_value = channel
    channel.subscribe.side_effect = ConnectionError("fixture")
    client = Mock()
    client.pubsub.return_value = channel
    ready = asyncio.Event()

    async def sleep(delay):
        delays.append(delay)
        assert channel.__aexit__.await_count == len(delays)
        if len(delays) == 7:
            raise asyncio.CancelledError

    with patch.object(main.asyncio, "sleep", sleep):
        try:
            await main.listen_for_commands(client, logging.getLogger("test"), ready)
        except asyncio.CancelledError:
            pass
    assert delays == [1, 2, 4, 8, 16, 30, 30] and not ready.is_set()


async def revocation(probe, sync):
    cid = 'a' * 64
    ticket = 'b' * 64
    key = 'MAILCOW_REVOKE:' + ticket
    mailbox = 'first@one.test'
    container = sync.containers.get.return_value
    container.id, container.status = cid, 'running'
    container.labels = {'com.docker.compose.service': 'dovecot-mailcow'}
    request = AsyncMock()
    request.json.return_value = {'cmd': 'doveadm', 'task': 'revoke_sessions', 'ticket': ticket}

    async def submit():
        response = await main.post_containers(cid, 'exec', request)
        return json.loads(response.body)['revoked']

    assert not await submit()
    await probe.psetex(key, 10, cid + ':' + mailbox)
    await asyncio.sleep(.05)
    assert not await submit()
    for invalid in ('*@one.test', 'fi?st@one.test', '-f@one.test', 'a/b@one.test', '127.0.0.1', mailbox + '\n'):
        await probe.setex(key, 15, cid + ':' + invalid)
        assert not await submit()
    await probe.setex(key, 15, 'd' * 64 + ':' + mailbox)
    assert not await submit()
    container.status = 'exited'
    await probe.setex(key, 15, cid + ':' + mailbox)
    assert not await submit()
    container.status = 'running'
    container.exec_run.assert_not_called()
    container.exec_run.return_value = (0, b'kicked connections from the following users:\nfirst@one.test\n')
    await probe.setex(key, 15, cid + ':' + mailbox)
    assert await submit()
    assert not await submit()
    container.exec_run.assert_called_once_with(['/usr/bin/doveadm', 'kick', mailbox])
    container.exec_run.return_value = (1, b'error')
    await probe.setex(key, 15, cid + ':' + mailbox)
    assert not await submit()


async def fixture():
    assert not Path("/var/run/docker.sock").exists()
    await backoff()
    os.environ.update(REDIS_SLAVEOF_IP="127.0.0.1", REDIS_SLAVEOF_PORT="6379", REDISPASS="")
    sync, aio = Mock(), AsyncMock()
    action = Mock()
    payload = {"api_call": "container_post", "post_action": "exec",
               "container_name": "fixture", "request": {"cmd": "reload", "task": "nginx"}}
    async with redis.Redis(host="127.0.0.1", socket_connect_timeout=1) as probe:
        async def subscribers(expected):
            async with asyncio.timeout(25):
                while True:
                    try:
                        count = (await probe.pubsub_numsub("MC_CHANNEL"))[0][1]
                        assert count <= 1, "duplicate subscription"
                        if count == expected:
                            return
                    except ConnectionError:
                        pass
                    await asyncio.sleep(.1)

        async def dispatch(number):
            assert await probe.publish("MC_CHANNEL", json.dumps(payload)) == 1
            async with asyncio.timeout(5):
                while action.call_count < number:
                    await asyncio.sleep(.05)
            assert action.call_count == number
            action.assert_called_with(payload["request"], container_name="fixture")

        with patch.object(main.docker, "DockerClient", return_value=sync), \
             patch.object(main.aiodocker, "Docker", return_value=aio):
            async with main.lifespan(main.app):
                main.dockerapi.container_post__exec__reload__nginx = action
                await subscribers(1)
                await revocation(probe, sync)
                await dispatch(1)
                for invalid in (b"not-json", b"[]", json.dumps(dict(payload, request={}))):
                    await probe.publish("MC_CHANNEL", invalid)
                await dispatch(2)
                for expected in (3, 4):
                    await probe.shutdown(nosave=True)
                    await subscribers(1)
                    await dispatch(expected)
            await subscribers(0)
            assert action.call_count == 4
            sync.close.assert_called_once()
            aio.close.assert_awaited_once()
            # Startup against an unavailable server must not signal ready prematurely.
            await probe.shutdown(nosave=True)
            async with main.lifespan(main.app):
                await subscribers(1)
            await subscribers(0)
    print("Redis reconnect, single dispatch, backoff and shutdown passed")


asyncio.run(fixture())
