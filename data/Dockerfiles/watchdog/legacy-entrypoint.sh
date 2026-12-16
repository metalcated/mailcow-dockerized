#!/usr/bin/env bash
set -euo pipefail

# Watchdog 2.13 always registers a worker for a service absent from this stack.
# Keep the image script intact and omit only that registration in the tmpfs copy.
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
