{ pkgs, ... }:
let
  inherit (pkgs) lib;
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
