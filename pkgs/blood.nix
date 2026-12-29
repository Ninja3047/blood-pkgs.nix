{
  lib,
  stdenvNoCC,
  fetchurl,
  fetchFromGitHub,
  patchelf,
  makeWrapper,
  clang,
  apple-sdk_15,
  lld,
  git,
  release,
  meta,
}:
let
  linux = stdenvNoCC.hostPlatform.isLinux;
  darwin = stdenvNoCC.hostPlatform.isDarwin;
  # Blood targets arm64-apple-macosx15.0. Match the deployment target in Nix's Clang wrapper.
  darwinFlags = lib.optionalString darwin (
    " --set-default SDKROOT ${apple-sdk_15.sdkroot}"
    + " --set MACOSX_DEPLOYMENT_TARGET 15.0"
    + " --set MACOSX_DEPLOYMENT_TARGET_${clang.suffixSalt} 15.0"
  );
  pin = release.systems.${stdenvNoCC.hostPlatform.system};
  seed = fetchurl {
    inherit (pin) url;
    sha256 = pin.hash;
  };
  toolchain = [
    clang
    git
  ]
  ++ lib.optional linux lld;
in
stdenvNoCC.mkDerivation {
  pname = "blood";
  inherit (release) version;
  src = fetchFromGitHub {
    owner = "anomalyco";
    repo = "blood";
    inherit (release.source) rev hash;
  };

  nativeBuildInputs = [ makeWrapper ] ++ toolchain ++ lib.optional linux patchelf;
  buildInputs = lib.optional darwin apple-sdk_15;
  # The std-store is sealed to the exact compiler binary.
  dontFixup = true;
  disallowedReferences = [ seed ];
  buildPhase = ''
    runHook preBuild
    export HOME="$TMPDIR/home" BLOOD_CC=${lib.getExe clang}
    export BLOOD_TOOLCHAIN=local BLOOD_TOOLCHAIN_AUTO=0 BLOOD_CALLS=off
    export BLOOD_STD_STORE=0 BLOOD_OBJ_CACHE=0 BLOOD_DIRECT_LD=0
    export BLOOD_CPU=generic BLOOD_JOBS="$NIX_BUILD_CORES"
    mkdir -p "$HOME" "$TMPDIR/seed" "$TMPDIR/bin"
    tar -xzf ${seed} -C "$TMPDIR/seed" blood
    ${lib.optionalString linux ''
      patchelf --set-interpreter ${clang.bintools.dynamicLinker} \
        --set-rpath ${clang.libc}/lib "$TMPDIR/seed/blood"
    ''}

    sh tools/stage-bootstrap-ws.sh "$TMPDIR/bootstrap"
    (cd "$TMPDIR/bootstrap"
      "$TMPDIR/seed/blood" --db "$TMPDIR/compiler-db" build blood.drive.main -o "$TMPDIR/bin/blood"
    )
    "$TMPDIR/bin/blood" --version | grep -F "blood $version"
    "$TMPDIR/bin/blood" build --std-store "$TMPDIR/bin/std-store"
    test -s "$TMPDIR/bin/std-store/sysroot.k2"

    mkdir -p "$TMPDIR/dev/pkg" "$TMPDIR/dev/apps"
    cp -R std "$TMPDIR/dev/"
    cp -R pkg/binfmt pkg/tar "$TMPDIR/dev/pkg/"
    cp -R apps/bdev "$TMPDIR/dev/apps/"
    (cd "$TMPDIR/dev"
      echo 'Workspace { members: ["std", "pkg/binfmt", "pkg/tar", "apps/bdev"] }' > workspace.blood
      "$TMPDIR/bin/blood" --db "$TMPDIR/dev-db" build bdev.main -o "$TMPDIR/bin/blood-dev"
    )
    sh tools/stage-compiler-share.sh --stage --root "$PWD" --version "$version" \
      --bdev "$TMPDIR/bin/blood-dev" --share-out "$TMPDIR/bin/share" \
      --readme-out "$TMPDIR/bin/README.md"
    runHook postBuild
  '';

  installPhase = ''
    runHook preInstall
    dest="$out/libexec/blood"
    mkdir -p "$dest" "$out/bin"
    cp -R "$TMPDIR/bin/"{blood,blood-dev,std-store,share,README.md} \
      LICENSE UNICODE-LICENSE.txt THIRD-PARTY-NOTICES.md "$dest"
    for program in blood blood-dev; do
      makeWrapper "$dest/$program" "$out/bin/$program" \
        --set-default BLOOD_TOOLCHAIN local --set-default BLOOD_TOOLCHAIN_AUTO 0 \
        --set-default BLOOD_CC ${lib.getExe clang} --set-default BLOOD_DIRECT_LD 0 \
        --prefix PATH : ${lib.makeBinPath toolchain}${darwinFlags}
    done
    runHook postInstall
  '';
  doInstallCheck = true;
  installCheckPhase = ''
    "$out/bin/blood" --version | grep -F "blood $version"
    "$out/bin/blood-dev" --version
  '';
  meta = meta // {
    sourceProvenance = [ lib.sourceTypes.fromSource ];
  };
}
