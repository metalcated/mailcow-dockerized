"""No production configuration or certificate volumes are used by these tests."""

import importlib.util
import json
import os
import unittest
from unittest.mock import Mock

from test_december_final import ACME
from test_phpfpm_legacy_update import ROOT, compose, run


spec = importlib.util.spec_from_file_location(
    "legacy_check", ROOT / "helper-scripts/maintenance/check-legacy-services.py")
legacy_check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(legacy_check)


class LegacyServiceChecks(unittest.TestCase):
    def setUp(self):
        self.config = compose((ROOT / "docker-compose.yml").read_text())
        self.env = self.config["services"]["watchdog-mailcow"]["environment"]
        self.config["services"]["dockerapi-mailcow"]["environment"]["REDIS_SLAVEOF_IP"] = ""

    def probe(self, reply="MC_CHANNEL\n1\n"):
        runner = Mock(side_effect=[json.dumps(self.config), "", reply])
        legacy_check.check(runner)
        self.assertIn("PUBSUB NUMSUB MC_CHANNEL", runner.call_args.args[-1])

    def test_logging_and_adapter(self):
        self.probe()
        for key in ("DEV_MODE", "WATCHDOG_VERBOSE"):
            with self.subTest(key=key), unittest.mock.patch.dict(self.env, {key: "y"}):
                with self.assertRaisesRegex(ValueError, "Watchdog"):
                    self.probe()
        self.config["services"]["watchdog-mailcow"]["command"] = ["/bin/bash", "/watchdog.sh"]
        with self.assertRaisesRegex(ValueError, "Watchdog"):
            self.probe()

    def test_subscriber_loss_duplicate_and_recovery(self):
        for reply in ("MC_CHANNEL\n0", "MC_CHANNEL\n2", "other\n1", ""):
            with self.subTest(reply=reply), self.assertRaisesRegex(ValueError, "MC_CHANNEL"):
                self.probe(reply)
        self.probe()
        self.config["services"]["dockerapi-mailcow"]["environment"]["REDIS_SLAVEOF_IP"] = "remote"
        with self.assertRaisesRegex(ValueError, "remote Redis"):
            self.probe()

    @unittest.skipUnless(os.getenv("MAILCOW_TEST_ACME_RUNTIME") == "1", "Offline image required")
    def test_legacy_certificate_lifecycle(self):
        fixture = ROOT / "helper-scripts/tests/acme_legacy_fixture.sh"
        output = run("docker", "run", "--rm", "--network=none", "--pull=never",
                     "--platform", "linux/amd64", "-e", "MAILCOW_ACME_FIXTURE=offline",
                     "--mount", f"type=bind,src={fixture},dst=/fixture.sh,readonly",
                     "--entrypoint", "bash", ACME, "/fixture.sh")
        self.assertIn("passed (offline CA stand-in)", output)
