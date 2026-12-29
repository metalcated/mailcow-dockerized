"""Rspamd upgrade and rollback fixtures on a disposable internal Docker network."""

import email
from email import policy
from email.message import EmailMessage
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest
import uuid

from olefy_fixture import clean_docx
from test_clamd_legacy_update import IMAGE as CLAMD
from test_olefy_legacy_update import IMAGE as OLEFY
from test_phpfpm_legacy_update import IMAGE as PHP, ROOT, check_legacy_schema, compose, run

BASELINE = "be4417db"
BUNDLE_IMAGE = "ghcr.io/mailcow/rspamd:4.3.2-1@sha256:1cb42d655b05d37111a2789d2839db58dc931126e77360588b7ad8c167eb0c69"
IMAGE = "ghcr.io/mailcow/rspamd:4.2.3-2@sha256:11c3c1c7290f6946781cf65185340ecb088e4aa01107a526a4f5955839d5d67e"
OLD_IMAGE = "ghcr.io/mailcow/rspamd:4.2.1-1@sha256:6e7375761b6234cf6db6d462dc3f68f121401e9e6b75d7889ec0b22a62f64b4c"
OCTOBER_ROLLBACK = "ghcr.io/mailcow/rspamd:3.14.3-1"
REDIS = "redis:7.4.12-alpine@sha256:338fbfc036dc5517ac0b04d6de21521085935336e565f223406180e9d84166e2"

# Copy the same mounted configuration onto the image's own versioned defaults.
BOOTSTRAP = r'''
for item in custom override.d local.d plugins.d lua rspamd.conf.local rspamd.conf.override; do
  cp -a /fixture/$item /etc/rspamd/
done
ln -sf /usr/lib/$(uname -m)-linux-gnu/liblua5.1-cjson.so.0.0.0 /usr/lib/rspamd/cjson.so
# Render just the image's DQS heredoc, without running its Redis setup.
sed -n '/cat <<EOF > .*dqs-rbl.conf$/,/^EOF$/p' /docker-entrypoint.sh | SPAMHAUS_DQS_KEY=fixture bash -e
test -s /etc/rspamd/custom/dqs-rbl.conf
rspamadm configtest
exec rspamd -f -u _rspamd -g _rspamd
'''


class RspamdScopeTests(unittest.TestCase):
    def test_bundle_2_images_only_and_rollback(self):
        from test_dockerapi_legacy_update import BUNDLE_IMAGE as api
        from test_watchdog_legacy_update import BUNDLE_IMAGE as watchdog
        before = compose(run("git", "show", "529e9a298:docker-compose.yml"))
        source = run("git", "show", "6f16baccd:docker-compose.yml")
        updates = {"dockerapi": api, "watchdog": watchdog, "rspamd": BUNDLE_IMAGE}
        overrides = {name + "_image": before["services"][name + "-mailcow"]["image"] for name in updates}
        self.assertEqual(compose(source, **overrides), before)
        for name, image in updates.items():
            before["services"][name + "-mailcow"]["image"] = image
            overrides[name + "_image"] = ""
            self.assertEqual(compose(source, **overrides), before)
        self.assertEqual(compose(source), before)
        current = compose((ROOT / "docker-compose.yml").read_text())
        service = current["services"]["rspamd-mailcow"]
        self.assertEqual(service.pop("entrypoint"), ["/bin/bash", "/opt/mailcow-rspamd.sh"])
        self.assertEqual(service.pop("command"), ["/usr/bin/rspamd", "-f", "-u", "_rspamd", "-g", "_rspamd"])
        self.assertEqual(service.pop("tmpfs"), ["/run/mailcow-redis:rw,noexec,nosuid,nodev,size=1m"])
        mount, = [v for v in service["volumes"] if v["target"] == "/opt/mailcow-rspamd.sh"]
        self.assertTrue(mount["read_only"])
        self.assertEqual(mount["source"], str(ROOT / "helper-scripts/maintenance/legacy-compat/rspamd.sh"))
        service["volumes"].remove(mount)
        for key in ("entrypoint", "command"):
            if key in before["services"]["rspamd-mailcow"]:
                service[key] = None
        self.assertEqual(current["services"]["rspamd-mailcow"], before["services"]["rspamd-mailcow"])

    def test_domain_footers_use_literal_substitution(self):
        source = (ROOT / "data/conf/rspamd/lua/rspamd.local.lua").read_text()
        footer = source[source.index("name = 'MOO_FOOTER'"):]
        self.assertNotIn("jinja_template", footer)
        for part in ("html", "plain"):
            self.assertIn(f"footer.{part} = expand_footer(footer.{part}, replacements)", footer)

    @unittest.skipUnless(shutil.which("lua"), "Install Lua to run placeholder checks")
    def test_placeholder_values_are_not_reinterpreted(self):
        source = (ROOT / "data/conf/rspamd/lua/rspamd.local.lua").read_text()
        start = source.index("local function expand_footer(")
        helper = source[start:source.index("rspamd_config:register_symbol(", start)]
        run("lua", "-", input=helper + r"""
local fields = {from_name = 'Example', custom_1 = '50% {= from_name =}', count = 0}
assert(expand_footer('{=from_name=}/{= missing =}/{= count =}', fields) == 'Example//0')
assert(expand_footer('{= custom_1 =}', fields) == '50% {= from_name =}')
assert(expand_footer('{= 2 + 2 =}', fields) == '{= 2 + 2 =}')
assert(expand_footer('', fields) == '')
""")

    def test_image_only_compose_and_override(self):
        before = compose(run("git", "show", BASELINE + ":docker-compose.yml"))
        source = run("git", "show", "cb14bf54:docker-compose.yml")
        after = compose(source)
        before["services"]["rspamd-mailcow"]["image"] = OLD_IMAGE
        self.assertEqual(before, after)
        self.assertEqual(compose(source, rspamd_image=OCTOBER_ROLLBACK)["services"]["rspamd-mailcow"]["image"], OCTOBER_ROLLBACK)

    def test_december_image_only_rollback_and_retry(self):
        before = compose(run("git", "show", "e73daa6f:docker-compose.yml"))
        source = run("git", "show", "c6cdabdb:docker-compose.yml")
        self.assertEqual(before["services"]["rspamd-mailcow"]["image"], OLD_IMAGE)
        self.assertEqual(compose(source, rspamd_image=OLD_IMAGE), before)
        before["services"]["rspamd-mailcow"]["image"] = IMAGE
        self.assertEqual(compose(source), before)
        self.assertEqual(compose(source, rspamd_image=""), before)

    def test_footer_change_and_held_paths(self):
        source = (ROOT / "data/conf/rspamd/lua/rspamd.local.lua").read_text()
        self.assertIn("rewrite.new_cte or 'quoted-printable'", source)
        self.assertEqual(source.count("'Content-Transfer-Encoding', new_cte"), 2)
        check_legacy_schema(self, BASELINE)
        for path in ("data/conf/postfix", "data/conf/dovecot", "data/conf/nginx"):
            self.assertEqual(run("git", "diff", BASELINE, "a20be67ca", "--", path), "")
            expected = "644b37cf2" if path == "data/conf/postfix" else BASELINE
            if path == "data/conf/dovecot":
                config = path + "/dovecot.conf"
                original = run("git", "show", expected + ":" + config)
                self.assertEqual((ROOT / config).read_text(), original.replace("auth_verbose_passwords = sha1:6", "auth_verbose_passwords = no"))
                self.assertEqual(run("git", "diff", expected, "--", path, ":!" + config), "")
                continue
            self.assertEqual(run("git", "diff", expected, "--", path), "")
        run("bash", "-n", "helper-scripts/maintenance/2026-10-rspamd.sh")


@unittest.skipUnless(os.getenv("MAILCOW_TEST_RSPAMD_RUNTIME") == "1", "Enable isolated Rspamd mail fixtures")
class RspamdRuntimeTests(unittest.TestCase):
    def test_private_redis_on_repeated_start(self):
        run("docker", "run", "--rm", "--pull=never", "--network=none",
            "--tmpfs", "/run/mailcow-redis:noexec,nodev,nosuid,size=1m",
            "--add-host", "rspamd:127.0.0.1", "--add-host", "dovecot:127.0.0.1",
            "--add-host", "redis:127.0.0.1",
            "-v", f"{ROOT}/helper-scripts/maintenance/legacy-compat/rspamd.sh:/adapter:ro",
            "-v", f"{ROOT}/data/conf/rspamd:/fixture:ro",
            "--entrypoint", "/bin/bash", BUNDLE_IMAGE, "-ec", r"""
            for item in custom override.d local.d plugins.d lua rspamd.conf.local rspamd.conf.override; do
              cp -a /fixture/$item /etc/rspamd/
            done
            nc() { return 0; }
            dig() { if [[ $1 == a ]]; then echo 127.0.0.1; fi; }
            redis-cli() { test "$REDISCLI_AUTH" = fixture && echo PONG; }
            export -f dig nc redis-cli
            export REDISPASS=fixture IPV4_NETWORK=172.22.1 SKIP_OLEFY=n SPAMHAUS_DQS_KEY=fixture
            for i in 1 2; do
              timeout 15 bash /adapter /bin/true
              cmp /fixture/local.d/redis.conf /etc/rspamd/local.d/redis.conf
              test "$(stat -c %u:%g:%a /run/mailcow-redis/redis.conf)" = 0:102:640
              rspamadm configtest
              rspamadm configdump redis | grep -q 'password = "fixture"'
            done
            """)

    def check_office_scan(self, name, olefy):
        message = EmailMessage(policy=policy.SMTP)
        message["From"] = "sender@example.test"
        message["To"] = "receiver@example.test"
        message["Subject"] = "Office scan fixture"
        message.set_content("Clean Word document attached.")
        message.add_attachment(clean_docx(), maintype="application",
                               subtype="vnd.openxmlformats-officedocument.wordprocessingml.document",
                               filename="fixture.docx")
        report = json.loads(run("docker", "exec", "-i", name, "rspamc", "-h", "127.0.0.1:11333",
                                "-j", "--settings", '{"symbols_enabled":["OLETOOLS_CHECK","OLETOOLS","MIME_TRACE"]}',
                                input=message.as_string()))
        self.assertEqual(report["action"], "no action", report)
        self.assertFalse(any(key.startswith("OLETOOLS") for key in report["symbols"]), report)
        # A clean result alone does not prove that Rspamd called the scanner.
        self.assertIn("OpenXML", run("docker", "logs", olefy))

    def check_signed_attachment(self, name):
        message = EmailMessage(policy=policy.SMTP)
        message["From"] = "fixture@example.test"
        message["To"] = "receiver@example.test"
        message["Subject"] = "Multipart fixture"
        message.set_content("Body before the footer.")
        payload = bytes(range(256))
        message.add_attachment(payload, maintype="application", subtype="octet-stream", filename="sample.bin")
        output = run("docker", "exec", "-i", name, "rspamc", "-h", "127.0.0.1:11333",
                     "-u", message["From"], "-F", message["From"], "-r", message["To"],
                     "--settings", '{"symbols_enabled":["MOO_FOOTER","MAILCOW_AUTH","DKIM_SIGNED"]}',
                     "-m", input=message.as_string())
        parsed = email.message_from_string(output, policy=policy.default)
        self.assertIn("Fixture footer fixture@example.test", parsed.get_body().get_content())
        self.assertEqual([part.get_content() for part in parsed.iter_attachments()], [payload])
        self.assertIn("d=example.test", parsed.get("DKIM-Signature", ""))
        self.assertIn("s=fixture", parsed["DKIM-Signature"])

    def test_old_and_new_mail_and_footer(self):
        prefix = "mailcow-rspamd-fixture-" + uuid.uuid4().hex[:10]
        network = prefix + "-net"
        containers = []
        run("docker", "network", "create", "--internal", network)
        try:
            with tempfile.TemporaryDirectory(prefix=prefix) as directory:
                fixture = Path(directory)
                (fixture / "router.php").write_text("""<?php
header('Content-Type: application/json');
$text = 'Fixture footer {= auth_user =} / {=custom_1=} / {= 2 + 2 =}';
echo json_encode(['html'=>'<p>'.$text.'</p>', 'plain'=>$text, 'skip_replies'=>1,
    'vars'=>json_encode(['custom_1'=>'50% {= from_name =}'])]);
""")
                redis = prefix + "-redis"
                containers.append(redis)
                run("docker", "run", "-d", "--name", redis, "--tmpfs", "/data", "--network", network, "--network-alias", "redis", "--network-alias", "redis-mailcow", REDIS, "redis-server", "--save", "", "--appendonly", "no")
                key = run("openssl", "genrsa", "2048")
                run("docker", "exec", "-i", redis, "redis-cli", "-x", "HSET",
                    "DKIM_PRIV_KEYS", "fixture.example.test", input=key)
                run("docker", "exec", redis, "redis-cli", "HSET", "DKIM_SELECTORS", "example.test", "fixture")
                php = prefix + "-http"
                containers.append(php)
                run("docker", "run", "-d", "--name", php, "--network", network, "--network-alias", "nginx", "--mount", "type=bind,src={},dst=/fixture,readonly".format(fixture), "--entrypoint", "php", PHP, "-S", "0.0.0.0:8081", "/fixture/router.php")
                clamd = prefix + "-clamd"
                containers.append(clamd)
                run("docker", "run", "-d", "--name", clamd, "--network", network, "--network-alias", "clamd",
                    "--mount", "type=bind,src={},dst=/etc/clamav,readonly".format(ROOT / "data/conf/clamav"),
                    "--entrypoint", "bash", CLAMD, "-ec", "mkdir -p /tmp/db /run/clamav; printf '%s\\n' 'MailcowFixture:0:*:6d61696c636f772066697874757265' > /tmp/db/fixture.ndb; chown -R clamav:clamav /tmp/db /run/clamav; exec clamd --datadir=/tmp/db")
                for attempt in range(30):
                    ready = subprocess.run(["docker", "exec", clamd, "clamdscan", "--ping", "1"], capture_output=True)
                    if ready.returncode == 0:
                        break
                    time.sleep(1)
                else:
                    self.fail("Fixture ClamAV startup failed")
                olefy = prefix + "-olefy"
                containers.append(olefy)
                run("docker", "run", "-d", "--name", olefy, "--network", network, "--network-alias", "olefy",
                    "-e", "OLEFY_BINDADDRESS=0.0.0.0", "-e", "OLEFY_BINDPORT=10055", "-e", "OLEFY_OLEVBA_PATH=/usr/bin/olevba",
                    "--entrypoint", "/usr/bin/python3", OLEFY, "-u", "/app/olefy.py")
                for index, image in enumerate((OLD_IMAGE, IMAGE, BUNDLE_IMAGE)):
                    name = prefix + "-" + str(index)
                    containers.append(name)
                    run("docker", "run", "-d", "--name", name, "--network", network,
                        "--add-host", "rspamd:127.0.0.1", "--add-host", "dovecot:127.0.0.1",
                        "--mount", "type=bind,src={},dst=/fixture,readonly".format(ROOT / "data/conf/rspamd"),
                        "--entrypoint", "bash", image, "-ec", BOOTSTRAP)
                    for attempt in range(30):
                        result = subprocess.run(["docker", "exec", name, "rspamc", "-h", "127.0.0.1:11333", "-t", "2", "-E", "-j"], capture_output=True, text=True)
                        if result.returncode == 0:
                            break
                        time.sleep(1)
                    else:
                        logs = subprocess.run(["docker", "logs", name], capture_output=True, text=True)
                        self.fail(logs.stdout + logs.stderr)
                    if image in (IMAGE, BUNDLE_IMAGE):
                        rbl = json.loads(run("docker", "exec", name, "rspamadm", "configdump", "-j", "rbl"))
                        dbl = rbl["rbls"]["DBL"]
                        self.assertEqual(dbl["rbl"], "fixture.dbl.dq.spamhaus.net")
                        self.assertIn("content_urls", dbl["checks"])
                        self.assertEqual(dbl["returncodes"]["DBL_PHISH"], "127.0.1.4")
                        self.check_office_scan(name, olefy)
                    self.check_signed_attachment(name)
                    settings = '{"symbols_enabled":["MOO_FOOTER","MAILCOW_AUTH"]}'
                    for subtype, encoding, body, reply in (
                        ("plain", "7bit", "Plain fixture text.", False),
                        ("plain", "8bit", "Unicode caf\u00e9 fixture.", False),
                        ("plain", "quoted-printable", "Quoted caf=C3=A9 fixture.", False),
                        ("html", "7bit", "<html><body>Fixture text.</body></html>", False),
                        ("plain", "7bit", "Reply fixture text.", True),
                    ):
                        message = "From: Fixture <fixture@example.test>\r\nTo: receiver@example.test\r\nSubject: Offline footer fixture\r\n"
                        if reply:
                            message += "In-Reply-To: <previous@example.test>\r\n"
                        message += f"MIME-Version: 1.0\r\nContent-Type: text/{subtype}; charset=utf-8\r\nContent-Transfer-Encoding: {encoding}\r\n\r\n{body}\r\n"
                        output = run("docker", "exec", "-i", name, "rspamc", "-h", "127.0.0.1:11333", "-t", "10", "-u", "fixture@example.test", "-F", "fixture@example.test", "-r", "receiver@example.test", "--settings", settings, "-m", input=message)
                        parsed = email.message_from_string(output, policy=policy.default)
                        content = parsed.get_content()
                        if reply:
                            self.assertIn(body, content)
                            self.assertNotIn("Fixture footer", content)
                        else:
                            self.assertIn("Fixture footer fixture@example.test / 50% {= from_name =} / {= 2 + 2 =}", content, output)
                        self.assertNotIn("=C3=A9", content)
                        self.assertNotIn("\ufffd", content)
                    gtube = "From: spam@example.test\r\nTo: receiver@example.test\r\nSubject: GTUBE\r\n\r\nXJS*C4JDBQADN1.NSBN3*2IDNEN*GTUBE-STANDARD-ANTI-UBE-TEST-EMAIL*C.34X\r\n"
                    report = json.loads(run("docker", "exec", "-i", name, "rspamc", "-h", "127.0.0.1:11333", "-j", "--settings", settings, input=gtube))
                    self.assertEqual(report["action"], "reject", report)
                    sample = "From: sender@example.test\r\nTo: receiver@example.test\r\nSubject: harmless antivirus marker\r\n\r\nmailcow fixture marker\r\n"
                    av = json.loads(run("docker", "exec", "-i", name, "rspamc", "-h", "127.0.0.1:11333", "-j", "--settings", '{"symbols_enabled":["CLAM_VIRUS"]}', input=sample))
                    self.assertIn("CLAM_VIRUS", av["symbols"], av)
                    run("docker", "exec", name, "bash", "-ec", 'printf "PING\\n\\n" | nc -q 1 -w 5 olefy 10055 | grep -qx PONG')
                    run("docker", "stop", name)
        finally:
            for name in reversed(containers):
                subprocess.run(["docker", "rm", "-f", name], capture_output=True)
            subprocess.run(["docker", "network", "rm", network], capture_output=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
