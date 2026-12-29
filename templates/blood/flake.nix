{
  description = "Blood project development shell";

  nixConfig = {
    extra-substituters = [ "https://blood-pkgs.cachix.org" ];
    extra-trusted-public-keys = [
      "blood-pkgs.cachix.org-1:zCOFgnAGhKNqID4jkOXBGlmc71lxBjZ2oX8RgPP3sf0="
    ];
  };

  inputs.blood-pkgs.url = "github:Ninja3047/blood-pkgs.nix";
  inputs.nixpkgs.follows = "blood-pkgs/nixpkgs";

  outputs = { blood-pkgs, nixpkgs, ... }: {
    devShells = builtins.mapAttrs (system: tools: {
      default = nixpkgs.legacyPackages.${system}.mkShellNoCC {
        # Add other project dependencies here, such as tools.bjq.
        packages = [ tools.blood ];
      };
    }) blood-pkgs.packages;
  };
}
