"""Run only via test_december_final in a disposable, offline network namespace."""

import ast
import json
import re
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import redis
from modules.NFTables import NFTables


def nft(*args):
    return subprocess.check_output(["nft", *args], text=True)


def legacy_rules():
    rules = {}
    for node in ast.walk(ast.parse(Path("/app/main.py").read_text())):
        if not isinstance(node, ast.Assign):
            continue
        target = node.targets[0]
        if (isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name)
                and target.value.id == "f2bregex" and isinstance(node.value, ast.Constant)):
            rules[str(ast.literal_eval(target.slice))] = node.value.value
    assert len(rules) == 9
    return rules


def main(mode):
    # Docker Desktop can create down, unnumbered tunnel devices even with network=none.
    up = {p.parent.name for p in Path("/sys/class/net").glob("*/flags")
          if int(p.read_text(), 16) & 1}
    if up != {"lo"} or any(subprocess.check_output(["ip", family, "route", "list"]).strip()
                          for family in ("-4", "-6")):
        raise RuntimeError("Not an isolated test namespace")
    r = redis.Redis(host="127.0.0.1", decode_responses=True)
    if mode == "before":
        assert not nft("list", "tables").strip()
        for family in ("ip", "ip6"):
            nft("add", "table", family, "filter")
            for hook in ("input", "forward"):
                nft("add", "chain", family, "filter", hook.upper(),
                    "{ type filter hook " + hook + " priority 0; policy accept; }")
            nft("add", "rule", family, "filter", "INPUT", "counter", "comment", '"fixture"')
        r.set("F2B_REGEX", json.dumps(legacy_rules()))
        r.set("before", r.get("F2B_REGEX"))

    logger = Mock()
    tables = NFTables("MAILCOW", logger)
    ports = [3306, 6379, 8983, 12345]
    if mode in ("before", "rollback"):
        if mode == "rollback":
            assert json.loads(r.get("F2B_REGEX")) == legacy_rules()
        tables.initChainIPv4()
        tables.initChainIPv6()
        tables.create_mailcow_isolation_rule("br-mailcow", ports, "")
    else:
        from modules.Netfilter import Netfilter
        from modules.IPTables import IPTables
        for method in ("ensure_chains", "ban", "unban"):
            assert hasattr(IPTables, method)
        if mode == "iptables":
            tables = IPTables("MAILCOW", logger)
            # iptables in this image is the nft frontend; python-iptables uses legacy tables.
            import iptc
            table = iptc.Table(iptc.Table.FILTER)
            table.create_chain("MAILCOW")
            old = iptc.Rule()
            old.protocol = "tcp"
            old.create_target("DROP")
            old.create_match("tcp").dport = "6379"
            iptc.Chain(table, "MAILCOW").insert_rule(old)
            # A legacy multiport entry can fail on decode. No reads before flush.
            from unittest.mock import patch
            read = iptc.Chain.rules.fget
            def checked_read(chain):
                entries = read(chain)
                if chain.name == "MAILCOW" and entries:
                    raise iptc.errors.XTablesError("multiport dports")
                return entries
            with patch.object(iptc.Chain, "rules", property(checked_read)):
                tables.clearIPv4Table()
            assert not table.is_chain("MAILCOW"), logger.mock_calls
            tables.initChainIPv4()
            for _ in range(2):
                assert tables.create_mailcow_isolation_rule("br-mailcow", ports, "192.0.2.7"), logger.mock_calls
            lines = iptc.Chain(table, "MAILCOW").rules
            for port in ports:
                matches = [s.target.name for s in lines if s.matches[0].dport == str(port)]
                assert matches == ["ACCEPT", "DROP"], matches
            assert not tables.ban(["192.0.2.12/32"])
            assert tables.unban(["192.0.2.12/32"])
            tables.clearIPv4Table()
            assert not table.is_chain("MAILCOW")
            print(mode, "verified")
            return
        nf = Netfilter(r, tables, logger, {})
        nf.setup()
        # The migration assumes a PHP auth event, unlike the legacy SQL path.
        legacy = json.loads(r.get("before"))
        line = "warning: client[192.0.2.12]: SASL LOGIN authentication failed: fixture"
        assert re.search(legacy["3"], line)
        if mode == "candidate":
            assert not nf.regexes.match(line)
            assert nf.regexes.match("MAILCOWAUTH: Login failed for user fixture with service imap from IP 192.0.2.12")
            assert r.get("before") != r.get("F2B_REGEX")
            r.set("F2B_REGEX", r.get("before"))
        else:
            assert r.get("before") == r.get("F2B_REGEX")
            assert nf.regexes.match(line) == ("3", "192.0.2.12")
            assert not nf.regexes.match(line + " Connection lost to authentication server")
            assert nf.regexes.match("auth: static(user,192.0.2.12,<abc>): Password mismatch")[1] == "192.0.2.12"
            patterns = nf.regexes.FORMER_DEFAULTS
            rules = {str(i): next(k for k, v in patterns.items() if v == i) for i in (1, 2, 3, 6, 9, 10, 11)}
            rules["42"] = "^custom: ([0-9.]+)$"
            raw = json.dumps(rules)
            r.set("F2B_REGEX", raw)
            nf.regexes.refresh(r)
            assert nf.regexes.match("custom: 192.0.2.1")[0] == "42"
            for key, action in [("9", "Disconnected: Connection closed (auth failed, 1 attempts in 0 secs)"),
                                ("10", "Aborted login (auth failed, 1 attempts in 0 secs)"),
                                ("10", "Aborted login (auth failed 1 attempts in 0 secs)"),
                                ("11", "Aborted login (tried to use disallowed plaintext auth)")]:
                text = f"imap-login: {action}: user=<fixture>, method=PLAIN, rip=2001:db8::1, lip=::1"
                assert nf.regexes.match(text) == (key, "2001:db8::1")
                assert not nf.regexes.match("other: " + text)
            assert not nf.regexes.match("imap-login: Disconnected: Logged out (no auth attempts): user=<>, rip=::1, lip=::1")
            assert r.get("F2B_REGEX") == raw
            r.set("F2B_REGEX", r.get("before"))
            nf.regexes.refresh(r)

        now = [1000]
        nf.bans.clock = lambda: now[0]
        r.hset("F2B_ACTIVE_BANS", mapping={"192.0.2.12/32": 1100, "2001:db8::5/128": 1100})
        nf.bans.restore()
        for addr in ("192.0.2.12", "2001:db8::5"):
            assert addr in nft("list", "ruleset")
        tables.clearIPv4Table()
        nf.check_chains()
        assert "192.0.2.12" in nft("list", "ruleset")
        now[0] = 1101
        nf.bans.purge()
        assert not r.hlen("F2B_ACTIVE_BANS")
        assert not any(a in nft("list", "ruleset") for a in ("192.0.2.12", "2001:db8::5"))
        nf.isolate()
        assert nft("list", "chain", "ip", "filter", "MAILCOW").count("mailcow isolation") == 4

    rules = nft("list", "chain", "ip", "filter", "MAILCOW")
    assert all(str(port) in rules for port in ports), rules
    assert "br-mailcow" in rules and "drop" in rules
    for family in ("ip", "ip6"):
        for hook in ("INPUT", "FORWARD"):
            assert nft("list", "chain", family, "filter", hook).count("jump MAILCOW") == 1
    tables.clearIPv4Table()
    tables.clearIPv6Table()
    after = nft("list", "ruleset")
    assert after.count("fixture") == 2 and "MAILCOW" not in after, after
    print(mode, "verified")


if __name__ == "__main__":
    main(sys.argv[1])
