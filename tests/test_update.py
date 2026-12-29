import copy
import json
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import update


class UpdateTest(unittest.TestCase):
    def setUp(self):
        self.spec = {"app": "example", "artifact": "desktop", "channel": "stable",
                     "systems": {"aarch64-darwin": "macos-arm64", "x86_64-linux": "linux-x64"}}
        digest = "ab" * 32
        self.manifest = {
            "schema": 1, "app": "example", "artifact": "desktop", "channel": "stable",
            "sequence": 1,
            "release": {
                "version": "1.0.0", "rollout_percent": 100,
                "targets": {
                    target: {"sha256": digest, "size": 42,
                             "url": f"/release/example/files/{digest}/{target}.zip"}
                    for target in self.spec["systems"].values()
                }
            }
        }

    def test_seed_lock(self):
        update.validate(json.loads((update.ROOT / "catalog.json").read_text()),
                        json.loads((update.ROOT / "pins.json").read_text()))

    def test_missing_package_or_target(self):
        catalog = json.loads((update.ROOT / "catalog.json").read_text())
        lock = json.loads((update.ROOT / "pins.json").read_text())
        del lock["packages"]["bawk"]["systems"]["aarch64-linux"]
        with self.assertRaisesRegex(ValueError, "pin targets"):
            update.validate(catalog, lock)
        del lock["packages"]["bawk"]
        with self.assertRaisesRegex(ValueError, "missing required packages"):
            update.validate(catalog, lock)

    def test_pins_must_match_their_release_origin(self):
        catalog = json.loads((update.ROOT / "catalog.json").read_text())
        lock = json.loads((update.ROOT / "pins.json").read_text())
        for name in ("blood", "thorn", "blood-hex"):
            with self.subTest(name=name):
                invalid = copy.deepcopy(lock)
                pin = invalid["packages"][name]["systems"]["x86_64-linux"]
                pin["url"] = "https://github.com/other/project/releases/download/1/file"
                with self.assertRaises(ValueError):
                    update.validate(catalog, invalid)

    def test_hash_conversions(self):
        digest = "ab" * 32
        converted = update.sri(digest)
        self.assertEqual(update.sri(converted), converted)
        self.assertEqual(update.sri("sha256:" + digest), converted)
        with self.assertRaises(ValueError):
            update.sri("sha256-invalid")

    def test_manifest_atomic_and_idempotent(self):
        pin = update.manifest_pin(self.spec, self.manifest, None)
        self.assertEqual(set(pin["systems"]), set(self.spec["systems"]))
        self.assertEqual(update.manifest_pin(self.spec, self.manifest, pin), pin)
        del self.manifest["release"]["targets"]["macos-arm64"]
        with self.assertRaises(ValueError):
            update.manifest_pin(self.spec, self.manifest, pin)

    def test_manifest_identity(self):
        self.manifest["app"] = "other"
        with self.assertRaises(ValueError):
            update.manifest_pin(self.spec, self.manifest, None)

    def test_manifest_host_and_hash(self):
        for url in ("https://evil.invalid/binary", "/release/example/files/" + "cd" * 32 + "/file"):
            manifest = copy.deepcopy(self.manifest)
            manifest["release"]["targets"]["macos-arm64"]["url"] = url
            with self.assertRaises(ValueError):
                update.manifest_pin(self.spec, manifest, None)

    def test_no_mutation_without_new_sequence(self):
        pin = update.manifest_pin(self.spec, self.manifest, None)
        self.manifest["release"]["version"] = "1.0.1"
        with self.assertRaises(ValueError):
            update.manifest_pin(self.spec, self.manifest, pin)

    def test_no_rollback(self):
        pin = update.manifest_pin(self.spec, self.manifest, None)
        self.manifest["sequence"] = 2
        self.manifest["release"]["version"] = "0.9.0"
        with self.assertRaises(ValueError):
            update.manifest_pin(self.spec, self.manifest, pin)

    def test_incomplete_rollout(self):
        self.manifest["release"]["rollout_percent"] = 50
        with self.assertRaises(update.Pending):
            update.manifest_pin(self.spec, self.manifest, None)

    def test_optional_unpublished_channel(self):
        self.spec["optional"] = True
        missing = urllib.error.HTTPError("https://anoma.ly", 404, "Not Found", None, None)
        with patch.object(update, "fetch_json", side_effect=missing), self.assertRaises(update.Pending):
            update.from_manifest(self.spec, None)
        self.manifest["release"] = None
        with self.assertRaises(update.Pending):
            update.manifest_pin(self.spec, self.manifest, None)

    def test_compiler_tags_are_not_tool_tags(self):
        def entry(tag, **kw):
            return {"tag_name": tag, "draft": False, "prerelease": False, **kw}
        entries = [entry("bgrep-v8.1.0"), entry("v1.2.3"), entry("v1.20.0"),
                   entry("v9.0.0", prerelease=True), entry("v10.0.0", draft=True)]
        with patch.object(update, "fetch_json", return_value=entries):
            self.assertEqual([r["tag_name"] for r in update.github_releases("anomalyco/blood")],
                             ["v1.20.0", "v1.2.3"])


if __name__ == "__main__":
    unittest.main()
