#!/usr/bin/env python3
"""Refresh the ignored legacy UI stamp after a reviewed checkout or rollback."""

import argparse
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="write the stamp (default: preview)")
    args = parser.parse_args()
    path = Path("data/web/inc/app_info.inc.php")
    if git("rev-parse", "--show-prefix") or path.is_symlink() or not path.is_file():
        raise SystemExit("Run from the checkout root with existing, regular app_info.inc.php")
    git("check-ignore", "-q", "--", str(path))
    commit, date = git("log", "-1", "--format=%H%n%ci", "HEAD").splitlines()
    short = commit[:9]
    if not re.fullmatch(r"[0-9a-f]{40}", commit) or git("rev-parse", short) != commit:
        raise SystemExit("Cannot identify this build unambiguously")
    if not re.fullmatch(r"[\d :+-]{25}", date):
        raise SystemExit("Unexpected Git date")
    info = path.stat()
    original = path.read_text()
    if not re.search(r'(?m)^\s*\$MAILCOW_BRANCH\s*=\s*"legacy";\s*$', original):
        raise SystemExit("Not a legacy stamp")
    result = original
    for key, value in {
        "VERSION": short, "COMMIT": commit, "COMMIT_DATE": date,
        "URL": "https://github.com/metalcated/mailcow-dockerized",
    }.items():
        pattern = rf'(?m)^([ \t]*\$MAILCOW_GIT_{key}\s*=\s*)"[^"\n]*";[ \t]*$'
        result, count = re.subn(pattern, rf'\g<1>"{value}";', result)
        if count != 1:
            raise SystemExit(f"Expected exactly one {key} entry")
    print(f"Legacy: {short}  Build: {date}")
    if original == result:
        print("Already current")
    elif not args.apply:
        print("Preview only; use --apply to refresh")
    else:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            tmp.write(result.encode())
            tmp.flush()
            os.fchown(tmp.fileno(), info.st_uid, info.st_gid)
            os.fchmod(tmp.fileno(), stat.S_IMODE(info.st_mode))
        if git("rev-parse", "HEAD") != commit or path.read_text() != original:
            raise SystemExit("Checkout or generated stamp changed during refresh")
        os.replace(tmp.name, path)
        print("Updated generated stamp")


if __name__ == "__main__":
    main()
