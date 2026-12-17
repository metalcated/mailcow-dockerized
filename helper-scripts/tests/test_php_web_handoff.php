<?php
// Offline FPM only: handle construction must leave redirect headers writable.
require '/web/inc/lib/Yubico.php';
$client = new Auth_Yubico('fixture');
$handle = $client->_make_curl_handle('https://example.invalid/', 1);
if (!$handle || headers_sent()) {
    exit;
}
header('Location: /debug');
