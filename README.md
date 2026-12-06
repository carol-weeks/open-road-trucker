# Open Road Trucker

An accessible truck driving game you play by ear, made for Sona and the
Linda screen reader. It works on any Linux desktop with GTK 3 and
speech-dispatcher.

Haul cargo between ten towns. Earn money, buy four trucks and upgrade them.
Watch out for traffic, speed cameras and roadworks, drive through rain and
at night, and keep an eye on your fuel.

## What's in the game

- Cargo jobs between 10 towns: furniture, fresh produce, steel coils,
  electronics, lumber, medical supplies and more. Longer, heavier and
  urgent loads pay more. Fragile cargo loses more pay when the truck is
  damaged. Deliver on time with no damage or fines for a 10 percent bonus.
- 4 trucks: the Old Hauler you start with, the Road Runner, the Highway
  King and the Titan Heavy. Each has its own top speed, pull, fuel tank,
  fuel economy and most cargo it can carry.
- Upgrades: engine tune (three levels), a bigger fuel tank, rain tires and
  bright headlights.
- Traffic in two lanes, with beeps that get faster as you close in on a
  slower vehicle, and a whoosh on the side of anything you pass.
- Speed cameras, roadworks with a closed lane, town speed limits.
- Fuel stations on the highway, a fuel gauge, and a tow if you run dry.
- Rain (turn on the wipers, and brake earlier) and night (turn on the
  headlights).
- An engine that climbs through the gears with your speed, rain on the
  windscreen, horns, air brakes, crashes and more. All sounds are made by
  the game itself.
- The garage for fuel, repairs and upgrades; the truck dealer; resting
  until morning.
- Your game is saved in `~/.local/share/open-road-trucker/save.json`.

## Keys while driving

- Up arrow, held: gas. Down arrow, held: brake.
- Left and Right arrows: change lane.
- C: cruise control on or off, at your speed.
- Space: horn. L: headlights. W: wipers.
- F: pull into a fuel station, below 30 miles per hour.
- S: speed and speed limit. D: distance to go. T: time and time left.
  G: fuel gauge. I: everything at once. N: what's next on the road.
- R: repeat the last message. Escape or P: pause. F1: the list of keys.

Everywhere else, the game is made of ordinary buttons: Tab and the arrow
keys move between them, and Enter or Space presses one.

## Installing on Sona

    ./install-local.sh

It appears in the menu under Games. To remove it: `./install-local.sh remove`.

## Building and testing

- `nix-build` builds the game into `result/bin/open-road-trucker`.
- `python3 open_road_trucker.py --self-test` lets a robot driver make six
  deliveries, with no screen and no sound, and checks buying, upgrades,
  saving and the sounds.

## License

GPL-3.0-or-later. The sounds are made by the game and are free for anyone
to use.
