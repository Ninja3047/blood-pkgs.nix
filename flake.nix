{
  description = "Automatically updated Nix packages for Anomaly's Blood software";

  nixConfig = {
    extra-substituters = [ "https://blood-pkgs.cachix.org" ];
    extra-trusted-public-keys = [
      "blood-pkgs.cachix.org-1:zCOFgnAGhKNqID4jkOXBGlmc71lxBjZ2oX8RgPP3sf0="
    ];
  };

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixpkgs-unstable";

  outputs =
    { nixpkgs, ... }:
    let
      inherit (nixpkgs) lib;
      systems = [
        "aarch64-darwin"
        "aarch64-linux"
        "x86_64-linux"
      ];
      forSystems = lib.genAttrs systems;
      catalog = builtins.fromJSON (builtins.readFile ./catalog.json);
      lock = builtins.fromJSON (builtins.readFile ./pins.json);
      packageSet =
        pkgs:
        import ./pkgs {
          inherit pkgs catalog;
          pins = lock.packages;
        };
      pkgsFor = forSystems (system: import nixpkgs { inherit system; });
      tools = forSystems (system: packageSet pkgsFor.${system});
      packages = forSystems (system: tools.${system} // { default = tools.${system}.blood; });
    in
    {
      inherit packages;
      apps = forSystems (
        system:
        lib.mapAttrs (_: pkg: {
          type = "app";
          program = lib.getExe pkg;
          meta.description = pkg.meta.description;
        }) packages.${system}
      );

      devShells = forSystems (
        system:
        let
          pkgs = pkgsFor.${system};
        in
        {
          default = pkgs.mkShellNoCC {
            packages = with tools.${system}; [
              blood
              blood-tools
              bawk
              bcsv
              bdiff
              bdu
              bfd
              bgrep
              bjq
              bpm
              bsort
              btoml
            ];
          };
          maintainer = pkgs.mkShellNoCC {
            packages = [
              pkgs.python3
              pkgs.actionlint
              pkgs.nixfmt
            ];
          };
        }
      );

      templates.default = {
        path = ./templates/blood;
        description = "A project shell with a pinned Blood compiler";
      };

      overlays.default = final: _prev: {
        bloodPkgs = packageSet final;
      };
      legacyPackages = tools;
      checks = forSystems (
        system:
        let
          pkgs = pkgsFor.${system};
          pinned = lib.filterAttrs (name: pkg: name != "hex" && pkg ? compiler) tools.${system};
        in
        tools.${system}
        // lib.mapAttrs' (name: pkg: lib.nameValuePair "${name}-compiler" pkg.compiler) pinned
        // lib.optionalAttrs pkgs.stdenv.hostPlatform.isDarwin {
          # Launch signed apps after Nix has finished registering their bundles.
          hex-version = pkgs.testers.testVersion { package = tools.${system}.hex; };
          switchblade-version = pkgs.testers.testVersion { package = tools.${system}.switchblade; };
        }
        // {
          updater =
            pkgs.runCommand "blood-updater-checks"
              {
                nativeBuildInputs = [
                  pkgs.python3
                  pkgs.actionlint
                ];
              }
              ''
                cd ${./.}
                python3 -B -m unittest discover -s tests -v
                python3 -B scripts/update.py --check
                actionlint .github/workflows/*.yml
                touch "$out"
              '';
        }
      );
      formatter = forSystems (system: pkgsFor.${system}.nixfmt);
    };
}
