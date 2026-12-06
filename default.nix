# Build with: nix-build    (the game ends up in result/bin/open-road-trucker)
{ pkgs ? import <nixpkgs> { } }:
pkgs.callPackage ./package.nix { }
