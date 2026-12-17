"""Docker API image contract checks with no host Docker socket."""

import os
import unittest
from test_phpfpm_legacy_update import ROOT, compose, run

BASELINE = "cb14bf54"
BUNDLE_IMAGE = "ghcr.io/mailcow/dockerapi:2.17@sha256:8dde2c7c365b37260e93e4e150428245ab6f20d36519abb5ba362b20b268a9cd"
IMAGE = "ghcr.io/mailcow/dockerapi:2.16@sha256:215ca0366a23b326f55d73bc3c25e1cbb7a57de2983146c7f36d19d6efbf4a53"
OLD_IMAGE = "ghcr.io/mailcow/dockerapi:2.12@sha256:90d6f26eb3fb8a47696d8719b71e9159849d5b49e4ce3e48967f2dfb5a8df55a"
OCTOBER_ROLLBACK = "ghcr.io/mailcow/dockerapi:2.11"


class DockerApiScopeTests(unittest.TestCase):
    def test_only_dockerapi_image_and_override(self):
        source = run("git", "show", "ef6bb1c2:docker-compose.yml")
        before = compose(run("git", "show", BASELINE + ":docker-compose.yml"))
        before["services"]["dockerapi-mailcow"]["image"] = OLD_IMAGE
        after = compose(source)
        self.assertEqual(before, after)
        self.assertNotIn("ports", after["services"]["dockerapi-mailcow"])
        self.assertEqual(compose(source, dockerapi_image=OCTOBER_ROLLBACK)["services"]["dockerapi-mailcow"]["image"], OCTOBER_ROLLBACK)
        run("bash", "-n", "helper-scripts/maintenance/2026-10-dockerapi.sh")

    def test_december_image_only_rollback_and_retry(self):
        before = compose(run("git", "show", "c6cdabdb:docker-compose.yml"))
        source = run("git", "show", "9a5490a4:docker-compose.yml")
        service = before["services"]["dockerapi-mailcow"]
        self.assertEqual(service["image"], OLD_IMAGE)
        self.assertNotIn("ports", service)
        self.assertTrue(service["volumes"][0]["read_only"])
        self.assertEqual(compose(source, dockerapi_image=OLD_IMAGE), before)
        service["image"] = IMAGE
        self.assertEqual(compose(source), before)
        self.assertEqual(compose(source, dockerapi_image=""), before)

    def test_bundle_2_api_and_rollback(self):
        source = (ROOT / "docker-compose.yml").read_text()
        key = "dockerapi-mailcow"
        service = compose(run("git", "show", "529e9a298:docker-compose.yml"))["services"][key]
        self.assertEqual(service["image"], IMAGE)
        self.assertEqual(compose(source, dockerapi_image=IMAGE)["services"][key], service)
        service["image"] = BUNDLE_IMAGE
        self.assertEqual(compose(source)["services"][key], service)
        self.assertEqual(compose(source, dockerapi_image="")["services"][key], service)

    @unittest.skipUnless(os.getenv("MAILCOW_TEST_DOCKERAPI_RUNTIME") == "1", "Enable offline API fixtures")
    def test_old_new_api_with_stubbed_clients(self):
        for version, image in (("2.12", OLD_IMAGE), ("2.16", IMAGE), ("2.17", BUNDLE_IMAGE)):
            with self.subTest(image=image):
                report = run("docker", "run", "--rm", "--pull=never", "--network=none",
                             "--mount", "type=bind,src={},dst=/fixture.py,readonly".format(ROOT / "helper-scripts/tests/dockerapi_fixture.py"),
                             "--entrypoint", "python", image, "/fixture.py", version)
                self.assertIn("fixtures passed", report)


if __name__ == "__main__":
    unittest.main(verbosity=2)
