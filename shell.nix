# For working on the game: nix-shell, then python3 open_road_trucker.py
{ pkgs ? import <nixpkgs> { } }:
pkgs.mkShell {
  packages = [
    (pkgs.python3.withPackages (ps: [ ps.pygobject3 ]))
    pkgs.gtk3 pkgs.gobject-introspection pkgs.speechd-minimal
    pkgs.gst_all_1.gstreamer pkgs.gst_all_1.gst-plugins-base pkgs.gst_all_1.gst-plugins-good
  ];
}
