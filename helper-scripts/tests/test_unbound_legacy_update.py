"""Unbound-only stage and disconnected resolver configuration/runtime checks."""

import os
from pathlib import Path
import re
import subprocess
import unittest

from test_phpfpm_legacy_update import ROOT, check_legacy_schema, compose, run

BASELINE = "72055a93"
STAGE = "29286ab5"
IMAGE = "ghcr.io/mailcow/unbound:1.26.2-1@sha256:016bd7056ac86ef3f43ae05d38b7bfa0c59afed69ffac1eab30ea00e0850cb8b"
SECURITY_IMAGE = "ghcr.io/mailcow/unbound:1.26.3-1@sha256:78ae854afe13241d780802f3f60dbe34c978e1e8c003392a60a288425d9cd724"
OLD_IMAGE = "ghcr.io/mailcow/unbound:1.25.1-1"


class UnboundComposeTests(unittest.TestCase):
    def test_only_image_changes_and_rollback(self):
        source = run("git", "show", STAGE + ":docker-compose.yml")
        old = compose(run("git", "show", BASELINE + ":docker-compose.yml"))
        new = compose(source)
        self.assertEqual(old["services"]["unbound-mailcow"].pop("image"), OLD_IMAGE)
        self.assertEqual(new["services"]["unbound-mailcow"].pop("image"), IMAGE)
        self.assertEqual(old, new)
        restored = compose(source, unbound_image=OLD_IMAGE)
        baseline = compose(run("git", "show", BASELINE + ":docker-compose.yml"))
        self.assertEqual(restored, baseline)

    def test_december_update_changes_only_unbound_and_rolls_back(self):
        before = compose(run("git", "show", "22f77de77:docker-compose.yml"))
        source = run("git", "show", "c5a71ed9f:docker-compose.yml")
        service = before["services"]["unbound-mailcow"]
        self.assertEqual(service["image"], IMAGE)
        self.assertEqual(compose(source, unbound_image=IMAGE), before)
        service["image"] = SECURITY_IMAGE
        self.assertEqual(compose(source), before)
        self.assertEqual(compose(source, unbound_image=""), before)

    def test_only_outbound_ipv6_queries_are_excluded(self):
        path = "data/conf/unbound/unbound.conf"
        before = run("git", "show", "c5a71ed9f:" + path)
        active = [line for line in (ROOT / path).read_text().splitlines()
                  if not line.lstrip().startswith("#")]
        self.assertEqual(active.count("  do-not-query-address: ::/0"), 1)
        active.remove("  do-not-query-address: ::/0")
        self.assertEqual(active, [line for line in before.splitlines() if not line.lstrip().startswith("#")])

    def test_sensitive_workflows_unchanged(self):
        check_legacy_schema(self, BASELINE)
        for path in ("data/conf/dovecot/auth/passwd-verify.lua",
                     "data/conf/nginx/templates/sites-default.conf.j2"):
            self.assertEqual((ROOT / path).read_bytes(), subprocess.check_output(
                ["git", "show", BASELINE + ":" + path], cwd=ROOT))

    def test_handoff_syntax_and_isolation(self):
        helper = ROOT / "helper-scripts/maintenance/2026-10-unbound.sh"
        run("bash", "-n", str(helper))
        self.assertIn("--network=none", helper.read_text())
        self.assertNotIn("docker compose run", helper.read_text())
        self.assertIn("MODE=${1:-check}", helper.read_text())
        doc = (ROOT / "helper-scripts/maintenance/2026-10-morning.md").read_text()
        for block in re.findall(r"```sh\n(.*?)\n```", doc, re.DOTALL):
            run("bash", "-n", input=block)


@unittest.skipUnless(os.getenv("MAILCOW_TEST_UNBOUND_RUNTIME") == "1", "Enable offline resolver fixtures")
class UnboundRuntimeTests(unittest.TestCase):
    def test_actual_config_start_and_udp_tcp_queries(self):
        script = r'''
            cp /fixture/unbound.conf /etc/unbound/unbound.conf
            cp /usr/share/dnssec-root/trusted-key.key /etc/unbound/trusted-key.key
            unbound-control-setup >/dev/null 2>&1
            cat >> /etc/unbound/unbound.conf <<'ZONE'
server:
  local-zone: "fixture.test." static
  local-data: "fixture.test. 60 IN A 192.0.2.9"
  local-data: "fixture.test. 60 IN AAAA 2001:db8::9"
  local-data: "fixture.test. 60 IN MX 10 mail.fixture.test."
ZONE
            unbound-checkconf
            unbound-checkconf -o module-config | grep -q validator
            test "$(unbound-checkconf -o do-ip6)" = yes
            test "$(unbound-checkconf -o do-not-query-address)" = ::/0
            unbound -d > /tmp/unbound-fixture.log 2>&1 &
            DAEMON=$!
            trap 'kill "$DAEMON" 2>/dev/null || true; wait "$DAEMON" 2>/dev/null || true' EXIT
            READY=0
            for ATTEMPT in $(seq 1 20); do
              if dig @127.0.0.1 fixture.test A +short +time=1 +tries=1 | grep -qx 192.0.2.9; then READY=1; break; fi
              sleep 1
            done
            if [ "$READY" != 1 ]; then cat /tmp/unbound-fixture.log; exit 1; fi
            dig @127.0.0.1 fixture.test A +tcp +short +time=1 +tries=1 | grep -qx 192.0.2.9
            dig @127.0.0.1 fixture.test MX +short +time=1 +tries=1 | grep -Fxq '10 mail.fixture.test.'
            dig @127.0.0.1 fixture.test AAAA +short +time=1 +tries=1 | grep -Fxq '2001:db8::9'
            dig @::1 fixture.test A +short +time=1 +tries=1 | grep -Fxq '192.0.2.9'
            dig @::1 fixture.test AAAA +tcp +short +time=1 +tries=1 | grep -Fxq '2001:db8::9'
            unbound-control status | grep -Fxq "version: $1"
            echo 'UDP/TCP fixture passed with validator enabled'
        '''
        for image, version in ((OLD_IMAGE, "1.25.1"), (IMAGE, "1.26.2"), (SECURITY_IMAGE, "1.26.3")):
            with self.subTest(image=image):
                command = ["docker", "run", "--rm", "--pull=never", "--network=none",
                    "--mount", "type=bind,src={},dst=/fixture,readonly".format(ROOT / "data/conf/unbound")]
                if os.getenv("MAILCOW_TEST_PLATFORM"):
                    command += ["--platform", os.environ["MAILCOW_TEST_PLATFORM"]]
                output = run(*command, "--entrypoint", "sh", image, "-ec", script, "check", version)
                self.assertIn("fixture passed", output)


if __name__ == "__main__":
    unittest.main(verbosity=2)
