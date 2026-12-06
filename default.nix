{ pkgs ? import <nixpkgs> { } }:

pkgs.python3Packages.buildPythonApplication {
  pname = "open-road-trucker";
  version = "1.1.0";
  format = "other";
  src = ./.;

  nativeBuildInputs = [
    (pkgs.wrapGAppsHook3 or pkgs.wrapGAppsHook)
    pkgs.gobject-introspection
  ];
  buildInputs = [
    pkgs.gtk3 pkgs.at-spi2-core pkgs.gsettings-desktop-schemas
    pkgs.gst_all_1.gstreamer pkgs.gst_all_1.gst-plugins-base pkgs.gst_all_1.gst-plugins-good
  ];
  propagatedBuildInputs = [ pkgs.python3Packages.pygobject3 ];

  dontWrapGApps = true;
  installPhase = ''
    install -Dm644 app_voices.py $out/${pkgs.python3.sitePackages}/app_voices.py
    install -Dm755 open_road_trucker.py $out/bin/open-road-trucker
    install -Dm644 open-road-trucker.desktop $out/share/applications/open-road-trucker.desktop
  '';
  preFixup = ''
    makeWrapperArgs+=("''${gappsWrapperArgs[@]}" --prefix PATH : ${pkgs.lib.makeBinPath [ pkgs.espeak-ng pkgs.procps ]})
  '';

  meta = {
    description = "Accessible truck driving game for blind and sighted players";
    license = pkgs.lib.licenses.agpl3Plus;
    mainProgram = "open-road-trucker";
  };
}
