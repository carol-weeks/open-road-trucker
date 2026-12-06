# Open Road Trucker

An accessible truck driving game for Linux (NixOS) written in Python and GTK3.
Take cargo jobs, drive between towns, mind the speed limits, traffic and fuel,
deliver on time, and save up for bigger trucks.

Made for **blind and sighted players**:

- Every control is on the keyboard.
- A live engine sound rises with your speed and clunks when it changes gear.
- Parking-sensor beeps warn about traffic ahead. They get faster and higher as you get closer.
- Knocks on the left or right speaker mean a car is beside you.
- Spoken alerts (espeak-ng) for road signs, speed cameras, fuel stations, roadworks and the depot.
  Every message also goes to a status line that screen readers such as Orca can read.
- Number keys 1–7 tell you your speed, fuel, distance, traffic, time, the next sign, and damage and money.
- Auto brake assist, large text and high contrast options.

## Features

- 10 towns and 12 cargo types. Some cargo is fragile or hazardous, and some needs a bigger truck.
- 4 trucks to buy, plus engine, fuel tank and eco upgrades.
- Speed zones, speed cameras and fines, roadworks with lane closures, rain and night driving.
- Fuel stations on the road, roadside rescue if you run dry, damage and repairs.
- On-time bonuses, late penalties, a career stats page and a map.
- Sound effects: engine, gear changes, indicators, horn, air brakes, crashes, camera flash,
  low-fuel alarm, refuelling, signs ahead, and a delivery tune.

## Keys while driving

| Key | Action |
|-----|--------|
| Up / Down | target speed +5 / −5 km/h |
| Page Up / Page Down | target speed +20 / −20 |
| Space | air-brake to a stop |
| Left / Right | change lane |
| H | horn (slow cars may move over) |
| R | refuel at a fuel station (right lane, 40 km/h or less) |
| 1–7 | speed, fuel, distance, traffic around you, time left, next sign, damage and money |
| 8 | list all keys |
| F | where you are going |
| M / E / V | sound effects, engine sound, voice on or off |
| S | save |
| P or Esc | pause |
| F1 | help, F6 focus the road |
| Alt+D/J/G/M/S/T/H | Drive, Jobs, Garage, Map, Stats, Settings, Help tabs |

## Build and run on NixOS

```sh
nix-build              # builds ./result/bin/open-road-trucker
./result/bin/open-road-trucker
```

Or for development: `nix-shell --run "python3 open_road_trucker.py"`.

Your saved game is in `~/.local/share/open-road-trucker/save.json`.

## License

Copyright (C) 2026 carol.
This program is free software: you can redistribute it and/or modify it under the terms of the
GNU Affero General Public License version 3 or later. See [LICENSE](LICENSE).
