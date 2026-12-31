import copy
import json
import sys
import tempfile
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
        del lock["packages"]["blood"]["systems"]["aarch64-linux"]
        with self.assertRaisesRegex(ValueError, "pin targets"):
            update.validate(catalog, lock)
        del lock["packages"]["bloodshot"]
        with self.assertRaisesRegex(ValueError, "missing required packages"):
            update.validate(catalog, lock)

    def test_pins_must_match_their_release_origin(self):
        catalog = json.loads((update.ROOT / "catalog.json").read_text())
        lock = json.loads((update.ROOT / "pins.json").read_text())
        for name in ("blood", "blood-hex"):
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
            update.from_manifest(self.spec, None, {})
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

    def test_pinned_sources_and_compilers(self):
        catalog = json.loads((update.ROOT / "catalog.json").read_text())
        lock = json.loads((update.ROOT / "pins.json").read_text())
        for path, value in [
            (("blood", "source", "rev"), "main"),
            (("blood-hex", "source", "hash"), "ab" * 32),
            (("blood-hex", "sdk", "rev"), "dev"),
            (("blood-hex", "sdk", "hash"), "not-a-hash"),
            (("blood-hex", "transcribe", "rev"), "a" * 39),
            (("bloodshot", "compiler", "source", "rev"), "v1"),
            (("bloodshot", "compiler", "systems", "x86_64-linux", "url"), "https://example.com/blood"),
            (("blood", "tools", "bgrep"), "rolling"),
        ]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                invalid = copy.deepcopy(lock)
                target = invalid["packages"]
                for key in path[:-1]:
                    target = target[key]
                target[path[-1]] = value
                update.validate(catalog, invalid)

    def test_tool_versions_come_from_the_tagged_source(self):
        catalog = {"bawk": {"kind": "blood-tool", "app": "bawk2"}}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            app = root / "apps/bawk2"
            app.mkdir(parents=True)
            (app / "fixture_tests.blood").write_text('const VERSION: str = "8.0.0"')
            with self.assertRaisesRegex(ValueError, "exactly one"):
                update.tool_versions(root, catalog)
            (app / "main.blood").write_text('pub const VERSION_TRIPLE: str = "1.2.3"')
            self.assertEqual(update.tool_versions(root, catalog), {"bawk": "1.2.3"})
            (app / "other.blood").write_text('const VERSION: str = "1.2.4"')
            with self.assertRaisesRegex(ValueError, "exactly one"):
                update.tool_versions(root, catalog)

    def test_manifest_reuses_source_only_for_the_same_artifacts(self):
        spec = {**self.spec, "repo": "anomalyco/example"}
        old = update.manifest_pin(spec, self.manifest, None)
        old["source"] = {"rev": "a" * 40, "hash": update.sri("12" * 32)}
        self.manifest["sequence"] += 1
        with patch.object(update, "fetch_json", return_value=self.manifest), \
                patch.object(update, "tag_commit", return_value="b" * 40) as tag, \
                patch.object(update, "source_inputs", return_value={"source": {"rev": "b" * 40}}):
            self.assertEqual(update.from_manifest(spec, old, {})["source"], old["source"])
            tag.assert_not_called()
            asset = self.manifest["release"]["targets"]["linux-x64"]
            asset["sha256"] = "cd" * 32
            asset["url"] = f"/release/example/files/{asset['sha256']}/linux-x64.zip"
            self.assertEqual(update.from_manifest(spec, old, {})["source"]["rev"], "b" * 40)
            tag.assert_called_once_with(spec["repo"], "v1.0.0")

    def test_hex_uses_separate_compiler_and_sdk_revisions(self):
        catalog = json.loads((update.ROOT / "catalog.json").read_text())
        release = {"tag_name": "v0.0.26", "prerelease": False, "draft": False}
        compiler, sdk, transcribe = "a" * 40, "b" * 40, "c" * 40
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "scripts").mkdir()
            (root / "scripts/install-toolchain.sh").write_text(
                f'BLOOD_VER="0.0.26"\nBLOOD_PKG_COMMIT="{sdk}"\nTRANSCRIBE_SOURCE_REF="{transcribe}"\n'
            )

            def pin(repo, rev):
                return {"repo": repo, "rev": rev}, root

            with patch.object(update, "source_pin", side_effect=pin), \
                    patch.object(update, "tag_commit", return_value=compiler) as tag, \
                    patch.object(update, "fetch_json", return_value=release), \
                    patch.object(update, "compiler_artifacts", return_value={}):
                result = update.source_inputs(catalog["blood-hex"], "d" * 40, catalog)
            tag.assert_called_once_with("anomalyco/blood", "v0.0.26")
            self.assertEqual(result["compiler"]["source"], {"repo": "anomalyco/blood", "rev": compiler})
            self.assertEqual(result["sdk"], {"repo": "anomalyco/blood", "rev": sdk})
            self.assertEqual(result["transcribe"], {"repo": "anomalyco/transcribe.cpp", "rev": transcribe})

    def test_bloodshot_requires_the_matching_compiler(self):
        catalog = json.loads((update.ROOT / "catalog.json").read_text())
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "scripts").mkdir()
            (root / "scripts/BLOOD_SHA").write_text("a" * 40)
            (root / "workspace.blood").write_text('toolchain: "0.0.23"')
            with patch.object(update, "source_pin", return_value=({}, root)), \
                    patch.object(update, "tag_commit", return_value="b" * 40), \
                    self.assertRaisesRegex(ValueError, "SDK does not match"):
                update.source_inputs(catalog["bloodshot"], "c" * 40, catalog)

    def test_switchblade_pins_linux_compiler_and_native_sources(self):
        catalog = json.loads((update.ROOT / "catalog.json").read_text())
        compiler, driver, aws, argon = (c * 40 for c in "abcd")
        release = {"tag_name": "v0.0.28", "prerelease": False, "draft": False}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "scripts").mkdir()
            (root / "scripts/toolchain.sh").write_text(f'BLOOD_TAG="0.0.28"\nBLOOD_COMMIT="{compiler}"\n')
            lock = "\n".join(
                f'LockedDep {{ name: "{name}" url: "https://github.com/anomalyco/blood.git" '
                f'ref: "refs/tags/v0.0.28" commit: "{compiler}" path: "pkg/{name.replace(".", "/")}" }}'
                for name in ("crypto", "crypto.awslc")
            )
            (root / "package.lock").write_text(lock)
            sdk = root / "pkg/crypto/awslc"
            sdk.mkdir(parents=True)
            (sdk / "package.blood").write_text('url: "https://anoma.ly/release/awslc-5.19.0-1-linux-x64.tar.gz"')
            (root / "versions.json").write_text(json.dumps({
                "version": "5.19.0-1",
                "awslc": {"repo": "https://github.com/aws/aws-lc.git", "commit": aws},
                "argon2": {"repo": "https://github.com/P-H-C/phc-winner-argon2.git", "commit": argon},
            }))

            def pin(repo, rev):
                return {"repo": repo, "rev": rev}, root

            with patch.object(update, "source_pin", side_effect=pin), \
                    patch.object(update, "tag_commit", side_effect=[compiler, driver]) as tag, \
                    patch.object(update, "fetch_json", return_value=release), \
                    patch.object(update, "compiler_artifacts", return_value={}) as artifacts:
                result = update.source_inputs(catalog["switchblade"], "e" * 40, catalog)
            artifacts.assert_called_once_with(release, {"x86_64-linux": catalog["blood"]["systems"]["x86_64-linux"]})
            tag.assert_called_with("anomalyco/awslc", "v5.19.0-1")
            self.assertEqual(result["compiler"]["source"]["rev"], compiler)
            self.assertEqual(result["awslc"]["source"]["rev"], driver)
            self.assertEqual(result["awslc"]["aws"], {"repo": "aws/aws-lc", "rev": aws})
            self.assertEqual(result["awslc"]["argon2"], {"repo": "P-H-C/phc-winner-argon2", "rev": argon})

            for changed in ("", lock + "\nLockedDep {}", lock.replace("anomalyco", "other"),
                            lock.replace("pkg/crypto/awslc", "pkg/other"), lock.replace(compiler, "b" * 40, 1)):
                (root / "package.lock").write_text(changed)
                with self.subTest(lock=changed), self.assertRaisesRegex(ValueError, "package.lock"):
                    update.check_switchblade_lock(root, compiler, "0.0.28")

    def test_switchblade_validates_pinned_dependencies(self):
        catalog = json.loads((update.ROOT / "catalog.json").read_text())
        lock = json.loads((update.ROOT / "pins.json").read_text())
        item = lock["packages"]["switchblade"]
        item["version"] = "0.1.24"
        blood = lock["packages"]["blood"]
        item["compiler"] = {**blood, "systems": {"x86_64-linux": blood["systems"]["x86_64-linux"]}}
        item["awslc"] = dict.fromkeys(("source", "aws", "argon2"), blood["source"])
        item["awslc"]["version"] = "5.19.0-1"
        update.validate(catalog, lock)
        item["awslc"]["argon2"] = {"rev": "main", "hash": update.sri("ab" * 32)}
        with self.assertRaisesRegex(ValueError, "invalid source pin"):
            update.validate(catalog, lock)

    def test_hex_matches_only_a_unique_blood_publication(self):
        spec = {"repo": "anomalyco/hex", "branch": "blood"}
        published = "2026-01-01T10:15:00Z"
        run = {"id": 42, "head_branch": "blood", "head_repository": {"full_name": spec["repo"]},
               "conclusion": "success", "head_sha": "a" * 40, "run_started_at": "2026-01-01T10:00:00Z",
               "updated_at": "2026-01-01T10:30:00Z"}
        job = {"name": "publish (anoma.ly/release)", "head_sha": run["head_sha"],
               "conclusion": "success", "started_at": "2026-01-01T10:14:00Z",
               "completed_at": "2026-01-01T10:16:00Z"}
        with patch.object(update, "fetch_json", side_effect=[{"workflow_runs": [run]}, {"jobs": [job]}]):
            self.assertEqual(update.published_commit(spec, published), run["head_sha"])
        for bad_run, bad_job in [
            ({"head_branch": "main"}, {}),
            ({"head_repository": {"full_name": "other/hex"}}, {}),
            ({"conclusion": "failure"}, {}),
            ({}, {"head_sha": "b" * 40}),
            ({}, {"name": "build"}),
            ({}, {"completed_at": "2026-01-01T10:14:59Z"}),
        ]:
            responses = [{"workflow_runs": [{**run, **bad_run}]}, {"jobs": [{**job, **bad_job}]}]
            with self.subTest(run=bad_run, job=bad_job), patch.object(update, "fetch_json", side_effect=responses):
                with self.assertRaisesRegex(ValueError, "unique"):
                    update.published_commit(spec, published)
        second = {**run, "head_sha": "b" * 40, "id": 43}
        responses = [{"workflow_runs": [run, second]}, {"jobs": [job]},
                     {"jobs": [{**job, "head_sha": second["head_sha"]}]}]
        with patch.object(update, "fetch_json", side_effect=responses), self.assertRaisesRegex(ValueError, "unique"):
            update.published_commit(spec, published)

    def test_source_release_must_cover_every_host(self):
        catalog = json.loads((update.ROOT / "catalog.json").read_text())
        spec = catalog["bloodshot"]
        release = {"tag_name": "v1.0.0", "assets": [
            {"state": "uploaded", "name": "bloodshot-1.0.0-linux-x64.tar.gz"},
        ]}
        with patch.object(update, "github_releases", return_value=[release]):
            with self.assertRaisesRegex(ValueError, "incomplete"):
                update.from_github("bloodshot", spec, None, catalog)
            with self.assertRaisesRegex(ValueError, "regressed"):
                update.from_github("bloodshot", spec, {"version": "2.0.0"}, catalog)


if __name__ == "__main__":
    unittest.main()
