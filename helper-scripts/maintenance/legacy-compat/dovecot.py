"""Dovecot 2.3.21.1-6 adapter. Only generate files in the container layer."""

from hashlib import sha256
import os
from pathlib import Path
import sys
import tempfile


def pinned(path, expected):
    source = Path(path).read_bytes()
    if sha256(source).hexdigest() != expected:
        raise SystemExit(f"Unexpected {path}; review the image before starting")
    return source.decode()


def install(path, body):
    with tempfile.NamedTemporaryFile(dir=Path(path).parent, delete=False) as tmp:
        tmp.write(body.encode())
        tmp.flush()
        os.fchmod(tmp.fileno(), 0o755)
    os.replace(tmp.name, path)


def prepare():
    entry = pinned("/docker-entrypoint.sh", "98685fbfda833394f150a645f6bf93ae079010d58074e6f2825ba6972df629ab")
    runner = pinned("/usr/local/bin/imapsync_runner.py", "80d696a7d85538c1a978ad1de51e8cc35baeb47ab5aa56c0f6997863b144051c")
    # Keep the candidate's quota, paths and active states. The legacy DB has no ACL groups.
    start = entry.index(", (SELECT GROUP_CONCAT(CONCAT('mcg_'")
    entry = entry[:start] + entry[entry.index(" FROM mailbox WHERE", start):]
    entry = entry.replace(' -a ${REDISPASS} --no-auth-warning', '')
    entry = entry.replace('${REDIS_CMDLINE} ', 'REDISCLI_AUTH="$REDISPASS" ${REDIS_CMDLINE} ')

    # The legacy UI stores the remote server and auth method on the job.
    # Retain the Python worker's lock, atomic claim, parameter filter and result handling.
    start = runner.index("i.source_id,")
    end = runner.index("        AND i.is_running", start)
    runner = runner[:start] + """i.host1, i.port1, i.enc1,
  1 AS verify_cert, i.authmech1 AS auth_type
    FROM imapsync i
      WHERE i.active = 1
""" + runner[end:]
    runner = runner.replace("i.prio DESC, ", "")
    start = runner.index("  settings = ", runner.index("def read_settings():"))
    runner = runner[:start] + "  return 1, 0\n\n" + runner[runner.index("# Build temp files", start):]
    # Legacy options use --option or --option=value. Do not silently ignore malformed options.
    start = runner.index("  try:\n    pairs = json.loads")
    end = runner.index("  for p in pairs", start)
    runner = runner[:start] + r"""  import shlex
  pairs = []
  for arg in shlex.split(j['custom_params'] or ''):
    opt, _, value = arg.partition('=')
    if not re.fullmatch(r'--[a-z0-9]+', opt) or opt[2:] in blocked_params:
      raise ValueError('Unsupported legacy sync option')
    pairs.append({'o': opt[2:], 'v': value})
""" + runner[end:]
    compile(runner, "legacy-sync.py", "exec")
    install("/usr/local/bin/legacy-sync.py", runner)
    install("/usr/local/bin/legacy-entrypoint.sh", entry)


if __name__ == "__main__":
    if os.environ.get("DB_VERSION") != "20112024_1105":
        raise SystemExit("Expected the legacy DB version")
    if not Path("/var/run/mysqld/mysqld.sock").is_socket():
        raise SystemExit("Local MariaDB socket required")
    prepare()
    os.execv("/usr/local/bin/legacy-entrypoint.sh", ["legacy-entrypoint.sh", *sys.argv[1:]])
