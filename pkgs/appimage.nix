{ lib, appimageTools, fetchurl, name, spec, pin, release, meta }:
let
  src = fetchurl { inherit (pin) url; sha256 = pin.hash; };
  inherit (release) version;
  contents = appimageTools.extract { pname = name; inherit version src; };
in
appimageTools.wrapType2 {
  pname = name;
  inherit version src meta;
  extraPkgs = pkgs: [ pkgs.stdenv.cc.cc.lib ]
    ++ lib.optional (name == "crypt") pkgs.sqlite
    ++ lib.optional (name == "switchblade") pkgs.libpng;
  extraInstallCommands = ''
    test -x ${contents}/AppRun
    mkdir -p "$out/share/applications"
    for file in ${contents}/*.desktop; do
      install -m644 "$file" "$out/share/applications/"
      sed -i -E "s|^Exec=[^ ]+|Exec=$out/bin/${name}|" "$out/share/applications/$(basename "$file")"
    done
    if [ -d ${contents}/usr/share/icons ]; then
      mkdir -p "$out/share/icons"
      cp -r ${contents}/usr/share/icons/. "$out/share/icons/"
    fi
  '';
}
