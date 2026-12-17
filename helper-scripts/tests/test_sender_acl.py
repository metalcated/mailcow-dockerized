"""Exercise mailbox edits against an offline MariaDB fixture with cached images."""
import json
import os
import time
import unittest
import uuid

from test_app_password_acl import fixture
from test_phpfpm_legacy_update import IMAGE, ROOT, run


SCHEMA = """
CREATE TABLE domain (domain varchar(255), description text, aliases int, mailboxes int,
  defquota int, maxquota int, created datetime, modified datetime, quota int, relayhost int,
  relay_all_recipients int, relay_unknown_only int, backupmx int, gal int, active int);
INSERT INTO domain (domain, aliases, mailboxes, defquota, maxquota, quota) VALUES
  ('one.test',10,10,10,100,500), ('Other.test',10,10,10,100,500),
  ('xn--bcher-kva.test',10,10,10,100,500);
CREATE TABLE domain_admins (username varchar(255), domain varchar(255), active int);
INSERT INTO domain_admins VALUES ('manager','one.test',1);
CREATE TABLE alias_domain (alias_domain varchar(255), target_domain varchar(255));
INSERT INTO alias_domain VALUES ('alias.test','Other.test'), ('mine.test','one.test');
CREATE TABLE mailbox (username varchar(255), name varchar(255), active int, domain varchar(255),
  local_part varchar(255), quota bigint, created datetime, modified datetime, attributes JSON,
  custom_attributes JSON, kind varchar(20));
INSERT INTO mailbox VALUES ('box@one.test','Box',1,'one.test','box',1048576,NOW(),NOW(),'{}','{}','');
CREATE TABLE quota2 (username varchar(255), bytes bigint, messages int);
INSERT INTO quota2 VALUES ('box@one.test',0,0);
CREATE TABLE sasl_log (username varchar(255), datetime datetime, service varchar(20));
CREATE TABLE pushover (username varchar(255), active int);
CREATE TABLE spamalias (address varchar(255), `goto` varchar(255), validity int);
CREATE TABLE tags_mailbox (username varchar(255), tag_name varchar(255));
CREATE TABLE tags_domain (domain varchar(255), tag_name varchar(255));
CREATE TABLE alias (address varchar(255), `goto` varchar(255), domain varchar(255), active int);
INSERT INTO alias VALUES ('fixed@one.test','box@one.test','one.test',1);
ALTER TABLE alias ADD public_comment text, ADD private_comment text, ADD sogo_visible int;
CREATE TABLE sender_acl (logged_in_as varchar(255), send_as varchar(255), external int DEFAULT 0);
"""


@unittest.skipUnless(os.getenv("MAILCOW_TEST_SENDER_ACL_RUNTIME") == "1", "offline Docker test")
class SenderAclTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = "mailcow-sender-fixture-" + uuid.uuid4().hex
        run("docker", "run", "--rm", "--pull=never", "--network=none", "-d",
            "--name", cls.db, "--tmpfs", "/var/lib/mysql",
            "-e", "MARIADB_ALLOW_EMPTY_ROOT_PASSWORD=1", "-e", "MARIADB_DATABASE=fixture",
            "mariadb:10.11", "--bind-address=127.0.0.1", "--character-set-server=utf8mb4",
            "--collation-server=utf8mb4_general_ci")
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

    def setUp(self):
        run(*self.mysql, input="""
            DELETE FROM sender_acl;
            INSERT INTO sender_acl VALUES
              ('box@one.test','@one.test',0), ('box@one.test','@outside.test',1);
        """)

    def edit(self, attrs, grant=1, role="domainadmin"):
        code = """<?php
$pdo = new PDO('mysql:host=127.0.0.1;dbname=fixture;charset=utf8mb4', 'root', '');
$redis = new class { function lPush($k,$v) {} function hMGet($k,$v) { return []; } };
function get_remote_ip() { return '192.0.2.1'; }
function ratelimit() { return false; }
putenv('MASTER=y');
putenv('SKIP_SOGO=y');
$_SERVER = ['REQUEST_METHOD'=>'POST','REQUEST_URI'=>'/api/v1/edit/mailbox',
            'HTTP_CONTENT_TYPE'=>'','SERVER_NAME'=>'mail.example.test','HTTP_ORIGIN'=>''];
$_SESSION = ['mailcow_cc_role'=>$argv[3], 'mailcow_cc_username'=>'manager',
             'acl'=>['extend_sender_acl'=>$argv[2]]];
$_GET = ['query'=>'edit/mailbox'];
$_POST = ['items'=>json_encode(['box@one.test']), 'attr'=>$argv[1]];
ob_start();
try {
"""
        code += fixture("inc/functions.inc.php") + fixture("inc/functions.mailbox.inc.php")
        code += fixture("json_api.php") + """
  $response = json_decode(ob_get_clean(), true, 512, JSON_THROW_ON_ERROR);
  $view = mailbox('get', 'sender_acl_handles', 'box@one.test');
  echo json_encode([array_column($response, 'msg'), $view]);
} catch (Throwable $e) {
  fwrite(STDERR, $e->getMessage());
  exit(1);
}
"""
        messages, view = json.loads(run(
            "docker", "run", "--rm", "--pull=never", "--network=container:" + self.db,
            "-i", "--entrypoint", "php", IMAGE, "--", json.dumps(attrs), str(grant), role,
            input=code))
        self.assertIn(["mailbox_modified", "box@one.test"], messages)
        self.assertEqual(view["sender_acl_domains"]["rw"], ["one.test"])
        self.assertCountEqual(view["fixed_sender_aliases"], ["fixed@one.test", "box@mine.test"])
        if role == "domainadmin":
            self.assertEqual(view["sender_acl_domains"]["selectable"], [])
        return messages, view["external_sender_aliases"]

    def test_address_validation_and_catchall(self):
        code = """<?php
ini_set('display_errors', 'stderr');
$pdo = new PDO('mysql:host=127.0.0.1;dbname=fixture', 'root', '');
putenv('SKIP_SOGO=y');
$_SESSION = ['mailcow_cc_role'=>'admin', 'mailcow_cc_username'=>'manager'];
function ratelimit() { return false; }
""" + fixture("inc/functions.inc.php") + fixture("inc/functions.mailbox.inc.php") + r"""
$pdo->beginTransaction();
$parts = ['first.last', "o'neil", 'sales+tag', '"quoted"', "bad\n", '', null, []];
$valid = array_map('is_valid_local_part', $parts);
$add = mailbox('add', 'mailbox', ['domain'=>'one.test','local_part'=>'"quoted"']);
$rename = mailbox('edit', 'mailbox_rename', ['domain'=>'one.test','old_local_part'=>'box',
  'new_local_part'=>'"quoted"', 'create_alias'=>1]);
mailbox('add', 'alias', ['address'=>'@one.test,sales+tag@one.test,"quoted"@one.test',
  'goto'=>'box@one.test','active'=>1,'sogo_visible'=>1,'goto_spam'=>0,'goto_ham'=>0,
  'goto_null'=>0,'private_comment'=>'','public_comment'=>'']);
$rows = $pdo->query('SELECT address FROM alias ORDER BY address')->fetchAll(PDO::FETCH_COLUMN);
$pdo->rollBack();
echo json_encode([$valid, $add, $rename, $rows]);
"""
        report = run("docker", "run", "--rm", "--pull=never", "--network=container:" + self.db,
                     "-i", "--entrypoint", "php", IMAGE, input=code)
        self.assertEqual(json.loads(report), [
            [True, True, True, False, False, False, False, False], False, False,
            ["@one.test", "fixed@one.test", "sales+tag@one.test"]])

    def test_sogo_startup_refresh_and_single_mailbox(self):
        run(*self.mysql, input="""
            CREATE DATABASE sogo_fixture;
            USE sogo_fixture;
            CREATE TABLE versions (application varchar(50), version varchar(50));
            INSERT INTO versions VALUES ('db_schema','20112024_1105');
            CREATE TABLE mailbox (username varchar(255), domain varchar(255), password text,
              attributes JSON, name text, kind text, multiple_bookings int, active int);
            INSERT INTO mailbox VALUES
              ('a.b@one.test','one.test','enabled','{"sogo_access":1,"force_pw_update":0}','A','',0,1),
              ('a+b@one.test','one.test','disabled','{"sogo_access":0,"force_pw_update":0}','B','',0,1),
              ('c@one.test','one.test','expired','{"sogo_access":1,"force_pw_update":1}','C','',0,1);
            CREATE TABLE grouped_mail_aliases (username text, aliases text);
            INSERT INTO grouped_mail_aliases VALUES ('axb@one.test','other@one.test'),
              ('a.b@one.test,a+b@one.test','shared@one.test');
            CREATE TABLE grouped_domain_alias_address (username text, ad_alias text);
            CREATE TABLE grouped_sender_acl_external (username text, send_as_acl text);
            CREATE TABLE _sogo_static_view (c_uid varchar(255) PRIMARY KEY, domain text,
              c_name text, c_password text, c_cn text, mail text, aliases text, ad_aliases text,
              ext_acl text, kind text, multiple_bookings int);
            INSERT INTO _sogo_static_view (c_uid) VALUES ('stale@one.test');
        """)
        # Run the actual CLI bootstrap with only the database socket changed to loopback.
        code = r"""<?php
$_SERVER['HTTP_HOST'] = 'one.test';
$cli = file_get_contents('/web/inc/init_db.inc.php');
$cli = str_replace('unix_socket=" . $database_sock . "', 'host=127.0.0.1', $cli);
$cli = str_replace('__DIR__', "'/web/inc'", $cli);
ob_start();
eval('?>' . $cli);
$startup = ob_get_clean();
function rows($pdo) {
  return $pdo->query("SELECT c_uid, c_password, aliases FROM _sogo_static_view")
             ->fetchAll(PDO::FETCH_UNIQUE | PDO::FETCH_ASSOC);
}
$before = rows($pdo);
update_sogo_static_view('a+b@one.test');
$after = rows($pdo);
echo json_encode([str_contains($startup, 'Fixed _sogo_static_view'), count($before),
  $before['a.b@one.test']['c_password'] === 'enabled',
  $before['a.b@one.test']['aliases'], $after['a+b@one.test']['aliases'],
  str_starts_with($before['a+b@one.test']['c_password'], '{SSHA256}'),
  str_starts_with($before['c@one.test']['c_password'], '{SSHA256}'),
  $before['a+b@one.test']['c_password'] !== $after['a+b@one.test']['c_password'],
  $before['c@one.test'] === $after['c@one.test']]);
"""
        report = run("docker", "run", "--rm", "--pull=never", "--network=container:" + self.db,
                     "--mount", f"type=bind,src={ROOT}/data/web/inc,dst=/web/inc,readonly",
                     "-e", "DBUSER=root", "-e", "DBPASS=", "-e", "DBNAME=sogo_fixture",
                     "-e", "SKIP_SOGO=n", "-i", "--entrypoint", "php", IMAGE, input=code)
        self.assertEqual(json.loads(report), [True, 3, True, "shared@one.test",
                                             "shared@one.test", True, True, True, True])

    def test_hosted_and_alias_domains_across_admin_scopes(self):
        for role in ("domainadmin", "admin"):
            with self.subTest(role=role):
                messages, external = self.edit({"extended_sender_acl":
                    "one.test, @mine.test; OTHER.test, user@other.test, @Alias.test, "
                    "user@ALIAS.test, b\u00fccher.test, not_valid, valid@outside.test"}, role=role)
                self.assertEqual(external, ["valid@outside.test"])
                self.assertIn(["extra_acl_invalid", "not_valid"], messages)
                self.assertCountEqual(
                    [m[1] for m in messages if m[0] == "extra_acl_invalid_domain"],
                    ["one.test", "mine.test", "other.test", "other.test", "alias.test",
                     "alias.test", "xn--bcher-kva.test"])

    def test_permission_and_unrelated_edit_preserve_grants(self):
        messages, external = self.edit({"extended_sender_acl": "new.test"}, grant=0)
        self.assertIn("extended_sender_acl_denied", messages)
        self.assertEqual(external, ["@outside.test"])
        self.assertEqual(self.edit({"name": "Renamed"})[1], ["@outside.test"])

    def test_external_edit_retry_reopen_and_clear(self):
        attrs = {"extended_sender_acl": "a@outside.test; new.test, @new.test"}
        for change in (attrs, attrs, {"name": "Box"}):
            messages, external = self.edit(change)
            self.assertEqual(len(messages), 1)
            self.assertCountEqual(external, ["a@outside.test", "@new.test"])
        self.assertEqual(self.edit({"extended_sender_acl": ""})[1], [])
