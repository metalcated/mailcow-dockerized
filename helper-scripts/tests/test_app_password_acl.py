"""Exercise the legacy app-password routes without touching a real mailbox."""
import base64
import json
import os
from pathlib import Path
import subprocess
import unittest

WEB = Path(__file__).resolve().parents[2] / "data/web"
PHP = json.loads(os.getenv("MAILCOW_PHP_COMMAND", '["php"]'))


def fixture(path):
    # Use the actual route with only the production service bootstrap removed.
    lines = (WEB / path).read_text().splitlines(keepends=True)
    body = "".join(line for line in lines if not line.startswith("require_once "))
    return "eval('?>' . base64_decode('" + base64.b64encode(body.encode()).decode() + "'));"


BOOT = fixture("inc/functions.app_passwd.inc.php") + r"""
class TestDatabase {
  public $writes = [];
  public $sql;
  function prepare($sql) { $this->sql = $sql; return $this; }
  function execute($args) {
    if (!str_starts_with($this->sql, 'SELECT')) $this->writes[] = strtok($this->sql, ' ');
    return true;
  }
  function fetch($mode) { return ['mailbox'=>'user@example.test', 'name'=>'Device', 'active'=>1]; }
  function fetchAll($mode) { return [['id'=>1,'name'=>'Device']]; }
  function lPush($name, $value) {}
}
$pdo = $redis = new TestDatabase;
function mailbox() {return ['domain'=>'example.test'];}
function hasMailboxObjectAccess($user, $role, $mailbox) {return $user === $mailbox;}
function hash_password($value) {return 'fixture';}
function getGUID() {return 'fixture';}
function get_remote_ip() {return '192.0.2.1';}
function cors($mode) {}
$PASSWD_REGEP = '.+';
$mailcow_hostname = 'mail.example.test';
$UI_TEXTS = ['main_name'=>'Webmail'];
$_SERVER = ['HTTP_USER_AGENT'=>'Macintosh','REQUEST_METHOD'=>'POST','REQUEST_URI'=>'/api/v1/add/app-passwd','HTTP_CONTENT_TYPE'=>''];
$_SESSION = ['mailcow_cc_username'=>'user@example.test','mailcow_cc_role'=>'user'];
$attr = ['id'=>1,'app_name'=>'Device','active'=>1,'protocols'=>['imap_access'],
         'app_passwd'=>'fixture-only','app_passwd2'=>'fixture-only',
         'password'=>'fixture-only','password2'=>'fixture-only'];
$_POST = ['attr'=>json_encode($attr)];
$_GET = ['query'=>'add/app-passwd'];
"""


def run(code):
    result = subprocess.run(PHP, input="<?php\n" + BOOT + code, text=True, capture_output=True)
    if result.returncode:
        raise AssertionError(result.stderr)
    return json.loads(result.stdout)


class AppPasswordAclTests(unittest.TestCase):
    def test_write_acl_and_mailbox_scope(self):
        report = run(r"""
foreach ([null,0,'0',1,'1'] as $grant) {
  unset($_SESSION['acl']);
  if (isset($grant)) $_SESSION['acl']['app_passwds'] = $grant;
  foreach (['add','edit','delete'] as $action) {
    $_SESSION['return'] = $pdo->writes = [];
    $result = app_passwd($action, $attr);
    $out[] = [$result !== false, $pdo->writes, $_SESSION['return'][0]['type'],
              str_contains(json_encode($_SESSION['return']), 'fixture-only')];
  }
}
$attr['username']='other@example.test';
$out[] = app_passwd('add', $attr);
unset($_SESSION['acl']);
$out[] = app_passwd('get')[0]['name'];
echo json_encode($out);
""")
        self.assertEqual(report[-2:], [False, "Device"])
        for i, row in enumerate(report[:-2]):
            writes = [["INSERT"], ["UPDATE", "UPDATE"], ["DELETE"]][i % 3]
            self.assertEqual(row, [True, writes, "success", False] if i >= 9 else [False, [], "danger", False])

    def test_api_requires_complete_writable_session(self):
        for setup, expected in [
            ("unset($_SESSION['mailcow_cc_username']);", 403),
            ("$_SESSION['pending_mailcow_cc_username']='pending';", 403),
            ("$_SESSION['mailcow_cc_api_access']='ro';", 403),
            ("$_SESSION['acl']['app_passwds']=0;", 200),
            ("$_SESSION['mailcow_cc_api_access']='rw';", 200),
        ]:
            result = run("""
$_SESSION['acl']['app_passwds']=1;
http_response_code(200);
ob_start();
register_shutdown_function(function() {
  global $pdo;
  $response = json_decode(ob_get_clean(), true);
  echo json_encode([http_response_code(), $pdo->writes, $response[0]['type'] ?? $response['type']]);
});
""" + setup + fixture("json_api.php"))
            self.assertEqual(result[0], expected)
            if expected == 403:
                self.assertEqual(result[1:], [[], "error"])
            elif "app_passwds" in setup:
                self.assertEqual(result[1:], [[], "danger"])
            else:
                self.assertEqual(result[1:], [["INSERT"], "success"])

    def test_apple_profile_with_and_without_permission(self):
        for acl, requested, only_email in [(0, 1, 0), (1, 0, 0), (1, 1, 1), (1, 1, 0)]:
            result = run(f"""
$_SESSION['acl']['app_passwds']='{acl}';
if ({requested}) $_GET['app_password']='';
if ({only_email}) $_GET['only_email']='';
ob_start();
""" + fixture("mobileconfig.php") + """
$profile = ob_get_clean();
echo json_encode([$pdo->writes, str_contains($profile, '<key>IncomingPassword</key>'),
                  str_contains($profile, '<key>CardDAVPassword</key>'),
                  str_contains($profile, '<key>IncomingMailServerHostName</key>')]);
""")
            enabled = bool(acl and requested)
            self.assertEqual(result, [["INSERT"] if enabled else [], enabled, enabled and not only_email, True])
