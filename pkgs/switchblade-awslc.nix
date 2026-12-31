{
  lib,
  stdenv,
  fetchFromGitHub,
  cmake,
  go,
  ninja,
  perl,
  python3,
  awslc,
}:
let
  target = if stdenv.hostPlatform.isAarch64 then "linux-arm64" else "linux-x64";
  aws = fetchFromGitHub {
    owner = "aws";
    repo = "aws-lc";
    inherit (awslc.aws) rev hash;
  };
  argon2 = fetchFromGitHub {
    owner = "P-H-C";
    repo = "phc-winner-argon2";
    inherit (awslc.argon2) rev hash;
  };
in
stdenv.mkDerivation {
  pname = "switchblade-awslc";
  inherit (awslc) version;
  src = fetchFromGitHub {
    owner = "anomalyco";
    repo = "awslc";
    inherit (awslc.source) rev hash;
  };
  nativeBuildInputs = [
    cmake
    go
    ninja
    perl
    python3
  ];
  # Match the GCC flags used by Nixpkgs for AWS-LC.
  env.CFLAGS = lib.optionalString stdenv.cc.isGNU "-Wno-error=stringop-overflow";
  dontConfigure = true;
  postPatch = ''
    # Keep Anomaly's symbol prefixing and smoke tests, using Nix's verified sources.
    substituteInPlace scripts/build.py \
      --replace-fail 'fetch_and_verify("aws-lc", awslc_spec, awslc_src, args.skip_fetch)' \
        'assert awslc_spec["commit"] == "${awslc.aws.rev}"' \
      --replace-fail 'fetch_and_verify("argon2", argon2_spec, argon2_src, args.skip_fetch)' \
        'assert argon2_spec["commit"] == "${awslc.argon2.rev}"'
    mkdir -p .build/src
    cp -R ${aws} .build/src/aws-lc
    chmod -R u+w .build/src/aws-lc
    ln -s ${argon2} .build/src/argon2
  '';
  buildPhase = ''
    export HOME="$TMPDIR/home" GOPROXY=off
    export CMAKE_BUILD_PARALLEL_LEVEL="$NIX_BUILD_CORES"
    export NIX_CFLAGS_COMPILE="$NIX_CFLAGS_COMPILE -ffile-prefix-map=$PWD=."
    python3 scripts/build.py --target ${target} --skip-fetch
  '';
  installPhase = ''
    mkdir -p "$out"
    cp -r .build/${target}/stage/awslc-$version-${target}/{include,lib,licenses} "$out/"
  '';
}
