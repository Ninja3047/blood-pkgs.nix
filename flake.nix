{
  description = "Automatically updated Nix packages for Anomaly's Blood software";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs = { nixpkgs, ... }:
    let
      lib = nixpkgs.lib;
      systems = [ "aarch64-darwin" "aarch64-linux" "x86_64-linux" ];
      catalog = builtins.fromJSON (builtins.readFile ./catalog.json);
      lock = builtins.fromJSON (builtins.readFile ./pins.json);
      forSystems = lib.genAttrs systems;
      packageSet = pkgs: import ./pkgs {
        inherit pkgs catalog;
        pins = lock.packages;
      };
      pkgsFor = forSystems (system: import nixpkgs {
        inherit system;
        config.allowUnfreePredicate = pkg:
          builtins.elem (lib.getName pkg) [ "crypt" "casket" "thorn" ];
      });
    in {
      packages = forSystems (system:
        let packages = packageSet pkgsFor.${system};
        in packages // { default = packages.blood; });
      overlays.default = final: _prev: {
        bloodPkgs = packageSet final;
      };
      legacyPackages = forSystems (system: packageSet pkgsFor.${system});
      checks = forSystems (system: packageSet pkgsFor.${system});
      formatter = forSystems (system: pkgsFor.${system}.nixfmt);
    };
}
