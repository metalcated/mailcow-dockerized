"""Exercise SOGo's Basic-auth handler and real check_login with offline fixtures."""
import base64
import json
import subprocess
import unittest

from test_admin_ip_access import BOOT, PHP, ROOT


def request(uri, client, *, peer="127.0.0.1", internal=True, success=False, retry=False,
            trace_service=False):
    server = {
        "REMOTE_ADDR": peer, "HTTP_X_ORIGINAL_URI": uri,
        "HTTP_X_FORWARDED_FOR": "192.0.2.250", "HTTP_SOGO_AUTH_INTERNAL": "1",
        "PHP_AUTH_USER": "user@example.test",
        "PHP_AUTH_PW": "fictional-password" if success else "fixture-invalid",
    }
    if internal:
        server["SOGO_AUTH_INTERNAL"] = "1"
    if client is not None:
        server["HTTP_X_REAL_IP"] = client

    # The admin IP fixture already loaded the real login functions. Record what
    # session and API checks would see at the point prerequisites are loaded.
    handler = (ROOT / "data/web/sogo-auth.php").read_text().replace(
        "require_once $_SERVER['DOCUMENT_ROOT'] . '/inc/prerequisites.inc.php';",
        "$on_load = get_remote_ip();")
    code = r"""
$_SERVER = json_decode(base64_decode('SERVER_DATA'), true);
$_ENV['ALLOW_ADMIN_EMAIL_LOGIN'] = 'n';
if (RETRY) $_SESSION['ldelay'] = '0';
$redis = new class {
  public $events = [];
  function publish($channel, $message) { $this->events[] = [$channel, $message]; }
};
ob_start();
register_shutdown_function(function () {
  global $on_load, $redis, $pdo;
  $body = ob_get_clean();
  echo json_encode([http_response_code() ?: 200, $body, $on_load, $redis->events, $pdo->queries]);
});
eval('?>' . base64_decode('HANDLER'));
"""
    code = code.replace("SERVER_DATA", base64.b64encode(json.dumps(server).encode()).decode())
    code = code.replace("RETRY", json.dumps(retry))
    code = code.replace("HANDLER", base64.b64encode(handler.encode()).decode())
    boot = BOOT
    if trace_service:
        boot = boot.replace("$this->queries++;", """
          $this->queries++;
          if (str_contains($sql, 'dav_access')) $GLOBALS['services'][] = 'dav';
          if (str_contains($sql, 'eas_access')) $GLOBALS['services'][] = 'eas';
        """)
        code = code.replace("$pdo->queries", "$GLOBALS['services'] ?? []")
    result = subprocess.run(PHP, input="<?php\nini_set('display_errors', 'stderr');\n" + boot + code,
                            text=True, capture_output=True, check=True, timeout=30)
    return json.loads(result.stdout), result.stderr


class SogoAuthIpTests(unittest.TestCase):
    def test_normalized_service_permissions(self):
        for path, expected in [
            ("/SOGo//DAV/calendar?name=../a", ["dav"]),
            ("/%64av/contacts", ["dav"]),
            ("/sogo%2FMICROSOFT-Server-ActiveSync?Cmd=Sync", ["eas"]),
            ("/Microsoft-Server-ActiveSync", ["eas"]),
            ("/SOGo/so/user?next=/dav", []),
        ]:
            with self.subTest(path=path):
                report, _ = request(path, "192.0.2.1", trace_service=True)
                self.assertEqual(report[-1], expected)

    def test_ambiguous_path_stops_before_login(self):
        for path in ("/SOGo/./dav/", "/SOGo/%2e%2e/dav/"):
            self.assertEqual(request(path, "192.0.2.1", success=True)[0],
                             [401, "Invalid login", "192.0.2.1", [], 0])

    def test_failed_login_and_retry_publish_client_address(self):
        for uri, client in [("/Microsoft-Server-ActiveSync", "198.51.100.45"),
                            ("/SOGo/dav/", "2001:db8::42")]:
            for retry in (False, True):
                with self.subTest(uri=uri, retry=retry):
                    (status, body, on_load, events, queries), log = request(uri, client, retry=retry)
                    self.assertEqual((status, body, on_load), (401, "Invalid login", client))
                    self.assertGreater(queries, 0)
                    self.assertEqual(events, [
                        ["F2B_CHANNEL", "mailcow UI: Invalid password for user@example.test by " + client]])
                    self.assertIn(events[0][1], log)

    def test_success_has_no_failure_event(self):
        for uri in ("/SOGo/dav/", "/Microsoft-Server-ActiveSync"):
            result, _ = request(uri, "203.0.113.5", success=True)
            self.assertEqual(result[:4], [200, "", "203.0.113.5", []])
            self.assertGreater(result[4], 0)

    def test_external_headers_cannot_trigger_basic_login(self):
        for peer in ("127.0.0.1", "203.0.113.5"):
            self.assertEqual(request("/SOGo/dav/", "192.0.2.1", peer=peer, internal=False)[0],
                             [200, "", None, [], 0])

    def test_invalid_internal_address_stops_before_login(self):
        for client in (None, "", "invalid", "192.0.2.1, 203.0.113.5", "192.0.2.1:123"):
            with self.subTest(client=client):
                self.assertEqual(request("/SOGo/dav/", client, success=True)[0],
                                 [401, "Invalid login", None, [], 0])
        self.assertEqual(request("/SOGo/dav/", "192.0.2.1", peer="203.0.113.5")[0],
                         [401, "Invalid login", None, [], 0])

    def test_nginx_overwrites_client_address_on_private_listener(self):
        templates = ROOT / "data/conf/nginx/templates"
        nginx = (templates / "nginx.conf.j2").read_text()
        site = (templates / "sites-default.conf.j2").read_text()
        self.assertRegex(nginx, r'map \$server_port \$sogo_auth_internal\s*{\s*65510\s+"1";\s*default "";\s*}')
        self.assertIn("listen 127.0.0.1:65510;", nginx)
        self.assertIn("fastcgi_param SOGO_AUTH_INTERNAL $sogo_auth_internal;", site)
        verify = site.split("location /sogo-auth-verify {", 1)[1].split("}", 1)[0]
        self.assertIn("internal;", verify)
        self.assertRegex(verify, r"proxy_set_header\s+X-Real-IP \$remote_addr;")
        self.assertIn("http://127.0.0.1:65510/sogo-auth;", verify)
