#!/bin/bash
# Ofelia's docker exec and gosu preserve the container environment.
host=redis
port=6379
if [[ -n ${REDIS_SLAVEOF_IP} ]]; then
  host=$REDIS_SLAVEOF_IP
  port=$REDIS_SLAVEOF_PORT
fi
for key in ACME_LOG POSTFIX_MAILLOG DOVECOT_MAILLOG SOGO_LOG NETFILTER_LOG \
           AUTODISCOVER_LOG API_LOG RL_LOG WATCHDOG_LOG CRON_LOG; do
  REDISCLI_AUTH="$REDISPASS" redis-cli -e -h "$host" -p "$port" LTRIM "$key" 0 "$LOG_LINES" >/dev/null 2>&1 ||
    printf 'Redis LTRIM %s failed (exit %d)\n' "$key" "$?" >&2
done
