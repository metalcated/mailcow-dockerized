"""Check the legacy MariaDB socket without using live volumes or credentials."""

import os
import time
import unittest
import uuid

from test_phpfpm_legacy_update import ROOT, compose, run


CLIENTS = {"php-fpm-mailcow", "sogo-mailcow", "dovecot-mailcow",
           "postfix-mailcow", "acme-mailcow", "watchdog-mailcow"}
OWNER = "mysql-mailcow"
VOLUME = "mysql-socket-vol-1"


class SocketTests(unittest.TestCase):
    def test_only_six_client_mounts_change(self):
        before = compose(run("git", "show", "25730028b:docker-compose.yml"))
        after = compose(run("git", "show", "3f683023e:docker-compose.yml"))
        clients = set()
        for name, service in before["services"].items():
            for mount in service.get("volumes", []):
                if mount.get("source") != VOLUME:
                    continue
                self.assertEqual(mount["type"], "volume")
                self.assertEqual(mount["target"].rstrip("/"), "/var/run/mysqld")
                self.assertFalse(mount.get("read_only"))
                if name != OWNER:
                    clients.add(name)
                    mount["read_only"] = True
        self.assertEqual(clients, CLIENTS)
        self.assertEqual(sum(m.get("source") == VOLUME
                             for m in before["services"][OWNER]["volumes"]), 1)
        self.assertEqual(after, before)
        current = compose((ROOT / "docker-compose.yml").read_text())
        def sockets(config):
            return {name: mount for name, service in config["services"].items()
                    for mount in service.get("volumes", []) if mount.get("source") == VOLUME}
        self.assertEqual(sockets(current), sockets(after))

    @unittest.skipUnless(os.getenv("MAILCOW_TEST_SOCKET_RUNTIME") == "1",
                         "Requires all seven images cached locally")
    def test_clients_can_use_sql_but_not_write_socket_directory(self):
        services = compose((ROOT / "docker-compose.yml").read_text())["services"]
        db = "socket-fixture-" + uuid.uuid4().hex
        run("docker", "run", "--rm", "-d", "--pull=never", "--name", db,
            "--network=none", "--memory=512m", "--tmpfs", "/var/lib/mysql", "-v", "/run/mysqld",
            "-e", "MARIADB_ROOT_PASSWORD=local-only", "-e", "MARIADB_DATABASE=fixture",
            "-e", "MARIADB_USER=fixture", "-e", "MARIADB_PASSWORD=fixture",
            services[OWNER]["image"], "--skip-networking", "--innodb-buffer-pool-size=32M")
        self.addCleanup(run, "docker", "stop", db)
        for _ in range(45):
            try:
                # Wait for PID 1 to replace the temporary initialization server.
                run("docker", "exec", db, "sh", "-ec",
                    'test "$(cat /proc/1/comm)" = mariadbd; '
                    'exec mariadb --protocol=socket -ufixture -pfixture fixture -e "SELECT 1"')
                break
            except AssertionError:
                time.sleep(1)
        else:
            self.fail("Disposable MariaDB not ready")

        socket_volume = run("docker", "inspect", "--format",
                            '{{range .Mounts}}{{if eq .Destination "/run/mysqld"}}'
                            '{{.Name}}{{end}}{{end}}', db).strip()
        self.assertRegex(socket_volume, r"^[0-9a-f]{64}$")
        for name in sorted(CLIENTS):
            with self.subTest(service=name):
                service = services[name]
                mount = next(m for m in service["volumes"] if m.get("source") == VOLUME)
                self.assertTrue(mount.get("read_only"))
                result = run("docker", "run", "--rm", "--pull=never", "--network=none",
                             "--read-only", "--memory=96m", "--tmpfs", "/tmp", "--entrypoint", "sh",
                             "--mount", f"type=volume,src={socket_volume},dst={mount['target']},readonly",
                             service["image"], "-ec", """
                    dir=/var/run/mysqld
                    test -S "$dir/mysqld.sock"
                    if touch "$dir/should-not-write" 2>/dev/null; then exit 1; fi
                    mariadb --skip-ssl --protocol=socket --socket="$dir/mysqld.sock" \
                      -ufixture -pfixture -BN fixture -e '
                      CREATE TEMPORARY TABLE probe (val INT);
                      INSERT INTO probe VALUES (42);
                      SELECT val FROM probe;'
                """)
                self.assertEqual(result.strip(), "42")
