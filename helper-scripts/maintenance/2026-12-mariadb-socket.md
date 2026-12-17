# MariaDB socket mounts on legacy

Base: `25730028b` (PHP 8.5.14). Backport the six client mount changes
from upstream `9c21ecf94`, preserving the legacy volume name, paths and
label settings. Only MariaDB manages files in the socket directory. A
read-only client mount does **not** restrict SQL writes or replace grants.
No database image, data volume, schema, authentication or mail image change
is involved. Do not use this procedure for an external database.

## Rehearsal

With Python 3, Compose and all seven images cached, run from the checkout:

```sh
PYTHONDONTWRITEBYTECODE=1 MAILCOW_TEST_SOCKET_RUNTIME=1 \
  python3 -m unittest discover -s helper-scripts/tests -p test_mariadb_socket.py
```

Check the entire rendered configuration against the PHP pin. The offline
test uses a disposable MariaDB with no network, no production mounts and
fixture-only data. It exercises each image's SQL client, not its full startup.

## Deployment and rollback

1. Use the [checkout safeguards](2026-12-legacy.md). Confirm backup coverage,
   snapshot, host identity, image IDs, generated settings and rollback revision.
   Save the prior Compose file privately. Compare the fully resolved project
   with production overrides before starting; only the six mount modes may
   change. Confirm the queue is drained and no IMAP sync job is running.
2. Announce the interruptions. Recreate one client at a time with
   `docker compose up -d --no-deps --no-build --pull never "$service"`.
   Verify its image ID, read-only socket mount, socket query and service
   readiness before advancing. Keep MariaDB running. Do not bring up the
   whole project. A plain restart will not replace the mounts.
3. Check ACME's configured mode, PHP-FPM and a nonempty login form. Restart
   Dovecot before SOGo because it refreshes shared sign-in files. Verify
   IMAP, the Redis log-trimming hook, SOGo directory parity and the theme.
   Check Postfix domain and spam alias lookups, SMTP submission and queue.
   Recreate Watchdog last and confirm the monitors recover.
4. Check all seven mount flags, unchanged database start time, schema, events,
   mailbox counts and untouched services. Test a fresh login, SOGo Disconnect,
   Outlook reconnection and mail with attachments in both directions.
5. Stop on failure. After notice, switch back to the verified PHP pin using
   the same checkout safeguards. Recreate only clients that changed, starting
   with the failing one, then verify their original read-write mounts, image
   IDs and service checks. Do not roll back the database or newer mail.
