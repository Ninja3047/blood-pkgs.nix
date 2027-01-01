{
  pkgs,
  source,
  release,
  ...
}:
let
  inherit (pkgs) lib;
  sdk = source "blood" release.sdk;
  transcribe = pkgs.stdenv.mkDerivation {
    pname = "hex-transcribe";
    version = builtins.substring 0 12 release.transcribe.rev;
    src = source "transcribe.cpp" release.transcribe;
    nativeBuildInputs = [
      pkgs.cmake
      pkgs.ninja
    ];
    preConfigure = ''
      # Keep transcribe's __FILE__ diagnostics independent of the builder's temporary directory.
      export NIX_CFLAGS_COMPILE="$NIX_CFLAGS_COMPILE -ffile-prefix-map=$PWD=."
    '';
    cmakeFlags = [
      "-DCMAKE_POSITION_INDEPENDENT_CODE=ON"
      "-DTRANSCRIBE_BUILD_SHARED=OFF"
      "-DTRANSCRIBE_BUILD_TESTS=OFF"
      "-DTRANSCRIBE_BUILD_EXAMPLES=OFF"
      "-DTRANSCRIBE_BUILD_TOOLS=OFF"
      "-DTRANSCRIBE_USE_OPENMP=OFF"
      "-DTRANSCRIBE_USE_SYSTEM_BLAS=OFF"
      "-DTRANSCRIBE_METAL=OFF"
      "-DTRANSCRIBE_VULKAN=OFF"
      "-DBUILD_SHARED_LIBS=OFF"
      "-DGGML_NATIVE=OFF"
      "-DGGML_CCACHE=OFF"
    ];
    postInstall = ''
      for archive in transcribe ggml ggml-cpu ggml-base; do
        if [ ! -f "$out/lib/lib$archive.a" ]; then
          install -Dm644 "$(find . -name "lib$archive.a" -print -quit)" -t "$out/lib"
        fi
      done
    '';
  };
  runtimeLibs = with pkgs; [
    vulkan-loader
    libglvnd
    alsa-lib
    libpulseaudio
    dbus
    pipewire
    libx11
    libxcb
    libxext
    libxi
    libxrandr
    libxtst
    wayland
    libxkbcommon
    wgpu-native
  ];
in
{
  entry = "hex_cmd.main";
  nativeBuildInputs = [ pkgs.pkg-config ];
  buildInputs = with pkgs; [
    transcribe
    stdenv.cc.cc.lib
    libxcb
    wayland
    wgpu-native
    libxkbcommon
    fontconfig
    freetype
    harfbuzz
  ];
  postPatch = ''
    mkdir -p pkg
    cp -R ${sdk}/pkg/{abi,color,gpu,motion,objc,ui,bsqlite,verify,image} pkg/
  '';
  preBuild = ''
    export NIX_CFLAGS_COMPILE="$NIX_CFLAGS_COMPILE $(pkg-config --cflags freetype2 harfbuzz)"
    export NIX_LDFLAGS="$NIX_LDFLAGS -lwgpu_native $(pkg-config --libs freetype2 harfbuzz fontconfig xcb xcb-randr wayland-client xkbcommon)"
    blood --db "$TMPDIR/db" load --stage-only .
  '';
  postBuild = ''
    dsp=hex.dsp.c
    if [ -f libs/hex_dsp/package.blood ]; then
      dsp=hex_dsp.c
    fi
    blood --db "$TMPDIR/db" build "$dsp" --emit cdylib -o "$TMPDIR/libhex_dsp.so"
  '';
  postInstall = ''
    install -Dm755 "$TMPDIR/libhex_dsp.so" -t "$out/lib"
    res="$out/share/blood-hex"
    mkdir -p "$res/shaders"
    cp -R resources/icons resources/sounds LICENSE THIRD_PARTY_NOTICES.md "$res/"
    cp pkg/ui/linux/shaders.wgsl.inc shaders/{hex_hud,keycap,app_icon}.wgsl "$res/shaders/"
    echo "$version" > "$res/VERSION"
    install -Dm644 resources/icons/ruby.png "$out/share/icons/hicolor/512x512/apps/blood-hex.png"
    wrapProgram "$out/bin/blood-hex" \
      --prefix PATH : ${
        lib.makeBinPath (
          with pkgs;
          [
            curl
            wl-clipboard
            wtype
            ydotool
            xdg-utils
            ffmpeg
            pipewire
          ]
        )
      } \
      --prefix LD_LIBRARY_PATH : "$out/lib:${lib.makeLibraryPath runtimeLibs}"
    ln -s blood-hex "$out/bin/hex"
    install -Dm644 ${
      pkgs.makeDesktopItem {
        name = "blood-hex";
        desktopName = "Blood Hex";
        exec = "blood-hex";
        icon = "blood-hex";
        categories = [
          "Utility"
          "AudioVideo"
          "Audio"
        ];
      }
    }/share/applications/blood-hex.desktop -t "$out/share/applications"
  '';
  installCheckPhase = ''
    test -s "$out/lib/libhex_dsp.so"
    "$out/bin/hex" --version
  '';
}
