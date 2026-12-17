"""Exercise the legacy Rspamd HTTP exporter with MAILCOW_TEST_QUARANTINE_RUNTIME=1."""
import json
import os
import time
import unittest
import uuid

from test_phpfpm_legacy_update import IMAGE as PHP, ROOT, run
from test_redis_legacy_update import IMAGE as REDIS


SCHEMA = """
CREATE TABLE alias (address varchar(255), goto text, active int);
CREATE TABLE mailbox (username varchar(255), active int);
CREATE TABLE quarantine (
  id int AUTO_INCREMENT PRIMARY KEY, qid text, subject text, score int, sender text,
  rcpt text, symbols text, user text, ip text, msg text, action text, fuzzy_hashes text
);
INSERT INTO mailbox VALUES ('a@one.test',1),('b@two.test',1);
INSERT INTO alias VALUES ('a@one.test','a@one.test',1),('b@two.test','b@two.test',1),
  ('alias@one.test','a@one.test',1);
"""

POST = r"""
$headers = [
  'X-Rspamd-Qid: ' . $argv[1], 'X-Rspamd-Rcpt: ' . $argv[2],
  'X-Rspamd-Fuzzy: unknown', 'X-Rspamd-Score: 12', 'X-Rspamd-Subject: fixture',
  'X-Rspamd-From: sender@example.test', 'X-Rspamd-Ip: 192.0.2.5',
  'X-Rspamd-User: fixture', 'X-Rspamd-Action: reject', 'X-Rspamd-Symbols: TEST',
  'Content-Type: message/rfc822'
];
$client = curl_init('http://127.0.0.1:9081/pipe.php');
curl_setopt_array($client, [CURLOPT_HTTPHEADER => $headers, CURLOPT_RETURNTRANSFER => true,
  CURLOPT_POSTFIELDS => "Subject: fixture\r\n\r\nTest body", CURLOPT_TIMEOUT => 5]);
if (curl_exec($client) === false) throw new RuntimeException(curl_error($client));
echo curl_getinfo($client, CURLINFO_HTTP_CODE);
"""


@unittest.skipUnless(os.getenv("MAILCOW_TEST_QUARANTINE_RUNTIME") == "1", "offline Docker test")
class QuarantineExporterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        prefix = "quarantine-pipe-" + uuid.uuid4().hex
        cls.db, cls.redis, cls.php = (prefix + suffix for suffix in ("-db", "-redis", "-php"))
        run("docker", "network", "create", "--internal", prefix)
        cls.addClassCleanup(run, "docker", "network", "rm", prefix)

        def start(name, *args):
            run("docker", "run", "--rm", "--pull=never", "-d", "--name", name, *args)
            cls.addClassCleanup(run, "docker", "stop", name)

        start(cls.db, "--network=none", "--tmpfs", "/var/lib/mysql", "-v", "/run/mysqld",
              "-e", "MARIADB_ALLOW_EMPTY_ROOT_PASSWORD=1", "-e", "MARIADB_DATABASE=fixture",
              "mariadb:10.11", "--skip-networking")
        start(cls.redis, "--network", prefix, "--network-alias", "redis-mailcow", "--tmpfs", "/data",
              "-e", "REDISCLI_AUTH=fixture", REDIS, "redis-server", "--requirepass", "fixture")
        start(cls.php, "--network", prefix, "--volumes-from", cls.db + ":ro",
              "-v", f"{ROOT}/data/conf/rspamd/meta_exporter:/meta_exporter:ro",
              "-v", f"{ROOT}/data/web/inc/vars.inc.php:/web/inc/vars.inc.php:ro",
              "-e", "DBUSER=root", "-e", "DBNAME=fixture", "-e", "DBPASS=", "-e", "REDISPASS=fixture",
              "--entrypoint", "php", PHP, "-S", "127.0.0.1:9081", "-t", "/meta_exporter")
        deadline = time.monotonic() + 45
        while True:
            try:
                cls.sql("SELECT 1")
                break
            except AssertionError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(1)
        cls.sql(SCHEMA)
        cls.cli("HSET", "DOMAIN_MAP", "one.test", "1", "two.test", "1")

    @classmethod
    def cli(cls, *args):
        return run("docker", "exec", cls.redis, "redis-cli", "-e", *args)

    @classmethod
    def sql(cls, query):
        return run("docker", "exec", "-i", cls.db, "mariadb", "-uroot", "-N", "fixture",
                   input=query).splitlines()

    def setUp(self):
        self.sql("TRUNCATE TABLE quarantine")
        self.cli("MSET", "Q_MAX_SIZE", "1", "Q_RETENTION_SIZE", "2", "Q_EXCLUDE_DOMAINS", "[]")

    def post(self, qid, *recipients, status="200"):
        self.assertEqual(run("docker", "exec", self.php, "php", "-r", POST, "--",
                             qid, json.dumps(recipients)), status)

    def test_missing_key_then_valid_exclusion_and_retry(self):
        self.cli("DEL", "Q_EXCLUDE_DOMAINS")
        self.post("first", "a+tag@one.test", "alias@one.test", "other@external.test")
        self.cli("SET", "Q_EXCLUDE_DOMAINS", '["one.test"]')
        self.post("second", "a@one.test", "b@two.test")
        self.cli("SET", "Q_EXCLUDE_DOMAINS", "[]")
        self.post("third", "a@one.test")
        self.assertEqual(self.sql("SELECT qid, rcpt FROM quarantine ORDER BY id"),
                         ["first\ta@one.test", "second\tb@two.test", "third\ta@one.test"])

    def test_invalid_values_and_per_mailbox_retention(self):
        self.post("keep", "b@two.test")
        for index, value in enumerate(("", "{", "null", "false", "1", '"string"')):
            with self.subTest(value=value):
                self.cli("SET", "Q_EXCLUDE_DOMAINS", value)
                self.post(f"test{index}", "a@one.test")
                self.assertEqual(self.sql("SELECT qid FROM quarantine ORDER BY id DESC LIMIT 1"),
                                 [f"test{index}"])
        self.assertEqual(self.sql("SELECT rcpt FROM quarantine ORDER BY id"),
                         ["b@two.test", "a@one.test", "a@one.test"])

    def test_size_limit_still_prevents_storage(self):
        self.cli("SET", "Q_MAX_SIZE", "0")
        self.post("large", "a@one.test", status="505")
        self.assertEqual(self.sql("SELECT COUNT(*) FROM quarantine"), ["0"])
