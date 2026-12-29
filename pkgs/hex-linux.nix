{ lib, stdenv, fetchurl, dpkg, autoPatchelfHook, makeWrapper,
  curl, wl-clipboard, wtype, ydotool, xdg-utils, ffmpeg, pipewire,
  alsa-lib, libpulseaudio, dbus, wayland, libxkbcommon, libxcb, libx11,
  libxext, libxi, libxrandr, libxtst, fontconfig, freetype, harfbuzz,
  vulkan-loader, libglvnd, name, spec, pin, release, meta }:
let
  runtimeLibs = map lib.getLib [
    vulkan-loader libglvnd alsa-lib libpulseaudio dbus pipewire libx11 libxcb wayland
  ];
in
stdenv.mkDerivation {
  pname = name;
  inherit (release) version;
  src = fetchurl { inherit (pin) url; sha256 = pin.hash; };
  nativeBuildInputs = [ dpkg autoPatchelfHook makeWrapper ];
  buildInputs = [
    stdenv.cc.cc.lib alsa-lib libpulseaudio dbus wayland libxkbcommon libxcb
    libx11 libxext libxi libxrandr libxtst fontconfig freetype harfbuzz
    vulkan-loader libglvnd pipewire
  ];
  runtimeDependencies = runtimeLibs;
  dontUnpack = true;
  dontBuild = true;
  dontStrip = true;
  installPhase = ''
    runHook preInstall
    dpkg-deb -x "$src" extracted
    mkdir -p "$out/libexec" "$out/bin" "$out/share"
    cp -a extracted/opt/blood-hex "$out/libexec/"
    cp -a extracted/usr/share/. "$out/share/"
    makeWrapper "$out/libexec/blood-hex/bin/blood-hex" "$out/bin/blood-hex" \
      --prefix PATH : ${lib.makeBinPath [ curl wl-clipboard wtype ydotool xdg-utils ffmpeg pipewire ]} \
      --prefix LD_LIBRARY_PATH : ${lib.makeLibraryPath runtimeLibs}
    ln -s blood-hex "$out/bin/hex"
    substituteInPlace "$out/share/applications/blood-hex.desktop" \
      --replace-fail "/usr/bin/blood-hex" "$out/bin/blood-hex"
    runHook postInstall
  '';
  preFixup = ''
    addAutoPatchelfSearchPath "$out/libexec/blood-hex/lib"
  '';
  meta = meta // { mainProgram = "hex"; };
}
