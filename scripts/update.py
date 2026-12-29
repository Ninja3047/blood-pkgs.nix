#!/usr/bin/env python3
"""Refresh pinned Anomaly release artifacts. No dependencies beyond Python and Nix.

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
    for system, target in spec["systems"].items():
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
    if old and old.get("sequence") == sequence and candidate != old:
        raise ValueError("release contents changed without a new sequence")
    return candidate


def from_manifest(spec: dict, old: dict | None) -> dict:
    url = f"{RELEASE}/{spec['app']}/{spec['artifact']}/{spec['channel']}.json"
    try:
        manifest = fetch_json(url)
    except urllib.error.HTTPError as error:
        if error.code == 404 and spec.get("optional") and old is None:
            raise Pending("channel has no published release") from error
        raise
    return manifest_pin(spec, manifest, old)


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


def source_pin(repo: str, tag: str) -> dict:
    rev = tag_commit(repo, tag)
    url = f"https://github.com/{repo}/archive/{rev}.tar.gz"
    raw = subprocess.check_output(
        ["nix", "store", "prefetch-file", "--unpack", "--json", url],
        text=True,
    )
    return {"rev": rev, "hash": sri(json.loads(raw)["hash"])}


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


def from_github(name: str, spec: dict, old: dict | None) -> dict:
    repo = spec["repo"]
    releases = github_releases(repo)
    if not releases:
        raise ValueError("no matching stable releases")
    release = releases[0]
    tag = release["tag_name"]
    version = checked_version(tag, True)
    if old and stable_key(version) < stable_key(old["version"]):
        raise ValueError("GitHub release regressed")
    assets = {a["name"]: a for a in release["assets"] if a["state"] == "uploaded"}
    names = {system: f"{name}-{version}-{target}.tar.gz" for system, target in spec["systems"].items()}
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
    result = {"version": version, "systems": systems}
    if spec["kind"] == "github-blood":
        result["source"] = old["source"] if old and old["version"] == version and "source" in old else source_pin(repo, tag)
    if old and version == old["version"] and result != old:
        raise ValueError(f"GitHub assets changed without a new version: {tag}")
    return result


def validate(catalog: dict, lock: dict) -> None:
    if lock["schema"] != 1 or set(lock["packages"]) - set(catalog):
        raise ValueError("unknown pins or schema")
    required = {name for name, spec in catalog.items() if not spec.get("optional")}
    if missing := required - lock["packages"].keys():
        raise ValueError(f"missing required packages: {', '.join(sorted(missing))}")
    for name, item in lock["packages"].items():
        spec = catalog[name]
        version = checked_version(item["version"], spec.get("channel") == "stable" or spec["kind"].startswith("github"))
        if not item["systems"] or item["systems"].keys() != spec["systems"].keys():
            raise ValueError(f"{name}: pin targets differ from catalog")
        if "sequence" in item and (type(item["sequence"]) is not int or item["sequence"] < 1):
            raise ValueError(f"{name}: invalid sequence")
        for system, pin in item["systems"].items():
            if pin["hash"] != sri(pin["hash"]):
                raise ValueError(f"{name}/{system}: expected SRI SHA-256")
            if spec["kind"] == "manifest":
                digest = base64.b64decode(pin["hash"][7:]).hex()
                check_manifest_url(pin["url"], spec["app"], digest)
            else:
                filename = f"{name}-{version}-{spec['systems'][system]}.tar.gz"
                prefix = f"https://github.com/{spec['repo']}/releases/download"
                if pin["url"] not in {f"{prefix}/{tag}/{filename}" for tag in (version, f"v{version}")}:
                    raise ValueError(f"{name}/{system}: unexpected GitHub asset URL")
        if spec["kind"] == "github-blood":
            if not COMMIT.fullmatch(item["source"]["rev"]):
                raise ValueError("invalid Blood source revision")
            sri(item["source"]["hash"])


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
    for name in requested:
        spec = catalog[name]
        old = lock["packages"].get(name)
        try:
            candidate = from_manifest(spec, old) if spec["kind"] == "manifest" else from_github(name, spec, old)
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
