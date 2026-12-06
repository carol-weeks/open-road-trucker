# Open Road Trucker, packaged for Nix and Sona.
# Python and GTK 3. GStreamer plays the engine, rain and sound effects;
# spd-say (speech-dispatcher) speaks. The sound effects are made here, when
# the game is built, so none belong to anyone else.
{ lib, stdenv, python3, gtk3, gobject-introspection, wrapGAppsHook3
, gst_all_1, speechd-minimal }:

let
  python = python3.withPackages (ps: [ ps.pygobject3 ]);
in
stdenv.mkDerivation {
  pname = "open-road-trucker";
  version = "1.0";
  src = ./.;

  nativeBuildInputs = [ gobject-introspection wrapGAppsHook3 ];
  buildInputs = [ gtk3 python gst_all_1.gstreamer gst_all_1.gst-plugins-base gst_all_1.gst-plugins-good ];
  dontWrapGApps = true;

  installPhase = ''
    runHook preInstall
    install -Dm755 open_road_trucker.py $out/bin/open-road-trucker
    substituteInPlace $out/bin/open-road-trucker \
      --replace-fail "#!/usr/bin/env python3" "#!${python}/bin/python3"
    ${python}/bin/python3 open_road_trucker.py --make-sounds $out/share/open-road-trucker/sounds
    install -Dm644 open-road-trucker.desktop $out/share/applications/open-road-trucker.desktop
    install -Dm644 README.md $out/share/doc/open-road-trucker/README.md
    runHook postInstall
  '';

  postFixup = ''
    wrapProgram $out/bin/open-road-trucker "''${gappsWrapperArgs[@]}" \
      --suffix PATH : ${lib.makeBinPath [ speechd-minimal ]} \
      --set OPEN_ROAD_TRUCKER_SOUNDS $out/share/open-road-trucker/sounds
  '';

  meta = {
    description = "An accessible truck driving game you play by ear";
    mainProgram = "open-road-trucker";
    license = lib.licenses.gpl3Plus;
    platforms = lib.platforms.linux;
  };
}
