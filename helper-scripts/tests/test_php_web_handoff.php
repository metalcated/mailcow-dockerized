<?php
// Exercise the two SOGo-only fields in an isolated, disposable Redis session.
if ($_SERVER['SCRIPT_NAME'] === '/sogo-session.php') {
    session_start();
    if ($_SERVER['REQUEST_METHOD'] === 'POST') {
        $_SESSION['sogo-sso-user-allowed'] = ['user@example.test'];
        $_SESSION['sogo-sso-pass'] = 'fixture-only';
    }
    echo (int)isset($_SESSION['sogo-sso-user-allowed']), (int)isset($_SESSION['sogo-sso-pass']);
    exit;
}

// Offline FPM only: handle construction must leave redirect headers writable.
require '/web/inc/lib/Yubico.php';
$client = new Auth_Yubico('fixture');
$handle = $client->_make_curl_handle('https://example.invalid/', 1);
if (!$handle || headers_sent()) {
    exit;
}
header('Location: /debug');
