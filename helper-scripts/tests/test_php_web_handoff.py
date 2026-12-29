"""Exercise the legacy website on both sides of a PHP upgrade, without host ports."""

import json
import os
import re
from pathlib import Path
import time
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor

from test_nginx_legacy_update import SECURITY_IMAGE as NGINX
from test_phpfpm_legacy_update import INI_DIR, LEGACY_IMAGE, PHP85_IMAGE, ROOT, run
from test_redis_legacy_update import IMAGE as REDIS


@unittest.skipUnless(os.getenv("MAILCOW_TEST_PHP_HANDOFF") == "1", "Isolated PHP web handoff")
class PhpWebHandoff(unittest.TestCase):
    def setUp(self):
        self.network = "php-handoff-" + uuid.uuid4().hex
        run("docker", "network", "create", "--internal", self.network)
        self.addCleanup(run, "docker", "network", "rm", self.network)
        self.db = self.network + "-db"
        run("docker", "run", "--rm", "-d", "--pull=never", "--name", self.db,
            "--network=none", "--tmpfs", "/var/lib/mysql", "-v", "/run/mysqld",
            "-e", "MARIADB_ROOT_PASSWORD=local-only", "-e", "MARIADB_DATABASE=fixture",
            "-e", "MARIADB_USER=fixture", "-e", "MARIADB_PASSWORD=fixture",
            "mariadb:10.11", "--skip-networking")
        self.addCleanup(run, "docker", "stop", self.db)
        self.start("redis", "--network-alias", "redis-mailcow", "--tmpfs", "/data",
                   REDIS, "redis-server", "--requirepass", "fixture")
        # The web bootstrap needs a TCP listener. No actual Docker API or socket.
        config = Path(__file__).with_suffix(".conf")
        self.web = self.start("web", "--network-alias", "dockerapi", "--network-alias", "nginx", "--entrypoint", "nginx",
                              "-v", f"{config}:/etc/nginx/nginx.conf:ro", NGINX, "-g", "daemon off;")
        for _ in range(45):
            try:
                self.sql("SELECT 1")
                return
            except AssertionError:
                time.sleep(1)
        self.fail("Isolated database did not start")

    def start(self, name, *args):
        container = run("docker", "run", "--rm", "--pull=never", "-d", "--network", self.network,
                        "--network-alias", name, *args).strip()
        self.addCleanup(self.stop, container)
        return container

    @staticmethod
    def stop(container):
        if run("docker", "ps", "-q", "--filter", "id=" + container).strip():
            run("docker", "stop", container)

    def sql(self, statement):
        return run("docker", "exec", "-i", self.db, "mariadb", "-ufixture", "-pfixture",
                   "-BN", "fixture", input=statement).strip()

    def request(self, path, *args, jar="fixture"):
        cookies = f"/tmp/{jar}.cookies"
        return run("docker", "exec", self.web, "curl", "-fsS", "--max-time", "15",
                   "-c", cookies, "-b", cookies, *args,
                   "http://127.0.0.1:8080/" + path)

    def login(self, jar):
        self.assertTrue('id="login_user"' in self.request("index.php", jar=jar), "Missing login form")
        self.assertEqual(self.request("admin.php", "-o", "/dev/null", "-w", "%{http_code}", jar=jar), "302")
        self.assertEqual(self.request("index.php", "-o", "/dev/null", "-w", "%{redirect_url}",
                                      "-d", "login_user=admin&pass_user=fixture-only", jar=jar),
                         "http://127.0.0.1:8080/debug")
        self.assertTrue('id="admin-content"' in self.request("admin.php", jar=jar), "Missing admin page")

    def disconnect(self):
        path = "sogo-auth.php?disconnect=1"
        header = ("-H", "X-SOGo-Disconnect: 1")
        def status(*args, jar="fixture"):
            return self.request(path, "--no-fail", "-o", "/dev/null", "-w", "%{http_code}", *args, jar=jar)

        self.assertEqual(status("-X", "POST", *header, jar="direct"), "204")
        self.assertEqual(self.request("sogo-session.php", "-X", "POST"), "11")
        self.assertEqual(status(*header), "405")
        self.assertEqual(status("-X", "POST"), "403")
        self.assertEqual(status("-X", "POST", *header, "-H", "Sec-Fetch-Site: cross-site"), "403")
        self.assertEqual(self.request("sogo-session.php"), "11")
        for _ in range(2):
            self.assertEqual(status("-X", "POST", *header, "-H", "Sec-Fetch-Site: same-origin"), "204")
            self.assertEqual(self.request("sogo-session.php"), "00")
        self.assertTrue('id="admin-content"' in self.request("admin.php"), "Disconnect ended Mailcow login")

    def footer(self):
        def lookup(domain, sender="sender"):
            address = f"{sender}@{domain}"
            body = self.request("footer.php", "-H", "Domain: " + domain,
                                "-H", "Username: " + address, "-H", "From: " + address)
            return json.loads(body)

        empty = {"html": "", "plain": "", "vars": [], "skip_replies": 0}
        self.assertEqual(lookup("missing.test"), empty)
        self.sql("""
            REPLACE INTO alias_domain (alias_domain, target_domain)
              VALUES ('skip.test','main.test'), ('include.test','main.test');
            REPLACE INTO domain_wide_footer
              (domain, plain, html, mbox_exclude, alias_domain_exclude, skip_replies)
              VALUES ('main.test','Hello','<b>Hello</b>','["skip@main.test"]','["skip.test"]',1),
                     ('bad.test','Hidden','Hidden','null','{}',0);
        """)
        for domain in ("main.test", "include.test"):
            footer = lookup(domain)
            self.assertEqual(footer["plain"], "Hello")
            self.assertEqual(footer["html"], "<b>Hello</b>")
            self.assertEqual(int(footer["skip_replies"]), 1)
        self.assertEqual(lookup("main.test", "skip"), empty)
        self.assertEqual(lookup("skip.test"), empty)
        self.assertEqual(lookup("bad.test"), empty)

    def session_controls(self):
        page = self.request("admin.php")
        token = re.search(r"var csrf_token = '([a-f0-9]{64})'", page).group(1)
        path = "json_api.php?query=get/quarantine/1"
        def status(path, *args, jar="fixture"):
            return self.request(path, "--no-fail", "-o", "/dev/null", "-w", "%{http_code}", *args, jar=jar)

        self.assertEqual(status("admin.php", "-X", "POST"), "403")
        self.assertEqual(status(path, "-H", "Content-Type: application/json", "-d", "{}"), "403")
        self.assertEqual(status("index.php", "-d", "logout=1"), "403")
        for _ in range(2):
            self.assertEqual(status("admin.php", "-H", "X-CSRF-Token: " + token, "-X", "POST"), "200")
        self.assertEqual(status("admin.php", "-d", "csrf_token=" + token), "200")
        self.sql("""
          REPLACE INTO api (api_key, allow_from, skip_ip_check, access) VALUES ('fixture-ro','',1,'ro');
          REPLACE INTO quarantine (id, qid, rcpt, msg) VALUES (1,'TESTQUEUE','box@one.test','fixture body');
        """)
        header = ("-H", "X-API-Key: fixture-ro")
        for url in (path, "json_api.php?query=get/quarantine/all"):
            result = json.loads(self.request(url, *header, jar="key"))
            row = result[0] if isinstance(result, list) else result
            self.assertEqual(int(row["id"]), 1)
            self.assertFalse({"qid", "qhash", "msg"}.intersection(row))
        self.assertEqual(status("admin.php", jar="key"), "302")
        self.assertEqual(status("admin.php", *header, jar="key"), "403")
        self.assertEqual(json.loads(self.request(path))["qid"], "TESTQUEUE")

    def reset_flow(self, php):
        token = "123ABC-234BCD-345CDE-456DEF-ABCDEF"
        path = "reset-password.php?continue=1"
        self.sql("""
            INSERT INTO domain (domain) VALUES ('one.test');
            REPLACE INTO mailbox (username,password,local_part,domain,attributes)
            VALUES ('reset@one.test','original','reset','one.test','{}');
            INSERT INTO tfa (username,key_id,authmech,secret,active)
            VALUES ('reset@one.test','test','totp','JBSWY3DPEHPK3PXP',1);
        """)
        factor = self.sql("SELECT id FROM tfa WHERE username='reset@one.test'")
        def issue():
            self.sql(f"INSERT INTO reset_password (username,token) VALUES ('reset@one.test','{token}')")

        def begin(jar):
            target = self.request("reset-password.php?token=" + token, "-o", "/dev/null",
                                  "-w", "%{redirect_url}", jar=jar)
            self.assertTrue(target.endswith("/reset-password?continue=1"))
            page = self.request(path, jar=jar)
            self.assertNotIn(token, page)
            self.assertNotIn('name="new_password"', page)
            self.assertIn('name="verify_tfa_login"', page)
            return re.search(r"var csrf_token = '([a-f0-9]{64})'", page).group(1)

        def complete(jar):
            return self.request(path, "--no-fail", "-o", "/dev/null", "-w", "%{http_code}",
                                "-d", "pw_reset=1&new_password=TestOnly9!Password&new_password2=TestOnly9!Password"
                                "&csrf_token=" + tokens[jar], jar=jar)

        issue()
        tokens = {"cancel": begin("cancel")}
        self.request("reset-password.php?cancel_tfa_login=1", jar="cancel")
        self.assertNotEqual(complete("cancel"), "302")
        tokens["expired"] = begin("expired")
        self.sql("UPDATE reset_password SET created='2001-01-01'")
        self.assertNotEqual(complete("expired"), "302")
        issue()
        for jar in ("first", "second"):
            tokens[jar] = begin(jar)
            self.assertEqual(self.request(path, "--no-fail", "-o", "/dev/null", "-w", "%{http_code}",
                                          "-d", "pw_reset=1", jar=jar), "403")
            self.assertNotEqual(complete(jar), "302")
            otp = run("docker", "exec", php, "php", "-r", r"""
                require '/web/inc/lib/vendor/autoload.php';
                echo (new RobThree\Auth\TwoFactorAuth())->getCode('JBSWY3DPEHPK3PXP');
            """).strip()
            self.assertEqual(self.request(path, "-o", "/dev/null", "-w", "%{http_code}",
                "-d", f"verify_tfa_login=1&tfa_method=totp&id={factor}&token={otp}&csrf_token={tokens[jar]}",
                jar=jar), "303")
            self.assertIn('name="new_password"', self.request(path, jar=jar))
        self.assertEqual(self.sql("SELECT password FROM mailbox WHERE username='reset@one.test'"), "original")
        with ThreadPoolExecutor(max_workers=2) as pool:
            # The loser either entered the locked transaction or was revoked at session load.
            self.assertIn(sorted(pool.map(complete, ("first", "second"))), (["200", "302"], ["302", "401"]))
        self.assertEqual(self.sql("SELECT COUNT(*) FROM reset_password"), "0")
        self.assertNotEqual(complete("first"), "302")
        self.assertEqual(self.sql("SELECT COUNT(*) FROM mailbox WHERE username='reset@one.test' AND password LIKE '{BLF-CRYPT}%'"), "1")

    def account_revocation(self):
        user = "reader@one.test"
        self.sql("""
            INSERT INTO mailbox (username,password,local_part,domain,attributes)
              SELECT 'reader@one.test',password,'reader','one.test','{}' FROM admin WHERE username='admin';
        """)

        def status(path, jar, *args):
            return self.request(path, "--no-fail", "-o", "/dev/null", "-w", "%{http_code}", *args, jar=jar)

        def login(jar, password):
            self.request("index.php", jar=jar)
            target = self.request("index.php", "-o", "/dev/null", "-w", "%{redirect_url}",
                                  "-d", f"login_user={user}&pass_user={password}", jar=jar)
            self.assertTrue(target.endswith("/user"), "Mailbox login failed")
            return re.search(r"var csrf_token = '([a-f0-9]{64})'", self.request("user.php", jar=jar)).group(1)

        def grant(jar, target=user):
            headers = self.request("internal-auth", "-D", "-", "-o", "/dev/null",
                                   "-H", "X-Original-URI: /SOGo/so/" + target + "/Mail/view", jar=jar)
            self.assertTrue(headers.startswith("HTTP/1.1 200"))
            return "X-User: " + target in headers

        def change(old):
            attributes = dict(user_old_pass=old, user_new_pass="Replacement9!Test", user_new_pass2="Replacement9!Test")
            return status("json_api.php?query=edit/self", "reader", "-H", "X-CSRF-Token: " + csrf,
                          "--data-urlencode", "attr=" + json.dumps(attributes))

        csrf = login("reader", "fixture-only")
        login("other-device", "fixture-only")
        login("third-device", "fixture-only")
        self.assertEqual(status("sogo-auth.php?login=" + user, "other-device"), "302")
        self.assertTrue(grant("other-device"))
        for target in (user, "reset@one.test"):
            self.assertEqual(status("sogo-auth.php?login=" + target, "fixture"), "302")
            self.assertTrue(grant("fixture", target))
        self.assertEqual(change("incorrect"), "200")
        self.assertTrue(grant("other-device"))
        self.assertEqual(change("fixture-only"), "200")
        self.assertFalse(grant("other-device"))
        self.assertFalse(grant("fixture"))
        self.assertTrue(grant("fixture", "reset@one.test"))
        self.assertEqual(change("fixture-only"), "401")
        self.assertEqual(status("user.php", "third-device"), "303")
        self.assertEqual(status("admin.php", "fixture"), "200")
        login("reader", "Replacement9!Test")
        self.sql("UPDATE admin SET password='replaced' WHERE username='admin'")
        self.assertFalse(grant("fixture", "reset@one.test"))
        self.assertEqual(status("admin.php", "fixture"), "302")
        self.assertEqual(status("json_api.php?query=get/domain/all", "fresh-3"), "401")
        self.assertEqual(status("user.php", "reader"), "200")
        self.sql("UPDATE domain SET active=0 WHERE domain='one.test'")
        self.assertEqual(status("user.php", "reader"), "303")

    def test_upgrade_rollback_and_retry(self):
        # Leave the same MariaDB and Redis running throughout, as in production.
        for index, image in enumerate((LEGACY_IMAGE, PHP85_IMAGE, LEGACY_IMAGE, PHP85_IMAGE)):
            php = self.start("php", "--volumes-from", self.db + ":ro",
                             "-v", f"{ROOT}/data/web:/web:ro",
                             "-v", f"{ROOT}/data/conf/rspamd/dynmaps:/dynmaps:ro",
                             "-v", f"{Path(__file__).with_suffix('.php')}:/fixture/otp-redirect.php:ro",
                             "--tmpfs", "/web/templates/cache:uid=82,gid=82",
                             "-v", f"{INI_DIR.parent}/php-fpm.d/pools.conf:/usr/local/etc/php-fpm.d/z-pools.conf:ro",
                             "-v", f"{INI_DIR}/other.ini:/usr/local/etc/php/conf.d/zzz-other.ini:ro",
                             "-v", f"{INI_DIR}/upload.ini:/usr/local/etc/php/conf.d/upload.ini:ro",
                             "-v", f"{INI_DIR}/opcache-recommended.ini:/usr/local/etc/php/conf.d/opcache-recommended.ini:ro",
                             "-e", "DBNAME=fixture", "-e", "DBUSER=fixture", "-e", "DBPASS=fixture",
                             "-e", "REDISPASS=fixture", "-e", "MAILCOW_HOSTNAME=mail.example.test",
                             "-e", "MAILCOW_PASS_SCHEME=BLF-CRYPT", "-e", "MASTER=y", "-e", "ALLOW_ADMIN_EMAIL_LOGIN=y",
                             "--entrypoint", "php-fpm", image, "-F", "-d", "session.save_handler=redis",
                             "-d", 'session.save_path="tcp://redis:6379?auth=fixture"')
            run("docker", "exec", php, "php", "/web/inc/init_db.inc.php")
            self.assertEqual(self.sql("SELECT version FROM versions WHERE application='db_schema'"),
                             "20112024_1105")
            # Container startup and DB initialization do not imply FastCGI readiness.
            for _ in range(20):
                status = self.request("index.php", "--no-fail", "-o", "/dev/null",
                                      "-w", "%{http_code}", jar="readiness")
                if status != "502":
                    break
                time.sleep(.5)
            self.assertEqual(status, "200", f"Login endpoint unavailable at step {index}")
            if index == 0:
                password = run("docker", "exec", php, "php", "-r",
                               "echo password_hash('fixture-only', PASSWORD_BCRYPT);")
                self.sql("UPDATE admin SET password='{BLF-CRYPT}" + password + "' WHERE username='admin'")
                self.login("fixture")
            elif image == PHP85_IMAGE:
                self.login(f"fresh-{index}")
            self.assertEqual(self.request("otp-redirect.php", "-o", "/dev/null", "-w", "%{redirect_url}"),
                             "http://127.0.0.1:8080/debug")
            # The GUI auth subrequest has its own bootstrap, unlike DAV or the login page.
            for jar in ("anonymous", "fixture"):
                self.assertEqual(self.request("internal-auth", "-o", "/dev/null", "-w", "%{http_code}",
                                              "-H", "X-Original-URI: /SOGo/so/user@example.test/Mail/view",
                                              jar=jar), "200")
            self.footer()
            self.disconnect()
            self.session_controls()
            if index == 1:
                self.reset_flow(php)
            response = self.request("admin.php", "-w", "%{http_code}")
            self.assertEqual(response[-3:], "200", f"Existing session failed at step {index}")
            self.assertTrue('id="admin-content"' in response, "Missing admin page")
            self.assertTrue('id="quarantinetable"' in self.request("quarantine.php"), "Missing quarantine page")
            if index == 3:
                self.account_revocation()
            # Stop just this PHP instance before reusing its network alias.
            run("docker", "stop", php)
            time.sleep(2)  # Wait for the one-second resolver cache to expire.
