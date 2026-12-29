{
  pkgs,
  name,
  spec,
  release,
  meta,
  blood,
}:
let
  inherit (pkgs) lib;
  source =
    repo: pin:
    pkgs.fetchFromGitHub {
      owner = "anomalyco";
      inherit repo;
      inherit (pin) rev hash;
    };
  recipe = import (./. + "/${name}.nix") {
    inherit
      pkgs
      source
      release
      blood
      ;
  };
  nativeLibs = recipe.buildInputs or [ ];
in
pkgs.clangStdenv.mkDerivation (
  {
    pname = name;
    inherit (release) version;
    src = source (lib.removePrefix "anomalyco/" spec.repo) release.source;
    inherit meta;
    passthru = lib.optionalAttrs (release ? compiler) { compiler = blood; };
    dontConfigure = true;
    buildPhase = ''
      export HOME="$TMPDIR/home" BLOOD_JOBS="$NIX_BUILD_CORES"
      export BLOOD_CPU=generic BLOOD_OBJ_CACHE=0 BLOOD_CALLS=off
      mkdir -p "$HOME" "$TMPDIR/bin"
      runHook preBuild
      blood --db "$TMPDIR/db" build ${recipe.entry} -o "$TMPDIR/bin/${name}"
      ${lib.optionalString (pkgs.stdenv.hostPlatform.isLinux && nativeLibs != [ ]) ''
        ${lib.getExe pkgs.patchelf} --add-rpath ${lib.makeLibraryPath nativeLibs} "$TMPDIR/bin/${name}"
      ''}
      runHook postBuild
    '';
    installPhase = ''
      runHook preInstall
      install -Dm755 "$TMPDIR/bin/${name}" "$out/bin/${name}"
      for doc in LICENSE THIRD-PARTY-NOTICES.md THIRD_PARTY.md; do
        if [ -f "$doc" ]; then
          install -Dm644 "$doc" "$out/share/doc/${name}/$doc"
        fi
      done
      runHook postInstall
    '';
    doInstallCheck = true;
    installCheckPhase = ''
      "$out/bin/${name}" --version | grep -F "$version"
    '';
  }
  // recipe
  // {
    nativeBuildInputs = [
      blood
      pkgs.makeWrapper
    ]
    ++ (recipe.nativeBuildInputs or [ ]);
  }
)
