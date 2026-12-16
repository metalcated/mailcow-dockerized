"""Compare the legacy stack and exercise the pinned Watchdog images offline."""

import hashlib
import os
from pathlib import Path
import re
import unittest

from test_phpfpm_legacy_update import ROOT, compose, run

BASELINE = "3fa94cef"
IMAGE = "ghcr.io/mailcow/watchdog:2.13@sha256:0eccc183c4aec13faed8fb335128443b9353574029cee4ec2464dddfad24c727"
ROLLBACK = "ghcr.io/mailcow/watchdog@sha256:58220cf0870e4c17cb035832809f8f0fca56ddb2fb74e5a12c7961eefef837b5"
ADAPTER = "data/Dockerfiles/watchdog/legacy-entrypoint.sh"
SERVICE = "watchdog-mailcow"


class WatchdogScopeTests(unittest.TestCase):
    def test_watchdog_only_and_rollback(self):
        source = (ROOT / "docker-compose.yml").read_text()
        before = compose(run("git", "show", BASELINE + ":docker-compose.yml"))
        after = compose(source)
        self.assertEqual(compose(source, watchdog_image="", watchdog_script=""), after)
        old = before["services"].pop(SERVICE)
        new = after["services"].pop(SERVICE)
        self.assertEqual(before, after)
        self.assertNotIn("postfix-tlspol-mailcow", after["services"])
        self.assertIn("olefy-mailcow", after["services"])
        self.assertEqual(old.pop("image"), "ghcr.io/mailcow/watchdog:2.07")
        self.assertIsNone(old.pop("command", None))
        self.assertEqual(new.pop("image"), IMAGE)
        self.assertEqual(new.pop("command"), ["/bin/bash", "/watchdog-legacy-entrypoint.sh"])
        schema = after["services"]["sogo-mailcow"]["environment"]["DB_VERSION"]
        self.assertEqual(new["environment"].pop("DB_VERSION"), schema)
        self.assertEqual(new["environment"].pop("DEV_MODE"), "n")
        self.assertEqual(new["environment"].pop("SKIP_OLEFY"), "n")
        mount = next(m for m in new["volumes"] if m["target"] == "/watchdog-legacy-entrypoint.sh")
        self.assertEqual(Path(mount["source"]), ROOT / ADAPTER)
        self.assertTrue(mount["read_only"])
        new["volumes"].remove(mount)
        self.assertEqual(old, new)
        rollback = compose(source, watchdog_image=ROLLBACK, watchdog_script="/watchdog.sh")
        self.assertEqual(rollback["services"][SERVICE]["command"], ["/bin/bash", "/watchdog.sh"])
        self.assertEqual(rollback["services"][SERVICE]["image"], ROLLBACK)
        run("bash", "-n", ADAPTER)


@unittest.skipUnless(os.getenv("MAILCOW_TEST_WATCHDOG_RUNTIME") == "1", "Requires both images locally")
class WatchdogRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = ["docker", "run", "--rm", "--pull=never", "--network=none", "--tmpfs", "/tmp",
                    "--mount", "type=bind,src={},dst=/adapter.sh,readonly".format(ROOT / ADAPTER)]
        if os.getenv("MAILCOW_TEST_PLATFORM"):
            cls.base += ["--platform", os.environ["MAILCOW_TEST_PLATFORM"]]
        cls.old = run(*cls.base, "--entrypoint", "cat", ROLLBACK, "/watchdog.sh")
        cls.original = run(*cls.base, "--entrypoint", "cat", IMAGE, "/watchdog.sh")
        cls.rendered = run(*cls.base, IMAGE, "/bin/bash", "/adapter.sh", "--print")

    def test_only_tls_policy_registration_omitted_and_wrong_image_rejected(self):
        self.assertEqual(hashlib.sha256(self.original.encode()).hexdigest(),
                         "a1e661e550305e98d90a30121a169c17f000321eca23987bf954a58dc672ebb3")
        block = re.search(r'\(\nwhile true; do\n  if ! postfix-tlspol_checks; then.*?BACKGROUND_TASKS\+=\(\$\{PID\}\)',
                          self.original, re.S).group()
        self.assertEqual(self.original.count(block), 1)
        self.assertEqual(self.rendered, self.original.replace(block, ""))
        self.assertIn("verified", run(*self.base, IMAGE, "/bin/bash", "/adapter.sh", "--check"))
        run(*self.base, ROLLBACK, "/bin/bash", "-n", "/watchdog.sh")
        run(*self.base, ROLLBACK, "/bin/bash", "-c", "! bash /adapter.sh --check")
        self.assertIn("/usr/lib/mailcow/check_dns.sh", self.rendered)
        self.assertIn("-f /etc/my.cnf.d/client.cnf", self.rendered)
        self.assertIn('"${DBV_NOW}" != "${DB_VERSION}"', self.rendered)

    def test_worker_parity_failure_dispatch_and_retry(self):
        # Run only the registration loops. Never execute a probe or the restart consumer.
        def workers(script):
            return script.split("# Create watchdog agents", 1)[1].split("# Monitor watchdog agents,", 1)[0]

        def names(script):
            return re.findall(r"if ! ([\w-]+_checks); then", workers(script))

        self.assertEqual(names(self.old), names(self.rendered))
        service = compose((ROOT / "docker-compose.yml").read_text())["services"][SERVICE]
        setup = ["BACKGROUND_TASKS=()", 'log_msg() { echo "ALERT:$*"; }']
        for key in ("SKIP_SOGO", "SKIP_CLAMD", "CHECK_UNBOUND", "SKIP_OLEFY",
                    "WATCHDOG_EXTERNAL_CHECKS", "WATCHDOG_MYSQL_REPLICATION_CHECKS"):
            setup.append(key + "=" + service["environment"][key])
        for name in names(self.rendered):
            setup.append(name + '() { if [[ $FAIL == y ]]; then FAIL=n; return 1; fi; '
                         'echo OK:' + name + '; exit 0; }')
        # Capture dispatches on stdout instead of allowing concurrent writes to the FIFO.
        loops = workers(self.rendered).replace(" > /tmp/com_pipe", "")
        for optional in (False, True):
            expected = names(self.old)
            if not optional:
                expected.remove("external_checks")
                expected.remove("mysql_repl_checks")
            for fail in ("n", "y"):
                script = "\n".join(setup) + "\nFAIL=" + fail + "\n"
                if optional:
                    script += "WATCHDOG_EXTERNAL_CHECKS=y\nWATCHDOG_MYSQL_REPLICATION_CHECKS=y\n"
                script += loops + '\nwait "${BACKGROUND_TASKS[@]}"\n'
                out = run(*self.base, "-i", IMAGE, "/bin/bash", "-s", input=script)
                self.assertCountEqual(re.findall(r"Spawned (\S+) with PID", out), expected)
                self.assertCountEqual(re.findall(r"OK:(\S+)", out), expected)
                self.assertEqual(out.count("ALERT:"), len(expected) if fail == "y" else 0)
                self.assertNotIn("postfix-tlspol", out)
                self.assertEqual(out.splitlines().count("olefy-mailcow"), int(fail == "y"))
                self.assertEqual(out.splitlines().count("postfix-mailcow"), int(fail == "y"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
