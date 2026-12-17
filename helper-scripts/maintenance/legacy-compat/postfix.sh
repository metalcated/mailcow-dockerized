#!/bin/bash
# Refuse to serve SMTP if the generated map queries would fail or cleanup lost its policy guard.
set -eu
db() {
  MYSQL_PWD="$DBPASS" mariadb --skip-ssl --socket=/var/run/mysqld/mysqld.sock -u "$DBUSER" -BN "$DBNAME"
}
for attempt in {1..30}; do
  if db <<< 'SELECT 1' >/dev/null 2>&1; then break; fi
  sleep 2
done
ready=$(db <<'SQL'
SELECT COUNT(*) FROM information_schema.EVENTS WHERE EVENT_SCHEMA=DATABASE()
  AND EVENT_NAME='clean_spamalias' AND STATUS='ENABLED'
  AND EVENT_DEFINITION LIKE '%AND permanent = 0%' AND @@global.event_scheduler='ON';
SELECT permanent FROM spamalias LIMIT 0;
SELECT sender_allowed FROM alias LIMIT 0;
SQL
)
if [[ $ready != 1 ]]; then
  echo 'Postfix requires the permanent-aware cleanup event' >&2
  exit 1
fi
exec /docker-entrypoint.sh "$@"
