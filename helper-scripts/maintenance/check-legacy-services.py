#!/usr/bin/env python3
"""Read-only checks for the single-listener, local-Redis legacy deployment."""

import json
import subprocess
import sys


def compose(*args):
    return subprocess.check_output(["docker", "compose", *args], text=True, timeout=20)


def check(run=compose):
    services = json.loads(run("config", "--format", "json"))["services"]
    watchdog = services["watchdog-mailcow"]
    env = watchdog["environment"]
    if (env.get("DEV_MODE") != "n" or
            env.get("WATCHDOG_VERBOSE", "").lower() not in ("n", "no") or
            watchdog.get("command") != ["/bin/bash", "/watchdog-legacy-entrypoint.sh"]):
        raise ValueError("Unexpected Watchdog logging or startup configuration")
    if services["dockerapi-mailcow"]["environment"].get("REDIS_SLAVEOF_IP"):
        raise ValueError("Check the Docker API subscription on its configured remote Redis")
    run("exec", "-T", "watchdog-mailcow", "sh", "-ec",
        'test "$DEV_MODE" = n; case "$WATCHDOG_VERBOSE" in n|no) ;; *) exit 1 ;; esac')
    reply = run("exec", "-T", "redis-mailcow", "sh", "-ec",
                'REDISCLI_AUTH="$REDISPASS" redis-cli -e --raw PUBSUB NUMSUB MC_CHANNEL')
    if reply.splitlines() != ["MC_CHANNEL", "1"]:
        raise ValueError("Expected exactly one MC_CHANNEL subscriber")


if __name__ == "__main__":
    try:
        check()
    except (ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
        sys.exit(f"Legacy service check failed: {error}")
    print("Watchdog defaults verified; one MC_CHANNEL subscriber")
