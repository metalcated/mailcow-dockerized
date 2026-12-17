"""Offline DKIM management tests. Never return generated key material to the runner."""

import json
import unittest

from test_app_password_acl import PHP, fixture
from test_phpfpm_legacy_update import run


BOOT = fixture("inc/functions.dkim.inc.php") + r"""
$_SESSION = ['mailcow_cc_username'=>'admin', 'mailcow_cc_role'=>'admin'];
$SPLIT_DKIM_255 = $SHOW_DKIM_PRIV_KEYS = false;
function is_valid_domain_name($domain) { return str_ends_with($domain, '.test'); }
function hasDomainAccess($user, $role, $domain) {
  return $role === 'admin' || ($role === 'domainadmin' && $domain === 'example.test');
}
function cors($mode) {}
function get_remote_ip() { return '192.0.2.1'; }
$redis = new class {
  public $hashes = [
    'DKIM_PUB_KEYS'=>['sub.example.test'=>'sub-public', 'source.test'=>'source-public'],
    'DKIM_SELECTORS'=>['sub.example.test'=>'dkim', 'source.test'=>'dkim.sub'],
    'DKIM_PRIV_KEYS'=>['dkim.sub.example.test'=>'sub-key', 'dkim.sub.source.test'=>'source-key']
  ];
  public $logs = [];
  function hGet($key, $name) { return $this->hashes[$key][$name] ?? false; }
  function hExists($key, $name) { return isset($this->hashes[$key][$name]); }
  function hSet($key, $name, $value) { $this->hashes[$key][$name] = $value; }
  function hDel($key, $name) { unset($this->hashes[$key][$name]); }
  function lPush($key, $line) { $this->logs[$key][] = json_decode($line, true)['data']; }
};
$before = $redis->hashes;
function last_message() {
  $message = end($_SESSION['return'])['msg'];
  return is_array($message) ? $message[0] : $message;
}
"""


def check(code):
    return json.loads(run(*PHP, input="<?php\n" + BOOT + code))


class DkimKeyNameTests(unittest.TestCase):
    def test_add_denial_retry_and_details(self):
        result = check("""
$_SESSION['mailcow_cc_role'] = 'domainadmin';
$args = ['dkim_selector'=>'dkim.sub', 'key_size'=>2048, 'domains'=>'example.test'];
dkim('add', $args);
$out = [last_message(), $redis->hashes === $before];
$args['dkim_selector'] = 'new.selector';
dkim('add', $args);
$details = dkim('details', 'example.test');
$out[] = [last_message(), $details['dkim_selector'], $details['privkey'] === '',
          $redis->hExists('DKIM_PRIV_KEYS', 'new.selector.example.test')];
$saved = $redis->hashes;
$args['domains'] = 'other.test';
dkim('add', $args);
$out[] = [last_message(), $redis->hashes === $saved];
echo json_encode($out);
""")
        self.assertEqual(result, ["dkim_domain_or_sel_exists", True,
                                  ["dkim_added", "new.selector", True, True], ["access_denied", True]])

    def test_duplicate_skips_collision_and_continues(self):
        result = check("""
$args = ['from_domain'=>'source.test', 'to_domain'=>['example.test', 'other.test']];
dkim('duplicate', $args);
echo json_encode([array_column(array_column($_SESSION['return'], 'msg'), 0),
  !$redis->hExists('DKIM_PUB_KEYS', 'example.test'),
  !$redis->hExists('DKIM_SELECTORS', 'example.test'),
  $redis->hGet('DKIM_PRIV_KEYS', 'dkim.sub.example.test') === 'sub-key',
  $redis->hGet('DKIM_PRIV_KEYS', 'dkim.sub.other.test') === 'source-key']);
""")
        self.assertEqual(result, [["dkim_domain_or_sel_exists", "dkim_duplicated"], True, True, True, True])

    def test_duplicate_requires_admin_and_valid_source(self):
        result = check("""
$args = ['from_domain'=>'missing.test', 'to_domain'=>['other.test']];
$missing = dkim('duplicate', $args);
$_SESSION['mailcow_cc_role']='domainadmin';
$args['from_domain']='source.test';
echo json_encode([$missing, dkim('duplicate', $args), $redis->hashes === $before]);
""")
        self.assertEqual(result, [False, False, True])

    def test_import_checks_ownership_before_delete_and_redacts_logs(self):
        for role, selector, overwrite, expected in (
            ("admin", "dkim.sub", 1, "dkim_domain_or_sel_exists"),
            ("admin", "dkim", 0, "dkim_domain_or_sel_exists"),
            ("domainadmin", "dkim", 1, "access_denied"),
            ("admin", "dkim", 1, "dkim_added"),
            ("admin", "rotated", 1, "dkim_added"),
        ):
            with self.subTest(role=role, selector=selector, overwrite=overwrite):
                setup = json.dumps([role, selector, overwrite])
                result = check("[$_SESSION['mailcow_cc_role'], $selector, $overwrite] = " + setup + ";" + r"""
$redis->hSet('DKIM_PUB_KEYS','example.test','old-public');
$redis->hSet('DKIM_SELECTORS','example.test','dkim');
$redis->hSet('DKIM_PRIV_KEYS','dkim.example.test','old-key');
$saved = $redis->hashes;
openssl_pkey_export(openssl_pkey_new(['private_key_bits'=>2048]), $pem);
while (openssl_error_string() !== false) {}
$_SERVER = ['REQUEST_METHOD'=>'POST','REQUEST_URI'=>'/api/v1/add/dkim_import','HTTP_CONTENT_TYPE'=>''];
$_GET = ['query'=>'add/dkim_import'];
$_POST = ['attr'=>json_encode(['domain'=>'example.test','dkim_selector'=>$selector,
    'overwrite_existing'=>$overwrite,'private_key_file'=>$pem])];
ob_start();
""" + fixture("json_api.php") + r"""
$body = ob_get_clean();
$log = $redis->logs['API_LOG'][0];
echo json_encode([last_message(), $redis->hashes === $saved,
  $redis->hGet('DKIM_PRIV_KEYS', $selector.'.example.test') === trim($pem),
  $redis->hGet('DKIM_PRIV_KEYS', 'dkim.sub.example.test') === 'sub-key',
  str_contains($log, '"private_key_file":"*"'), !str_contains($body.$log, 'BEGIN'),
  !$redis->hExists('DKIM_PRIV_KEYS','dkim.example.test')]);
""")
                allowed = expected == "dkim_added"
                self.assertEqual(result, [expected, not allowed, allowed, True, True, True,
                                          allowed and selector == "rotated"])
