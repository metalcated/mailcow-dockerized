"""Run with MAILCOW_TEST_TFA_RUNTIME=1 and the pinned PHP and Redis images.

Use the actual second-factor handler and its Redis client on isolated loopback.
Only synthetic identities enter the fixture. No real accounts, codes or bans.
"""

import json
import os
import time
import unittest
import uuid

from test_phpfpm_legacy_update import IMAGE as PHP, ROOT, run
from test_redis_legacy_update import IMAGE as REDIS


class TfaMessages(unittest.TestCase):
    def test_lock_message(self):
        for lang in ("en-gb", "de-de"):
            messages = json.loads((ROOT / f"data/web/lang/lang.{lang}.json").read_text())
            self.assertTrue(messages["danger"]["tfa_login_locked"])


BOOT = r"""
$_SERVER['HTTP_HOST'] = 'example.test';
$_SERVER['REMOTE_ADDR'] = '192.0.2.1';
require '/inc/vars.inc.php';
require '/inc/lib/vendor/autoload.php';
require '/inc/functions.inc.php';
$ADMIN_IP_ALLOWLIST = ['192.0.2.0/24'];
$redis = new Redis();
$redis->connect('127.0.0.1', 6379);
$user = 'fixture@example.test';
$key = 'TFA_FAILS_' . $user;
$_SESSION = ['pending_mailcow_cc_username'=>$user, 'pending_mailcow_cc_role'=>'user'];
$_SESSION['pending_mailcow_cc_stamp'] = 'fixture';
$tfa = new RobThree\Auth\TwoFactorAuth($OTP_LABEL, 6, 30, 'sha1');
$secret = $tfa->createSecret();
$valid = ['verify_tfa_login'=>1, 'tfa_method'=>'totp', 'id'=>1, 'token'=>$tfa->getCode($secret)];
$invalid = array_replace($valid, ['token'=>'fixture-not-a-code']);
class TfaDatabase {
  public $queries = 0;
  public $sql;
  function prepare($sql) {
    if (!str_starts_with($sql, 'SELECT')) throw new RuntimeException('unexpected write');
    $this->queries++;
    $this->sql = $sql;
    return $this;
  }
  function execute($params) {}
  function fetchAll($mode) { return [['id'=>1, 'secret'=>$GLOBALS['secret']]]; }
  function fetch($mode) {
    if (str_contains($this->sql, 'superadmin')) return ['superadmin'=>1];
    return ['id'=>1, 'secret'=>'fixture:test', 'publicKey'=>'fixture', 'username'=>$GLOBALS['user']];
  }
}
$pdo = new TfaDatabase();
"""


@unittest.skipUnless(os.getenv("MAILCOW_TEST_TFA_RUNTIME") == "1", "Enable offline TFA fixtures")
class TfaRuntime(unittest.TestCase):
    def setUp(self):
        self.name = 'mailcow-tfa-fixture-' + uuid.uuid4().hex
        run('docker', 'run', '--rm', '--pull=never', '--network=none', '--name', self.name,
            '-d', REDIS, 'redis-server', '--bind', '127.0.0.1', '--save', '', '--appendonly', 'no')
        self.addCleanup(run, 'docker', 'stop', self.name)
        for _ in range(20):
            if run('docker', 'exec', self.name, 'redis-cli', 'PING').strip() == 'PONG':
                return
            time.sleep(.1)
        self.fail('Redis startup timed out')

    def php(self, code):
        output = run('docker', 'run', '--rm', '--pull=never', '--network=container:' + self.name,
                     '--mount', f'type=bind,src={ROOT}/data/web/inc,dst=/inc,readonly',
                     '-i', '--entrypoint', 'php', PHP, input='<?php\n' + BOOT + code)
        return json.loads(output)

    def test_per_account_fixed_window_and_expiry(self):
        result = self.php(r"""
verify_tfa_login($user, $invalid);
$deadline = $redis->rawCommand('PEXPIRETIME', $key);
$out = [$redis->ttl($key)];
for ($i=1; $i<10; $i++) {
  $_SERVER['REMOTE_ADDR'] = '198.51.100.' . $i;
  verify_tfa_login(strtoupper($user), $invalid);
}
$out[] = verify_tfa_login($user, $valid);
$out[] = end($_SESSION['return'])['msg'];
$out[] = $pdo->queries;
$out[] = $redis->rawCommand('PEXPIRETIME', $key) === $deadline;
$out[] = verify_tfa_login('other@example.test', $valid);
$redis->pExpire($key, 25);
usleep(75000);
$out[] = verify_tfa_login($user, $valid);
$out[] = $redis->exists($key);
echo json_encode($out);
""")
        self.assertIn(result[0], (899, 900))
        self.assertEqual(result[1:], [False, 'tfa_login_locked', 10, True, True, True, 0])

    def test_retry_and_login_completion(self):
        self.assertEqual(self.php(r"""
for ($i=0; $i<9; $i++) verify_tfa_login($user, $invalid);
$_POST = $valid;
require '/inc/triggers.inc.php';
echo json_encode([$redis->exists($key), $_SESSION['mailcow_cc_username'], $_SESSION['mailcow_cc_role'],
                  isset($_SESSION['pending_mailcow_cc_username']), $_SESSION['tfa_id']]);
"""), [0, 'fixture@example.test', 'user', False, 1])

    def test_rejected_reset_and_missing_pending_session(self):
        self.assertEqual(self.php(r"""
$out[] = verify_tfa_login(null, $valid);
$_SESSION['pending_pw_reset_token'] = 'synthetic';
$_SESSION['pending_pw_new_password'] = 'synthetic';
$redis->setex($key, 30, 10);
$_POST = $valid;
require '/inc/triggers.inc.php';
echo json_encode([$out[0], $pdo->queries, isset($_SESSION['pending_pw_reset_token']),
                  isset($_SESSION['pending_pw_new_password']), isset($_SESSION['mailcow_cc_username']),
                  end($_SESSION['return'])['msg']]);
"""), [False, 0, False, False, False, 'tfa_login_locked'])

    def test_ip_gate_and_factor_switch(self):
        self.assertEqual(self.php(r"""
$_SERVER['REMOTE_ADDR'] = '203.0.113.1';
foreach (['admin', 'domainadmin'] as $role) {
  $_SESSION['pending_mailcow_cc_role'] = $role;
  $out[] = verify_tfa_login($user, $valid);
}
$out[] = [$pdo->queries, $redis->exists($key)];
$_SERVER['REMOTE_ADDR'] = '192.0.2.1';
$TFA_MAX_FAILS = 2;
$out[] = verify_tfa_login($user, ['tfa_method'=>'yubi_otp', 'token'=>'invalid']);
$out[] = verify_tfa_login($user, $invalid);
$out[] = verify_tfa_login($user, ['tfa_method'=>'webauthn']);
$out[] = end($_SESSION['return'])['msg'];
echo json_encode($out);
"""), [False, False, [0, 0], False, False, False, 'tfa_login_locked'])

    def test_retired_and_invalid_methods_do_not_touch_registrations(self):
        self.assertEqual(self.php(r"""
$out = [];
foreach (['u2f', null, true, []] as $method) {
  $out[] = verify_tfa_token($user, ['tfa_method'=>$method]);
}
$out[] = $pdo->queries;
$out[] = verify_tfa_login($user, $valid);
echo json_encode($out);
"""), [False, False, False, False, 0, True])

    def test_yubico_and_webauthn_success_clear_failures(self):
        self.assertEqual(self.php(r"""
class Auth_Yubico { function verify($value) { return true; } }
class PEAR { static function isError($value) { return false; } }
$WebAuthn = new class { function processGet(...$args) {} };
$_SESSION['pending_mailcow_cc_role'] = 'admin';
$_SESSION['challenge'] = 'fixture';
$web = json_encode(['clientDataJSON'=>'','authenticatorData'=>'','signature'=>'','id'=>'']);
foreach (['yubi_otp'=>str_repeat('c',44), 'webauthn'=>$web] as $type=>$value) {
  verify_tfa_login($user, $invalid);
  $out[] = verify_tfa_login($user, ['tfa_method'=>$type,'id'=>1,'token'=>$value]);
  $out[] = $redis->exists($key);
}
echo json_encode($out);
"""), [True, 0, True, 0])

    def test_unavailable_counter_denies_login(self):
        self.assertEqual(self.php(r"""
$redis->setex($key, 30, 'invalid');
echo json_encode([verify_tfa_login($user, $valid), $pdo->queries, end($_SESSION['return'])['msg']]);
"""), [False, 0, 'temp_error'])
