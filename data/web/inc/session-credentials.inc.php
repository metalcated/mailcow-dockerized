<?php
// Store neither the password nor its database verifier in the browser session.
function mailcow_credential_stamp($role, $username, $verifier) {
  global $database_pass;
  if (!is_string($database_pass) || $database_pass === '' || !is_string($verifier)) {
    throw new RuntimeException('Credential binding unavailable');
  }
  return hash_hmac('sha256', "mailcow-session-v1\0" . $role . "\0" . strtolower($username) . "\0" . $verifier, $database_pass);
}

function mailcow_current_stamp($role, $username) {
  global $pdo, $database_type, $database_sock, $database_name, $database_user, $database_pass;
  if (!is_string($username) || $username === '') return null;
  if ($role === 'user') {
    $sql = "SELECT mailbox.password FROM mailbox JOIN domain ON mailbox.domain = domain.domain
      WHERE mailbox.username = :user AND mailbox.active = 1 AND domain.active = 1
        AND mailbox.kind NOT REGEXP 'location|thing|group'";
  } elseif ($role === 'admin' || $role === 'domainadmin') {
    $sql = "SELECT password FROM admin WHERE username = :user AND active = 1 AND superadmin = :superadmin";
  } else {
    return null;
  }
  // SOGo's lightweight GUI auth subrequest does not run prerequisites.inc.php.
  if (!isset($pdo)) {
    $pdo = new PDO($database_type . ':unix_socket=' . $database_sock . ';dbname=' . $database_name,
      $database_user, $database_pass, [PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION, PDO::ATTR_EMULATE_PREPARES => false]);
  }
  $params = [':user' => $username];
  if ($role !== 'user') $params[':superadmin'] = (int)($role === 'admin');
  $stmt = $pdo->prepare($sql);
  $stmt->execute($params);
  $row = $stmt->fetch(PDO::FETCH_ASSOC);
  return $row ? mailcow_credential_stamp($role, $username, $row['password']) : null;
}

function mailcow_stamp_valid($role, $username, $stamp) {
  if (!is_string($stamp)) return false;
  $current = mailcow_current_stamp($role, $username);
  return $current !== null && hash_equals($current, $stamp);
}

// A new login must never inherit another identity's delegation or SSO grants.
function mailcow_bind_login($stamp) {
  if (!is_string($stamp)) throw new RuntimeException('Missing login credential binding');
  unset($_SESSION['dual-login'], $_SESSION['sogo-sso-user-allowed'], $_SESSION['sogo-sso-pass'],
    $_SESSION['sogo-sso-stamps']);
  $_SESSION['mailcow_cc_stamp'] = $stamp;
}

function mailcow_session_credentials_valid() {
  if (isset($_SESSION['mailcow_cc_role']) &&
      !mailcow_stamp_valid($_SESSION['mailcow_cc_role'], $_SESSION['mailcow_cc_username'] ?? null,
        $_SESSION['mailcow_cc_stamp'] ?? null)) return false;
  if (isset($_SESSION['dual-login'])) {
    $original = $_SESSION['dual-login'];
    if (!mailcow_stamp_valid($original['role'] ?? null, $original['username'] ?? null, $original['stamp'] ?? null)) return false;
  }
  if (isset($_SESSION['pending_mailcow_cc_role']) &&
      !mailcow_stamp_valid($_SESSION['pending_mailcow_cc_role'], $_SESSION['pending_mailcow_cc_username'] ?? null,
        $_SESSION['pending_mailcow_cc_stamp'] ?? null)) return false;
  if (isset($_SESSION['password_reset'])) {
    $reset = $_SESSION['password_reset'];
    if (!mailcow_stamp_valid('user', $reset['username'] ?? null, $reset['stamp'] ?? null)) return false;
  }
  return true;
}

function mailcow_enforce_session_credentials() {
  if (!empty($_SESSION['mailcow_cc_api'])) return;
  try {
    if (mailcow_session_credentials_valid()) return;
  } catch (Throwable $e) {
    // Do not destroy valid sessions on a transient database error.
    error_log('Mailcow session credential check unavailable');
    http_response_code(503);
    exit;
  }
  $_SESSION = [];
  if (session_status() === PHP_SESSION_ACTIVE) session_destroy();
  header('Cache-Control: no-store');
  if (($_SERVER['SOGO_AUTH_INTERNAL'] ?? '') === '1') {
    // No X-Auth: let SOGo use its own authentication, not an auth_request redirect.
    http_response_code(200);
  } elseif (defined('MAILCOW_JSON_API') || !in_array($_SERVER['REQUEST_METHOD'] ?? 'GET', ['GET', 'HEAD'], true)) {
    http_response_code(401);
  } else {
    header('Location: /', true, 303);
  }
  exit;
}
