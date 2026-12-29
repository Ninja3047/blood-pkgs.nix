{
  pkgs,
  catalog,
  pins,
}:
let
  inherit (pkgs) lib;
  system = pkgs.stdenv.hostPlatform.system;
  compiler =
    release:
    pkgs.callPackage ./blood.nix {
      inherit release;
      meta = {
        inherit (catalog.blood) description homepage;
        license = lib.licenses.mit;
        platforms = builtins.attrNames release.systems;
        mainProgram = "blood";
      };
    };
  available = lib.filterAttrs (
    name: spec:
    if spec.kind == "blood-tool" then
      pins.blood.tools ? ${name}
    else
      builtins.hasAttr system spec.systems && builtins.hasAttr name pins
  ) catalog;
  packages = lib.mapAttrs (
    name: spec:
    let
      isTool = spec.kind == "blood-tool";
      isBundle = pkgs.stdenv.hostPlatform.isDarwin && spec ? bundle;
      release = if isTool then { version = pins.blood.tools.${name}; } else pins.${name};
      meta = {
        inherit (spec) description homepage;
        license = lib.licenses.mit;
        platforms = builtins.attrNames (if isTool then catalog.blood.systems else spec.systems);
        mainProgram = if name == "blood-hex" then "hex" else name;
        sourceProvenance = [
          (if isBundle then lib.sourceTypes.binaryNativeCode else lib.sourceTypes.fromSource)
        ];
      };
      args = {
        inherit
          name
          spec
          release
          meta
          ;
      };
    in
    if name == "blood" then
      compiler release
    else if isBundle then
      pkgs.callPackage ./bundle.nix args
    else if isTool then
      pkgs.callPackage ./blood-tool.nix (
        args
        // {
          inherit (packages) blood;
          tools = lib.optionals (name == "blood-tools") (
            map (n: packages.${n}) [
              "bawk"
              "bdu"
              "bfd"
              "bgrep"
              "bjq"
            ]
          );
        }
      )
    else
      import ./source.nix (
        args
        // {
          inherit pkgs;
          blood = if release ? compiler then compiler release.compiler else packages.blood;
        }
      )
  ) available;
in
packages // lib.optionalAttrs (packages ? blood-hex) { hex = packages.blood-hex; }
