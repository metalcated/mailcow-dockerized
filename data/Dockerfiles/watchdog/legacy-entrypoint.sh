#!/usr/bin/env bash
set -euo pipefail

# Watchdog 2.13 always registers a worker for a service absent from this stack.
# Keep the image script intact; both adjustments apply only to the tmpfs copy.
expected=a1e661e550305e98d90a30121a169c17f000321eca23987bf954a58dc672ebb3
if ! echo "$expected  /watchdog.sh" | sha256sum -c - >/dev/null; then
  echo 'Unsupported Watchdog script; check the image and legacy adapter.' >&2
  exit 1
fi

worker=$(cat <<'WORKER'
(
while true; do
  if ! postfix-tlspol_checks; then
    log_msg "Postfix TLS Policy hit error limit"
    echo postfix-tlspol-mailcow > /tmp/com_pipe
  fi
done
) &
PID=$!
echo "Spawned postfix-tlspol_checks with PID ${PID}"
BACKGROUND_TASKS+=(${PID})
WORKER
)
source_script=$(</watchdog.sh)
adapted=${source_script/"$worker"/}
if [[ $adapted == "$source_script" || $adapted == *"$worker"* ]]; then
  echo 'Expected exactly one postfix-tlspol worker registration.' >&2
  exit 1
fi

# Only hosted domains use internal Postfix. Keep external alerts independent
# of Postfix, and fall back to direct MX if the domain map is unavailable.
direct=$(cat <<'DIRECT'
      RCPT_DOMAIN=
      RCPT_MX=
      RCPT_DOMAIN=$(echo ${rcpt} | awk -F @ {'print $NF'})
      CHECK_FOR_VALID_MX=$(dig +short ${RCPT_DOMAIN} mx)
      if [[ -z ${CHECK_FOR_VALID_MX} ]]; then
        log_msg "Cannot determine MX for ${rcpt}, skipping email notification..."
        return 1
      fi
      [ -f "/tmp/${1}" ] && BODY="/tmp/${1}"
      timeout 10s ./smtp-cli --missing-modules-ok \
DIRECT
)
route=$(cat <<'ROUTE'
      local -a smtp_route=()
      local domain=${rcpt##*@}
      if [[ ${WATCHDOG_NOTIFY_LOCAL_POSTFIX:-n} == y ]] &&
         [[ $(REDISCLI_AUTH="$REDISPASS" timeout 2s redis-cli --raw \
              -h "${REDIS_SLAVEOF_IP:-redis}" -p "${REDIS_SLAVEOF_PORT:-6379}" \
              HGET DOMAIN_MAP "${domain,,}") == 1 ]]; then
        smtp_route=(--server=postfix-mailcow:25)
      elif [[ -z $(dig +short "$domain" mx) ]]; then
        log_msg "Cannot determine MX for ${rcpt}, skipping email notification..."
        continue
      fi
      [ -f "/tmp/${1}" ] && BODY="/tmp/${1}"
      timeout 10s ./smtp-cli --missing-modules-ok "${smtp_route[@]}" \
ROUTE
)
if [[ $adapted != *"$direct"* || ${adapted#*"$direct"} == *"$direct"* ]]; then
  echo 'Expected exactly one Watchdog notification route.' >&2
  exit 1
fi
adapted=${adapted/"$direct"/"$route"}

script=$(mktemp /tmp/watchdog-legacy.XXXXXX)
printf '%s\n\n' "$adapted" > "$script"
chmod 700 "$script"
bash -n "$script"
case "${1:-run}" in
  --check) echo 'Watchdog adapter verified without starting workers.' ;;
  --print) cat "$script" ;;
  run) export DEV_MODE=n; exec bash "$script" ;;
  *) echo 'Expected run, --check, or --print.' >&2; exit 2 ;;
esac
