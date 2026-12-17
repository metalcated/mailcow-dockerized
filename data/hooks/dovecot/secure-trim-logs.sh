#!/bin/bash
# The pinned image does not build from our Dockerfile. Only replace its
# original trim job, never a local customization or a future image's script.
set -eu
target=/usr/local/bin/trim_logs.sh
original=3f6c2505465e350e70d1b71517323b25b9069de5893cab14a99ea58ef3a7e8fc
candidate=17d4199f0a079d79cf55ee886e3f8fe2f1f40ae962ebda2a820ffae15d75738a
[[ -f $target && ! -L $target ]] || exit 0
current=$(sha256sum "$target")
[[ ${current%% *} == "$original" || ${current%% *} == "$candidate" ]] || exit 0

# Stage beside the live file: Ofelia can start a job during this update.
stage=$(mktemp "$target.XXXXXXXX")
install -m 0755 /dev/stdin "$stage" <<'TRIM_LOGS'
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
TRIM_LOGS
bash -n "$stage"
mv -fT "$stage" "$target"
