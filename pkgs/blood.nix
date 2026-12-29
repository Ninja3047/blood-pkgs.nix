{ lib, stdenvNoCC, fetchurl, fetchFromGitHub, autoPatchelfHook, makeWrapper,
  clang, lld, git, name, spec, pin, release, meta }:
let
  linux = stdenvNoCC.hostPlatform.isLinux;
  source = fetchFromGitHub {
    owner = "anomalyco";
    repo = "blood";
    inherit (release.source) rev hash;
  };
in
stdenvNoCC.mkDerivation {
  pname = "blood";
  inherit (release) version;
  src = fetchurl { inherit (pin) url; sha256 = pin.hash; };
  nativeBuildInputs = [ makeWrapper ] ++ lib.optionals linux [ autoPatchelfHook clang lld git ];
  dontUnpack = true;
  dontBuild = true;
  # The std-store is sealed to the exact compiler binary.
  # Patching it on Linux requires rebuilding the store before installation.
  dontFixup = true;
  dontStrip = true;
  installPhase = ''
    runHook preInstall
    dest="$out/libexec/blood"
    mkdir -p "$dest" "$out/bin"
    tar -xzf "$src" -C "$dest"
    ${lib.optionalString linux ''
      rm -rf "$dest/std-store"
      autoPatchelf "$dest/blood" "$dest/blood-dev"
      mkdir -p "$TMPDIR/blood-home" "$TMPDIR/blood-tmp"
      cp -R --no-preserve=mode ${source} "$TMPDIR/blood-source"
      (
        cd "$TMPDIR/blood-source"
        HOME="$TMPDIR/blood-home" TMPDIR="$TMPDIR/blood-tmp" \
          BLOOD_TOOLCHAIN=local BLOOD_STD_STORE=0 BLOOD_OBJ_CACHE=0 \
          BLOOD_CC=${lib.getExe clang} "$dest/blood" build --std-store "$dest/std-store"
      )
    ''}
    test -s "$dest/std-store/sysroot.k2"
    for program in blood blood-dev; do
      makeWrapper "$dest/$program" "$out/bin/$program" \
        --set-default BLOOD_TOOLCHAIN local --set-default BLOOD_TOOLCHAIN_AUTO 0 \
        ${if linux then "--set-default BLOOD_CC ${lib.getExe clang} --prefix PATH : ${lib.makeBinPath [ clang lld git ]}" else "--suffix PATH : /usr/bin:/bin:/usr/sbin:/sbin"}
    done
    runHook postInstall
  '';
  doInstallCheck = true;
  installCheckPhase = ''
    "$out/bin/blood" --version | grep -F ${lib.escapeShellArg release.version}
  '';
  meta = meta;
}
