{
  lib,
  stdenvNoCC,
  makeWrapper,
  blood,
  name,
  spec,
  release,
  meta,
  tools ? [ ],
}:
let
  app = spec.app or name;
  entry = builtins.replaceStrings [ "-" ] [ "_" ] app;
in
stdenvNoCC.mkDerivation {
  pname = name;
  inherit (release) version;
  inherit (blood) src;
  nativeBuildInputs = [ blood ] ++ lib.optional (tools != [ ]) makeWrapper;
  unpackPhase = ''
    runHook preUnpack
    mkdir -p workspace/apps
    cp -R "$src/std" "$src/pkg" workspace/
    cp -R "$src/apps/${app}" workspace/apps/
    sourceRoot=workspace
    runHook postUnpack
  '';
  dontConfigure = true;
  buildPhase = ''
    runHook preBuild
    export HOME="$TMPDIR/home" BLOOD_CPU=generic BLOOD_JOBS="$NIX_BUILD_CORES"
    export BLOOD_CALLS=off BLOOD_STD_STORE=0 BLOOD_OBJ_CACHE=0
    mkdir -p "$HOME"
    echo 'Workspace { members: ["std", "pkg/**", "apps/${app}"] }' > workspace.blood
    blood --db "$TMPDIR/db" load --stage-only .
    blood --db "$TMPDIR/db" build ${entry}.main -o "$TMPDIR/${name}"
    runHook postBuild
  '';
  installPhase = ''
    runHook preInstall
    install -Dm755 "$TMPDIR/${name}" "$out/bin/${name}"
    install -Dm644 "$src/"{LICENSE,THIRD-PARTY-NOTICES.md,UNICODE-LICENSE.txt} -t "$out/share/doc/${name}"
    ${lib.optionalString (tools != [ ]) ''
      wrapProgram "$out/bin/${name}" --prefix PATH : ${lib.makeBinPath tools}
    ''}
    runHook postInstall
  '';
  doInstallCheck = true;
  installCheckPhase = ''
    "$out/bin/${name}" --version | grep -Fx "${name} $version"
  '';
  inherit meta;
}
