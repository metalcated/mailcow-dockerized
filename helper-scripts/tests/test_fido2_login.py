"""Run with MAILCOW_TEST_FIDO2_RUNTIME=1, cached PHP and MariaDB images, no external network."""
import json
import os
import time
import unittest
import uuid

from test_phpfpm_legacy_update import IMAGE, ROOT, run


SCHEMA = """
CREATE TABLE admin (username varchar(255) PRIMARY KEY, superadmin tinyint, active tinyint);
INSERT INTO admin VALUES ('admin',1,1), ('manager',0,1), ('disabled',1,0),
  ('off@one.test',0,0), ('invalid',2,1);
CREATE TABLE domain (domain varchar(255) PRIMARY KEY, active tinyint);
INSERT INTO domain VALUES ('one.test',1), ('two.test',0);
CREATE TABLE mailbox (username varchar(255) PRIMARY KEY, domain varchar(255), kind varchar(100),
  active tinyint, attributes JSON);
INSERT INTO mailbox VALUES
  ('box@one.test','one.test','',1,'{"shared":"0","force_pw_update":"0"}'),
  ('off@one.test','one.test','',1,'{}'),
  ('off@two.test','two.test','',1,'{}'),
  ('missing@three.test','three.test','',1,'{}'),
  ('inactive@one.test','one.test','',0,'{}'),
  ('locked@one.test','one.test','',2,'{}'),
  ('shared@one.test','one.test','',1,'{"shared":"1"}'),
  ('update@one.test','one.test','',1,'{"force_pw_update":1}'),
  ('meeting@one.test','one.test','location',1,'{}'),
  ('equipment@one.test','one.test','thing',1,'{}'),
  ('team@one.test','one.test','group',1,'{}');
ALTER TABLE admin ADD password varchar(255) NOT NULL DEFAULT 'fixture';
ALTER TABLE mailbox ADD password varchar(255) NOT NULL DEFAULT 'fixture';
CREATE TABLE fido2 (username varchar(255), credentialId blob, credentialPublicKey text,
  certificateSubject text, active tinyint DEFAULT 1);
INSERT INTO fido2 (username,credentialId,credentialPublicKey)
  SELECT username,username,'fixture' FROM
    (SELECT username FROM admin UNION SELECT username FROM mailbox UNION SELECT 'removed') u;
INSERT INTO fido2 VALUES ('box@one.test','revoked','fixture',NULL,0);
"""


# Use the live endpoint code with an isolated bootstrap and synthetic verifier verdict.
BOOT = r"""<?php
$_SERVER = ['REQUEST_METHOD'=>'POST', 'REQUEST_URI'=>'/api/v1/process/fido2-args',
            'SERVER_NAME'=>'mail.test', 'HTTP_HOST'=>'mail.test', 'REMOTE_ADDR'=>'192.0.2.10',
            'HTTP_CONTENT_TYPE'=>'', 'HTTP_ORIGIN'=>''];
$_GET = ['query'=>'process/fido2-args'];
require '/inc/vars.inc.php';
$database_pass = 'fixture';
require '/inc/functions.inc.php';
$ADMIN_IP_ALLOWLIST = ['192.0.2.0/24'];
$pdo = new PDO('mysql:host=127.0.0.1;dbname=fixture;charset=utf8mb4', 'root', '',
               [PDO::ATTR_EMULATE_PREPARES=>false]);
function get_remote_ip() { return $_SERVER['REMOTE_ADDR']; }
$redis = new class { function lPush($k,$v) {} function hMGet($k,$v) { return []; } };
$WebAuthn = new class {
  public $called = false;
  function processGet(...$args) {
    $this->called = true;
    if ($GLOBALS['argv'][2] === 'error') throw new RuntimeException('verification failed');
    return $GLOBALS['argv'][2] !== 'invalid';
  }
};
session_start();
$before = session_id();
if ($argv[2] !== 'missing') $_SESSION['challenge'] = 'fixture';
$body = json_encode(['id'=>base64_encode($argv[1]), 'clientDataJSON'=>'',
                     'authenticatorData'=>'', 'signature'=>'']);
if ($argv[2] === 'malformed') $body = '{}';
ob_start();
register_shutdown_function(function() use ($before, $WebAuthn) {
  $result = json_decode(ob_get_clean(), true);
  echo json_encode([$result, $_SESSION['mailcow_cc_role'] ?? null,
    $_SESSION['mailcow_cc_username'] ?? null, isset($_SESSION['fido2_cid']),
    session_status() === PHP_SESSION_ACTIVE && session_id() !== $before,
    isset($_SESSION['challenge']), $WebAuthn->called]);
});
"""


@unittest.skipUnless(os.getenv("MAILCOW_TEST_FIDO2_RUNTIME") == "1", "offline Docker test")
class Fido2LoginTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = "mailcow-fido2-fixture-" + uuid.uuid4().hex
        run("docker", "run", "--rm", "--pull=never", "--network=none", "-d",
            "--name", cls.db, "--tmpfs", "/var/lib/mysql",
            "-e", "MARIADB_ALLOW_EMPTY_ROOT_PASSWORD=1", "-e", "MARIADB_DATABASE=fixture",
            "mariadb:10.11", "--bind-address=127.0.0.1")
        cls.addClassCleanup(run, "docker", "stop", cls.db)
        cls.mysql = ["docker", "exec", "-i", cls.db, "mariadb", "-h127.0.0.1", "-uroot", "fixture"]
        deadline = time.monotonic() + 45
        while True:
            try:
                run(*cls.mysql, input="SELECT 1;")
                break
            except AssertionError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(1)
        run(*cls.mysql, input=SCHEMA)
        api = (ROOT / "data/web/json_api.php").read_text()
        cls.route = api.replace("require_once $_SERVER['DOCUMENT_ROOT'] . '/inc/prerequisites.inc.php';", "")
        cls.route = cls.route.replace("file_get_contents('php://input')", "$body")

    def login(self, name, role=None, verdict="ok", called=True):
        report = json.loads(run(
            "docker", "run", "--rm", "--pull=never", "--network=container:" + self.db,
            "--mount", f"type=bind,src={ROOT}/data/web/inc,dst=/inc,readonly",
            "-i", "--entrypoint", "php", IMAGE, "-d", "session.save_path=/tmp",
            "--", name, verdict, input=BOOT + "?>" + self.route))
        allowed = role is not None
        self.assertEqual(report, [{"success": allowed}, role, name if allowed else None,
                                  allowed, allowed, False, called])

    def test_roles_with_legacy_admin_schema_and_renewal(self):
        for name, role in (("admin", "admin"), ("manager", "domainadmin"), ("box@one.test", "user")):
            with self.subTest(name=name):
                self.login(name, role)

    def test_account_state_after_verification(self):
        for name in ("disabled", "off@one.test", "invalid", "removed", "off@two.test",
                     "missing@three.test", "inactive@one.test", "locked@one.test",
                     "shared@one.test", "update@one.test", "meeting@one.test",
                     "equipment@one.test", "team@one.test"):
            with self.subTest(name=name):
                self.login(name)

    def test_unusable_credential_or_assertion(self):
        for verdict in ("missing", "malformed", "invalid", "error"):
            with self.subTest(verdict=verdict):
                self.login("box@one.test", verdict=verdict, called=verdict in ("invalid", "error"))
        self.login("revoked", called=False)
        self.login("unknown", called=False)

    def test_disable_restore_and_retry_existing_key(self):
        self.login("box@one.test", "user")
        try:
            run(*self.mysql, input="UPDATE domain SET active=0 WHERE domain='one.test';")
            self.login("box@one.test")
        finally:
            run(*self.mysql, input="UPDATE domain SET active=1 WHERE domain='one.test';")
        self.login("box@one.test", "user")
