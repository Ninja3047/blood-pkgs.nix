#!/usr/bin/env python3
"""Refresh pinned Anomaly source releases and macOS applications. No dependencies beyond Python and Nix.

Only official release services are consulted; no installation scripts are run.
All supported targets for an app are updated atomically to one release.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RELEASE = "https://anoma.ly/release"
GH_API = "https://api.github.com"
STABLE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
VERSION = re.compile(r"^v?\d+\.\d+\.\d+(?:-[a-zA-Z0-9.-]+)?$")
HEX = re.compile(r"^[a-f0-9]{64}$")
COMMIT = re.compile(r"^[a-f0-9]{40}$")


class Pending(Exception):
    """An optional channel has not published its first release."""


def sri(value: str) -> str:
    if not isinstance(value, str):
        raise TypeError("missing SHA-256")
    if value.startswith("sha256-"):
        decoded = base64.b64decode(value[7:], validate=True)
        if len(decoded) != 32:
            raise ValueError("wrong SHA-256 length")
        return "sha256-" + base64.b64encode(decoded).decode("ascii")
    value = value.removeprefix("sha256:").lower()
    if not HEX.fullmatch(value):
        raise ValueError(f"invalid SHA-256: {value!r}")
    return "sha256-" + base64.b64encode(bytes.fromhex(value)).decode("ascii")


def fetch(url: str) -> bytes:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in {
        "anoma.ly", "api.github.com", "github.com",
    }:
        raise ValueError(f"unapproved release origin: {url}")
    headers = {"User-Agent": "blood-pkgs.nix release updater"}
    if parsed.hostname == "api.github.com":
        headers["Accept"] = "application/vnd.github+json"
        if token := os.environ.get("GH_TOKEN"):
            headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=45) as response:
        # These are metadata and checksum files, never release binaries.
        raw = response.read(16 * 1024 * 1024 + 1)
        if len(raw) > 16 * 1024 * 1024:
            raise ValueError("release metadata exceeds 16 MiB")
        return raw


def fetch_json(url: str):
    return json.loads(fetch(url))


def checked_version(raw: str, stable: bool = False) -> str:
    if not isinstance(raw, str) or not (STABLE if stable else VERSION).fullmatch(raw):
        raise ValueError(f"invalid release version: {raw!r}")
    return raw.removeprefix("v")


def stable_key(version: str) -> tuple[int, ...]:
    m = STABLE.fullmatch(version)
    if not m:
        raise ValueError(f"not a stable version: {version}")
    return tuple(map(int, m.groups()))


def check_manifest_url(url: str, app: str, digest: str) -> None:
    prefix = f"{RELEASE}/{app}/files/{digest}/"
    if not url.startswith(prefix) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]*", url[len(prefix):]):
        raise ValueError(f"unexpected content-addressed URL: {url}")


def manifest_targets(spec: dict) -> dict:
    # Source-only systems still need compiler pins but have no upstream app artifact.
    targets = {}
    for system, target in spec["systems"].items():
        if target != "source":
            targets[system] = target
        elif not spec.get("repo") or (system.endswith("-darwin") and "bundle" in spec):
            raise ValueError(f"{system}: cannot build this package from source")
    return targets


def manifest_pin(spec: dict, manifest: dict, old: dict | None) -> dict:
    for field in ("app", "artifact", "channel"):
        if manifest.get(field) != spec[field]:
            raise ValueError(f"manifest {field} mismatch")
    if manifest.get("schema") != 1:
        raise ValueError("unsupported manifest schema")
    sequence = manifest["sequence"]
    if type(sequence) is not int or sequence < 1:
        raise ValueError("invalid sequence")
    release = manifest["release"]
    if release is None and spec.get("optional") and old is None:
        raise Pending("channel has no published release")
    version = checked_version(release["version"], spec["channel"] == "stable")
    if version in release.get("revoked_versions", []):
        raise ValueError(f"revoked release: {version}")
    if release.get("rollout_percent", 100) != 100:
        raise Pending("release rollout is not yet complete")
    if old:
        if sequence < old.get("sequence", 0):
            raise ValueError("manifest sequence regressed")
        if spec["channel"] == "stable" and stable_key(version) < stable_key(old["version"]):
            raise ValueError("stable release regressed")
    systems = {}
    for system, target in manifest_targets(spec).items():
        asset = release["targets"].get(target)
        if not asset:
            raise ValueError(f"release {version} has no {target} target")
        digest = asset["sha256"].lower()
        if not HEX.fullmatch(digest):
            raise ValueError(f"{target}: invalid SHA-256")
        if type(asset.get("size")) is not int or asset["size"] <= 0:
            raise ValueError(f"{target}: invalid artifact size")
        url = urllib.parse.urljoin(RELEASE + "/", asset["url"])
        check_manifest_url(url, spec["app"], digest)
        systems[system] = {"url": url, "hash": sri(digest)}
    candidate = {"version": version, "sequence": sequence, "systems": systems}
    if old and old.get("sequence") == sequence and any(old.get(k) != v for k, v in candidate.items()):
        raise ValueError("release contents changed without a new sequence")
    return candidate


def from_manifest(spec: dict, old: dict | None, catalog: dict) -> dict:
    url = f"{RELEASE}/{spec['app']}/{spec['artifact']}/{spec['channel']}.json"
    try:
        manifest = fetch_json(url)
    except urllib.error.HTTPError as error:
        if error.code == 404 and spec.get("optional") and old is None:
            raise Pending("channel has no published release") from error
        raise
    candidate = manifest_pin(spec, manifest, old)
    if "repo" not in spec:
        return candidate
    if old and candidate["version"] == old["version"] and candidate["systems"] == old["systems"]:
        return {**old, **candidate}
    if spec.get("branch"):
        rev = published_commit(spec, manifest["published_at"])
    else:
        rev = tag_commit(spec["repo"], "v" + candidate["version"])
    return {**candidate, **source_inputs(spec, rev, catalog)}


def github_releases(repo: str) -> list[dict]:
    # Blood's repo also has releases for individual tools. Select only plain
    # X.Y.Z compiler tags, not bgrep-v... / nightly / draft / prerelease tags.
    entries = fetch_json(f"{GH_API}/repos/{repo}/releases?per_page=100")
    return sorted(
        (r for r in entries if not r["draft"] and not r["prerelease"] and STABLE.fullmatch(r["tag_name"])),
        key=lambda r: stable_key(r["tag_name"]), reverse=True,
    )


def tag_commit(repo: str, tag: str) -> str:
    ref = fetch_json(f"{GH_API}/repos/{repo}/git/ref/tags/{tag}")["object"]
    for _ in range(5):
        if ref["type"] == "commit" and COMMIT.fullmatch(ref["sha"]):
            return ref["sha"]
        if ref["type"] != "tag" or not COMMIT.fullmatch(ref["sha"]):
            raise ValueError("unexpected Git tag object")
        ref = fetch_json(f"{GH_API}/repos/{repo}/git/tags/{ref['sha']}")["object"]
    raise ValueError("too many annotated Git tag indirections")


def published_commit(spec: dict, published: str) -> str:
    # Hex publishes the Blood beta from a workflow on a separate, untagged branch.
    repo, branch = spec["repo"], spec["branch"]
    stamp = datetime.fromisoformat(published)
    runs = fetch_json(
        f"{GH_API}/repos/{repo}/actions/workflows/release.yml/runs"
        f"?branch={branch}&status=success&per_page=30"
    )["workflow_runs"]
    matches = set()
    for run in runs:
        if (run["head_branch"] != branch or run["head_repository"]["full_name"] != repo
                or run["conclusion"] != "success" or not COMMIT.fullmatch(run["head_sha"])):
            continue
        if not datetime.fromisoformat(run["run_started_at"]) <= stamp <= datetime.fromisoformat(run["updated_at"]):
            continue
        jobs = fetch_json(f"{GH_API}/repos/{repo}/actions/runs/{int(run['id'])}/jobs?per_page=100")["jobs"]
        for job in jobs:
            if (job["name"].startswith("publish (anoma.ly/release)") and job["conclusion"] == "success"
                    and job["head_sha"] == run["head_sha"]
                    and datetime.fromisoformat(job["started_at"]) <= stamp <= datetime.fromisoformat(job["completed_at"])):
                matches.add(job["head_sha"])
    if len(matches) != 1:
        raise ValueError("cannot identify a unique Blood release build for this manifest")
    return matches.pop()


@cache
def source_pin(repo: str, rev: str) -> tuple[dict, Path]:
    if not COMMIT.fullmatch(rev):
        raise ValueError(f"expected a full Git revision for {repo}")
    url = f"https://github.com/{repo}/archive/{rev}.tar.gz"
    raw = subprocess.check_output(
        ["nix", "store", "prefetch-file", "--unpack", "--json", url],
        text=True,
    )
    result = json.loads(raw)
    return {"rev": rev, "hash": sri(result["hash"])}, Path(result["storePath"])


def tool_versions(root: Path, catalog: dict) -> dict:
    pattern = re.compile(r'^(?:pub |priv )?const VERSION(?:_TRIPLE)?: str = "(\d+\.\d+\.\d+)";?$', re.M)
    versions = {}
    for name, spec in catalog.items():
        if spec["kind"] != "blood-tool":
            continue
        directory = root / "apps" / spec.get("app", name)
        found = {version for path in directory.rglob("*.blood") if not path.name.endswith("_tests.blood")
                 for version in pattern.findall(path.read_text())}
        if len(found) != 1:
            raise ValueError(f"{name}: expected exactly one source version")
        versions[name] = found.pop()
    return versions


def check_switchblade_lock(root: Path, commit: str, version: str) -> None:
    # The Nix build replaces these two remote dependencies with local workspace members.
    lock = (root / "package.lock").read_text()
    paths = {"crypto": "pkg/crypto", "crypto.awslc": "pkg/crypto/awslc"}
    expected = {
        (name, path, "https://github.com/anomalyco/blood.git", f"refs/tags/v{version}", commit)
        for name, path in paths.items()
    }
    locked = set()
    for block in re.findall(r"LockedDep\s*\{([^{}]*)\}", lock):
        dep = dict(re.findall(r'(\w+):\s*"([^"]+)"', block))
        locked.add(tuple(dep.get(k) for k in ("name", "path", "url", "ref", "commit")))
    if locked != expected or lock.count("LockedDep") != len(expected):
        raise ValueError("unexpected dependencies in Switchblade package.lock")


def awslc_inputs(sdk: Path) -> dict:
    manifest = (sdk / "pkg/crypto/awslc/package.blood").read_text()
    releases = set(re.findall(r'/awslc-(\d+\.\d+\.\d+-\d+)-linux-(?:x64|arm64)\.tar\.gz"', manifest))
    if len(releases) != 1:
        raise ValueError("expected one AWS-LC release for Linux")
    version = releases.pop()
    source, driver = source_pin("anomalyco/awslc", tag_commit("anomalyco/awslc", "v" + version))
    versions = json.loads((driver / "versions.json").read_text())
    if (versions["version"] != version or versions["awslc"]["repo"] != "https://github.com/aws/aws-lc.git"
            or versions["argon2"]["repo"] != "https://github.com/P-H-C/phc-winner-argon2.git"):
        raise ValueError("unexpected AWS-LC sources")
    return {
        "version": version,
        "source": source,
        "aws": source_pin("aws/aws-lc", versions["awslc"]["commit"])[0],
        "argon2": source_pin("P-H-C/phc-winner-argon2", versions["argon2"]["commit"])[0],
    }


def source_inputs(spec: dict, rev: str, catalog: dict) -> dict:
    repo = spec["repo"]
    source, root = source_pin(repo, rev)
    result = {"source": source}
    if repo == "anomalyco/bloodshot":
        sdk_commit = (root / "scripts/BLOOD_SHA").read_text().strip()
        workspace = (root / "workspace.blood").read_text()
        version = re.search(r'^\s*toolchain: "(\d+\.\d+\.\d+)"', workspace, re.M)
    elif repo == "anomalyco/switchblade":
        script = (root / "scripts/toolchain.sh").read_text()
        version = re.search(r'^BLOOD_TAG="(\d+\.\d+\.\d+)"', script, re.M)
        sdk = re.search(r'^BLOOD_COMMIT="([a-f0-9]{40})"', script, re.M)
        if not sdk:
            raise ValueError("missing Switchblade Blood commit")
        sdk_commit = sdk[1]
    elif repo == "anomalyco/hex":
        script = (root / "scripts/install-toolchain.sh").read_text()
        version = re.search(r'^BLOOD_VER="(\d+\.\d+\.\d+)"', script, re.M)
        sdk = re.search(r'^BLOOD_PKG_COMMIT="([a-f0-9]{40})"', script, re.M)
        transcribe = re.search(r'^TRANSCRIBE_SOURCE_REF="([a-f0-9]{40})"', script, re.M)
        if not sdk or not transcribe:
            raise ValueError("missing Hex source dependencies")
        sdk_commit = sdk[1]
        result["transcribe"] = source_pin("anomalyco/transcribe.cpp", transcribe[1])[0]
    else:
        return result
    if not version or not COMMIT.fullmatch(sdk_commit):
        raise ValueError(f"{repo}: missing Blood toolchain")
    tag = "v" + version[1]
    compiler_commit = tag_commit("anomalyco/blood", tag)
    if repo == "anomalyco/hex":
        # Hex pins its pkg/ snapshot independently of the compiler release.
        result["sdk"] = source_pin("anomalyco/blood", sdk_commit)[0]
    elif compiler_commit != sdk_commit:
        raise ValueError(f"{repo}: SDK does not match the Blood compiler tag")
    if repo == "anomalyco/switchblade":
        check_switchblade_lock(root, compiler_commit, version[1])
    release = fetch_json(f"{GH_API}/repos/anomalyco/blood/releases/tags/{tag}")
    if release["tag_name"] != tag or release["prerelease"] or release["draft"]:
        raise ValueError(f"{repo}: invalid compiler release")
    compiler, sdk_root = source_pin("anomalyco/blood", compiler_commit)
    result["compiler"] = {
        "source": compiler,
        **compiler_artifacts(release, compiler_targets(spec, catalog)),
    }
    if repo == "anomalyco/switchblade":
        result["awslc"] = awslc_inputs(sdk_root)
    return result


def compiler_targets(spec: dict, catalog: dict) -> dict:
    hosts = catalog["blood"]["systems"]
    return {system: hosts[system] for system, target in spec["systems"].items() if target == "source"}


def checksums(assets: dict, repo: str, tag: str) -> dict:
    checksum_asset = next((n for n in ("SHA256SUMS.txt", "SHA256SUMS", "checksums.txt") if n in assets), None)
    if not checksum_asset:
        return {}
    url = f"https://github.com/{repo}/releases/download/{tag}/{checksum_asset}"
    result = {}
    for line in fetch(url).decode("utf-8").splitlines():
        match = re.fullmatch(r"([0-9a-fA-F]{64})\s+\*?(\S+)", line.strip())
        if match:
            digest, filename = match.groups()
            result[filename.removeprefix("./")] = sri(digest)
    return result


def compiler_artifacts(release: dict, targets: dict) -> dict:
    repo = "anomalyco/blood"
    tag = release["tag_name"]
    version = checked_version(tag, True)
    assets = {a["name"]: a for a in release["assets"] if a["state"] == "uploaded"}
    names = {system: f"blood-{version}-{target}.tar.gz" for system, target in targets.items()}
    if not all(filename in assets for filename in names.values()):
        raise ValueError(f"{tag} release assets incomplete")
    sums = checksums(assets, repo, tag) if any(
        not assets[filename].get("digest") for filename in names.values()
    ) else {}
    systems = {}
    for system, filename in names.items():
        asset = assets[filename]
        expected_url = f"https://github.com/{repo}/releases/download/{tag}/{filename}"
        if asset["browser_download_url"] != expected_url:
            raise ValueError(f"unexpected GitHub asset URL: {asset['browser_download_url']}")
        digest = asset.get("digest")
        published = sums.get(filename)
        if digest and published and sri(digest) != published:
            raise ValueError(f"checksum disagreement for {filename}")
        systems[system] = {"url": expected_url, "hash": sri(digest) if digest else sri(published)}
    return {"version": version, "systems": systems}


def from_github(spec: dict, old: dict | None, catalog: dict) -> dict:
    repo = spec["repo"]
    releases = github_releases(repo)
    if not releases:
        raise ValueError("no matching stable releases")
    release = releases[0]
    tag = release["tag_name"]
    version = checked_version(tag, True)
    if old and stable_key(version) < stable_key(old["version"]):
        raise ValueError("GitHub release regressed")
    same_release = old and old["version"] == version
    if spec["kind"] == "github-source":
        if same_release:
            return old
        return {"version": version, **source_inputs(spec, tag_commit(repo, tag), catalog)}
    result = compiler_artifacts(release, spec["systems"])
    if same_release:
        result.update(source=old["source"], tools=old["tools"])
    else:
        source, root = source_pin(repo, tag_commit(repo, tag))
        result.update(source=source, tools=tool_versions(root, catalog))
    if old and version == old["version"] and result != old:
        raise ValueError(f"GitHub assets changed without a new version: {tag}")
    return result


def validate_source(pin: dict) -> None:
    if not COMMIT.fullmatch(pin["rev"]) or pin["hash"] != sri(pin["hash"]):
        raise ValueError("invalid source pin")


def validate_compiler(pin: dict, targets: dict) -> None:
    version = checked_version(pin["version"], stable=True)
    validate_source(pin["source"])
    if not targets or pin["systems"].keys() != targets.keys():
        raise ValueError("compiler pin targets differ from catalog")
    for system, target in targets.items():
        asset = pin["systems"][system]
        filename = f"blood-{version}-{target}.tar.gz"
        prefix = "https://github.com/anomalyco/blood/releases/download"
        if asset["url"] not in {f"{prefix}/{tag}/{filename}" for tag in (version, f"v{version}")}:
            raise ValueError(f"blood/{system}: unexpected GitHub asset URL")
        if asset["hash"] != sri(asset["hash"]):
            raise ValueError(f"blood/{system}: expected SRI SHA-256")


def validate(catalog: dict, lock: dict) -> None:
    packages = lock["packages"]
    tools = {name for name, spec in catalog.items() if spec["kind"] == "blood-tool"}
    if lock["schema"] != 2 or set(packages) - (set(catalog) - tools):
        raise ValueError("unknown pins or schema")
    required = {name for name, spec in catalog.items() if not spec.get("optional")} - tools
    if missing := required - packages.keys():
        raise ValueError(f"missing required packages: {', '.join(sorted(missing))}")
    if packages["blood"]["tools"].keys() != tools:
        raise ValueError("Blood tools differ from catalog")
    for version in packages["blood"]["tools"].values():
        checked_version(version, stable=True)
    for name, item in packages.items():
        spec = catalog[name]
        if name == "blood":
            validate_compiler(item, spec["systems"])
            continue
        checked_version(item["version"], spec.get("channel") == "stable" or spec["kind"] == "github-source")
        if spec.get("repo"):
            validate_source(item["source"])
        if "source" in spec["systems"].values():
            validate_compiler(item["compiler"], compiler_targets(spec, catalog))
        if name == "switchblade":
            checked_version(item["awslc"]["version"])
            for key in ("source", "aws", "argon2"):
                validate_source(item["awslc"][key])
        if name == "blood-hex":
            validate_source(item["sdk"])
            validate_source(item["transcribe"])
        if spec["kind"] == "github-source":
            continue
        if not spec["systems"] or item["systems"].keys() != manifest_targets(spec).keys():
            raise ValueError(f"{name}: pin targets differ from catalog")
        if type(item.get("sequence")) is not int or item["sequence"] < 1:
            raise ValueError(f"{name}: invalid sequence")
        for system, pin in item["systems"].items():
            if pin["hash"] != sri(pin["hash"]):
                raise ValueError(f"{name}/{system}: expected SRI SHA-256")
            digest = base64.b64decode(pin["hash"][7:]).hex()
            check_manifest_url(pin["url"], spec["app"], digest)


def write_atomic(path: Path, data: dict) -> None:
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        json.dump(data, f, indent=2, sort_keys=True)
        f.write("\n")
    os.chmod(tmp, 0o644)
    tmp.replace(path)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--only", action="append", help="refresh only this package (repeatable)")
    p.add_argument("--check", action="store_true", help="validate committed pins without network")
    p.add_argument("--allow-partial", action="store_true", help="write independently verified updates even if another package fails")
    p.add_argument("--dry-run", action="store_true", help="check upstream, but do not write")
    args = p.parse_args()
    catalog = json.loads((ROOT / "catalog.json").read_text())
    path = ROOT / "pins.json"
    lock = json.loads(path.read_text())
    validate(catalog, lock)
    if args.check:
        print("pin file validated")
        return 0
    requested = args.only or list(catalog)
    if unknown := set(requested) - set(catalog):
        p.error(f"unknown package(s): {', '.join(sorted(unknown))}")
    failed = False
    changed = False
    releases = dict.fromkeys("blood" if catalog[name]["kind"] == "blood-tool" else name for name in requested)
    for name in releases:
        spec = catalog[name]
        old = lock["packages"].get(name)
        try:
            candidate = from_manifest(spec, old, catalog) if spec["kind"] == "manifest" else from_github(spec, old, catalog)
            if candidate != old:
                lock["packages"][name] = candidate
                changed = True
                if old and old["version"] == candidate["version"]:
                    print(f"{name}: {candidate['version']} refreshed release metadata")
                else:
                    print(f"{name}: {old['version'] if old else 'new'} -> {candidate['version']}")
            else:
                print(f"{name}: {candidate['version']} unchanged")
        except Pending as error:
            print(f"{name}: pending: {error}")
        except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
            print(f"{name}: {error}", file=sys.stderr)
            failed = True
    # Fail closed: no changes persisted if any required manifest cannot be resolved.
    if failed:
        if not args.allow_partial or not changed:
            print("At least one release lookup failed; keeping the previous pins.", file=sys.stderr)
            return 1
        print("WARNING: failed releases retain their existing pins; only verified changes will be written.", file=sys.stderr)
    validate(catalog, lock)
    if changed and not args.dry_run:
        write_atomic(path, lock)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
