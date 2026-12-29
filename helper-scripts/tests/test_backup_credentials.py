"""Exercise the helper commands with fictional values, never a live backup."""
import subprocess
import unittest
from pathlib import Path


HELPERS = Path(__file__).resolve().parents[1]
SCRIPTS = [HELPERS / name for name in ("backup_and_restore.sh", "_cold-standby.sh")]


class BackupCredentials(unittest.TestCase):
    def test_rotation_requires_success_in_any_argument_order(self):
        source = SCRIPTS[0].read_text()
        function = source[source.index("function backup()"):source.index("function restore()")]
        stubs = """
        mkdir() { :; }
        chmod() { :; }
        cp() { :; }
        touch() { :; }
        which() { echo fixture; }
        grep() { echo mariadb:fixture; }
        docker() {
          if [[ $1 == run ]]; then
            [[ "$*" != *"backup_$FAIL.tar.gz"* ]] || return 1
          else
            echo fixture
          fi
        }
        find() { echo rotation; }
        BACKUP_LOCATION=/fixture
        """
        for fail in ("vmail", "crypt", "redis", "rspamd", "postfix", "mariadb", "none"):
            for args in ("all --delete-days 7", "--delete-days 7 all"):
                run = subprocess.run(["bash", "-c", stubs + function + f"\nFAIL={fail} backup {args}"],
                                     capture_output=True, text=True, timeout=5)
                self.assertEqual(run.returncode, int(fail != "none"), (fail, run.stderr))
                self.assertEqual("rotation" in run.stdout, fail == "none")

    def test_sql_backup(self):
        for path in SCRIPTS:
            with self.subTest(script=path.name):
                source = path.read_text()
                start = source.index("sql_password=")
                if path.name.startswith("_"):
                    command = source[start:source.index(" ; then", start)].replace("if ! printf", "printf") + " || return 1"
                else:
                    command = source[start:source.index("\n      fi", start)]
                self.assertNotIn("rm -rf", command)
                script = r"""
DBROOT='fixture #quote"slash\value'
SQLIMAGE=mariadb:10.11
docker() {
  if [[ $1 != run ]]; then echo fixture; return; fi
  [[ "$*" != *"$DBROOT"* && "$*" != *--password* ]] || exit 2
  [[ "$*" == *--defaults-extra-file=/dev/shm/mariabackup.cnf* ]] || exit 3
  [[ "$*" == *" -i "* ]] || exit 4
  [[ $(cat) == $'[client]\npassword="fixture #quote\\"slash\\\\value"' ]] || exit 5
  echo received
  return "$RESULT"
}
run_backup() {
COMMAND
}
run_backup
""".replace("COMMAND", command)
                for status in (0, 1):
                    result = subprocess.run(["bash", "-c", f"RESULT={status}\n" + script],
                                            capture_output=True, text=True, timeout=5)
                    self.assertEqual(result.stdout.strip(), "received", result.stderr)
                    self.assertEqual(result.returncode, status)

    def test_redis_save(self):
        for path in SCRIPTS:
            command, = [line for line in path.read_text().splitlines() if "redis-cli -e save" in line]
            script = r"""
REDISPASS='redis fixture'
docker() {
  if [[ $1 == ps ]]; then echo fixture; return; fi
  [[ $* == 'exec -e REDISCLI_AUTH fixture redis-cli -e save' ]] || exit 2
  [[ $REDISCLI_AUTH == "$REDISPASS" ]] || exit 3
  echo received
  return "$RESULT"
}
save() {
COMMAND
echo complete
}
save
""".replace("COMMAND", command)
            for status in (0, 1):
                result = subprocess.run(["bash", "-c", f"RESULT={status}\n" + script],
                                        capture_output=True, text=True, timeout=5)
                self.assertEqual(result.stdout.splitlines(), ["received"] + ([] if status else ["complete"]))
                self.assertEqual(result.returncode, status)
