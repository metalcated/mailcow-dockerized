<?php
require_once $_SERVER['DOCUMENT_ROOT'] . '/inc/prerequisites.inc.php';

if (isset($_SESSION['mailcow_cc_role']) && $_SESSION['mailcow_cc_role'] == 'admin') {
  header('Location: /debug');
  exit();
}
elseif (isset($_SESSION['mailcow_cc_role']) && $_SESSION['mailcow_cc_role'] == 'domainadmin') {
  header('Location: /mailbox');
  exit();
}
elseif (isset($_SESSION['mailcow_cc_role']) && $_SESSION['mailcow_cc_role'] == 'user') {
  header('Location: /user');
  exit();
}

header('Referrer-Policy: no-referrer');
header('Cache-Control: no-store');
$_SESSION['return_to'] = '/reset-password';
$_SESSION['index_query_string'] = '';
if (isset($_GET['token'])) {
  clear_pending_auth();
  $token = $_GET['token'];
  if (is_string($token) && preg_match('/^[A-F0-9]{6}(?:-[A-F0-9]{6}){4}$/D', $token)) {
    $digest = hash('sha256', $token);
    $username = reset_password('check', $digest);
    if ($username && ($stamp = mailcow_current_stamp('user', $username)) && session_regenerate_id(true)) {
      // A form or MFA challenge from an older link in another tab must no longer submit.
      $_SESSION['CSRF']['TOKEN'] = bin2hex(random_bytes(32));
      $_SESSION['password_reset'] = ['digest' => $digest, 'username' => $username, 'stamp' => $stamp];
      $methods = get_tfa($username)['additional'];
      if ($methods) {
        $_SESSION['pending_mailcow_cc_username'] = $username;
        $_SESSION['pending_tfa_methods'] = $methods;
      }
    }
  }
  header('Location: /reset-password?continue=1', true, 303);
  exit;
}
$reset = $_SESSION['password_reset'] ?? null;
$valid = $reset && reset_password('check', $reset['digest']) === $reset['username'];
if ($reset && !$valid) clear_pending_auth();
require_once $_SERVER['DOCUMENT_ROOT'] . '/inc/header.inc.php';

$template = 'reset-password.twig';
$template_data = [
  'is_mobileconfig' => false,
  'is_reset_token_valid' => $valid,
  'reset_attempt' => isset($_GET['continue'])
];

require_once $_SERVER['DOCUMENT_ROOT'] . '/inc/footer.inc.php';
