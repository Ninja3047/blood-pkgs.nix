{ pkgs, blood, ... }:
let
  inherit (pkgs) lib;
  linux = pkgs.stdenv.hostPlatform.isLinux;
  libs = with pkgs; [
    cairo
    ffmpeg_8
    fontconfig
    freetype
    fribidi
    harfbuzz
    libGLU
    libexif
    libpng
    libx11
    libxcb
    libxkbcommon
    wayland
    zlib
    libglvnd
    vulkan-loader
    wgpu-native
  ];
in
{
  entry = "bloodshot.cli.main";
  nativeBuildInputs = [
    pkgs.rsync
    pkgs.pkg-config
  ];
  buildInputs = lib.optionals linux libs;
  postPatch = ''
    substituteInPlace scripts/sync-upstream.sh --replace-fail "rsync -a " "rsync -a --chmod=Du+w "
  '';
  preBuild = ''
    BLOOD_BIN=${blood}/libexec/blood/blood BLOOD_REPO=${blood.src} bash scripts/sync-upstream.sh
    substituteInPlace src/cli/bloodshot.blood \
      --replace-fail 'BLOODSHOT_VERSION: str = "0.0.0-local"' "BLOODSHOT_VERSION: str = \"$version\"" \
      --replace-fail 'BLOODSHOT_CHANNEL: str = "dev"' 'BLOODSHOT_CHANNEL: str = "stable"'
    ${lib.optionalString linux ''
      export NIX_CFLAGS_COMPILE="$NIX_CFLAGS_COMPILE $(pkg-config --cflags freetype2 harfbuzz fribidi cairo)"
    ''}
  '';
  postInstall = lib.optionalString linux ''
    wrapProgram "$out/bin/bloodshot" --prefix PATH : ${
      lib.makeBinPath [
        pkgs.ffmpeg_8
        pkgs.shaderc
      ]
    } \
      --prefix LD_LIBRARY_PATH : ${lib.makeLibraryPath libs}
  '';
}
