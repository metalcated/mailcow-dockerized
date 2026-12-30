"""Disposable native sessions only. No real accounts, exposed ports or Docker socket."""
import json
import os
import time
import unittest
import uuid

from test_december_final import NEW_DOVE, start
from test_phpfpm_legacy_update import PHP85_IMAGE, ROOT, run
from test_sogo_legacy_update import SECURITY_IMAGE as SOGO

MEMCACHE = "memcached:alpine@sha256:6cddaa7796e9322de7ca2778b48ed7878c51b6514acaa68773f3282a75c76f32"
ENABLED = os.getenv("MAILCOW_TEST_NATIVE_SESSIONS") == "1"


class PasswordHooks(unittest.TestCase):
    def test_mailbox_writes_only(self):
        web = ROOT / "data/web/inc"
        base = (web / "functions.inc.php").read_text()
        admin = (web / "functions.mailbox.inc.php").read_text()
        hook = "mailcow_revoke_mail_clients($username);"
        self.assertEqual(base.count(hook), 2)
        self.assertEqual(admin.count(hook), 1)
        for source in (base.split("function edit_user_account(", 1)[1],
                       admin.split("case 'edit':", 1)[1].split("case 'mailbox':", 1)[1]):
            update = source.split("if ($stmt->rowCount() === 1) " + hook, 1)
            self.assertEqual(len(update), 2)
            self.assertIn(":password_hashed", update[0].rsplit("$stmt->execute", 1)[1])
        reset = base.split("function reset_password(", 1)[1].split(hook, 1)[0]
        self.assertIn("$pdo->commit();", reset)
        self.assertIn("$pdo->rollBack();", reset)


@unittest.skipUnless(ENABLED, "Enable disposable native mail fixtures")
class NativeSessions(unittest.TestCase):
    def test_imap_disconnect(self):
        dove = start(self, "--entrypoint", "sleep", NEW_DOVE, "120")
        run("docker", "exec", "-i", dove, "python3", "-", input=r"""
import imaplib, poplib, subprocess, time, shutil
from pathlib import Path
root = Path('/var/vmail')
root.mkdir(exist_ok=True)
shutil.chown(root, user='vmail', group='vmail')
Path('/etc/dovecot/dovecot.conf').write_text('''
protocols = imap pop3
listen = 127.0.0.1
ssl = no
log_path = /tmp/dove.log
mail_location = maildir:/var/vmail/%u
auth_username_format = %Lu
passdb {
  driver = passwd-file
  args = /tmp/fixture-users
}
userdb {
  driver = static
  args = uid=vmail gid=vmail home=/var/vmail/%u
}
''')
def change(password):
    Path('/tmp/fixture-users').write_text('first@one.test:{PLAIN}' + password +
        '\nsecond@one.test:{PLAIN}other\n')
change('old')
subprocess.run(['dovecot'], check=True)
def login(user, password):
    client = imaplib.IMAP4('127.0.0.1', timeout=15)
    client.login(user, password)
    return client
first = login('FiRst@one.test', 'old')
another = login('first@one.test', 'old')
other = login('second@one.test', 'other')
pop = poplib.POP3('127.0.0.1', timeout=5)
pop.user('first@one.test')
pop.pass_('old')
change('new')
time.sleep(1.2)
def kick():
    p = subprocess.run(['/usr/bin/doveadm', 'kick', 'first@one.test'], capture_output=True)
    return p.returncode, p.stdout.strip(), p.stderr.strip()
result = kick()
assert result == (0, b'kicked connections from the following users:\nfirst@one.test', b''), result
time.sleep(.5)
for client in (first, another, pop):
    try:
        client.noop()
    except (imaplib.IMAP4.abort, poplib.error_proto, ConnectionError):
        continue
    raise AssertionError('Session stayed open')
assert other.noop()[0] == 'OK'
result = kick()
assert result == (68, b'no users kicked', b''), result
assert login('first@one.test', 'new').noop()[0] == 'OK'
assert other.noop()[0] == 'OK'
""")

    def test_native_cookie(self):
        net = "native-fixture-" + uuid.uuid4().hex
        run("docker", "network", "create", "--internal", net)
        self.addCleanup(run, "docker", "network", "rm", net)
        db = start(self, "--tmpfs", "/var/lib/mysql", "-v", "/run/mysqld",
                   "-e", "MARIADB_USER=fixture", "-e", "MARIADB_PASSWORD=fixture",
                   "-e", "MARIADB_ROOT_PASSWORD=fixture-only", "-e", "MARIADB_DATABASE=fixture",
                   "mariadb:10.11", "--skip-networking")
        start(self, "--network-alias", "memcached", MEMCACHE, network=net)
        sql = ["docker", "exec", "-i", db, "mariadb", "-BN", "-ufixture", "-pfixture", "fixture"]
        for _ in range(45):
            try:
                run(*sql, input="SELECT 1;")
                break
            except AssertionError:
                time.sleep(1)
        else:
            self.fail("Database unavailable")
        php = start(self, "--volumes-from", db + ":ro", "-v", f"{ROOT}/data/web:/web:ro",
                    "-e", "DBUSER=fixture", "-e", "DBNAME=fixture", "-e", "DBPASS=fixture",
                    "-e", "MAILCOW_PASS_SCHEME=BLF-CRYPT", "-e", "MAILCOW_HOSTNAME=mail.one.test",
                    "--entrypoint", "sleep", PHP85_IMAGE, "300", network=net)
        run("docker", "exec", php, "php", "/web/inc/init_db.inc.php")
        run(*sql, input="""INSERT INTO domain (domain) VALUES ('one.test');
            INSERT INTO mailbox (username, password, local_part, domain, name, attributes)
            SELECT CONCAT(n,'@one.test'), 'pending', n, 'one.test', n, '{"sogo_access":"1","force_pw_update":"0"}'
              FROM (SELECT 'first' n UNION SELECT 'second') u;""")

        def password_change(code):
            run("docker", "exec", "-i", php, "php", input="""<?php
                require '/web/inc/vars.inc.php';
                require '/web/inc/functions.inc.php';
                $pdo = new PDO('mysql:unix_socket=/run/mysqld/mysqld.sock;dbname=fixture','fixture','fixture');
                """ + code)

        password_change("""
            $pdo->prepare('UPDATE mailbox SET password=?')->execute(['{BLF-CRYPT}'.password_hash('Fixture9!Old', PASSWORD_BCRYPT)]);
            update_sogo_static_view();
        """)
        sogo = start(self, "--volumes-from", db + ":ro", "--entrypoint", "sh", SOGO, "-ec", """
            mkdir -p /etc/sogo /var/run/sogo
            chown sogo:sogo /var/run/sogo
            exec sleep 300
        """, network=net)
        url = 'mysql://fixture:fixture@%2Fvar%2Frun%2Fmysqld%2Fmysqld.sock/fixture/'
        config = """{
          WOPort = "127.0.0.1:20000"; WONoDetach = YES; WOWorkersCount = 1;
          WOLogFile = "/tmp/test.log"; SOGoTimeZone = "UTC"; SOGoMailDomain = "one.test";
          SOGoMemcachedHost = "memcached"; SOGoTrustProxyAuthentication = YES;
          SOGoEnablePublicAccess = NO;
          domains = { "one.test" = { SOGoMailDomain = "one.test"; SOGoUserSources = (
            { type = sql; id = "one.test"; canAuthenticate = YES; isAddressBook = YES;
              displayName = "GAL one.test"; DomainFieldName = domain; userPasswordAlgorithm = "BLF-CRYPT"; prependPasswordScheme = YES;
              viewURL = "URLPREFIX_sogo_static_view"; }
          ); }; };
          OCSFolderInfoURL = "URLPREFIXsogo_folder_info"; OCSSessionsFolderURL = "URLPREFIXsogo_sessions_folder";
          SOGoProfileURL = "URLPREFIXsogo_user_profile"; OCSStoreURL = "URLPREFIXsogo_store";
          OCSAclURL = "URLPREFIXsogo_acl"; OCSAdminURL = "URLPREFIXsogo_admin";
        }""".replace("URLPREFIX", url)
        run("docker", "exec", "-i", sogo, "python3", "-c",
            'import sys,pathlib; pathlib.Path("/etc/sogo/sogo.conf").write_text(sys.stdin.read())', input=config)
        run("docker", "exec", "-d", "-u", "sogo", sogo, "/usr/local/sbin/sogod", "-WOPidFile", "/tmp/fixture.pid")

        def browser(name, password=""):
            # Cookie jars never leave the disposable SOGo container.
            output = run("docker", "exec", "-i", sogo, "python3", "-", name, password, input=r"""
import http.client, json, sys, time
from http.cookiejar import MozillaCookieJar
from urllib.request import HTTPCookieProcessor, build_opener, HTTPRedirectHandler, Request
from urllib.error import HTTPError, URLError
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args): return None
name, password = sys.argv[1:]
user = name + '@one.test'
jar = MozillaCookieJar('/tmp/' + name + '.cookies')
if not password:
    jar.load(ignore_discard=True)
    for c in jar: c.secure = False
opener = build_opener(NoRedirect, HTTPCookieProcessor(jar))
path = 'connect' if password else 'so/' + user + '/jsonSettings'
body = json.dumps(dict(userName=user,password=password,rememberLogin=0)).encode() if password else None
request = Request('http://127.0.0.1:20000/SOGo/' + path, data=body, headers={'Content-Type':'application/json','X-Requested-With':'XMLHttpRequest','Accept':'application/json'})
if not password: request.add_header('X-XSRF-TOKEN',next(c.value for c in jar if c.name=='XSRF-TOKEN'))
for i in range(25):
    try:
        r = opener.open(request, timeout=10)
    except HTTPError as e:
        r = e
    except (URLError, http.client.RemoteDisconnected):
        time.sleep(.4)
        continue
    if password: jar.save(ignore_discard=True)
    data = r.read()
    if r.getheader("Content-Encoding") == "gzip":
        import gzip
        data = gzip.decompress(data)
    info = True if b'Calendar' in data else ('login' if b'login' in data.lower() else len(data))
    if not password and not request.has_header('Cookie'): raise RuntimeError("Cookie not sent")
    print(json.dumps([r.status, bool(len(jar)), info]))
    break
else:
    raise RuntimeError('SOGo not ready')
""")
            return json.loads(output)

        for name in ("first", "second", "FiRst"):
            self.assertEqual(browser(name, "Fixture9!Old")[:2], [200, True])
            self.assertEqual(browser(name), [200, True, True])
        password_change("""
            $_SESSION = ['mailcow_cc_role'=>'user', 'mailcow_cc_username'=>'first@one.test'];
            $redis = new class {
                public $record = [];
                function hGet($key, $field) { return 1; }
                function setex($key, $ttl, $value) {
                    $this->record[$key] = [$ttl, $value];
                    return true;
                }
            };
            $posts = 0;
            function docker($action, $service, $path=null, $data=null) {
                global $redis, $posts;
                $id = str_repeat('a', 64);
                if ($service !== 'dovecot-mailcow') exit(3);
                if ($action === 'get_id') return $id;
                if ($action !== 'post' || $path !== 'exec' || $data['cmd'] !== 'doveadm' ||
                    $data['task'] !== 'revoke_sessions' || strlen($data['ticket']) !== 64 ||
                    $redis->record['MAILCOW_REVOKE:'.$data['ticket']] !== [15, $id.':first@one.test']) exit(4);
                return json_encode(['revoked'=> ++$posts === 1]);
            }
            $edit = ['user_new_pass'=>'Fixture9!New', 'user_new_pass2'=>'Fixture9!New', 'pw_recovery_email'=>null];
            edit_user_account($edit + ['user_old_pass'=>'incorrect']);
            if ($posts || $redis->record) exit(5);
            $c = new Memcached();
            $c->addServer('memcached',11211);
            $c->set('sentinel', 'present');
            edit_user_account($edit + ['user_old_pass'=>'Fixture9!Old']);
            if ($posts !== 1 || in_array('warning', array_column($_SESSION['return'], 'type'))) exit(1);
            if ($c->get('sentinel') !== 'present') exit(2);
        """)
        for name in ("first", "FiRst"):
            self.assertIn(browser(name), ([200, True, 'login'], [403, True, 0]), name)
        self.assertEqual(browser("second"), [200, True, True])
        self.assertEqual(browser("first", "Fixture9!New")[:2], [200, True])
        self.assertEqual(browser("first"), [200, True, True])
        self.assertIn(browser("FiRst"), ([200, True, 'login'], [403, True, 0]))
        password_change("""
            function docker(...$args) { return false; }
            mailcow_revoke_mail_clients('first@one.test');
            if (array_column($_SESSION['return'], 'msg') !== ['dovecot_revocation_failed']) exit(6);
        """)
