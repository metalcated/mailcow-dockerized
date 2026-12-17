"""Exercise both transport-test paths without a database or SMTP server."""

import json
import unittest

from test_app_password_acl import PHP, fixture
from test_phpfpm_legacy_update import run


ROUTE = fixture("inc/ajax/transport_check.php")


def check(session, kind):
    # Stop at the lookup boundary. An empty result cannot dispatch a message.
    code = """<?php
$_SESSION = json_decode($argv[1], true);
$_GET = ['transport_type' => $argv[2], 'transport_id' => '17'];
$lookups = [];
function transport($action, $id) {
  $GLOBALS['lookups'][] = ['transport', $action, $id];
  return [];
}
function relayhost($action, $id) {
  $GLOBALS['lookups'][] = ['relayhost', $action, $id];
  return [];
}
http_response_code(200);
ob_start();
register_shutdown_function(function () {
  echo json_encode([http_response_code(), $GLOBALS['lookups'], ob_get_clean()]);
});
"""
    return json.loads(run(*PHP, "--", json.dumps(session), kind, input=code + ROUTE))


class TransportPermissionsTests(unittest.TestCase):
    def test_api_requires_explicit_write_access_before_lookup(self):
        api = {"mailcow_cc_role": "admin", "mailcow_cc_api": True}
        for kind in ("transport-map", "sender-dependent"):
            for access in ({}, {"mailcow_cc_api_access": "ro"},
                           {"mailcow_cc_api_access": "unknown"}, {"mailcow_cc_api_access": True}):
                with self.subTest(kind=kind, access=access):
                    self.assertEqual(check({**api, **access}, kind), [403, [], "Permission denied."])

    def test_admin_and_writable_api_keep_both_lookups(self):
        admin = {"mailcow_cc_role": "admin"}
        writable = {**admin, "mailcow_cc_api": True, "mailcow_cc_api_access": "rw"}
        for kind, lookup in (("transport-map", "transport"), ("sender-dependent", "relayhost")):
            for session in (admin, writable):
                with self.subTest(kind=kind, session=session):
                    self.assertEqual(check(session, kind),
                                     [200, [[lookup, "details", 17]], "Unknown transport."])

    def test_write_access_does_not_replace_admin_role(self):
        for session in ({}, {"mailcow_cc_role": "user"}, {"mailcow_cc_role": "domainadmin"},
                        {"mailcow_cc_api": True, "mailcow_cc_api_access": "rw"}):
            with self.subTest(session=session):
                self.assertEqual(check(session, "transport-map")[1:], [[], "Permission denied."])
