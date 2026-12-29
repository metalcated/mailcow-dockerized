#!/usr/bin/env bash
set -euo pipefail

# The supported images register a worker for a service absent from this stack.
# Keep the image script intact; both adjustments apply only to the tmpfs copy.
digest=$(sha256sum /watchdog.sh)
case ${digest%% *} in
  a1e661e550305e98d90a30121a169c17f000321eca23987bf954a58dc672ebb3) ;; # 2.13 rollback
  76cafcc5ca40ce11a14f2a77715294290510a00d399c775ea413892d94609610) ;; # 2.14
  008fbb2e0f3c4f16787b886456e855e3eaef809efca9bb458ce88ff2c5a5dc89) ;; # 2.15
  *) echo 'Unsupported Watchdog script; check the image and legacy adapter.' >&2; exit 1 ;;
esac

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
# Leave each version's body handling between MX lookup and SMTP intact.
direct=$(sed -n '/^      RCPT_DOMAIN=$/,/^      fi$/p' /watchdog.sh)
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
ROUTE
)
if [[ -z $direct || $adapted != *"$direct"* || ${adapted#*"$direct"} == *"$direct"* ]]; then
  echo 'Expected exactly one Watchdog notification route.' >&2
  exit 1
fi
adapted=${adapted/"$direct"/"$route"}
smtp='timeout 10s ./smtp-cli --missing-modules-ok'
if [[ $adapted != *"$smtp"* || ${adapted#*"$smtp"} == *"$smtp"* ]]; then
  echo 'Expected exactly one Watchdog SMTP command.' >&2
  exit 1
fi
routed_smtp="$smtp "'"${smtp_route[@]}"'
adapted=${adapted/"$smtp"/"$routed_smtp"}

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
