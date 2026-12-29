# blood-pkgs.nix

[![Check packages](https://github.com/Ninja3047/blood-pkgs.nix/actions/workflows/check.yml/badge.svg)](https://github.com/Ninja3047/blood-pkgs.nix/actions/workflows/check.yml)
[![Update Blood packages](https://github.com/Ninja3047/blood-pkgs.nix/actions/workflows/update.yml/badge.svg)](https://github.com/Ninja3047/blood-pkgs.nix/actions/workflows/update.yml)

An unofficial Nix flake for Anomaly software written in
[Blood](https://github.com/anomalyco/blood). It packages official release
artifacts with fixed SHA-256 hashes. Evaluation uses the checked-in pins and
never looks up the latest release.

## Install

With flakes and the Nix command enabled, try the compiler or install packages
individually.

```sh
nix run github:Ninja3047/blood-pkgs.nix#blood -- --version
nix profile install github:Ninja3047/blood-pkgs.nix#blood
nix profile install github:Ninja3047/blood-pkgs.nix#hex
```

The default package is `blood`. Both `hex` and `blood-hex` select the same
Blood beta build of Hex 4. Install just one of these aliases.

## Platforms

| Package | Linux x86-64 | Linux ARM64 | macOS Apple Silicon | Channel |
| --- | :---: | :---: | :---: | --- |
| `blood` | Yes | Yes | Yes | Stable |
| `hex` / `blood-hex` | Yes | Yes | Yes | Blood beta |
| `switchblade` | Yes | — | Yes | Stable |
| `bloodshot` | Yes | — | Yes | Stable |
| `crypt` | Yes | Yes | Yes | Stable |
| `bawk`, `bdu`, `bfd`, `bgrep`, `bjq` | Yes | Yes | Yes | Stable |
| `bcsv`, `bdiff`, `btoml`, `bsort`, `bpm` | Yes | Yes | Yes | Stable |
| `blood-tools` | Yes | Yes | Yes | Stable |
| `casket`, `thorn` | Yes | — | Yes | Stable |
| `spaceman` | — | — | Pending | Blood beta |
| `thermite` | Pending | — | — | Blood dev |

“Yes” denotes a pinned package. Unavailable packages are absent from the flake
outputs. The updater watches the Blood channels for Spaceman and Thermite and
adds each once a matching release passes the checks. Older Rust releases are
excluded. [bpack](https://github.com/anomalyco/bpack) currently requires a source
build through Thorn.

On macOS, Blood requires the Xcode Command Line Tools. GUI packages preserve
the signed bundles under `Applications/` in the package output. For example,
run `nix build github:Ninja3047/blood-pkgs.nix#hex` and open
`result/Applications/Hex.app`. Grant microphone or accessibility permissions
in macOS as needed. Thorn requires macOS 26 or newer.

On Linux, Hex uses the official DEB package. Crypt and Switchblade use the
Nixpkgs AppImage runtime. Desktop apps may require a compatible compositor,
audio services, and GPU drivers.

## Use in a flake

Add this input to your flake.

```nix
inputs.blood-pkgs.url = "github:Ninja3047/blood-pkgs.nix";
```

For example, in a Home Manager module with `inputs` available, select
packages for the current host.

```nix
{ pkgs, inputs, ... }:
let
  bloodPkgs = inputs.blood-pkgs.packages.${pkgs.stdenv.hostPlatform.system};
in {
  home.packages = [
    bloodPkgs.blood
    bloodPkgs.hex
    bloodPkgs.bgrep
  ];
}
```

Alternatively, add `inputs.blood-pkgs.overlays.default` to your Nixpkgs
overlays and use `pkgs.bloodPkgs.blood`, `pkgs.bloodPkgs.hex`, and so on.
The standalone flake permits Crypt, Casket, and Thorn, which are conservatively
marked unfree. Overlay users must allow those packages in their Nixpkgs
configuration.

Run `nix flake update blood-pkgs` in the consuming configuration to adopt
new releases.

## Updates and checks

[Update Blood packages](https://github.com/Ninja3047/blood-pkgs.nix/actions/workflows/update.yml)
checks upstream every six hours at 00:17, 06:17, 12:17, and 18:17 UTC.
It can also be dispatched manually.

1. The updater reads the official release manifests and GitHub releases
   specified in `catalog.json`. It checks the channel, version, rollout,
   target coverage, and published hashes. A failed lookup keeps the previous
   pins for that package.
2. If `pins.json` changes, the same [checks](https://github.com/Ninja3047/blood-pkgs.nix/actions/workflows/check.yml)
   used for pushes and pull requests run against the candidate file on all
   three native runners. This includes the Python tests, pin validation,
   and `nix flake check`.
3. Only the publish job has write access. It verifies the candidate’s SHA-256
   and checks that the default branch still points at the tested commit
   before pushing only `pins.json`. A concurrent change stops the update.

To work from a checkout, run the following commands.

```sh
python3 -m unittest discover -s tests -v
python3 scripts/update.py --check
python3 scripts/update.py --dry-run
nix flake show
nix flake check --no-update-lock-file -L
```

To refresh selected packages, use
`python3 scripts/update.py --only switchblade --only blood-hex`.
The updater keeps each package’s targets on one release. Use
`python3 scripts/update.py --allow-partial` to accept independent updates if
another upstream lookup fails. The separate Nixpkgs revision in `flake.lock`
is updated manually with `nix flake update nixpkgs`.

This repository is unaffiliated with Anomaly.
