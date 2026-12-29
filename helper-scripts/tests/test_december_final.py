"""Offline December rehearsals for unmodified images and opt-in compatibility overlays."""

import json
import os
import re
import time
import unittest
import uuid

from test_phpfpm_legacy_update import ROOT, run
from test_redis_legacy_update import IMAGE as REDIS
from test_sender_acl import SCHEMA
from test_unbound_legacy_update import SECURITY_IMAGE as UNBOUND


DOVE = "ghcr.io/mailcow/dovecot:2.3.21.1-2@sha256:4b351795c1e08f52c6ea5de23054fb7ff94d144ff3263821178cc4f883b6f0e1"
POST = "ghcr.io/mailcow/postfix:1.80@sha256:42d375c15eab3230f9c1f0f96698d7dc621dea6fe1bbb78293172f1ed312aad5"
ACME = "ghcr.io/mailcow/acme:1.92@sha256:72e91064e311998d91246a656e4cc36a4e6fdb89e13434fd0d53ba090d892068"
NET = "ghcr.io/mailcow/netfilter:1.64@sha256:a6c7f44c10c5edf01afa1bb155d1d42e2b04f81284a738a2d5643c834c33a143"
NEW_DOVE = "ghcr.io/mailcow/dovecot:2.3.21.1-7@sha256:c9e0cead4503801c1364f22bd9e9bd06359b6a1176280f8430da49ab3503f344"
NEW_POST = "ghcr.io/mailcow/postfix:3.10.13-2@sha256:e09eb576c58bbb88d577192904275266d3f7520feed39811700991ade95e96ec"
TLS = "ghcr.io/mailcow/postfix-tlspol:1.14.5@sha256:c5a1f0ddf348bcd74f5ef7049b1f005fe440e9e83a48ae0e90d7b27637dea209"
NEW_ACME = "ghcr.io/mailcow/acme:2.00@sha256:60bb2831604cd8f2c959673658df79d35d3bf675eb2709c611617aefcabe46e3"
NEW_NET = "ghcr.io/mailcow/netfilter:1.68@sha256:65e723da4b1ec3d2b9a2ad828947ceec0694725b9d9c3bb0d05c4e2543fcea92"

ENABLED = os.getenv("MAILCOW_TEST_DECEMBER_RUNTIME") == "1"
FIXTURES = ROOT / "helper-scripts/tests"
COMPAT = ROOT / "helper-scripts/maintenance/legacy-compat"
SQL = """
UPDATE domain SET active=1, backupmx=0;
ALTER TABLE alias_domain ADD active int DEFAULT 1;
ALTER TABLE alias ADD id int AUTO_INCREMENT PRIMARY KEY;
ALTER TABLE mailbox ADD mailbox_path_prefix varchar(255) DEFAULT '/var/vmail/', ADD password text;
UPDATE mailbox SET attributes='{"mailbox_format":"maildir:"}', password='{PLAIN}fixture-only';
ALTER TABLE sasl_log ADD app_password int, ADD real_rip varchar(64);
CREATE TABLE app_passwd (id int, mailbox text, password text, active int, domain text, imap_access int, smtp_access int);
CREATE TABLE transports (destination text, nexthop text, active int);
INSERT INTO transports VALUES ('one.test','[relay.invalid]',1);
CREATE TABLE tls_policy_override (dest text, policy text, parameters text, active int);
INSERT INTO tls_policy_override VALUES ('one.test','encrypt','',1);
INSERT INTO spamalias VALUES ('live@one.test','box@one.test',UNIX_TIMESTAMP()+600),
  ('expired@one.test','box@one.test',1);
"""


def image_run(image, command, *args, network="none", platform="linux/amd64"):
    return run("docker", "run", "--rm", "--pull=never", "--platform", platform,
               "--network", network, "--memory=256m", *args, "--entrypoint", "sh",
               image, "-ec", command)


def start(test, *args, network="none"):
    name = "mailcow-dec-fixture-" + uuid.uuid4().hex
    run("docker", "run", "--rm", "--pull=never", "--network", network, "--memory=512m",
        "--name", name, "-d", *args)
    test.addCleanup(run, "docker", "stop", "-t", "3", name)
    return name


class CompatibilityOverlays(unittest.TestCase):
    def test_independent_compose_changes(self):
        images = {"netfilter": NEW_NET, "dovecot": NEW_DOVE, "postfix": NEW_POST}
        env = dict(os.environ, DBNAME="fixture", DBUSER="fixture", DBPASS="fixture", DBROOT="fixture",
                   REDISPASS="fixture", TZ="UTC", MAILCOW_HOSTNAME="mail.example.test", ADDITIONAL_SAN="")
        for name in images:
            env.pop(name.upper() + "_COMPAT_IMAGE", None)

        def render(*names):
            files = [arg for name in names for arg in ("-f", str(COMPAT / (name + ".yml")))]
            return json.loads(run("docker", "compose", "--env-file", os.devnull, "-f", str(ROOT / "docker-compose.yml"),
                                  *files, "config", "--format", "json", env=env))

        base = render()
        combined = render(*images)
        self.assertEqual(base["volumes"], combined["volumes"])
        for name, image in images.items():
            service = name + "-mailcow"
            one = render(name)
            new = one["services"][service]
            self.assertEqual(new["image"], image)
            self.assertEqual(new, combined["services"][service])
            mounts = {m["target"]: m for m in new["volumes"]}
            if name == "netfilter":
                self.assertEqual(mounts["/app/modules/IPTables.py"]["source"], str(COMPAT / "IPTables.py"))
            else:
                self.assertTrue(mounts["/var/run/mysqld"]["read_only"])
            for mount in mounts.values():
                if str(COMPAT) in mount.get("source", ""):
                    self.assertTrue(mount["read_only"])
                    self.assertTrue(os.path.isfile(mount["source"]))
            if name == "dovecot":
                self.assertEqual(new["environment"]["DB_VERSION"], "20112024_1105")
                self.assertIn("$MASTER", new["labels"]["ofelia.job-exec.dovecot_imapsync_runner.command"])
            one["services"][service] = base["services"][service]
            self.assertEqual(one, base)


@unittest.skipUnless(ENABLED, "Enable disposable December SQL fixtures")
class MailDatabase(unittest.TestCase):
    def setUp(self):
        db = start(self, "--tmpfs", "/var/lib/mysql", "-v", "/run/mysqld", "-v", "/fixture-mail",
                   "-e", "MARIADB_USER=fixture", "-e", "MARIADB_PASSWORD=fixture",
                   "-e", "MARIADB_ROOT_PASSWORD=fixture-only", "-e", "MARIADB_DATABASE=fixture",
                   "mariadb:10.11", "--skip-networking", "--event-scheduler=ON",
                   "--innodb-buffer-pool-size=32M")
        self.cli = ["docker", "exec", "-i", db, "mariadb", "--protocol=socket", "-BN",
                    "-ufixture", "-pfixture", "fixture"]
        for _ in range(60):
            if run("docker", "exec", db, "cat", "/proc/1/comm").strip() == "mariadbd":
                try:
                    self.sql("SELECT 1")
                    break
                except AssertionError:
                    pass
            time.sleep(.5)
        else:
            self.fail("Fixture database not ready")
        self.sql(SCHEMA + SQL)

        def anonymous_volume(path):
            volume = run("docker", "inspect", "-f", '{{range .Mounts}}{{if eq .Destination "' +
                         path + '"}}{{.Name}}{{end}}{{end}}', db).strip()
            self.assertRegex(volume, r"^[a-f0-9]{64}$")
            return volume

        self.socket_mount = anonymous_volume("/run/mysqld") + ":/var/run/mysqld:ro"
        self.mail_mount = anonymous_volume("/fixture-mail") + ":/var/vmail"

    def sql(self, query):
        return run(*self.cli, input=query).strip()

    def test_dovecot_startup_sync_and_trim(self):
        schema = (ROOT / "data/web/inc/init_db.inc.php").read_text().split('"imapsync" => array(', 1)[1]
        cols = re.findall(r'"(\w+)" => "([^"]+)"', schema.split('"keys" =>', 1)[0])
        self.sql("CREATE TABLE imapsync (" + ", ".join(name + " " + definition for name, definition in cols)
                 + ", PRIMARY KEY (id));" + """
            CREATE TABLE versions(application VARCHAR(50) PRIMARY KEY,version VARCHAR(100));
            INSERT INTO versions VALUES ('db_schema','20112024_1105');
            INSERT INTO imapsync(user1,user2,password1,host1,port1,mins_interval,active,dry)
              VALUES ('src','box@one.test','fixture','127.0.0.1',993,60,1,1);
        """)
        redis = start(self, REDIS, "redis-server", "--bind", "127.0.0.1", "--requirepass", "fixture")

        def boot():
            return image_run(NEW_DOVE, r"""
                mkdir -p /etc/dovecot/auth /etc/sogo /etc/phpfpm /templates /etc/ssl/mail /mail_crypt /var/vmail_index
                cp /src/dovecot.folders.conf /src/global_sieve_* /etc/dovecot/
                cp /src/auth/passwd-verify.lua /etc/dovecot/auth/
                touch /templates/quarantine.tpl /dev/console /etc/dovecot/extra.conf
                openssl req -subj /CN=mail.test -newkey rsa:2048 -nodes -x509 -days 1 \
                  -out /etc/ssl/mail/cert.pem -keyout /etc/ssl/mail/key.pem 2>/dev/null
                openssl genpkey -genparam -algorithm DH -pkeyopt group:ffdhe2048 -out /etc/ssl/mail/dhparams.pem
                # External DNS and spam-rule downloads are unavailable in this namespace.
                printf '#!/bin/sh\nexit 0\n' > /usr/local/bin/dig
                printf '#!/bin/sh\nexit 1\n' > /usr/local/bin/curl
                chmod 755 /usr/local/bin/dig /usr/local/bin/curl
                timeout 90 python3 /opt/legacy-dovecot.py /bin/true
                for spec in /etc/sogo/sieve.creds:999 /etc/sogo/cron.creds:999 /etc/phpfpm/sogo-sso.pass:82 /etc/dovecot/dovecot-master.passwd:401 /etc/dovecot/sogo-sso.conf:401; do
                  test "$(stat -c %u:%g:%a "${spec%:*}")" = "0:${spec#*:}:640"
                done
                test "$(doveconf -h auth_verbose_passwords)" = no
                grep -Fq 'allow_nets=127.0.0.1/32,::1/128,172.22.1.248/32' /etc/dovecot/dovecot-master.passwd
                test "$(wc -l < /etc/dovecot/dovecot-master.passwd)" -eq 1
                doveconf -n >/dev/null
                if grep -q mailbox_group /etc/dovecot/sql/dovecot-dict-sql-userdb.conf; then exit 1; fi
                cmp /expected /usr/local/bin/trim_logs.sh
                gosu vmail /usr/local/bin/trim_logs.sh
                gosu nobody /usr/local/bin/legacy-sync.py
                sql() {
                  MYSQL_PWD=fixture mariadb --skip-ssl --socket=/var/run/mysqld/mysqld.sock -ufixture fixture -BN -e "$1"
                }
                # The real runner scans /proc for "imapsync" followed by whitespace.
                table=imapsync;
                test "$(sql "SELECT exit_status FROM $table WHERE success=0 AND is_running=0")" = EXIT_CONNECTION_FAILURE_HOST1
                sql "UPDATE $table SET host1='192.0.2.25', enc1='SSL', last_run=NULL, custom_params='--maxsize=512'"
                # Only the remote copier is a stub. Exercise the actual runner's claim and completion.
                printf '%s\n' '#!/bin/sh' 'test -z "$DBPASS$REDISPASS" || exit 1' \
                  'case "$*" in *"--ssl1"*SSL_verify_mode=1*"--dry"*"--maxsize=512"*) echo "Exiting with return value 0 (OK)" ;; esac' \
                  > /usr/local/bin/$table
                gosu nobody /usr/local/bin/legacy-sync.py
                gosu nobody /usr/local/bin/legacy-sync.py
            """, "-v", self.socket_mount, "-v", f"{ROOT}/data/conf/dovecot:/src:ro",
                "-v", f"{ROOT}/data/conf/dovecot/dovecot.conf:/opt/mailcow-dovecot.conf:ro",
                "-v", f"{COMPAT}/auth-worker.conf:/etc/dovecot/dovecot.conf:ro",
                "-v", f"{COMPAT}/dovecot.py:/opt/legacy-dovecot.py:ro",
                "-v", f"{ROOT}/data/hooks/dovecot/secure-trim-logs.sh:/hooks/secure-trim-logs.sh:ro",
                "-v", f"{ROOT}/data/Dockerfiles/dovecot/trim_logs.sh:/expected:ro",
                "-e", "REDIS_SLAVEOF_IP=127.0.0.1", "-e", "REDIS_SLAVEOF_PORT=6379", "-e", "REDISPASS=fixture",
                "-e", "DBUSER=fixture", "-e", "DBNAME=fixture", "-e", "DBPASS=fixture", "-e", "MASTER=y",
                "-e", "IPV4_NETWORK=172.22.1", "-e", "LOG_LINES=2", "-e", "MAILCOW_HOSTNAME=mail.test",
                "-e", "DB_VERSION=20112024_1105", "-e", "SKIP_FTS=y", "-e", "ACL_ANYONE=disallow",
                network="container:" + redis)
        self.assertIn("DB schema is 20112024_1105", boot())
        self.assertEqual(self.sql("SELECT is_running,success,exit_status FROM imapsync"), "0\t1\tOK")

    def test_postfix_local_exception(self):
        image_run(NEW_POST, """
            test "$(postmap -q 'fixture@mailcow.local' regexp:/tmp/local.regexp)" = OK
            for addr in 'box@example.test' 'box@mailcow.local.test' 'box@mailcowXlocal' 'a@b@mailcow.local'; do
                status=0
                postmap -q "$addr" regexp:/tmp/local.regexp || status=$?
                test "$status" = 1
            done
        """, "-v", f"{ROOT}/data/conf/postfix/allow_mailcow_local.regexp:/tmp/local.regexp:ro")

    def test_postfix_generated_maps_upgrade_and_rollback(self):
        self.maps(POST, "before")
        self.maps(NEW_POST, "incompatible")
        migration = (COMPAT / "postfix.sql").read_text()
        php = (ROOT / "data/Dockerfiles/phpfpm/docker-entrypoint.sh").read_text()
        event = php[php.index("DROP EVENT IF EXISTS clean_spamalias;"):php.index("DROP EVENT IF EXISTS clean_oauth2;")]

        def check_startup():
            return image_run(NEW_POST, "bash /opt/legacy-postfix.sh /bin/true",
                             "-v", self.socket_mount, "-v", f"{COMPAT}/postfix.sh:/opt/legacy-postfix.sh:ro",
                             "-e", "DBUSER=fixture", "-e", "DBNAME=fixture", "-e", "DBPASS=fixture")

        self.sql("CREATE TABLE versions (application TEXT,version TEXT);"
                 "INSERT INTO versions VALUES ('db_schema','20112024_1105');")
        with self.assertRaisesRegex(AssertionError, "Upgrade the PHP cleanup event first"):
            self.sql(migration)
        self.sql(event)
        with self.assertRaisesRegex(AssertionError, "Unknown column 'permanent'"):
            check_startup()
        self.sql(migration)
        check_startup()
        self.sql("INSERT INTO spamalias VALUES ('keep@one.test','box@one.test',1,1);"
                 "INSERT INTO spamalias (address,validity) VALUES ('expired2@one.test',1);")
        self.sql(event)
        for _ in range(24):
            if self.sql("SELECT COUNT(*) FROM spamalias WHERE address LIKE 'expired%'") == "0":
                break
            time.sleep(.25)
        self.assertEqual(self.sql("SELECT address,permanent FROM spamalias ORDER BY address"),
                         "keep@one.test\t1\nlive@one.test\t0")
        self.maps(NEW_POST, "upgraded")
        self.sql("UPDATE alias SET sender_allowed=0 WHERE address='fixed@one.test'")
        self.sql(migration)
        self.maps(NEW_POST, "restricted")
        rollback = (COMPAT / "postfix-rollback-check.sql").read_text()
        with self.assertRaisesRegex(AssertionError, "Sender restrictions require"):
            self.sql(rollback)
        self.sql("UPDATE alias SET sender_allowed=1")
        with self.assertRaisesRegex(AssertionError, "Permanent aliases require"):
            self.sql(rollback)
        self.sql("UPDATE spamalias SET permanent=0,validity=UNIX_TIMESTAMP()+600 WHERE permanent=1")
        self.sql(rollback)
        self.maps(POST, "legacy")
        self.assertEqual(self.sql("SELECT permanent FROM spamalias WHERE address='keep@one.test'"), "0")
        self.maps(NEW_POST, "upgraded")

    def maps(self, image, mode):
        # Render only the selected map definitions, never the image's full entrypoint.
        image_run(image, r"""
            mkdir -p /opt/postfix/conf
            cd /opt/postfix/conf
            touch main.cf master.cf
            for name in virtual_spamalias_maps virtual_sender_acl virtual_domains_maps \
                        virtual_mailbox_maps transport_maps tls_policy_override_maps; do
              awk -v f="/sql/mysql_$name.cf" 'index($0,f) && /^cat <<EOF/ {body=1;next}
                  body && /^EOF$/ {exit} body' /opt/postfix.sh |
                sed -E 's/[$][{]DB(USER|PASS|NAME)[}]/fixture/g' > "$name"
              grep -q '^query = ' "$name"
            done
            lookup() { postmap -q "$2" "mysql:$PWD/$1"; }
            miss() {
              rc=0
              result=$(lookup "$1" "$2" 2>&1) || rc=$?
              test "$rc" = 1 && test -z "$result" || exit 1
            }
            test "$(lookup virtual_domains_maps one.test)" = one.test
            test "$(lookup virtual_mailbox_maps box@one.test)" = 'maildir:/var/vmail/one.test/box/'
            test "$(lookup transport_maps one.test)" = 'smtp_via_transport_maps:[relay.invalid]'
            test "$(lookup tls_policy_override_maps one.test | xargs)" = encrypt
            if [ "$MODE" = incompatible ]; then
              lookup virtual_spamalias_maps live@one.test 2>&1 | grep -q "Unknown column 'permanent'"
              lookup virtual_sender_acl fixed@one.test 2>&1 | grep -q "Unknown column 'sender_allowed'"
              exit 0
            fi
            test "$(lookup virtual_spamalias_maps live@one.test)" = box@one.test
            miss virtual_spamalias_maps expired@one.test
            if [ "$MODE" = restricted ]; then
              miss virtual_sender_acl fixed@one.test
            else
              test "$(lookup virtual_sender_acl fixed@one.test)" = box@one.test
            fi
            if [ "$MODE" = before ]; then
              miss virtual_spamalias_maps keep@one.test
            else
              test "$(lookup virtual_spamalias_maps keep@one.test)" = box@one.test
            fi
        """, "-v", self.socket_mount, "-e", "MODE=" + mode)

    def test_dovecot_userdb_auth_and_rollback(self):
        def query(image):
            return image_run(image, "grep '^user_query = ' /docker-entrypoint.sh").strip()

        legacy, candidate = query(DOVE), query(NEW_DOVE)
        self.assertIn("mailbox_group_member", candidate)
        rendered = candidate.split(" = ", 1)[1].replace("%u", "box@one.test")
        with self.assertRaisesRegex(AssertionError, "1146.*mailbox_group"):
            self.sql(rendered)
        config = (ROOT / "data/conf/dovecot/dovecot.conf").read_text()
        auth = "\n".join(re.findall(r"^passdb \{\n.*?^\}", config, re.M | re.S))
        self.assertEqual(auth.count("driver = lua"), 2)
        mounts = ["-v", f"{COMPAT}/dovecot.py:/opt/legacy-dovecot.py:ro",
                  "-v", f"{COMPAT}/auth-worker.conf:/usr/local/etc/mailcow-auth-worker.conf:ro",
                  "-v", f"{ROOT}/data/hooks/dovecot/secure-trim-logs.sh:/hooks/secure-trim-logs.sh:ro"]
        adapted = image_run(NEW_DOVE, """
            cd /opt
            python3 -c 'import runpy; runpy.run_path("legacy-dovecot.py")["prepare"]()'
            bash -n /usr/local/bin/legacy-entrypoint.sh
            grep '^user_query = ' /usr/local/bin/legacy-entrypoint.sh
        """, *mounts).strip()
        self.assertEqual(adapted, legacy)
        for step, image in enumerate((DOVE, NEW_DOVE, DOVE)):
            with self.subTest(image=image):
                image_run(image, r"""
                  mkdir -p /etc/dovecot/auth /var/vmail /var/vmail_index /var/volatile
                  chown vmail:vmail /var/vmail /var/vmail_index /var/volatile
                  touch /etc/dovecot/dovecot-master.passwd
                  touch /opt/mailcow-dovecot.conf
                  printf '%s\n' 'driver = mysql' \
                    'connect = host=/var/run/mysqld/mysqld.sock dbname=fixture user=fixture password=fixture' \
                    "$USER_QUERY" > /etc/dovecot/fixture.sql
                  printf '%s\n' 'protocols = imap' 'listen = 127.0.0.1' 'ssl = no' \
                    'log_path = /dev/stderr' 'import_environment = DBUSER DBPASS DBNAME' \
                    '!include_try /usr/local/etc/mailcow-auth-worker.conf' \
                    'auth_master_user_separator = *' 'mail_home = /var/vmail/%d/%n' "$PASSDB" \
                    'userdb {' '  driver = sql' '  args = /etc/dovecot/fixture.sql' '}' \
                    > /etc/dovecot/dovecot.conf
                  dovecot
                  for service in imap smtp; do
                    doveadm auth test -x service="$service" -x rip=127.0.0.1 box@one.test fixture-only |
                      grep -q 'auth succeeded'
                  done
                  doveadm user -f mail box@one.test | grep -q '^maildir:/var/vmail/one.test/box/'
                  python3 - <<'PY'
import imaplib, os
step = int(os.environ["STEP"])
with imaplib.IMAP4("127.0.0.1", timeout=10) as box:
    box.login("box@one.test", "fixture-only")
    if step < 2:
        msg = b"Subject: fixture-%d\r\n\r\nOffline mail.\r\n" % step
        assert box.append("INBOX", None, None, msg)[0] == "OK"
    assert box.select("INBOX", readonly=True)[1] == [str(min(step+1, 2)).encode()]
    for i in range(min(step+1, 2)):
        assert box.search(None, "SUBJECT", "fixture-%d" % i)[1][0]
PY
                  dovecot stop
                """, "-v", self.socket_mount, "-v", self.mail_mount, "-e", f"STEP={step}",
                     *(mounts if image == NEW_DOVE else []),
                     "-v", f"{ROOT}/data/conf/dovecot/auth/passwd-verify.lua:/etc/dovecot/auth/passwd-verify.lua:ro",
                     "-e", "PASSDB=" + auth,
                     "-e", "USER_QUERY=" + legacy.replace("${MAILDIR_SUB}", ""),
                     "-e", "DBUSER=fixture", "-e", "DBNAME=fixture", "-e", "DBPASS=fixture")


@unittest.skipUnless(ENABLED, "Enable disposable December network fixtures")
class ServiceChecks(unittest.TestCase):
    def setUp(self):
        name = start(self, REDIS, "redis-server", "--bind", "127.0.0.1",
                     "--save", "", "--appendonly", "no")
        self.network = "container:" + name
        for _ in range(40):
            try:
                if run("docker", "exec", name, "redis-cli", "PING").strip() == "PONG":
                    break
            except AssertionError:
                pass
            time.sleep(.15)
        else:
            self.fail("Offline Redis did not start")

    def test_nftables_rollback_and_rule_migration(self):
        # Netlink requires a native image, never host networking or privileged mode.
        arch = run("docker", "version", "--format", "{{.Server.Arch}}").strip()
        for image, step in [(NET, "before"), (NEW_NET, "candidate"), (NEW_NET, "compat"),
                            (NEW_NET, "iptables"), (NET, "rollback")]:
            mounts = []
            if step in ("compat", "iptables"):
                for module in ("Regexes", "IPTables"):
                    mounts.extend(["-v", f"{COMPAT}/{module}.py:/app/modules/{module}.py:ro"])
            output = image_run(image, 'python /app/december_netfilter_fixture.py "$STEP"',
                               "-e", "STEP=" + step, "--cap-add=NET_ADMIN", *mounts,
                               "-v", f"{FIXTURES}/december_netfilter_fixture.py:/app/december_netfilter_fixture.py:ro",
                               network=self.network, platform="linux/" + arch)
            self.assertIn(step + " verified", output)

    def test_tls_policy_socketmap(self):
        # A static DNS zone without MTA-STS should leave the Postfix policy unchanged.
        dns = start(self, "--platform=linux/amd64", "--entrypoint", "sh", UNBOUND, "-ec", """
            printf '%s\\n' 'server:' '  interface: 127.0.0.1' '  do-ip6: no' \
              '  local-zone: "test." static' '  local-data: "one.test. 60 IN A 192.0.2.1"' \
              > /tmp/dns.conf
            exec unbound -d -c /tmp/dns.conf
        """, network=self.network)
        policy = start(self, "--platform=linux/amd64", "--entrypoint", "sh", TLS, "-ec", """
            mkdir -p /var/lib/postfix-tlspol
            sed -n '/^server:$/,/^EOF$/p' /opt/postfix-tlspol.sh |
              sed -e '/^EOF$/d' -e 's/127.0.0.11:/127.0.0.1:/' -e 's/log-level:.*/log-level: info/' \
              > /tmp/policy.yaml
            exec /usr/local/bin/postfix-tlspol -config /tmp/policy.yaml
        """, network=self.network)
        try:
            for _ in range(20):
                try:
                    answer = run("docker", "exec", policy, "dig", "@127.0.0.1", "one.test",
                                 "+short", "+time=1", "+tries=1")
                    if answer.strip() == "192.0.2.1":
                        break
                except AssertionError:
                    pass
                time.sleep(.2)
            else:
                self.fail("Local DNS not ready")
            image_run(NEW_POST, r"""
                mkdir -p /opt/postfix/conf
                cd /opt/postfix/conf
                touch main.cf master.cf
                for attempt in 1 2; do
                  rc=0
                  output=$(timeout 12 postmap -q one.test socketmap:inet:127.0.0.1:8642:QUERYwithTLSRPT 2>&1) || rc=$?
                  test "$rc" = 1 && test -z "$output" || { echo "$rc: $output"; exit 1; }
                done
            """, network=self.network)
            image_run(NEW_POST, "sh /smtp-test.sh", "-v",
                      f"{FIXTURES}/december_smtp_fixture.sh:/smtp-test.sh:ro", network=self.network)
        except AssertionError as error:
            self.fail(f"{error}\n{run('docker', 'logs', dns)}\n{run('docker', 'logs', policy)}")

    def test_disabled_acme_rollback(self):
        for image in (ACME, NEW_ACME, ACME):
            output = image_run(image, r"""
                rc=0
                timeout 4 bash /srv/acme.sh 2>&1 || rc=$?
                echo "exit=$rc"
            """, "-e", "SKIP_LETS_ENCRYPT=y", "-e", "MAILCOW_HOSTNAME=mail.example.test",
                "-e", "REDIS_SLAVEOF_IP=127.0.0.1", "-e", "REDIS_SLAVEOF_PORT=6379",
                "-e", "REDISPASS=", network=self.network)
            self.assertIn("SKIP_LETS_ENCRYPT=y", output)
            self.assertNotIn("Waiting for Docker API", output)
            self.assertRegex(output, r"exit=4\b" if image == NEW_ACME else r"exit=(124|143)\b")
