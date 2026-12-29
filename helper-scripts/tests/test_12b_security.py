"""Check the fork's actual API log and delegated mailbox creation logic offline."""
import unittest

from test_admin_ip_access import ROOT, php


class RevisionBWebTests(unittest.TestCase):
    def test_api_log_keeps_context_without_credentials(self):
        api = (ROOT / "data/web/json_api.php").read_text()
        result = php(api[api.index("function api_log("):api.index("// Block requests")] + """
            $redis = new class { function lPush($key, $json) { echo $json; } };
            $_SERVER['REQUEST_URI'] = '/api/v1/add/test?token=fictional';
            api_log(['attr'=>json_encode(['name'=>'visible','private_key'=>'fictional',
                    'nested'=>[['api_key'=>'fictional','password'=>'fictional']],
                    'oauth_extra_params'=>['value'=>'fictional']]),
                    'private_key_file'=>['value'=>'fictional'], 'csrf_token'=>'fictional']);
        """)
        self.assertEqual(result['uri'], '/api/v1/add/test')
        self.assertIn('visible', result['data'])
        self.assertNotIn('fictional', result['data'])

    def test_mailbox_add_uses_template_for_non_delegated_fields(self):
        source = (ROOT / "data/web/inc/functions.mailbox.inc.php").read_text()
        start = source.index("$tls_enforce_in =", source.index("$template_attr = null;"))
        fields = source[start:source.index("if (!in_array($quarantine_category", start)]
        start = source.index("if (isset($_data['acl']))", start)
        roles = source[start:source.index("try {", start)]
        for permitted in (0, 1):
            result = php("""
                $_SESSION['acl'] = array_fill_keys(['protocol_access','mailbox_relayhost',
                    'sogo_access','syncjobs','tls_policy','quarantine_category'], %d);
                $MAILBOX_DEFAULT_ATTRIBUTES = ['imap_access'=>1,'sogo_access'=>0,
                    'smtp_access'=>1,'pop3_access'=>0,'sieve_access'=>1,'tls_enforce_out'=>1,
                    'quarantine_notification'=>'never',
                    'tls_enforce_in'=>1,'quarantine_category'=>'reject','acl_syncjobs'=>0];
                foreach (['spam_alias','tls_policy','spam_score','spam_policy','delimiter_action',
                          'eas_reset','sogo_profile_reset','pushover','quarantine','quarantine_attachments',
                          'quarantine_notification','quarantine_category','app_passwds','pw_reset'] as $name) {
                    $MAILBOX_DEFAULT_ATTRIBUTES['acl_' . $name] = 0;
                }
                $_data = ['imap_access'=>0,'sogo_access'=>1,'relayhost'=>3,
                    'tls_enforce_in'=>0,'quarantine_category'=>'all','acl'=>['syncjobs']];
            """ % permitted + fields + roles + """
                echo json_encode([$imap_access,$sogo_access,$relayhost,$tls_enforce_in,
                                  $quarantine_category,$_data['syncjobs']]);
            """)
            self.assertEqual(result, [0, 1, 3, 0, 'all', 1] if permitted else [1, 0, 0, 1, 'reject', 0])
