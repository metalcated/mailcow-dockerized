"""Run with MAILCOW_TEST_QUARANTINE_RUNTIME=1 and cached PHP and MariaDB images."""
import json
import os
import time
import unittest
import uuid

from test_app_password_acl import fixture
from test_phpfpm_legacy_update import IMAGE, ROOT, run


SCHEMA = """
CREATE TABLE domain (domain varchar(255));
CREATE TABLE domain_admins (username varchar(255), domain varchar(255), active int);
CREATE TABLE alias_domain (alias_domain varchar(255), target_domain varchar(255));
CREATE TABLE quarantine (
  id int PRIMARY KEY, rcpt varchar(255), qid text, subject text, symbols text,
  score int, sender text, action text, created datetime, notified int, msg text
);
INSERT INTO domain VALUES ('one.example.test'), ('onexexample.test'), ('other.test');
INSERT INTO domain_admins VALUES
  ('first','one.example.test',1), ('first','other.test',0), ('second','onexexample.test',1);
INSERT INTO alias_domain VALUES ('alias.example.test','one.example.test'),
  ('aliasxexample.test','other.test');
INSERT INTO quarantine (id, rcpt) VALUES
  (1,'a@one.example.test'), (2,'b@ONE.EXAMPLE.TEST'), (3,'c@alias.example.test'),
  (4,'a@onexexample.test'), (5,'c@aliasxexample.test'), (6,'d@sub.one.example.test'),
  (7,'e@other.test');
"""


@unittest.skipUnless(os.getenv("MAILCOW_TEST_QUARANTINE_RUNTIME") == "1", "offline Docker test")
class QuarantineScopeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = "mailcow-quarantine-fixture-" + uuid.uuid4().hex
        run("docker", "run", "--rm", "--pull=never", "--network=none", "-d",
            "--name", cls.db, "--tmpfs", "/var/lib/mysql",
            "-e", "MARIADB_ALLOW_EMPTY_ROOT_PASSWORD=1", "-e", "MARIADB_DATABASE=fixture",
            "mariadb:10.11", "--bind-address=127.0.0.1", "--character-set-server=utf8mb4",
            "--collation-server=utf8mb4_general_ci")
        cls.addClassCleanup(run, "docker", "stop", cls.db)
        mysql = ["docker", "exec", "-i", cls.db, "mariadb", "-h127.0.0.1", "-uroot", "fixture"]
        deadline = time.monotonic() + 45
        while True:
            try:
                run(*mysql, input="SELECT 1;")
                break
            except AssertionError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(1)
        run(*mysql, input=SCHEMA)

    def listing(self, role, username):
        code = """<?php
$pdo = new PDO('mysql:host=127.0.0.1;dbname=fixture;charset=utf8mb4', 'root', '');
$redis = new class { function lPush($key, $value) {} };
function get_remote_ip() { return '192.0.2.1'; }
function cors($mode) {}
$_SERVER = ['REQUEST_METHOD'=>'GET','REQUEST_URI'=>'/api/v1/get/quarantine/all','HTTP_CONTENT_TYPE'=>''];
$_GET = ['query'=>'get/quarantine/all'];
$_SESSION = ['mailcow_cc_role'=>$argv[1], 'mailcow_cc_username'=>$argv[2]];
"""
        code += fixture("inc/functions.mailbox.inc.php")
        code += fixture("inc/functions.quarantine.inc.php")
        code += fixture("json_api.php")
        rows = json.loads(run("docker", "run", "--rm", "--pull=never",
                              "--network=container:" + self.db, "-i", "--entrypoint", "php",
                              IMAGE, "--", role, username, input=code))
        for row in rows:
            self.assertNotIn("msg", row)
        return sorted(int(row["id"]) for row in rows)

    def test_only_granted_primary_and_alias_domains(self):
        self.assertEqual(self.listing("domainadmin", "first"), [1, 2, 3])
        self.assertEqual(self.listing("domainadmin", "second"), [4])
        self.assertEqual(self.listing("domainadmin", "unassigned"), [])
        self.assertEqual(self.listing("domainadmin", "first"), [1, 2, 3])

    def test_attachment_release_mailer_failure_is_handled(self):
        result = run("docker", "run", "--rm", "--pull=never", "--network=none",
                     "-v", f"{ROOT}/data/conf/phpfpm/php-conf.d/other.ini:/usr/local/etc/php/conf.d/zzz-other.ini:ro",
                     "--add-host", "postfix:127.0.0.1", "--add-host", "postfix-mailcow:127.0.0.1",
                     "-v", f"{ROOT}/data/web/inc:/inc:ro", "--entrypoint", "php", IMAGE, "-r", r"""
            require '/inc/lib/vendor/autoload.php';
            require '/inc/functions.quarantine.inc.php';
            $lang = ['quarantine'=>['release_subject'=>'Release %s','release_body'=>'Mail']];
            $redis = new class { function get($name) { return 'attachment'; } };
            $pdo = new class {
              function prepare($sql) {
                if (!str_starts_with($sql, 'SELECT')) throw new RuntimeException('unexpected write');
                return $this;
              }
              function execute($args) {}
              function fetch($mode) {
                return ['id'=>1,'qid'=>'sample','sender'=>'sender@example.test',
                        'rcpt'=>'test@example.test','msg'=>"Subject: fixture\r\n\r\nexample"];
              }
            };
            function logger($event) { echo $event['return'][0]['msg'][0]; }
            if (quarantine('quick_release', str_repeat('a',64)) !== false) exit(1);
        """)
        self.assertEqual(result, "release_send_failed")

    def test_admin_and_mailbox_scopes(self):
        self.assertEqual(self.listing("admin", "admin"), list(range(1, 8)))
        self.assertEqual(self.listing("user", "a@one.example.test"), [1])
        self.assertEqual(self.listing("user", "empty@one.example.test"), [])
