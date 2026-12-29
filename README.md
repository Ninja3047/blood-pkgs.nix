# blood-pkgs.nix

Nix flake for Anomaly software written in [Blood](https://github.com/anomalyco/blood).

## Run

```sh
nix run github:Ninja3047/blood-pkgs.nix#blood -- --version
nix run github:Ninja3047/blood-pkgs.nix#hex
```

## Development shell

```sh
# Blood and the CLI tools
nix develop github:Ninja3047/blood-pkgs.nix

# Selected tools
nix shell github:Ninja3047/blood-pkgs.nix#bgrep github:Ninja3047/blood-pkgs.nix#bjq
```

## Start a Blood project

```sh
nix run github:Ninja3047/blood-pkgs.nix#blood -- new hello
cd hello
nix flake init -t github:Ninja3047/blood-pkgs.nix
nix flake lock
nix develop -c blood test
nix develop -c blood run
```

## Add to an existing flake

```nix
inputs.blood-pkgs.url = "github:Ninja3047/blood-pkgs.nix";
```

Include `blood-pkgs` in your `outputs` arguments. Add this module to your
NixOS or nix-darwin `modules` list. For Home Manager, use `home.packages`
in place of `environment.systemPackages`.

```nix
({ pkgs, ... }:
  let
    tools = blood-pkgs.packages.${pkgs.stdenv.hostPlatform.system};
  in {
    environment.systemPackages = [ tools.blood tools.hex tools.bgrep ];
  })
```

The overlay `blood-pkgs.overlays.default` exposes `pkgs.bloodPkgs`.
When using the overlay, allow unfree packages for Crypt, Casket, and Thorn.

Update with `nix flake update blood-pkgs`.

## Packages

| Package | Linux x86-64 | Linux ARM64 | macOS Apple Silicon |
| --- | :---: | :---: | :---: |
| `blood` (default) | ✓ | ✓ | ✓ |
| `hex` / `blood-hex` (Hex 4 beta) | ✓ | ✓ | ✓ |
| `crypt` | ✓ | ✓ | ✓ |
| `switchblade`, `bloodshot`, `casket`, `thorn` | ✓ | — | ✓ |
| `bawk`, `bcsv`, `bdiff`, `bdu`, `bfd` | ✓ | ✓ | ✓ |
| `bgrep`, `bjq`, `bpm`, `bsort`, `btoml`, `blood-tools` | ✓ | ✓ | ✓ |

Blood requires Xcode Command Line Tools on macOS. Thorn requires macOS 26 or newer.

## Build a macOS app

```sh
nix build github:Ninja3047/blood-pkgs.nix#hex
open result/Applications/Hex.app
```
