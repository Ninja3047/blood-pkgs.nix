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

## Binary cache

```nix
nix.settings = {
  extra-substituters = [ "https://blood-pkgs.cachix.org" ];
  extra-trusted-public-keys = [ "blood-pkgs.cachix.org-1:zCOFgnAGhKNqID4jkOXBGlmc71lxBjZ2oX8RgPP3sf0=" ];
};
```

## Packages

| Package | Linux x86-64 | Linux ARM64 | macOS Apple Silicon |
| --- | :---: | :---: | :---: |
| [`blood`](https://github.com/anomalyco/blood) (default) | ✓ | ✓ | ✓ |
| [`hex`](https://github.com/anomalyco/hex/tree/blood) / [`blood-hex`](https://github.com/anomalyco/hex/tree/blood) (Hex 4 beta) | ✓ | ✓ | ✓ |
| [`crypt`](https://github.com/anomalyco/crypt) | ✓ | ✓ | ✓ |
| [`switchblade`](https://github.com/anomalyco/switchblade) | ✓ | — | ✓ |
| [`bloodshot`](https://github.com/anomalyco/bloodshot) | ✓ | — | ✓ |
| [`casket`](https://github.com/anomalyco/casket) | ✓ | — | ✓ |
| [`thorn`](https://github.com/anomalyco/thorn) | ✓ | — | ✓ |
| [`bawk`](https://github.com/anomalyco/blood/tree/dev/apps/bawk2) | ✓ | ✓ | ✓ |
| [`bcsv`](https://github.com/anomalyco/blood/tree/dev/apps/bcsv) | ✓ | ✓ | ✓ |
| [`bdiff`](https://github.com/anomalyco/blood/tree/dev/apps/bdiff) | ✓ | ✓ | ✓ |
| [`bdu`](https://github.com/anomalyco/blood/tree/dev/apps/bdu) | ✓ | ✓ | ✓ |
| [`bfd`](https://github.com/anomalyco/blood/tree/dev/apps/bfd) | ✓ | ✓ | ✓ |
| [`bgrep`](https://github.com/anomalyco/blood/tree/dev/apps/bgrep) | ✓ | ✓ | ✓ |
| [`bjq`](https://github.com/anomalyco/blood/tree/dev/apps/bjq) | ✓ | ✓ | ✓ |
| [`blood-tools`](https://github.com/anomalyco/blood/tree/dev/apps/blood-tools) | ✓ | ✓ | ✓ |
| [`bpm`](https://github.com/anomalyco/blood/tree/dev/apps/bpm) | ✓ | ✓ | ✓ |
| [`bsort`](https://github.com/anomalyco/blood/tree/dev/apps/bsort) | ✓ | ✓ | ✓ |
| [`btoml`](https://github.com/anomalyco/blood/tree/dev/apps/btoml) | ✓ | ✓ | ✓ |
