<?php

$ALLOW_ADMIN_EMAIL_LOGIN = (preg_match(
  "/^([yY][eE][sS]|[yY])+$/",
  $_ENV["ALLOW_ADMIN_EMAIL_LOGIN"]
));

$session_var_user_allowed = 'sogo-sso-user-allowed';
$session_var_pass = 'sogo-sso-pass';

$is_internal_auth = (($_SERVER['SOGO_AUTH_INTERNAL'] ?? '') === '1');

// Disconnect only the SOGo grants for this browser. Never run Mailcow's logout
// or dual-login handlers, or create a Mailcow session for a direct SOGo login.
if (!$is_internal_auth && isset($_GET['disconnect'])) {
  header('Cache-Control: no-store');
  if ($_SERVER['REQUEST_METHOD'] !== 'POST') {
    header('Allow: POST', true, 405);
    exit;
  }
  if (($_SERVER['HTTP_X_SOGO_DISCONNECT'] ?? '') !== '1' ||
      ($_SERVER['HTTP_SEC_FETCH_SITE'] ?? 'same-origin') !== 'same-origin') {
    http_response_code(403);
    exit;
  }
  if (isset($_COOKIE[session_name()])) {
    require_once __DIR__ . '/inc/vars.inc.php';
    if (file_exists(__DIR__ . '/inc/vars.local.inc.php')) {
      require_once __DIR__ . '/inc/vars.local.inc.php';
    }
    if (!session_start(['gc_maxlifetime' => $SESSION_LIFETIME, 'cookie_httponly' => true,
                        'use_strict_mode' => true, 'cookie_samesite' => 'Lax'])) {
      http_response_code(503);
      exit;
    }
    unset($_SESSION[$session_var_user_allowed], $_SESSION[$session_var_pass], $_SESSION['sogo-sso-stamps']);
    if (!session_write_close()) {
      http_response_code(503);
      exit;
    }
  }
  http_response_code(204);
  exit;
}

$is_gui_auth = $is_internal_auth && !isset($_GET['login']) &&
  strncasecmp($_SERVER['HTTP_X_ORIGINAL_URI'] ?? '', '/SOGo/so/', 9) === 0;

if ($is_internal_auth && (isset($_SERVER['PHP_AUTH_USER']) || $is_gui_auth)) {
  // Only /sogo-auth-verify on the private listener replaces X-Real-IP with
  // Nginx's resolved client address. Set it before session and login checks.
  $client_ip = $_SERVER['HTTP_X_REAL_IP'] ?? '';
  if (($_SERVER['REMOTE_ADDR'] ?? '') !== '127.0.0.1' || !filter_var($client_ip, FILTER_VALIDATE_IP)) {
    http_response_code(401);
    exit('Invalid login');
  }
  $_SERVER['REMOTE_ADDR'] = $client_ip;
}

// validate credentials for basic auth requests
if ($is_internal_auth && isset($_SERVER['PHP_AUTH_USER'])) {
  // load prerequisites only when required
  require_once $_SERVER['DOCUMENT_ROOT'] . '/inc/prerequisites.inc.php';
  $username = $_SERVER['PHP_AUTH_USER'];
  $password = $_SERVER['PHP_AUTH_PW'];
  // Nginx forwards the original request URI, not the normalized route.
  $original_uri = $_SERVER['HTTP_X_ORIGINAL_URI'] ?? '';
  $route_path = preg_replace('#/{2,}#', '/', rawurldecode(explode('?', $original_uri, 2)[0]));
  if (preg_match('#(^|/)\.\.?(/|$)#', $route_path) === 1) {
    http_response_code(401);
    exit('Invalid login');
  }
  $is_dav = preg_match('#^/(SOGo/)?dav#i', $route_path) === 1;
  $is_eas = preg_match('#^/(SOGo/)?Microsoft-Server-ActiveSync#i', $route_path) === 1;
  $login_check = check_login($username, $password, array('dav' => $is_dav, 'eas' => $is_eas));
  if ($login_check === 'user') {
    header("X-User: $username");
    header("X-Auth: Basic ".base64_encode("$username:$password"));
    header("X-Auth-Type: Basic");
    exit;
  } else {
    header('HTTP/1.0 401 Unauthorized');
    echo 'Invalid login';
    exit;
  }
}
// check permissions and redirect for direct GET ?login=xy requests
elseif (isset($_GET['login'])) {
  // load prerequisites only when required
  require_once $_SERVER['DOCUMENT_ROOT'] . '/inc/prerequisites.inc.php';
  // check if dual_login is active
  $is_dual = (!empty($_SESSION["dual-login"]["username"])) ? true : false;
  // check permissions (if dual_login is active, deny sso when acl is not given)
  $login = html_entity_decode(rawurldecode($_GET["login"]));
  if (isset($_SESSION['mailcow_cc_role']) &&
    (($_SESSION['acl']['login_as'] == "1" && $ALLOW_ADMIN_EMAIL_LOGIN !== 0) || ($is_dual === false && $login == $_SESSION['mailcow_cc_username']))) {
    if (filter_var($login, FILTER_VALIDATE_EMAIL)) {
      if (user_get_alias_details($login) !== false) {
        if (!hasMailboxObjectAccess($_SESSION['mailcow_cc_username'], $_SESSION['mailcow_cc_role'], $login)) {
          header("Location: /");
          exit;
        }
        $stamp = mailcow_current_stamp('user', $login);
        if (!$stamp) {
          http_response_code(403);
          exit;
        }
        $_SESSION['sogo-sso-stamps'][$login] = $stamp;
        // load master password
        $sogo_sso_pass = file_get_contents("/etc/sogo-sso/sogo-sso.pass");
        // register username and password in session
        $_SESSION[$session_var_user_allowed][] = $login;
        $_SESSION[$session_var_pass] = $sogo_sso_pass;
        // update sasl logs
        $service = ($app_passwd_data['eas'] === true) ? 'EAS' : 'DAV';
        $stmt = $pdo->prepare("REPLACE INTO sasl_log (`service`, `app_password`, `username`, `real_rip`) VALUES ('SSO', 0, :username, :remote_addr)");
        $stmt->execute(array(
          ':username' => $login,
          ':remote_addr' => ($_SERVER['HTTP_X_REAL_IP'] ?? $_SERVER['REMOTE_ADDR'])
        ));
        // redirect to sogo (sogo will get the correct credentials via nginx auth_request
        header("Location: /SOGo/so/{$login}");
        exit;
      }
    }
  }
  header('HTTP/1.0 403 Forbidden');
  echo "Forbidden";
  exit;
}
// only check for admin-login on sogo GUI requests
elseif ($is_gui_auth) {
  // This subrequest only checks browser sessions, never Mailcow API credentials.
  if (!empty($_SERVER['HTTP_X_API_KEY'])) {
    http_response_code(401);
    exit('Invalid login');
  }
  require_once $_SERVER['DOCUMENT_ROOT'] . '/inc/vars.inc.php';
  if (file_exists($_SERVER['DOCUMENT_ROOT'] . '/inc/vars.local.inc.php')) {
    include_once $_SERVER['DOCUMENT_ROOT'] . '/inc/vars.local.inc.php';
  }
  // Load the same administrator IP policy and network helpers as the main UI.
  require_once $_SERVER['DOCUMENT_ROOT'] . '/inc/functions.inc.php';
  require_once $_SERVER['DOCUMENT_ROOT'] . '/inc/sessions.inc.php';

  // extract email address from "/SOGo/so/user@domain/xy"
  $url_parts = explode("/", $_SERVER['HTTP_X_ORIGINAL_URI']);
  $email_list = array(
      $url_parts[3],                                // Requested mailbox
      ($_SESSION['mailcow_cc_username'] ?? ''),     // Current user
      ($_SESSION["dual-login"]["username"] ?? ''),  // Dual login user
  );
  foreach($email_list as $email) {
    // check if this email is in session allowed list
    if (
        !empty($email) &&
        filter_var($email, FILTER_VALIDATE_EMAIL) &&
        is_array($_SESSION[$session_var_user_allowed] ?? null) &&
        in_array($email, $_SESSION[$session_var_user_allowed], true)
    ) {
      // A delegated grant belongs to both the browser owner and the target mailbox.
      if (!isset($_SESSION['mailcow_cc_role']) ||
          !mailcow_stamp_valid('user', $email, $_SESSION['sogo-sso-stamps'][$email] ?? null)) {
        unset($_SESSION['sogo-sso-stamps'][$email]);
        $_SESSION[$session_var_user_allowed] = array_values(array_diff($_SESSION[$session_var_user_allowed], [$email]));
        if (!$_SESSION[$session_var_user_allowed]) unset($_SESSION[$session_var_pass]);
        break;
      }
      $username = $email;
      $password = $_SESSION[$session_var_pass];
      header("X-User: $username");
      header("X-Auth: Basic ".base64_encode("$username:$password"));
      header("X-Auth-Type: Basic");
      exit;
    }
  }
}

// if username is empty, SOGo will use the normal login methods / login form
header("X-User: ");
header("X-Auth: ");
header("X-Auth-Type: ");
