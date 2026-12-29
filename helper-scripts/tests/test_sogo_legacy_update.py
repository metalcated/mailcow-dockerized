"""SOGo-only stage and offline startup-fixture checks, with no production data.

Runtime startup uses the actual packaged bootstrap but stubs SQL, socket probes,
and the final daemon handoff. This verifies generated configuration and assets,
not real database compatibility, SSO, mail delivery, or Outlook behavior.
"""

import base64
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import subprocess
import tempfile
import unittest
import uuid

from test_phpfpm_legacy_update import ROOT, check_legacy_schema, compose, run


BASELINE = "f42caf12"
STAGE = "4d1a89d2"
OCTOBER_ROLLBACK = "ghcr.io/mailcow/sogo:5.12.9-1"
OLD_IMAGE = "ghcr.io/mailcow/sogo:5.12.12-1@sha256:dddbb48cbfbd0dd984953fd69e45ed3b33d157665f0ac3df9c0237876ebe8ae0"
IMAGE = "ghcr.io/mailcow/sogo:5.12.13-1@sha256:f6b085494f4582ec069f529d9dd367c0d61134576bbf6bfe4103a5f97671901f"
PRE_12B_IMAGE = "ghcr.io/mailcow/sogo:5.12.14-1@sha256:38a7243e4b2c43fb48c67150cf1458bc7e3038c4135799bff1b857ef9d8ebab9"
SECURITY_IMAGE = "ghcr.io/mailcow/sogo:5.12.14-2@sha256:3ad02b607d84cbf11b513665a551bc33cbfb395e85eb6f6a77f5dd251d9d60eb"
ASSETS = {
    "custom-theme.js": "js/theme.js",
    "custom-sogo.js": "js/custom-sogo.js",
    "theme-default.css": "css/theme-default.css",
    "custom-favicon.ico": "img/sogo.ico",
    "custom-shortlogo.svg": "img/sogo-compact.svg",
    "custom-fulllogo.svg": "img/sogo-full.svg",
    "custom-fulllogo.png": "img/sogo-logo.png",
}


class SogoComposeTests(unittest.TestCase):
    def test_only_sogo_image_changes(self):
        old = compose(run("git", "show", BASELINE + ":docker-compose.yml"))
        new = compose(run("git", "show", STAGE + ":docker-compose.yml"))
        old_image = old["services"]["sogo-mailcow"].pop("image")
        new_image = new["services"]["sogo-mailcow"].pop("image")
        self.assertEqual(old_image, OCTOBER_ROLLBACK)
        self.assertEqual(new_image, OLD_IMAGE)
        self.assertEqual(old, new)

    def test_image_rollback_and_retry(self):
        source = run("git", "show", STAGE + ":docker-compose.yml")
        expected = compose(source)
        rollback = compose(source, sogo_image=OCTOBER_ROLLBACK)
        expected["services"]["sogo-mailcow"]["image"] = OCTOBER_ROLLBACK
        self.assertEqual(rollback, expected)
        self.assertEqual(compose(source, sogo_image=""), compose(source))

    def test_december_image_and_legacy_schema_only(self):
        before = compose(run("git", "show", "c9bfd60d:docker-compose.yml"))
        source = run("git", "show", "e73daa6f:docker-compose.yml")
        service = before["services"]["sogo-mailcow"]
        self.assertEqual(service["image"], OLD_IMAGE)
        schema = re.findall(r'\$db_version\s*=\s*"([^"]+)";',
                            (ROOT / "data/web/inc/init_db.inc.php").read_text())
        self.assertEqual(schema, ["20112024_1105"])
        service["environment"]["DB_VERSION"] = schema[0]
        self.assertEqual(compose(source, sogo_image=OLD_IMAGE), before)
        service["image"] = IMAGE
        self.assertEqual(compose(source), before)
        self.assertEqual(compose(source, sogo_image=""), before)

    def test_security_update_changes_only_image_and_rolls_back(self):
        before = compose(run("git", "show", "e226392e:docker-compose.yml"))
        source = run("git", "show", "22f77de77:docker-compose.yml")
        service = before["services"]["sogo-mailcow"]
        self.assertEqual(service["image"], IMAGE)
        self.assertEqual(compose(source, sogo_image=IMAGE), before)
        service["image"] = PRE_12B_IMAGE
        self.assertEqual(compose(source), before)
        self.assertEqual(compose(source, sogo_image=""), before)

    def test_12b_image_and_rollback(self):
        source = (ROOT / "docker-compose.yml").read_text()
        service = compose(source)["services"]["sogo-mailcow"]
        self.assertEqual(service["image"], SECURITY_IMAGE)
        service["image"] = PRE_12B_IMAGE
        self.assertEqual(compose(source, sogo_image=PRE_12B_IMAGE)["services"]["sogo-mailcow"], service)

    def test_image_update_preserved_theme_at_rollout(self):
        for asset in ASSETS:
            path = "data/conf/sogo/" + asset
            with self.subTest(path=path):
                self.assertEqual(subprocess.check_output(["git", "show", STAGE + ":" + path], cwd=ROOT),
                                 subprocess.check_output(["git", "show", BASELINE + ":" + path], cwd=ROOT))

    def test_authentication_schema_and_routes_are_unchanged(self):
        check_legacy_schema(self, BASELINE)
        for path in (
            "data/conf/sogo/sogo.conf", "data/conf/sogo/plist_ldap",
            "data/conf/nginx/templates/sites-default.conf.j2",
            "data/conf/dovecot/auth/passwd-verify.lua",
        ):
            with self.subTest(path=path):
                self.assertEqual((ROOT / path).read_bytes(), subprocess.check_output(
                    ["git", "show", BASELINE + ":" + path], cwd=ROOT))
        self.assertTrue(os.access(ROOT / "data/conf/sogo/plist_ldap.sh", os.X_OK))
        run("bash", "-n", "data/conf/sogo/plist_ldap.sh")

    def test_runbook_commands_parse_and_preflight_never_runs_full_bootstrap(self):
        doc = (ROOT / "helper-scripts/maintenance/2026-10-sogo.md").read_text()
        blocks = re.findall(r"```sh\n(.*?)\n```", doc, re.DOTALL)
        self.assertGreaterEqual(len(blocks), 2)
        for block in blocks:
            run("bash", "-n", input=block)
        self.assertIn("cmp \"$RECOVERY_DIR/old-startup.sha256\"", doc)
        self.assertIn("Existing untracked LDAP script found; stop for review.", doc)
        self.assertNotIn("run --rm --no-deps --pull", doc)
        self.assertNotIn("supervisorctl", doc)
        self.assertNotIn("docker compose run", doc)
        checks = [line.strip() for line in doc.splitlines()
                  if line.strip().startswith("docker run ")]
        self.assertEqual(len(checks), 2)
        for check in checks:
            self.assertIn("--network=none", check)
            self.assertIn("--pull=never", check)
            self.assertNotIn("/var/run/mysqld", check)
            self.assertNotIn("/sogo_web", check)
        self.assertEqual(checks[1].count(",readonly\""), 2)


@unittest.skipUnless(os.getenv("MAILCOW_TEST_SOGO_RUNTIME") == "1",
                     "Set MAILCOW_TEST_SOGO_RUNTIME=1 for offline startup fixtures")
class SogoRuntimeTests(unittest.TestCase):
    def test_documented_preflight_runs_without_compose_network_or_volumes(self):
        doc = (ROOT / "helper-scripts/maintenance/2026-10-sogo.md").read_text()
        checks = [line.strip() for line in doc.splitlines()
                  if line.strip().startswith("docker run ")]
        with tempfile.TemporaryDirectory(prefix="mailcow-sogo-preflight-") as directory:
            env = os.environ.copy()
            env.update({"SOGO_TARGET": OLD_IMAGE, "RECOVERY_DIR": directory,
                        "PWD": str(ROOT)})
            for check in checks:
                run("bash", "-euc", check, env=env)
            actual = (Path(directory) / "new-startup.sha256").read_text()
            expected = self.container(OCTOBER_ROLLBACK, ["-ec",
                "sha256sum /bootstrap-sogo.sh /docker-entrypoint.sh /etc/supervisor/supervisord.conf"])
            self.assertEqual(actual, expected)

    def container(self, image, args, mounts=(), env=()):
        name = "mailcow-sogo-check-" + uuid.uuid4().hex
        command = ["docker", "run", "--rm", "--name", name, "--pull=never", "--network=none"]
        if os.getenv("MAILCOW_TEST_PLATFORM"):
            command += ["--platform", os.environ["MAILCOW_TEST_PLATFORM"]]
        for source, target in mounts:
            command += ["--mount", "type=bind,src={},dst={},readonly".format(source, target)]
        for value in env:
            command += ["--env", value]
        try:
            return run(*command, "--entrypoint", "bash", image, *args)
        except BaseException:
            subprocess.run(["docker", "stop", "--time", "1", name],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
            raise

    def test_entrypoint_and_supervisor_unchanged(self):
        script = "sha256sum /docker-entrypoint.sh /etc/supervisor/supervisord.conf"
        expected = self.container(OLD_IMAGE, ["-ec", script])
        for image in (IMAGE, SECURITY_IMAGE):
            self.assertEqual(self.container(image, ["-ec", script]), expected)

    def test_only_schema_wait_changes_in_51213_bootstrap(self):
        def bootstrap_parts(image):
            script = self.container(image, ["-ec", "cat /bootstrap-sogo.sh"])
            start, wait = script.split("# Wait for updated schema", 1)
            wait, end = wait.split('echo "DB schema is', 1)
            return (start, end), wait
        old, _ = bootstrap_parts(OLD_IMAGE)
        new, wait = bootstrap_parts(IMAGE)
        self.assertEqual(old, new)
        self.assertIn('while [[ "${DBV_NOW}" != "${DB_VERSION}" ]]', wait)

    def test_december_runtime_and_theme_hooks(self):
        script = """
            bash -n /bootstrap-sogo.sh
            grep -Fq 'while [[ "${DBV_NOW}" != "${DB_VERSION}" ]]' /bootstrap-sogo.sh
            test -d /usr/local/lib/GNUstep/SOGo/ActiveSync.SOGo
            frame=/usr/local/lib/GNUstep/SOGo/Templates/UIxPageFrame.wox
            grep -Fq 'css/theme-default.css' "$frame"
            grep -Fq 'list="additionalJSFiles"' "$frame"
            grep -Fq 'list="systemAdditionalJSFiles"' "$frame"
            test -x /usr/sbin/sogo-tool
            test -x /usr/sbin/sogo-ealarms-notify
            ldd /usr/local/sbin/sogod > /tmp/sogo-libraries
            if grep -q 'not found' /tmp/sogo-libraries; then exit 1; fi
            grep -aFom1 "$1" /usr/local/sbin/sogod /usr/local/lib/sogo/libSOGo.so.5
        """
        for image, version in ((IMAGE, "5.12.13"), (SECURITY_IMAGE, "5.12.14")):
            with self.subTest(version=version):
                report = self.container(image, ["-ec", script, "check", version])
                self.assertIn(version, report)

    def test_ldap_adapter_preserves_template_and_rejects_missing_arguments(self):
        with tempfile.TemporaryDirectory(prefix="mailcow-ldap-fixture-") as directory:
            template = Path(directory) / "plist_ldap"
            template.write_text('<dict><key>domain</key><string>${line}</string><key>gal</key><string>${gal}</string></dict>\n')
            mounts = [(template, "/etc/sogo/plist_ldap"),
                      (ROOT / "data/conf/sogo/plist_ldap.sh", "/etc/sogo/plist_ldap.sh")]
            output = self.container(SECURITY_IMAGE, ["/etc/sogo/plist_ldap.sh", "example.test", "YES"], mounts)
            value = plistlib.loads(('<?xml version="1.0"?><plist version="1.0">' + output + '</plist>').encode())
            self.assertEqual(value, {"domain": "example.test", "gal": "YES"})
            self.container(SECURITY_IMAGE, ["-ec", "if /etc/sogo/plist_ldap.sh; then exit 1; fi"], mounts)

    def startup_fixture(self, image, master="y"):
        with tempfile.TemporaryDirectory(prefix="mailcow-sogo-fixture-") as directory:
            binaries = Path(directory)
            stubs = {
                "mariadb-admin": "#!/bin/sh\nexit 0\n",
                "nc": "#!/bin/sh\nexit 1\n",
                "mariadb": """#!/bin/sh
printf '%s\\n' "$*" >> /tmp/sogo-queries
case "$*" in
  *'SELECT version FROM versions'*) printf '20112024_1105\\n' ;;
  *'SELECT domain, CASE gal'*) printf 'example.test\\tYES\\n' ;;
  *'DROP TRIGGER IF EXISTS sogo_update_password'*) : ;;
  *) echo 'Unexpected fixture SQL' >&2; exit 1 ;;
esac
""",
                "gosu": """#!/bin/sh
# Exercise the real privilege drop for plist creation, intercept only the daemon.
case "$1:$2" in
  sogo:mkdir|sogo:install) exec /usr/local/bin/gosu "$@" ;;
esac
test "$*" = 'sogo /usr/sbin/sogod' || exit 1
test "$(stat -c '%U:%G %a' /var/lib/sogo/GNUstep/Defaults/sogod.plist)" = "sogo:sogo 600" || exit 1
python3 - <<'PY'
import base64, hashlib, json, os
from pathlib import Path
web = Path("/sogo_web/WebServerResources")
print(json.dumps({
    "plist": base64.b64encode(Path("/var/lib/sogo/GNUstep/Defaults/sogod.plist").read_bytes()).decode(),
    "queries": Path("/tmp/sogo-queries").read_text(),
    "assets": {p: hashlib.sha256((web / p).read_bytes()).hexdigest() for p in os.environ["FIXTURE_ASSETS"].split()},
}))
PY
""",
            }
            for name, content in stubs.items():
                path = binaries / name
                path.write_text(content)
                path.chmod(0o755)
            service = compose((ROOT / "docker-compose.yml").read_text(), sogo_image=image)["services"]["sogo-mailcow"]
            mounts = [(binaries, "/fixture/bin")]
            for mount in service["volumes"]:
                if mount["type"] == "bind" and mount["target"] != "/hooks":
                    mounts.append((mount["source"], mount["target"]))
            output = self.container(service["image"], ["-ec", "mkdir -p /sogo_web /sogo_backup; exec timeout 30 bash /bootstrap-sogo.sh"], mounts, [
                "DB_VERSION=" + service["environment"]["DB_VERSION"],
                "FIXTURE_ASSETS=" + " ".join(ASSETS.values()),
                "PATH=/fixture/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
                "DBUSER=fixture", "DBPASS=fixture-only", "DBNAME=fixture", "MASTER=" + master,
                "IPV4_NETWORK=172.22.1", "MAILCOW_PASS_SCHEME=BLF-CRYPT", "TZ=America/New_York",
            ])
            result = json.loads(output.splitlines()[-1])
            result["plist"] = plistlib.loads(base64.b64decode(result["plist"]))
            return result

    def test_generated_profile_and_copied_theme_match_previous_image(self):
        old = self.startup_fixture(OLD_IMAGE)
        previous = self.startup_fixture(IMAGE)
        prior = self.startup_fixture(PRE_12B_IMAGE)
        new = self.startup_fixture(SECURITY_IMAGE)
        for value in (old, previous, prior, new):
            self.assertTrue(value["plist"].pop("SOGoEncryptionKey"))
        self.assertEqual(old, previous)
        self.assertEqual(previous, prior)
        self.assertEqual(prior, new)
        profile = new["plist"]
        self.assertEqual(profile["SOGoTrustProxyAuthentication"], "YES")
        self.assertIn("172.22.1.250:143", profile["SOGoIMAPServer"])
        self.assertIn("172.22.1.253:588", profile["SOGoSMTPServer"])
        self.assertIn("_sogo_static_view", profile["domains"]["example.test"]["SOGoUserSources"][0]["viewURL"])
        self.assertNotRegex(new["queries"], r"CREATE VIEW|ALTER TABLE|CREATE TRIGGER")
        for source, target in ASSETS.items():
            self.assertEqual(new["assets"][target], hashlib.sha256((ROOT / "data/conf/sogo" / source).read_bytes()).hexdigest())

    def test_replica_startup_does_not_drop_trigger(self):
        replica = self.startup_fixture(SECURITY_IMAGE, master="n")
        self.assertNotIn("DROP TRIGGER", replica["queries"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
