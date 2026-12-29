{ pkgs, catalog, pins }:
let
  inherit (pkgs) lib;
  system = pkgs.stdenv.hostPlatform.system;
  available = lib.filterAttrs (name: spec:
    builtins.hasAttr system spec.systems &&
    builtins.hasAttr name pins &&
    builtins.hasAttr system pins.${name}.systems
  ) catalog;
  packages = lib.mapAttrs (name: spec:
    let
      release = pins.${name};
      pin = release.systems.${system};
      meta = {
        inherit (spec) description homepage;
        license = if spec.unfree or false then lib.licenses.unfree else lib.licenses.mit;
        platforms = builtins.attrNames release.systems;
        mainProgram = if name == "blood-hex" then "hex" else name;
        sourceProvenance = [ lib.sourceTypes.binaryNativeCode ];
      };
      args = { inherit name spec pin release meta; };
    in
      if name == "blood" then pkgs.callPackage ./blood.nix args
      else if spec.recipe == "hex" then
        if pkgs.stdenv.hostPlatform.isDarwin then pkgs.callPackage ./bundle.nix (args // {
          bundle = "Hex.app";
          programs = { hex = "Contents/MacOS/blood-hex"; blood-hex = "Contents/MacOS/blood-hex"; };
        }) else pkgs.callPackage ./hex-linux.nix args
      else if pkgs.stdenv.hostPlatform.isDarwin && spec ? bundle then
        pkgs.callPackage ./bundle.nix (args // { inherit (spec) bundle programs; })
      else if spec.recipe == "appimage" then pkgs.callPackage ./appimage.nix args
      else pkgs.callPackage ./cli.nix (args // {
        tools = lib.optionals (name == "blood-tools") (map (n: packages.${n}) [
          "bawk" "bdu" "bfd" "bgrep" "bjq"
        ]);
      })
  ) available;
in packages // lib.optionalAttrs (packages ? blood-hex) { hex = packages.blood-hex; }
