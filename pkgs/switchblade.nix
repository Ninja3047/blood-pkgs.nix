{
  pkgs,
  blood,
  release,
  ...
}:
let
  inherit (pkgs) lib;
  awslc = pkgs.callPackage ./switchblade-awslc.nix { inherit (release) awslc; };
in
{
  entry = "switchblade.main";
  nativeBuildInputs = with pkgs; [
    pkg-config
    wayland-scanner
  ];
  buildInputs = with pkgs; [
    wayland
    wayland-protocols
    libxkbcommon
    libxcb
    wgpu-native
    cairo
    libpng
    fontconfig
    freetype
    harfbuzz
    zlib
  ];
  preBuild = ''
    bash scripts/write-build-info.sh "$version" stable
    WGPU_NATIVE_PREFIX=${pkgs.wgpu-native.dev} bash libs/gui2/linux/build.sh libs/ui/.build/linux
  '';
  postInstall = ''
    install -Dm644 assets/icons/vamp.png "$out/share/icons/hicolor/512x512/apps/switchblade.png"
    install -Dm644 assets/AppIcon-1024.png "$out/share/icons/hicolor/1024x1024/apps/switchblade.png"
    install -Dm644 libs/bwasm/LICENSE "$out/share/doc/switchblade/bwasm-LICENSE"
    install -Dm644 ${
      pkgs.makeDesktopItem {
        name = "switchblade";
        desktopName = "Switchblade";
        exec = "switchblade %u";
        icon = "switchblade";
        categories = [ "Utility" ];
        mimeTypes = [ "x-scheme-handler/switchblade" ];
        startupWMClass = "switchblade";
      }
    }/share/applications/switchblade.desktop -t "$out/share/applications"
    wrapProgram "$out/bin/switchblade" \
      --prefix PATH : ${
        lib.makeBinPath (
          with pkgs;
          [
            curl
            xdg-utils
            wl-clipboard
          ]
        )
      } \
      --prefix LD_LIBRARY_PATH : ${
        lib.makeLibraryPath (
          with pkgs;
          [
            wgpu-native
            vulkan-loader
            libglvnd
          ]
        )
      }
  '';
}
// lib.optionalAttrs (release ? awslc) {
  env = {
    SWITCHBLADE_BLOOD = lib.getExe blood;
    BLOOD_STD_STORE = "${blood}/libexec/blood/std-store";
    BLOOD_OFFLINE = "1";
    NIX_CFLAGS_COMPILE = "-isystem ${awslc}/include";
    NIX_LDFLAGS = "-L${awslc}/lib";
  };
  postPatch = ''
    # Use the locked Blood packages as workspace members and link the source-built libraries.
    mkdir -p pkg
    cp -R ${blood.src}/pkg/crypto pkg/
    chmod -R u+w pkg/crypto
    substituteInPlace workspace.blood --replace-fail 'members: [' 'members: ["pkg/**", '
    substituteInPlace src/package.blood libs/switchblade_crypto/package.blood \
      --replace-fail ', source: .Blood' ""
    sed -i '/^ *archives: \[$/,/^ *\]$/d' pkg/crypto/awslc/package.blood
    rm package.lock
  '';
  preInstall = ''
    install -Dm644 ${blood.src}/LICENSE "$out/share/doc/switchblade/blood-LICENSE"
    install -Dm644 ${awslc}/licenses/* -t "$out/share/doc/switchblade"
  '';
}
