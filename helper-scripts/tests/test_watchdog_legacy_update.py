"""Compare the legacy stack and exercise the pinned Watchdog images offline."""

import hashlib
import os
from pathlib import Path
import re
import unittest

from test_phpfpm_legacy_update import ROOT, compose, run

BASELINE = "3fa94cef"
STAGE = "e226392e"
IMAGE = "ghcr.io/mailcow/watchdog:2.13@sha256:0eccc183c4aec13faed8fb335128443b9353574029cee4ec2464dddfad24c727"
ROLLBACK = "ghcr.io/mailcow/watchdog@sha256:58220cf0870e4c17cb035832809f8f0fca56ddb2fb74e5a12c7961eefef837b5"
ADAPTER = "data/Dockerfiles/watchdog/legacy-entrypoint.sh"
SERVICE = "watchdog-mailcow"
BUNDLE_IMAGE = "ghcr.io/mailcow/watchdog:2.14@sha256:248f538ce900d3472cecb45e14a4ca2b21bfcd962236d2f4eb24ac884ec4800e"
REVISION_B_IMAGE = "ghcr.io/mailcow/watchdog:2.15@sha256:3f8fe6980502255d70f4c198b5575c4e9bca5e16fcb50475ffec96cfc2f6c3d3"


class WatchdogScopeTests(unittest.TestCase):
    def test_bundle_2_image_only_and_adapter_rollback(self):
        source = (ROOT / "docker-compose.yml").read_text()
        service = compose(run("git", "show", "529e9a298:docker-compose.yml"))["services"][SERVICE]
        self.assertEqual(service["image"], IMAGE)
        socket = next(m for m in service["volumes"] if m["source"] == "mysql-socket-vol-1")
        socket["read_only"] = True
        self.assertEqual(compose(source, watchdog_image=IMAGE)["services"][SERVICE], service)
        service["image"] = BUNDLE_IMAGE
        self.assertEqual(compose(source, watchdog_image=BUNDLE_IMAGE)["services"][SERVICE], service)
        service["image"] = REVISION_B_IMAGE
        self.assertEqual(compose(source)["services"][SERVICE], service)
        self.assertEqual(compose(source, watchdog_image="")["services"][SERVICE], service)

    def test_watchdog_only_and_rollback(self):
        source = run("git", "show", STAGE + ":docker-compose.yml")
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
        self.assertEqual(new["environment"].pop("WATCHDOG_NOTIFY_LOCAL_POSTFIX"), "y")
        mount = next(m for m in new["volumes"] if m["target"] == "/watchdog-legacy-entrypoint.sh")
        self.assertEqual(Path(mount["source"]), ROOT / ADAPTER)
        self.assertTrue(mount["read_only"])
        new["volumes"].remove(mount)
        self.assertEqual(old, new)
        rollback = compose(source, watchdog_image=ROLLBACK, watchdog_script="/watchdog.sh")
        self.assertEqual(rollback["services"][SERVICE]["command"], ["/bin/bash", "/watchdog.sh"])
        self.assertEqual(rollback["services"][SERVICE]["image"], ROLLBACK)
        run("bash", "-n", ADAPTER)

    def test_only_local_notification_switch_added_and_can_be_disabled(self):
        before = compose(run("git", "show", "10f54996:docker-compose.yml"))
        source = run("git", "show", STAGE + ":docker-compose.yml")
        for override, value in ((None, "y"), ("n", "n")):
            after = compose(source, watchdog_local_postfix=override)
            self.assertEqual(after["services"][SERVICE]["environment"].pop("WATCHDOG_NOTIFY_LOCAL_POSTFIX"), value)
            self.assertEqual(after, before)


@unittest.skipUnless(os.getenv("MAILCOW_TEST_WATCHDOG_RUNTIME") == "1", "Requires both images locally")
class WatchdogRuntimeTests(unittest.TestCase):
    image = IMAGE
    digest = "a1e661e550305e98d90a30121a169c17f000321eca23987bf954a58dc672ebb3"

    @classmethod
    def setUpClass(cls):
        cls.base = ["docker", "run", "--rm", "--pull=never", "--network=none", "--tmpfs", "/tmp",
                    "--mount", "type=bind,src={},dst=/adapter.sh,readonly".format(ROOT / ADAPTER)]
        if os.getenv("MAILCOW_TEST_PLATFORM"):
            cls.base += ["--platform", os.environ["MAILCOW_TEST_PLATFORM"]]
        cls.old = run(*cls.base, "--entrypoint", "cat", ROLLBACK, "/watchdog.sh")
        cls.original = run(*cls.base, "--entrypoint", "cat", cls.image, "/watchdog.sh")
        cls.rendered = run(*cls.base, cls.image, "/bin/bash", "/adapter.sh", "--print")

    def test_only_worker_and_notification_route_changed_and_wrong_image_rejected(self):
        self.assertEqual(hashlib.sha256(self.original.encode()).hexdigest(), self.digest)
        block = re.search(r'\(\nwhile true; do\n  if ! postfix-tlspol_checks; then.*?BACKGROUND_TASKS\+=\(\$\{PID\}\)',
                          self.original, re.S).group()
        self.assertEqual(self.original.count(block), 1)
        expected = self.original.replace(block, "")
        start = "      RCPT_DOMAIN=\n"
        end = '        "${SMTP_VERBOSE}"'
        self.assertTrue(self.rendered.startswith(expected[:expected.index(start)]))
        self.assertTrue(self.rendered.endswith(expected[expected.index(end):]))
        self.assertIn("verified", run(*self.base, self.image, "/bin/bash", "/adapter.sh", "--check"))
        run(*self.base, ROLLBACK, "/bin/bash", "-n", "/watchdog.sh")
        run(*self.base, ROLLBACK, "/bin/bash", "-c", "! bash /adapter.sh --check")
        self.assertIn("/usr/lib/mailcow/check_dns.sh", self.rendered)
        self.assertIn("-f /etc/my.cnf.d/client.cnf", self.rendered)
        self.assertIn('"${DBV_NOW}" != "${DB_VERSION}"', self.rendered)

    def notify(self, recipients, enabled="y", fail=False):
        # Run the real notification function with command doubles, never the workers.
        function = self.rendered.split("function notify_error()", 1)[1].split("get_container_ip()", 1)[0]
        fixture = r"""
log_msg() { echo "LOG:$*"; }
dig() { [[ ${2,,} != local.test && $2 != missing.test ]] && echo '10 mx.remote.test.'; }
curl() { echo WEBHOOK; }
timeout() {
  if [[ $2 == redis-cli ]]; then
    [[ $REDISCLI_AUTH == fixture && $* != *fixture* && $* == *"HGET DOMAIN_MAP "* ]] || exit 6
    case ${!#} in
      local.test) echo 1 ;;
      outage.test) return 124 ;;
    esac
    return 0
  fi
  [[ $1 == 10s && $2 == ./smtp-cli ]] || exit 7
  local server=direct recipient
  for arg in "$@"; do
    case "$arg" in
      --server=*) server=${arg#*=} ;;
      --to=*) recipient=${arg#*=} ;;
    esac
  done
  echo "SEND:$recipient:$server"
  [[ $FAIL == y ]] && return 0
  return 1
}
notify_error watchdog-mailcow "Startup fixture"
"""
        env = {"WATCHDOG_NOTIFY_EMAIL": recipients, "WATCHDOG_NOTIFY_LOCAL_POSTFIX": enabled,
               "REDISPASS": "fixture", "WATCHDOG_NOTIFY_WEBHOOK": "https://example.invalid",
               "WATCHDOG_NOTIFY_WEBHOOK_BODY": "{}", "FAIL": "y" if fail else "n"}
        args = [arg for key, value in env.items() for arg in ("-e", key + "=" + value)]
        return run(*self.base, "-i", *args, self.image, "/bin/bash", "-s",
                   input="function notify_error()" + function + fixture)

    def test_mixed_recipients_do_not_share_routes_or_require_public_mx_for_local_mail(self):
        out = self.notify("a@LOCAL.test,b@remote.test,c@missing.test,d@local.test")
        self.assertEqual(re.findall(r"^SEND:(.*)$", out, re.M),
                         ["a@LOCAL.test:postfix-mailcow:25", "b@remote.test:direct",
                          "d@local.test:postfix-mailcow:25"])
        self.assertIn("Cannot determine MX for c@missing.test", out)
        self.assertEqual(out.count("Sent notification email"), 3)
        self.assertEqual(out.count("WEBHOOK"), 1)

    def test_map_timeout_opt_out_and_smtp_rejection(self):
        self.assertIn("SEND:a@outage.test:direct", self.notify("a@outage.test"))
        self.assertIn("SEND:a@remote.test:direct", self.notify("a@remote.test", enabled="n"))
        self.assertIn("Cannot determine MX", self.notify("a@local.test", enabled="n"))
        out = self.notify("a@local.test", fail=True)
        self.assertEqual(out.count("SEND:"), 1)
        self.assertIn("Error while sending notification email", out)
        self.assertNotIn("Sent notification email", out)
        self.assertIn("WEBHOOK", out)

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
                out = run(*self.base, "-i", self.image, "/bin/bash", "-s", input=script)
                self.assertCountEqual(re.findall(r"Spawned (\S+) with PID", out), expected)
                self.assertCountEqual(re.findall(r"OK:(\S+)", out), expected)
                self.assertEqual(out.count("ALERT:"), len(expected) if fail == "y" else 0)
                self.assertNotIn("postfix-tlspol", out)
                self.assertEqual(out.splitlines().count("olefy-mailcow"), int(fail == "y"))
                self.assertEqual(out.splitlines().count("postfix-mailcow"), int(fail == "y"))


class BundleWatchdogRuntimeTests(WatchdogRuntimeTests):
    image = BUNDLE_IMAGE
    digest = "76cafcc5ca40ce11a14f2a77715294290510a00d399c775ea413892d94609610"

    def test_preserve_separate_email_and_webhook_bodies(self):
        start = '      MAIL_BODY="${BODY}"'
        end = '      timeout 10s ./smtp-cli'
        self.assertIn(self.original[self.original.index(start):self.original.index(end)], self.rendered)
        self.assertIn('--body-plain="${MAIL_BODY}"', self.rendered)
        self.assertIn('WEBHOOK_TEXT="${BODY}"', self.rendered)


class RevisionBWatchdogRuntimeTests(BundleWatchdogRuntimeTests):
    image = REVISION_B_IMAGE
    digest = "008fbb2e0f3c4f16787b886456e855e3eaef809efca9bb458ce88ff2c5a5dc89"


if __name__ == "__main__":
    unittest.main(verbosity=2)
