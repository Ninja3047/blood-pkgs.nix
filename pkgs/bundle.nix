{ lib, stdenvNoCC, fetchurl, unzip, name, spec, pin, release, meta, bundle, programs }:
stdenvNoCC.mkDerivation {
  pname = name;
  inherit (release) version;
  src = fetchurl { inherit (pin) url; sha256 = pin.hash; };
  nativeBuildInputs = [ unzip ];
  dontUnpack = true;
  dontBuild = true;
  # Developer ID signatures include the bundle contents; never modify them.
  dontFixup = true;
  installPhase = ''
    runHook preInstall
    mkdir -p "$out/Applications" "$out/bin"
    unzip -q "$src" -d "$out/Applications"
    test -d "$out/Applications/${bundle}"
    ${lib.concatStringsSep "\n" (lib.mapAttrsToList (command: relative: ''
      test -x "$out/Applications/${bundle}/${relative}"
      ln -s "$out/Applications/${bundle}/${relative}" "$out/bin/${command}"
    '') programs)}
    runHook postInstall
  '';
  meta = meta // { mainDarwinApp = bundle; };
}
