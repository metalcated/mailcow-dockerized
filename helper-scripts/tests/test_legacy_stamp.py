import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "maintenance/refresh-legacy-build.py"


class LegacyStamp(unittest.TestCase):
    def test_preview_apply_retry_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            def run(*args, check=True):
                return subprocess.run(args, cwd=tmp, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                      check=check, text=True)

            run("git", "init", "-q")
            path = Path(tmp) / "data/web/inc/app_info.inc.php"
            path.parent.mkdir(parents=True)
            (Path(tmp) / ".gitignore").write_text("/data/web/inc/app_info.inc.php\n")
            old = ('<?php\n  $MAILCOW_BRANCH="legacy";\n  $MAILCOW_UPDATEDAT=123;\n'
                   '  $MAILCOW_GIT_OWNER="mailcow";\n' +
                   ''.join(f'  $MAILCOW_GIT_{key}="previous";\n'
                           for key in ["VERSION", "COMMIT", "COMMIT_DATE", "URL"]))
            path.write_text(old)
            os.chmod(path, 0o640)
            for revision in ["first", "second"]:
                run("git", "-c", "user.email=build@example.test", "-c", "user.name=Build",
                    "-c", "commit.gpgsign=false", "commit", "--allow-empty", "-m", revision)
            run(sys.executable, SCRIPT)
            self.assertEqual(path.read_text(), old)
            for revision in ["HEAD", "HEAD^"]:
                run("git", "switch", "--detach", revision)
                commit, date = run("git", "log", "-1", "--format=%H%n%ci").stdout.splitlines()
                run(sys.executable, SCRIPT, "--apply")
                data = path.read_text()
                for field in [commit, commit[:9], date, "https://github.com/metalcated/mailcow-dockerized"]:
                    self.assertIn(f'="{field}";', data)
                self.assertIn('$MAILCOW_UPDATEDAT=123;', data)
                self.assertIn('$MAILCOW_GIT_OWNER="mailcow";', data)
                self.assertEqual(path.stat().st_mode & 0o777, 0o640)
                self.assertIn("Already current", run(sys.executable, SCRIPT, "--apply").stdout)
            for invalid in [old.replace("legacy", "master"), old.replace("COMMIT_DATE", "VERSION")]:
                path.write_text(invalid)
                self.assertNotEqual(run(sys.executable, SCRIPT, "--apply", check=False).returncode, 0)
                self.assertEqual(path.read_text(), invalid)
