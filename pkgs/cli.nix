{ lib, stdenv, fetchurl, autoPatchelfHook, makeWrapper, ffmpeg_8, shaderc,
  cairo, fontconfig, freetype, fribidi, harfbuzz, libGLU, libexif, libpng,
  libx11, libxcb, libxkbcommon, wayland, zlib, libglvnd, vulkan-loader, openssl,
  name, spec, pin, release, meta, tools ? [ ] }:
let
  linux = stdenv.hostPlatform.isLinux;
  isBloodshot = spec.recipe == "bloodshot";
  bloodshotLibs = [ cairo ffmpeg_8 fontconfig freetype fribidi harfbuzz libGLU
    libexif libpng libx11 libxcb libxkbcommon wayland zlib libglvnd vulkan-loader ];
in
stdenv.mkDerivation {
  pname = name;
  inherit (release) version;
  src = fetchurl { inherit (pin) url; sha256 = pin.hash; };
  nativeBuildInputs = [ makeWrapper ] ++ lib.optionals linux [ autoPatchelfHook ];
  buildInputs = lib.optionals linux [ stdenv.cc.cc.lib zlib openssl ]
    ++ lib.optionals (linux && isBloodshot) [
      cairo ffmpeg_8 fontconfig freetype fribidi harfbuzz libGLU libexif
      libpng libx11 libxcb libxkbcommon wayland
    ];
  runtimeDependencies = lib.optionals (linux && isBloodshot)
    (map lib.getLib [ libglvnd vulkan-loader wayland ]);
  dontUnpack = true;
  dontBuild = true;
  dontStrip = true;
  dontFixup = !linux;
  installPhase = ''
    runHook preInstall
    mkdir -p unpack "$out/bin" "$out/share/doc/${name}"
    tar -xzf "$src" -C unpack
    # Official tarballs normally contain the executable at their root.
    mapfile -t binaries < <(find unpack -type f -name ${lib.escapeShellArg name})
    if [ "''${#binaries[@]}" -ne 1 ]; then
      echo "Expected exactly one ${name} executable in release archive" >&2
      exit 1
    fi
    install -m755 "''${binaries[0]}" "$out/bin/${name}"
    for doc in LICENSE README.md THIRD-PARTY-NOTICES.md; do
      test ! -f "unpack/$doc" || install -m644 "unpack/$doc" "$out/share/doc/${name}/"
    done
    ${lib.optionalString (tools != [ ]) ''
      wrapProgram "$out/bin/${name}" --prefix PATH : ${lib.makeBinPath tools}
    ''}
    ${lib.optionalString (linux && isBloodshot) ''
      wrapProgram "$out/bin/bloodshot" --prefix PATH : ${lib.makeBinPath [ ffmpeg_8 shaderc ]} \
        --prefix LD_LIBRARY_PATH : ${lib.makeLibraryPath bloodshotLibs}
    ''}
    runHook postInstall
  '';
  doInstallCheck = true;
  installCheckPhase = ''
    runHook preInstallCheck
    "$out/bin/${name}" --version | grep -F ${lib.escapeShellArg release.version}
    runHook postInstallCheck
  '';
  meta = meta;
}
