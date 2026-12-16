"""MAILCOW_TEST_TRIM_RUNTIME=1 runs the pinned Dovecot and Redis images offline."""
import os
import subprocess
import time
import unittest
import uuid

from test_phpfpm_legacy_update import ROOT, run
from test_redis_legacy_update import IMAGE as REDIS


SCRIPT = ROOT / "data/Dockerfiles/dovecot/trim_logs.sh"
HOOK = ROOT / "data/hooks/dovecot/secure-trim-logs.sh"
IMAGE = "ghcr.io/mailcow/dovecot@sha256:4b351795c1e08f52c6ea5de23054fb7ff94d144ff3263821178cc4f883b6f0e1"
KEYS = ("ACME_LOG POSTFIX_MAILLOG DOVECOT_MAILLOG SOGO_LOG NETFILTER_LOG "
        "AUTODISCOVER_LOG API_LOG RL_LOG WATCHDOG_LOG CRON_LOG").split()
SECRET = "fixture-only * [test] $value /&"


class TrimLogsTests(unittest.TestCase):
    def test_hook_matches_image_build_source(self):
        self.assertTrue(os.access(HOOK, os.X_OK))
        for script in (HOOK, SCRIPT):
            run("bash", "-n", str(script))
        embedded = HOOK.read_text().split("<<'TRIM_LOGS'\n", 1)[1].split("TRIM_LOGS\n", 1)[0]
        self.assertEqual(embedded, SCRIPT.read_text())

    def test_failed_command_never_prints_password_or_arguments(self):
        # The fake client deliberately writes sensitive diagnostics to both streams.
        fixture = r'''
redis-cli() {
  [[ "$REDISCLI_AUTH" == "$REDISPASS" ]] || return 81
  [[ $# == 9 && $1 == -e && $2 == -h && $3 == "$expected_host" &&
     $4 == -p && $5 == "$expected_port" && $6 == LTRIM && $8 == 0 && $9 == 25 ]] || return 82
  printf '%s\n' "$REDISPASS"
  printf '%s\n' "$REDISPASS" >&2
  return 17
}
source "$1"
'''
        for host, port in [("", ""), ("primary.example.test", "6380")]:
            result = subprocess.run(
                ["bash", "-c", fixture, "fixture", str(SCRIPT)], text=True, capture_output=True,
                check=True, env=dict(PATH=os.environ["PATH"], LOG_LINES="25", REDISPASS=SECRET,
                                     REDIS_SLAVEOF_IP=host, REDIS_SLAVEOF_PORT=port,
                                     expected_host=host or "redis", expected_port=port or "6379"))
            self.assertEqual(result.stdout, "")
            self.assertEqual(result.stderr.splitlines(),
                             [f"Redis LTRIM {key} failed (exit 17)" for key in KEYS])


@unittest.skipUnless(os.getenv("MAILCOW_TEST_TRIM_RUNTIME") == "1", "Offline Dovecot trim fixture")
class TrimLogsRuntimeTests(unittest.TestCase):
    def dovecot(self, command, network="none", password=SECRET):
        return run("docker", "run", "--rm", "--pull=never", "--platform=linux/amd64",
                   "--network=" + network, "--entrypoint", "bash",
                   "-v", f"{HOOK}:/hooks/secure-trim-logs.sh:ro",
                   "-v", f"{SCRIPT}:/expected:ro", "-e", "LOG_LINES=2",
                   "-e", "REDISPASS=" + password, "-e", "REDIS_SLAVEOF_IP=127.0.0.1",
                   "-e", "REDIS_SLAVEOF_PORT=6379", IMAGE, "-ec", command)

    def test_pinned_script_install_restart_rollback_and_unknown_image(self):
        self.dovecot("""
            target=/usr/local/bin/trim_logs.sh
            hook=/hooks/secure-trim-logs.sh
            cp -p "$target" /original
            for attempt in first retry; do
              "$hook"
              cmp /expected "$target"
              test "$(stat -c %a:%u:%g "$target")" = 755:0:0
              /usr/local/bin/gosu vmail test -x "$target"
              inode=$(stat -c %i "$target")
              "$hook"
              test "$inode" = "$(stat -c %i "$target")"
              cp -p /original "$target"
              cmp /original "$target"
            done
            printf 'custom script\\n' >> "$target"
            before=$(sha256sum "$target")
            "$hook"
            test "$before" = "$(sha256sum "$target")"
        """)

    def test_real_redis_auth_failure_retry_and_retention(self):
        name = "dovecot-trim-" + uuid.uuid4().hex
        run("docker", "run", "--rm", "--pull=never", "--network=none", "--name", name,
            "-d", "-e", "REDISCLI_AUTH=" + SECRET, REDIS, "redis-server", "--bind", "127.0.0.1",
            "--save", "", "--appendonly", "no", "--requirepass", SECRET)
        self.addCleanup(run, "docker", "stop", name)
        for _ in range(30):
            if subprocess.run(["docker", "exec", name, "redis-cli", "PING"],
                              capture_output=True).stdout.strip() == b"PONG":
                break
            time.sleep(.1)
        else:
            self.fail("Redis fixture did not become ready")
        run("docker", "exec", name, "sh", "-ec",
            'for key do redis-cli RPUSH "$key" one two three four; done', "fixture", *KEYS, "OTHER")
        job = """
            /hooks/secure-trim-logs.sh
            /usr/local/bin/gosu vmail /usr/local/bin/trim_logs.sh 2>&1
        """
        failed = self.dovecot(job, "container:" + name, "fixture-wrong")
        self.assertEqual(len(failed.splitlines()), len(KEYS))
        for msg, key in zip(failed.splitlines(), KEYS):
            self.assertRegex(msg, rf"^Redis LTRIM {key} failed \(exit [1-9][0-9]*\)$")
        self.assertEqual(self.dovecot(job, "container:" + name), "")
        values = run("docker", "exec", name, "sh", "-ec",
                     'for key do redis-cli --raw LRANGE "$key" 0 -1; done', "fixture", *KEYS, "OTHER")
        self.assertEqual(values.splitlines(), ["one", "two", "three"] * (len(KEYS) + 1) + ["four"])
