#!/usr/bin/env python3
"""Open Road Trucker - an accessible truck driving game for GTK3.

Pick up cargo jobs, drive your truck between towns, watch your speed,
fuel and the traffic, and deliver on time to earn money for bigger trucks.

Built for blind and sighted players:
  * every control works from the keyboard
  * a live engine sound rises and falls with your speed
  * parking-sensor beeps warn you about traffic ahead, panned left/right
    for cars beside you
  * road signs, fuel stations, cameras and the depot are spoken aloud
    (espeak-ng) and sent to screen readers such as Orca
  * large text and high contrast options

Copyright (C) 2026 carol. Licensed under the GNU AGPL version 3 or later.
"""

import json
import math
import os
import random
import shutil
import subprocess
import sys
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

import app_voices  # noqa: E402

try:
    gi.require_version("Gst", "1.0")
    from gi.repository import Gst  # noqa: E402
    Gst.init(None)
except (ValueError, ImportError):
    Gst = None

APP_NAME = "Open Road Trucker"
DATA_DIR = os.path.join(GLib.get_user_data_dir(), "open-road-trucker")
SAVE_FILE = os.path.join(DATA_DIR, "save.json")

# --------------------------------------------------------------------------
# Game data
# --------------------------------------------------------------------------
CITIES = {
    "Maple Ridge": (0, 0), "Ironport": (9, 2), "Cedar Falls": (4, 8),
    "Sunvale": (13, 9), "Harbor Point": (-6, 6), "Redstone": (7, -6),
    "Lakeshore": (-4, -7), "Pine Junction": (15, -3), "Granite City": (-10, -1),
    "Westbrook": (2, 14),
}

# name, class needed, pay per km, weight (0-1), fragile, hazardous
CARGO = [
    ("Groceries", 1, 260, 0.30, False, False),
    ("Furniture", 1, 280, 0.35, True, False),
    ("Mail and parcels", 1, 250, 0.20, False, False),
    ("Fresh fruit", 1, 300, 0.30, True, False),
    ("Lumber", 2, 330, 0.55, False, False),
    ("Fuel tanker", 2, 420, 0.60, False, True),
    ("Glass panels", 2, 400, 0.45, True, False),
    ("New cars", 3, 470, 0.65, True, False),
    ("Steel beams", 3, 450, 0.80, False, False),
    ("Chemicals", 3, 540, 0.60, False, True),
    ("Wind turbine blade", 4, 650, 0.85, True, False),
    ("Mining excavator", 4, 700, 1.00, False, False),
]

# name, class, price, top speed km/h, acceleration km/h per second, tank litres,
# litres per km, paint colour, description
TRUCKS = [
    ("Rookie 200", 1, 0, 95, 7.0, 120, 7.5, (0.85, 0.15, 0.15),
     "A small red starter truck. Slow but reliable."),
    ("Road Hauler", 2, 14000, 105, 8.5, 160, 7.0, (0.10, 0.35, 0.85),
     "A blue mid-size truck that can pull lumber, glass and fuel tankers."),
    ("Highway King", 3, 38000, 115, 10.0, 200, 6.5, (0.95, 0.70, 0.05),
     "A big yellow rig for cars, steel and chemicals."),
    ("Titan XL", 4, 85000, 125, 11.5, 260, 6.0, (0.15, 0.60, 0.25),
     "A huge green heavy-haul tractor for oversized loads."),
]

UPGRADES = {
    "engine": ("Engine tune", "Faster acceleration and plus 5 km/h top speed per level.", 3000),
    "tank": ("Bigger fuel tank", "Plus 40 litres of fuel per level.", 2000),
    "eco": ("Eco kit", "Uses 8 percent less fuel per level.", 2500),
}
MAX_UPGRADE = 3
FUEL_PRICE = 2.10       # dollars per litre
REPAIR_PRICE = 45       # dollars per percent of damage
LANES = 3               # lanes in your direction, 0 = left, 2 = right
SIDE_NAMES = {0: "left lane", 1: "middle lane", 2: "right lane"}

HELP_TEXT = """Driving keys (click the road or press F6 to put the focus on it):
Up arrow: go 5 km/h faster.  Down arrow: go 5 km/h slower.
Page Up or Page Down: change your speed by 20 km/h.
Space: brake to a stop.   Left and Right arrows: change lanes.
H: horn.   R: pull in for fuel at a fuel station.
1: speed.  2: fuel.  3: distance to the depot.  4: traffic around you.
5: time left.  6: the next road sign or stop.  7: damage and money.
8: list every key.  M: sound on or off.  E: engine sound on or off.
V: built-in voice on or off.  S: save the game.  F: what town you are driving to.
P or Escape: pause.   F1: this help.   F6: put the focus back on the road.
Alt+D, J, G, M, S, T, H: go to the Drive, Jobs, Garage, Map, Stats, Settings or Help tab.

How to drive:
You set a target speed and the truck speeds up or slows down by itself.
Stay at or below the speed limit, or speed cameras will fine you.
Beeps mean a vehicle is ahead in your lane. Faster, higher beeps mean it is closer.
Slow down or change lanes to pass it. A low knock on the left or right
means a car is beside you there, so you cannot move into that lane.
Fuel stations are on the right. Move into the right lane, slow to 40 or less,
and press R when you are told the station is here.
At the end, stop in the depot bay to deliver. Deliver on time for a bonus.
Sounds: the engine hum gets higher as you go faster, and clunks when it changes gear.
Clicking means your indicator is on. A hiss is the air brake. A ding means a road sign
is coming up. A camera flash with a high beep means a speeding fine. Three beeps mean
low fuel. A rumble means you tried to move into a closed lane or off the road.
A glugging sound is fuel going in. A tune plays when you deliver."""


def money(v):
    return f"${v:,.0f}"


def city_distance(a, b):
    (x1, y1), (x2, y2) = CITIES[a], CITIES[b]
    return round(max(2.5, math.hypot(x1 - x2, y1 - y2) * 0.55), 1)


# --------------------------------------------------------------------------
# Speech, sound and accessibility helpers
# --------------------------------------------------------------------------
class Speaker:
    """Speaks with the voice chosen in app_voices. Urgent messages interrupt; others wait their turn."""

    def __init__(self):
        self.exe = shutil.which("espeak-ng") or shutil.which("espeak")
        self.proc = None
        self.rate = 175
        self.queue = []

    def busy(self):
        return self.proc is not None and self.proc.poll() is None

    def say(self, text, urgent=True):
        if not self.exe:
            return
        if not urgent and self.busy():
            self.queue = [q for q in self.queue if q != text][-2:] + [text]
            return
        self.queue.clear()
        self._run(text)

    def _run(self, text):
        self.stop(clear=False)
        try:
            self.proc = app_voices.start(text, self.rate)
        except OSError:
            self.proc = None

    def pump(self):
        if self.queue and not self.busy():
            self._run(self.queue.pop(0))

    def stop(self, clear=True):
        if clear:
            self.queue.clear()
        if self.busy():
            self.proc.terminate()
        self.proc = None


class Sound:
    """Engine drone, beeps, horn and crash sounds made live with GStreamer."""

    def __init__(self):
        self.ok = False
        self.engine_on = False
        self.beep_off_id = 0
        self.fx_off_id = 0
        if Gst is None:
            return
        try:
            self.eng = Gst.parse_launch(
                "audiotestsrc name=src wave=saw freq=45 is-live=true ! "
                "audiocheblimit mode=low-pass cutoff=500 ! volume name=vol volume=0 ! autoaudiosink")
            self.beep = Gst.parse_launch(
                "audiotestsrc name=src wave=sine freq=800 is-live=true ! audioconvert ! "
                "audiopanorama name=pan ! volume name=vol volume=0 ! autoaudiosink")
            self.fx = Gst.parse_launch(
                "audiotestsrc name=src wave=square freq=330 is-live=true ! audioconvert ! "
                "audiopanorama name=pan ! volume name=vol volume=0 ! autoaudiosink")
            for p in (self.eng, self.beep, self.fx):
                p.set_state(Gst.State.PLAYING)
            self.ok = True
        except GLib.Error:
            self.ok = False

    @staticmethod
    def _el(pipe, name):
        return pipe.get_by_name(name)

    def engine(self, speed_kmh, throttle, enabled):
        if not self.ok:
            return
        vol = 0.0
        if enabled:
            vol = 0.10 + 0.06 * throttle
        self._el(self.eng, "vol").set_property("volume", vol)
        # Gear-like pitch: rises with speed, drops a little at each "gear change".
        gear_span = 22.0
        within = (speed_kmh % gear_span) / gear_span
        freq = 38 + speed_kmh * 0.45 + within * 18
        self._el(self.eng, "src").set_property("freq", freq)

    def tone(self, freq, length_ms=70, pan=0.0, volume=0.35):
        if not self.ok:
            return
        self._el(self.beep, "src").set_property("freq", freq)
        self._el(self.beep, "pan").set_property("panorama", max(-1.0, min(1.0, pan)))
        self._el(self.beep, "vol").set_property("volume", volume)
        if self.beep_off_id:
            GLib.source_remove(self.beep_off_id)
        self.beep_off_id = GLib.timeout_add(length_ms, self._beep_off)

    def _beep_off(self):
        self._el(self.beep, "vol").set_property("volume", 0.0)
        self.beep_off_id = 0
        return False

    def effect(self, wave, freq, length_ms, volume=0.4, pan=0.0):
        if not self.ok:
            return
        src = self._el(self.fx, "src")
        Gst.util_set_object_arg(src, "wave", wave)
        src.set_property("freq", freq)
        self._el(self.fx, "pan").set_property("panorama", pan)
        self._el(self.fx, "vol").set_property("volume", volume)
        if self.fx_off_id:
            GLib.source_remove(self.fx_off_id)
        self.fx_off_id = GLib.timeout_add(length_ms, self._fx_off)

    def _fx_off(self):
        self._el(self.fx, "vol").set_property("volume", 0.0)
        self.fx_off_id = 0
        return False

    def horn(self):
        self.effect("square", 311, 450, 0.25)

    def crash(self):
        self.effect("white-noise", 100, 600, 0.6)

    def chime(self):
        self.tone(880, 120)
        GLib.timeout_add(150, lambda: self.tone(1320, 160) and False)

    def cash(self):
        for i, f in enumerate((660, 880, 1100, 1320)):
            GLib.timeout_add(110 * i, lambda f=f: self.tone(f, 90) and False)

    def seq(self, notes, gap=110, length=80, volume=0.35, pan=0.0):
        """Play a little tune: notes is a list of frequencies (0 = rest)."""
        for i, f in enumerate(notes):
            if f:
                GLib.timeout_add(gap * i, lambda f=f: self.tone(f, length, pan, volume) and False)

    def later(self, ms, fn):
        GLib.timeout_add(ms, lambda: fn() and False)

    def indicator(self, direction):
        pan = -0.8 if direction < 0 else 0.8
        for i in range(3):
            self.later(i * 260, lambda: self.effect("square", 1800, 18, 0.3, pan))
            self.later(i * 260 + 130, lambda: self.effect("square", 1400, 18, 0.25, pan))

    def air_brake(self):
        self.effect("pink-noise", 100, 700, 0.35)

    def engine_start(self):
        for i, f in enumerate((30, 45, 38, 60, 50)):
            self.later(i * 140, lambda f=f: self.effect("saw", f, 130, 0.5))

    def gear(self):
        self.effect("saw", 90, 60, 0.25)

    def glug(self):
        for i in range(8):
            self.later(i * 380, lambda i=i: self.tone(320 - i * 12, 120, 0.6, 0.3))

    def fanfare(self):
        self.seq([523, 659, 784, 0, 659, 1047], gap=140, length=120)

    def warning(self):
        self.seq([880, 0, 880, 0, 880], gap=120, length=90, volume=0.4)

    def flash(self):
        self.effect("white-noise", 100, 90, 0.5)
        self.later(120, lambda: self.tone(1600, 140, 0, 0.35))

    def rumble(self, pan):
        self.effect("red-noise", 100, 200, 0.5, pan)

    def ding(self):
        self.tone(1175, 90, 0, 0.25)

    def menu_click(self):
        self.tone(1500, 25, 0, 0.15)

    def silence(self):
        if not self.ok:
            return
        for p in (self.eng, self.beep, self.fx):
            self._el(p, "vol").set_property("volume", 0.0)

    def shutdown(self):
        if self.ok:
            for p in (self.eng, self.beep, self.fx):
                p.set_state(Gst.State.NULL)


def screen_reader_running():
    try:
        return subprocess.run(["pgrep", "-x", "orca"], stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL).returncode == 0
    except OSError:
        return False


def name_widget(widget, name, description=None):
    acc = widget.get_accessible()
    if acc is not None:
        acc.set_name(name)
        if description:
            acc.set_description(description)
    widget.set_tooltip_text(description or name)
    return widget


def big_button(label, tip, callback, *args):
    btn = Gtk.Button.new_with_mnemonic(label)
    btn.get_style_context().add_class("big")
    name_widget(btn, label.replace("_", ""), tip)
    btn.connect("clicked", lambda _b: callback(*args))
    return btn


CSS = b"""
window { background-color: #eef2f5; }
label { color: #111; }
.title { font-size: 24px; font-weight: bold; color: #13324a; }
.hud { font-size: 17px; font-weight: bold; }
.status { font-size: 17px; padding: 8px; background-color: #fff7d6; color: #222;
          border: 2px solid #d9b100; border-radius: 6px; }
.big { font-size: 17px; padding: 8px 14px; }
.warn { color: #a00000; }
"""
CSS_LARGE = b"label, button, list, row { font-size: 22px; } .title { font-size: 32px; } .hud { font-size: 24px; }"
CSS_CONTRAST = b"""
window, list, row, box, notebook, viewport { background-color: #000; }
label, button, row { color: #ffff00; }
button { background-image: none; background-color: #000; border: 3px solid #ffff00; }
.status { background-color: #000; color: #fff; border: 3px solid #fff; }
.title { color: #00ffff; }
row:selected, row:focus { background-color: #0000aa; }
*:focus { outline: 4px solid #00ffff; }
"""


# --------------------------------------------------------------------------
# Save data
# --------------------------------------------------------------------------
def new_save():
    return {
        "driver": "", "money": 2000, "city": "Maple Ridge", "owned": [0], "truck": 0,
        "fuel": TRUCKS[0][5], "damage": 0.0,
        "upgrades": {"0": {"engine": 0, "tank": 0, "eco": 0}},
        "stats": {"deliveries": 0, "km": 0.0, "earned": 0, "fines": 0, "crashes": 0, "on_time": 0},
        "settings": {"speech": not screen_reader_running(), "rate": 175, "sounds": True,
                     "engine": True, "large": False, "contrast": False,
                     "autobrake": True, "traffic": 2, "chatty": True},
        "jobs": [], "day": 1,
    }


def load_save():
    try:
        with open(SAVE_FILE) as f:
            data = json.load(f)
    except (OSError, ValueError):
        return new_save()
    base = new_save()
    for k, v in base.items():
        data.setdefault(k, v)
    for k, v in base["settings"].items():
        data["settings"].setdefault(k, v)
    for k, v in base["stats"].items():
        data["stats"].setdefault(k, v)
    return data


def write_save(data):
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = SAVE_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, SAVE_FILE)


# --------------------------------------------------------------------------
# A trip: the road, traffic and the truck's motion
# --------------------------------------------------------------------------
class Car:
    COLOURS = [(0.9, 0.9, 0.9), (0.2, 0.2, 0.25), (0.75, 0.1, 0.1), (0.1, 0.3, 0.7),
               (0.95, 0.8, 0.2), (0.3, 0.6, 0.3), (0.6, 0.6, 0.65)]

    def __init__(self, lane, pos, speed, kind):
        self.lane = lane
        self.pos = pos          # metres along the road (front bumper)
        self.want = speed       # preferred speed km/h
        self.speed = speed
        self.kind = kind        # car, van, lorry
        self.length = {"car": 4.5, "van": 6.0, "lorry": 12.0}[kind]
        self.colour = random.choice(self.COLOURS)


class Trip:
    TRUCK_LEN = 16.0

    def __init__(self, job, truck_stats, settings, fuel):
        self.job = job
        self.length = job["km"] * 1000.0
        self.stats = truck_stats
        self.settings = settings
        self.weight = job["weight"]
        self.pos = 0.0
        self.speed = 0.0
        self.target = 0.0
        self.lane = 2
        self.lane_anim = 2.0
        self.fuel = fuel
        self.elapsed = 0.0
        self.damage_truck = 0.0
        self.damage_cargo = 0.0
        self.fines = 0
        self.fuel_cost = 0
        self.crashes = 0
        self.cars = []
        self.rain = random.random() < 0.25
        self.night = random.random() < 0.3
        self.done = False
        self.result = None
        self.crash_cool = 0.0
        self.refuelling = 0.0
        self.horn_cool = 0.0
        self.build_road()

    # ---- the road --------------------------------------------------------
    def build_road(self):
        L = self.length
        self.zones = []     # (start, end, limit, label)
        self.roadworks = []  # (start, end) left lane closed
        self.cameras = []   # positions
        self.stations = []  # positions of fuel stations
        cursor = 0.0
        # leave town
        self.zones.append((0, 700, 50, "town"))
        cursor = 700
        while cursor < L - 1200:
            seg = random.uniform(1200, 2600)
            end = min(cursor + seg, L - 900)
            self.zones.append((cursor, end, 90, "highway"))
            if random.random() < 0.45 and end - cursor > 1500:
                rs = cursor + random.uniform(500, end - cursor - 900)
                self.roadworks.append((rs, rs + random.uniform(350, 600)))
            if random.random() < 0.5:
                self.cameras.append(cursor + random.uniform(300, end - cursor - 100))
            cursor = end
            if cursor < L - 1800 and random.random() < 0.35:
                self.zones.append((cursor, cursor + 600, 60, "village"))
                self.cameras.append(cursor + 300)
                cursor += 600
        self.zones.append((cursor, L + 2000, 50, "town"))
        self.cameras.append(cursor + 250)
        # fuel stations every few km
        p = random.uniform(1500, 2500)
        while p < L - 1000:
            self.stations.append(p)
            p += random.uniform(3000, 4500)
        if not self.stations and L > 2500:
            self.stations.append(L / 2)
        self.cameras.sort()
        self.announced = set()
        self.passed_cameras = set()

    def limit_at(self, pos):
        limit = 90
        for s, e, lim, _ in self.zones:
            if s <= pos < e:
                limit = lim
        for s, e in self.roadworks:
            if s <= pos < e:
                limit = min(limit, 60)
        return limit

    def zone_label(self, pos):
        for s, e, _lim, lab in self.zones:
            if s <= pos < e:
                return lab
        return "highway"

    def lane_closed(self, lane, pos):
        return lane == 0 and any(s - 10 <= pos <= e for s, e in self.roadworks)

    def upcoming(self):
        """Things ahead: list of (distance, kind, text) sorted by distance."""
        out = []
        p = self.pos
        for s, _e, lim, lab in self.zones:
            if s > p:
                out.append((s - p, "zone", f"Speed limit {lim}, entering {lab}"))
        for s, e in self.roadworks:
            if s > p:
                out.append((s - p, "works", "Roadworks, left lane closed, speed limit 60"))
            elif s <= p < e:
                out.append((0, "worksend", f"Roadworks end in {e - p:.0f} metres"))
        for c in self.cameras:
            if c > p:
                out.append((c - p, "camera", "Speed camera"))
        for st in self.stations:
            if st > p - 30:
                out.append((max(0, st - p), "fuel", "Fuel station on the right"))
        out.append((self.length - p, "depot", f"Depot at {self.job['to']}"))
        out.sort(key=lambda t: t[0])
        return out

    # ---- traffic ---------------------------------------------------------
    def spawn_traffic(self):
        density = (4, 7, 11)[self.settings.get("traffic", 2) - 1]
        ahead = [c for c in self.cars if c.pos > self.pos + 60]
        if len(ahead) < density and random.random() < 0.08:
            lane = random.randrange(LANES)
            pos = self.pos + random.uniform(300, 520)
            if self.lane_closed(lane, pos) or pos > self.length - 150:
                return
            if any(c.lane == lane and abs(c.pos - pos) < 40 for c in self.cars):
                return
            kind = random.choices(["car", "van", "lorry"], [6, 2, 2])[0]
            base = {0: 95, 1: 82, 2: 70}[lane] + random.uniform(-10, 8)
            if kind == "lorry":
                base = min(base, 78)
            lim = self.limit_at(pos)
            self.cars.append(Car(lane, pos, base, kind))
            self.cars[-1].speed = min(base, lim + 5)

    def car_ahead(self, lane, pos, exclude=None):
        best = None
        for c in self.cars:
            if c is exclude or c.lane != lane:
                continue
            if c.pos - c.length > pos and (best is None or c.pos < best.pos):
                best = c
        return best

    def beside(self, lane):
        if lane < 0 or lane >= LANES:
            return None
        for c in self.cars:
            if c.lane == lane and (self.pos - self.TRUCK_LEN - 3) < c.pos < (self.pos + c.length + 3):
                return c
        return None

    def gap_ahead(self):
        c = self.car_ahead(self.lane, self.pos)
        if c is None:
            return None, None
        return c.pos - c.length - self.pos, c

    def move_traffic(self, dt):
        for c in self.cars:
            lim = self.limit_at(c.pos)
            want = min(c.want, lim + 6)
            if self.lane_closed(c.lane, c.pos + 80):
                c.lane = 1
            front = self.car_ahead(c.lane, c.pos, exclude=c)
            gap = None
            if front is not None:
                gap = front.pos - front.length - c.pos
            # the player's truck is an obstacle too
            if self.lane == c.lane and self.pos - self.TRUCK_LEN > c.pos:
                pg = self.pos - self.TRUCK_LEN - c.pos
                if gap is None or pg < gap:
                    gap, front = pg, None
                    lead_speed = self.speed
                else:
                    lead_speed = front.speed
            else:
                lead_speed = front.speed if front else want
            if gap is not None and gap < 45:
                want = min(want, lead_speed - (8 if gap < 15 else 0))
            if c.speed < want:
                c.speed = min(want, c.speed + 10 * dt)
            else:
                c.speed = max(max(want, 0), c.speed - 25 * dt)
            c.pos += c.speed / 3.6 * dt
        self.cars = [c for c in self.cars if self.pos - 200 < c.pos < self.pos + 700]

    # ---- the player's truck ---------------------------------------------
    def top_speed(self):
        return self.stats["top"]

    def change_lane(self, d):
        """Returns (ok, message)."""
        new = self.lane + d
        if new < 0 or new >= LANES:
            return False, "No more lanes that way."
        if self.speed < 3:
            return False, "Get moving before you change lanes."
        if self.lane_closed(new, self.pos) or self.lane_closed(new, self.pos + 40):
            return False, "That lane is closed for roadworks."
        c = self.beside(new)
        if c is not None:
            return False, f"Blocked. A {c.kind} is beside you in the {SIDE_NAMES[new]}."
        self.lane = new
        return True, f"Moved to the {SIDE_NAMES[new]}."

    def update(self, dt, events):
        """Advance the simulation. events is a list the window will announce."""
        if self.done:
            return
        self.elapsed += dt
        self.crash_cool = max(0.0, self.crash_cool - dt)
        self.horn_cool = max(0.0, self.horn_cool - dt)
        if self.refuelling > 0:
            self.refuelling -= dt
            self.speed = 0
            if self.refuelling <= 0:
                events.append(("refuelled", None))
            self.move_traffic(dt)
            return

        target = min(self.target, self.top_speed())
        if self.fuel <= 0:
            target = 0
        # auto brake assist
        gap, front = self.gap_ahead()
        autobraking = False
        if self.settings.get("autobrake") and front is not None:
            closing = self.speed - front.speed
            stop_dist = (self.speed / 3.6) ** 2 / (2 * 5.0) + 12
            if gap < 25 or (closing > 0 and gap < stop_dist):
                if target > front.speed - 3:
                    target = max(0, front.speed - 3)
                    autobraking = True
        accel = self.stats["accel"] * (1.0 - 0.45 * self.weight)
        brake = 18.0 * (0.7 if self.rain else 1.0)
        if autobraking or self.target == 0:
            brake *= 1.6
        if self.speed < target:
            self.speed = min(target, self.speed + accel * dt)
            throttle = 1.0
        else:
            self.speed = max(target, self.speed - brake * dt)
            throttle = 0.0
        self.throttle = throttle
        self.autobraking = autobraking

        dist = self.speed / 3.6 * dt
        self.pos += dist
        use = self.stats["lpk"] * (0.6 + 0.8 * self.weight) * (0.5 + 0.5 * throttle) * dist / 1000
        before = self.fuel
        self.fuel = max(0.0, self.fuel - use)
        tank = self.stats.get("tank", 100)
        if before >= tank * 0.15 > self.fuel:
            events.append(("lowfuel", "Low fuel! Under 15 percent. Find a fuel station."))
        gear = int(self.speed // 22)
        if gear != getattr(self, "gear", 0):
            if gear > getattr(self, "gear", 0):
                events.append(("gear", None))
            self.gear = gear
        self.lane_anim += (self.lane - self.lane_anim) * min(1.0, dt * 6)

        self.move_traffic(dt)
        self.spawn_traffic()
        self.check_collisions(events)
        self.check_road(events)

    def check_collisions(self, events):
        if self.crash_cool > 0:
            return
        hit = None
        for c in self.cars:
            if c.lane != self.lane:
                continue
            if c.pos - c.length <= self.pos and c.pos >= self.pos - self.TRUCK_LEN:
                hit = c
                break
        cone = self.lane_closed(self.lane, self.pos) and self.lane == 0
        if hit is None and not cone:
            return
        impact = max(10.0, self.speed - (hit.speed if hit else 0))
        self.damage_truck = min(100, self.damage_truck + impact * 0.35)
        mult = 2.0 if self.job["fragile"] else 1.0
        self.damage_cargo = min(100, self.damage_cargo + impact * 0.3 * mult)
        self.crashes += 1
        self.crash_cool = 2.0
        if hit:
            # push the other car forward and slow everyone down
            hit.pos = self.pos + hit.length + 6
            hit.speed = max(hit.speed, self.speed * 0.6 + 10)
            what = f"Crash! You hit a {hit.kind}."
        else:
            self.lane = 1
            what = "Crash! You drove into the roadworks cones."
        self.speed = max(0.0, self.speed * 0.35)
        self.target = min(self.target, self.speed)
        events.append(("crash", f"{what} Cargo damage now {self.damage_cargo:.0f} percent."))

    def check_road(self, events):
        p = self.pos
        # announcements ahead
        for dist_ahead, kind, text in self.upcoming():
            for mark in (600, 200):
                key = (kind, text, round((p + dist_ahead) / 10), mark)
                if kind in ("zone",) and mark == 600:
                    continue
                if dist_ahead <= mark and key not in self.announced and dist_ahead > 0:
                    self.announced.add(key)
                    for m2 in (600, 200):  # do not repeat the further one later
                        self.announced.add((kind, text, round((p + dist_ahead) / 10), m2))
                    events.append(("ahead", f"{text} in {self.round_dist(dist_ahead)}."))
        # entering a new speed zone
        lim = self.limit_at(p)
        if getattr(self, "last_limit", None) != lim:
            if getattr(self, "last_limit", None) is not None:
                events.append(("limit", f"Speed limit now {lim}."))
            self.last_limit = lim
        # cameras
        for cpos in self.cameras:
            if cpos <= p and cpos not in self.passed_cameras:
                self.passed_cameras.add(cpos)
                lim_c = self.limit_at(cpos)
                if self.speed > lim_c + 5:
                    fine = int(100 + (self.speed - lim_c) * 15)
                    self.fines += fine
                    events.append(("fine", f"Flash! Speed camera caught you at {self.speed:.0f} "
                                           f"in a {lim_c} zone. Fine {money(fine)}."))
                else:
                    events.append(("camera_ok", "Passed the speed camera. Good driving."))
        # fuel station
        for st in self.stations:
            key = ("fuelhere", st)
            if st - 120 <= p <= st + 30 and key not in self.announced:
                self.announced.add(key)
                events.append(("fuelhere", "Fuel station here. Right lane, 40 or slower, then press R."))
        # depot
        if self.length - 150 <= p <= self.length + 25 and self.speed < 0.5:
            self.done = True
            events.append(("arrived", None))
        elif p > self.length + 60:
            self.pos = self.length - 450
            self.elapsed += 60
            self.cars = []
            self.announced = {k for k in self.announced if k[0] != "depot"}
            events.append(("missed", "You drove past the depot. You turned around, which cost one minute."))
        if self.fuel <= 0 and self.speed < 0.5 and not getattr(self, "towed", False):
            self.towed = True
            events.append(("empty", None))

    def can_refuel(self):
        for st in self.stations:
            if st - 150 <= self.pos <= st + 40:
                if self.lane != 2:
                    return False, "Move into the right lane to reach the fuel station."
                if self.speed > 40:
                    return False, "Too fast to pull in. Slow to 40 or less."
                return True, ""
        return False, "There is no fuel station here."

    @staticmethod
    def round_dist(m):
        if m >= 1000:
            return f"{m / 1000:.1f} kilometres"
        return f"{int(round(m / 50.0) * 50) or 10} metres"


# --------------------------------------------------------------------------
# The road view (drawn with Cairo)
# --------------------------------------------------------------------------
class RoadView(Gtk.DrawingArea):
    PX_PER_M = 3.2

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.set_can_focus(True)
        self.set_size_request(520, 460)
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.add_events(Gdk.EventMask.KEY_PRESS_MASK | Gdk.EventMask.BUTTON_PRESS_MASK)
        self.connect("draw", self.on_draw)
        self.connect("button-press-event", lambda *_: self.grab_focus())
        name_widget(self, "Road. Driving area",
                    "Use arrow keys to drive: up and down change speed, left and right change lanes. "
                    "Press F1 for all keys.")
        self.rain_seed = [(random.random(), random.random()) for _ in range(120)]

    def on_draw(self, _w, cr):
        w = self.get_allocated_width()
        h = self.get_allocated_height()
        trip = self.win.trip
        night = trip.night if trip else False
        contrast = self.win.data["settings"]["contrast"]
        grass = (0.05, 0.15, 0.05) if night else (0.35, 0.65, 0.3)
        if contrast:
            grass = (0, 0, 0)
        cr.set_source_rgb(*grass)
        cr.paint()
        if trip is None:
            cr.set_source_rgb(1, 1, 1) if (night or contrast) else cr.set_source_rgb(0.1, 0.1, 0.1)
            cr.select_font_face("Sans", 0, 1)
            cr.set_font_size(24)
            msg = "Pick a job on the Jobs tab to start driving"
            ext = cr.text_extents(msg)
            cr.move_to(max(10, (w - ext.width) / 2), h / 2)
            cr.show_text(msg)
            return
        lane_w = min(90, (w - 160) / LANES)
        road_w = lane_w * LANES
        rx = (w - road_w) / 2
        truck_y = h * 0.72       # where the front of your truck is drawn
        k = self.PX_PER_M

        def y_of(pos):
            return truck_y - (pos - trip.pos) * k

        # road surface
        cr.set_source_rgb(0.12, 0.12, 0.14) if not contrast else cr.set_source_rgb(0.2, 0.2, 0.2)
        cr.rectangle(rx - 8, 0, road_w + 16, h)
        cr.fill()
        # edge lines
        cr.set_source_rgb(1, 1, 1)
        cr.set_line_width(4)
        for x in (rx, rx + road_w):
            cr.move_to(x, 0)
            cr.line_to(x, h)
        cr.stroke()
        # lane dashes
        cr.set_line_width(3)
        offset = (trip.pos * k) % 40
        for i in range(1, LANES):
            x = rx + i * lane_w
            y = -40 + offset
            while y < h:
                cr.move_to(x, y)
                cr.line_to(x, y + 20)
                y += 40
        cr.stroke()

        top_pos = trip.pos + truck_y / k
        bottom_pos = trip.pos - (h - truck_y) / k
        # roadworks: orange cones across the left lane
        for s, e in trip.roadworks:
            if e < bottom_pos or s > top_pos:
                continue
            cr.set_source_rgba(0.9, 0.45, 0.0, 0.25)
            cr.rectangle(rx, y_of(e), lane_w, y_of(s) - y_of(e))
            cr.fill()
            p = max(s, bottom_pos - 10)
            while p < min(e, top_pos + 10):
                y = y_of(p)
                cr.set_source_rgb(1, 0.5, 0)
                cr.move_to(rx + lane_w * 0.75, y - 10)
                cr.line_to(rx + lane_w * 0.75 - 7, y + 6)
                cr.line_to(rx + lane_w * 0.75 + 7, y + 6)
                cr.close_path()
                cr.fill()
                p += 12
        # fuel stations
        for st in trip.stations:
            if bottom_pos - 60 < st < top_pos + 60:
                y = y_of(st)
                cr.set_source_rgb(0.1, 0.4, 0.85)
                cr.rectangle(rx + road_w + 14, y - 50, 62, 70)
                cr.fill()
                self.label(cr, "FUEL", rx + road_w + 20, y - 5, 16, (1, 1, 1))
        # cameras
        for cp in trip.cameras:
            if bottom_pos < cp < top_pos:
                y = y_of(cp)
                cr.set_source_rgb(0.95, 0.8, 0.1)
                cr.rectangle(rx - 46, y - 18, 28, 22)
                cr.fill()
                cr.set_source_rgb(0, 0, 0)
                cr.arc(rx - 32, y - 7, 6, 0, 2 * math.pi)
                cr.fill()
        # speed limit signs at zone starts
        for s, _e, lim, _lab in trip.zones:
            if bottom_pos < s < top_pos and s > 0:
                self.sign(cr, rx - 50, y_of(s), lim)
        for s, _e in trip.roadworks:
            if bottom_pos < s < top_pos:
                self.sign(cr, rx - 50, y_of(s), 60)
        # depot
        if trip.length - 200 < top_pos:
            y = y_of(trip.length)
            cr.set_source_rgb(0.8, 0.8, 0.8)
            cr.rectangle(rx + road_w * 0.66, y - 4, road_w * 0.34, 90 * k / 3.2)
            cr.set_source_rgba(1, 1, 0, 0.35)
            cr.rectangle(rx, y_of(trip.length + 25), road_w, (105) * k)
            cr.fill()
            cr.set_source_rgb(0.55, 0.3, 0.15)
            cr.rectangle(rx + road_w + 14, y - 120, 110, 110)
            cr.fill()
            self.label(cr, "DEPOT", rx + road_w + 26, y - 60, 18, (1, 1, 1))
            self.label(cr, "STOP HERE", rx + 10, y + 30, 18, (1, 1, 0))
        # traffic
        for c in trip.cars:
            y = y_of(c.pos)
            if -60 < y < h + 60:
                x = rx + c.lane * lane_w + lane_w * 0.2
                self.vehicle(cr, x, y, lane_w * 0.6, c.length * k, c.colour, night)
        # your truck: cab then trailer
        tx = rx + trip.lane_anim * lane_w + lane_w * 0.14
        tw = lane_w * 0.72
        colour = self.win.truck_def()[7]
        cr.set_source_rgb(*colour)
        self.rounded(cr, tx, truck_y, tw, 5 * k, 6)
        cr.fill()
        cr.set_source_rgb(0.6, 0.85, 1)
        cr.rectangle(tx + 5, truck_y + 4, tw - 10, 7)
        cr.fill()
        cr.set_source_rgb(0.92, 0.92, 0.92)
        self.rounded(cr, tx - 2, truck_y + 5 * k + 3, tw + 4, 11 * k, 3)
        cr.fill()
        self.label(cr, trip.job["cargo"][:12], tx + 2, truck_y + 5 * k + 22, 11, (0.1, 0.1, 0.1))
        if night:
            cr.set_source_rgba(1, 1, 0.7, 0.18)
            cr.move_to(tx + 4, truck_y)
            cr.line_to(tx - 20, truck_y - 170)
            cr.line_to(tx + tw + 20, truck_y - 170)
            cr.line_to(tx + tw - 4, truck_y)
            cr.fill()
        if trip.rain:
            cr.set_source_rgba(0.7, 0.8, 1, 0.5)
            cr.set_line_width(1.5)
            t = time.monotonic()
            for (a, b) in self.rain_seed:
                x = (a * w + t * 40) % w
                y = (b * h + t * 700) % h
                cr.move_to(x, y)
                cr.line_to(x - 3, y + 14)
            cr.stroke()
        # HUD
        self.hud(cr, w, h, trip)

    def hud(self, cr, w, h, trip):
        cr.set_source_rgba(0, 0, 0, 0.6)
        self.rounded(cr, 10, 10, 170, 100, 10)
        cr.fill()
        lim = trip.limit_at(trip.pos)
        over = trip.speed > lim + 2
        self.label(cr, f"{trip.speed:.0f}", 20, 62, 46, (1, 0.3, 0.3) if over else (1, 1, 1))
        self.label(cr, "km/h", 110, 60, 16, (1, 1, 1))
        self.label(cr, f"Target {trip.target:.0f}", 20, 95, 15, (0.8, 0.9, 1))
        self.sign(cr, w - 45, 55, lim)
        # fuel gauge
        frac = trip.fuel / max(1, self.win.tank_size())
        cr.set_source_rgba(0, 0, 0, 0.6)
        cr.rectangle(w - 40, h - 160, 26, 140)
        cr.fill()
        cr.set_source_rgb(*((0.9, 0.2, 0.1) if frac < 0.2 else (0.2, 0.8, 0.3)))
        cr.rectangle(w - 36, h - 24 - 132 * frac, 18, 132 * frac)
        cr.fill()
        self.label(cr, "FUEL", w - 50, h - 166, 12, (1, 1, 1))
        # progress
        prog = min(1.0, trip.pos / trip.length)
        cr.set_source_rgba(0, 0, 0, 0.6)
        cr.rectangle(10, h - 30, w - 70, 18)
        cr.fill()
        cr.set_source_rgb(1, 0.8, 0.1)
        cr.rectangle(12, h - 28, (w - 74) * prog, 14)
        cr.fill()
        if getattr(trip, "autobraking", False):
            self.label(cr, "AUTO BRAKE", w / 2 - 60, 30, 20, (1, 0.4, 0.2))
        if self.win.paused:
            cr.set_source_rgba(0, 0, 0, 0.55)
            cr.paint()
            self.label(cr, "PAUSED - press P", w / 2 - 110, h / 2, 28, (1, 1, 1))

    @staticmethod
    def label(cr, text, x, y, size, rgb):
        cr.select_font_face("Sans", 0, 1)
        cr.set_font_size(size)
        cr.set_source_rgb(*rgb)
        cr.move_to(x, y)
        cr.show_text(text)

    def sign(self, cr, x, y, lim):
        cr.set_source_rgb(1, 1, 1)
        cr.arc(x, y, 22, 0, 2 * math.pi)
        cr.fill()
        cr.set_source_rgb(0.85, 0.05, 0.05)
        cr.set_line_width(5)
        cr.arc(x, y, 20, 0, 2 * math.pi)
        cr.stroke()
        self.label(cr, str(lim), x - (13 if lim < 100 else 18), y + 7, 18, (0, 0, 0))

    @staticmethod
    def rounded(cr, x, y, w, h, r):
        cr.new_sub_path()
        cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
        cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
        cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
        cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
        cr.close_path()

    def vehicle(self, cr, x, y, w, length, colour, night):
        cr.set_source_rgb(*colour)
        self.rounded(cr, x, y, w, length, 5)
        cr.fill()
        cr.set_source_rgb(0.15, 0.2, 0.3)
        cr.rectangle(x + 4, y + length - 12, w - 8, 6)
        cr.fill()
        cr.set_source_rgb(1, 0.1, 0.1) if night else cr.set_source_rgb(0.6, 0.05, 0.05)
        cr.rectangle(x + 2, y + length - 4, 6, 4)
        cr.rectangle(x + w - 8, y + length - 4, 6, 4)
        cr.fill()


# --------------------------------------------------------------------------
# Main window
# --------------------------------------------------------------------------
class TruckWindow(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title=APP_NAME)
        self.set_default_size(980, 760)
        self.data = load_save()
        self.speaker = Speaker()
        self.speaker.rate = self.data["settings"]["rate"]
        self.sound = Sound()
        self.trip = None
        self.paused = False
        self.beep_timer = 0.0
        self.side_timer = 0.0
        self.last_tick = time.monotonic()
        self.hud_timer = 0.0

        self.css = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), self.css,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.apply_style()

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, border_width=10)
        self.add(outer)
        self.status = Gtk.Label(label=f"Welcome to {APP_NAME}!", xalign=0, wrap=True, selectable=True)
        self.status.get_style_context().add_class("status")
        name_widget(self.status, "Latest message")
        try:
            from gi.repository import Atk
            self.status.get_accessible().set_role(Atk.Role.NOTIFICATION)
        except Exception:
            pass

        self.notebook = Gtk.Notebook()
        self.notebook.set_scrollable(True)
        outer.pack_start(self.notebook, True, True, 0)
        outer.pack_start(self.status, False, False, 0)

        self.pages = {}
        for key, title, builder in (
            ("drive", "_Drive", self.build_drive), ("jobs", "_Jobs", self.build_jobs),
            ("garage", "_Garage", self.build_garage), ("map", "_Map", self.build_map),
            ("stats", "_Stats", self.build_stats), ("settings", "Se_ttings", self.build_settings),
            ("help", "_Help", self.build_help)):
            page = builder()
            lab = Gtk.Label.new_with_mnemonic(title)
            self.notebook.append_page(page, lab)
            self.pages[key] = page
        self.notebook.connect("switch-page", self.on_switch_page)
        self.connect("key-press-event", self.on_key)
        self.connect("destroy", self.on_destroy)

        GLib.timeout_add(33, self.tick)
        self.show_all()
        if not self.data["jobs"]:
            self.new_jobs()
        self.refresh_all()
        GLib.idle_add(self.first_run)

    # ---- general helpers -------------------------------------------------
    def apply_style(self):
        s = self.data["settings"]
        css = CSS + (CSS_LARGE if s["large"] else b"") + (CSS_CONTRAST if s["contrast"] else b"")
        self.css.load_from_data(css)

    def say(self, text, speak=True, urgent=True):
        self.status.set_text(text)
        acc = self.status.get_accessible()
        if acc is not None:
            acc.set_description(text)
        if speak and self.data["settings"]["speech"]:
            self.speaker.say(text, urgent)

    def save(self):
        if self.trip:
            self.data["fuel"] = self.trip.fuel
        write_save(self.data)

    def truck_def(self):
        return TRUCKS[self.data["truck"]]

    def upgrades(self, idx=None):
        idx = self.data["truck"] if idx is None else idx
        return self.data["upgrades"].setdefault(str(idx), {"engine": 0, "tank": 0, "eco": 0})

    def tank_size(self):
        return self.truck_def()[5] + 40 * self.upgrades()["tank"]

    def truck_stats(self):
        t = self.truck_def()
        u = self.upgrades()
        return {"top": t[3] + 5 * u["engine"], "accel": t[4] * (1 + 0.12 * u["engine"]),
                "lpk": t[6] * (1 - 0.08 * u["eco"]), "tank": self.tank_size()}

    def first_run(self):
        if not self.data["driver"]:
            dlg = Gtk.Dialog(title="Welcome, driver", transient_for=self, modal=True)
            dlg.add_button("_Start", Gtk.ResponseType.OK)
            box = dlg.get_content_area()
            box.set_spacing(8)
            box.set_border_width(12)
            intro = Gtk.Label(label=f"Welcome to {APP_NAME}! You start in Maple Ridge with a small truck "
                                    "and $2,000. Take jobs, deliver cargo, and grow your trucking company.\n\n"
                                    "What is your driver name?", wrap=True, xalign=0)
            entry = Gtk.Entry(activates_default=True)
            entry.set_text("Driver")
            name_widget(entry, "Driver name")
            intro.set_mnemonic_widget(entry)
            box.pack_start(intro, False, False, 0)
            box.pack_start(entry, False, False, 0)
            dlg.set_default_response(Gtk.ResponseType.OK)
            dlg.show_all()
            self.say(intro.get_text())
            dlg.run()
            self.data["driver"] = entry.get_text().strip() or "Driver"
            dlg.destroy()
            self.save()
            self.notebook.set_current_page(1)
            self.say(f"Hi {self.data['driver']}! Here is the job board. Pick a job and press Accept. "
                     "Press F1 any time for help.")
        else:
            self.say(f"Welcome back, {self.data['driver']}. You are in {self.data['city']} "
                     f"with {money(self.data['money'])}.")

    # ---- Drive page ------------------------------------------------------
    def build_drive(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, border_width=6)
        grid = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=4,
                           column_spacing=12, homogeneous=True)
        self.hud_labels = {}
        for key in ("speed", "limit", "fuel", "left", "time", "damage", "lane", "next"):
            lab = Gtk.Label(xalign=0, selectable=True)
            lab.get_style_context().add_class("hud")
            lab.set_can_focus(True)
            self.hud_labels[key] = lab
            grid.add(lab)
        box.pack_start(grid, False, False, 0)
        self.road = RoadView(self)
        self.road.connect("key-press-event", self.on_road_key)
        box.pack_start(self.road, True, True, 0)
        row = Gtk.Box(spacing=8)
        self.pause_btn = big_button("_Pause", "Pause or carry on driving", self.toggle_pause)
        row.pack_start(big_button("_Focus road", "Put the keyboard focus on the road so you can drive",
                                  lambda: self.road.grab_focus()), False, False, 0)
        row.pack_start(self.pause_btn, False, False, 0)
        row.pack_start(big_button("_Abandon job", "Give up this delivery. You lose a fee.",
                                  self.abandon), False, False, 0)
        box.pack_start(row, False, False, 0)
        return box

    def update_hud_labels(self):
        t = self.trip
        L = self.hud_labels
        if t is None:
            for lab in L.values():
                lab.set_text("")
            L["speed"].set_text("No job yet.")
            L["fuel"].set_text(f"Fuel {self.data['fuel']:.0f} of {self.tank_size()} litres")
            return
        lim = t.limit_at(t.pos)
        L["speed"].set_text(f"Speed {t.speed:.0f} km/h (target {t.target:.0f})")
        L["limit"].set_text(f"Limit {lim}")
        L["fuel"].set_text(f"Fuel {t.fuel:.0f} L")
        L["left"].set_text(f"Depot in {max(0, t.length - t.pos) / 1000:.2f} km")
        rem = t.job["deadline"] - t.elapsed
        L["time"].set_text(("Time left " if rem >= 0 else "Late by ") + self.fmt_time(abs(rem)))
        L["damage"].set_text(f"Cargo damage {t.damage_cargo:.0f}%")
        L["lane"].set_text(SIDE_NAMES[t.lane].capitalize())
        nxt = [u for u in t.upcoming() if u[0] > 0]
        L["next"].set_text(f"Next: {nxt[0][2]} in {Trip.round_dist(nxt[0][0])}" if nxt else "")

    @staticmethod
    def fmt_time(s):
        s = int(s)
        return f"{s // 60} min {s % 60} s" if s >= 60 else f"{s} s"

    # ---- Jobs page -------------------------------------------------------
    def build_jobs(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, border_width=10)
        self.jobs_title = Gtk.Label(xalign=0)
        self.jobs_title.get_style_context().add_class("title")
        box.pack_start(self.jobs_title, False, False, 0)
        hint = Gtk.Label(label="Use the arrow keys to read the jobs. Press Enter or Accept to take one.",
                         xalign=0, wrap=True)
        box.pack_start(hint, False, False, 0)
        self.job_list = Gtk.ListBox()
        name_widget(self.job_list, "Job board", "Available deliveries from this town")
        self.job_list.connect("row-activated", lambda _l, _r: self.accept_job())
        sc = Gtk.ScrolledWindow(vexpand=True)
        sc.add(self.job_list)
        box.pack_start(sc, True, True, 0)
        row = Gtk.Box(spacing=8)
        row.pack_start(big_button("_Accept job", "Start driving the selected delivery", self.accept_job),
                       False, False, 0)
        row.pack_start(big_button("_New jobs ($50)", "Pay $50 for a fresh list of jobs",
                                  self.paid_new_jobs), False, False, 0)
        row.pack_start(big_button("Buy _fuel", "Fill your tank here in town", self.town_refuel),
                       False, False, 0)
        box.pack_start(row, False, False, 0)
        return box

    def new_jobs(self):
        here = self.data["city"]
        cls = self.truck_def()[1]
        jobs = []
        others = [c for c in CITIES if c != here]
        random.shuffle(others)
        for dest in others[:7]:
            options = [c for c in CARGO if c[1] <= max(cls, 1)]
            if random.random() < 0.25:
                options = [c for c in CARGO if c[1] == min(4, cls + 1)] or options
            cargo = random.choice(options)
            km = city_distance(here, dest)
            pay = int(km * cargo[2] * random.uniform(0.9, 1.15) / 10) * 10
            jobs.append({
                "to": dest, "km": km, "cargo": cargo[0], "class": cargo[1], "pay": pay,
                "weight": cargo[3], "fragile": cargo[4], "hazard": cargo[5],
                "deadline": int(km * 1000 / (72 / 3.6) * 1.3 + 30),
            })
        jobs.sort(key=lambda j: j["km"])
        self.data["jobs"] = jobs

    def job_text(self, j):
        flags = []
        if j["fragile"]:
            flags.append("fragile")
        if j["hazard"]:
            flags.append("hazardous, pays more")
        need = ""
        if j["class"] > self.truck_def()[1]:
            need = f" Needs a class {j['class']} truck: {TRUCKS[j['class'] - 1][0]}."
        f = (", " + ", ".join(flags)) if flags else ""
        return (f"{j['cargo']} to {j['to']}, {j['km']} km, pays {money(j['pay'])}, "
                f"time limit {self.fmt_time(j['deadline'])}{f}.{need}")

    def refresh_jobs(self):
        self.jobs_title.set_text(f"Job board in {self.data['city']}  -  {money(self.data['money'])}")
        for child in self.job_list.get_children():
            self.job_list.remove(child)
        for j in self.data["jobs"]:
            text = self.job_text(j)
            lab = Gtk.Label(label=text, xalign=0, wrap=True, margin=8)
            if j["class"] > self.truck_def()[1]:
                lab.get_style_context().add_class("warn")
            row = Gtk.ListBoxRow()
            row.add(lab)
            name_widget(row, text)
            self.job_list.add(row)
        self.job_list.show_all()
        first = self.job_list.get_row_at_index(0)
        if first:
            self.job_list.select_row(first)

    def paid_new_jobs(self):
        if self.trip:
            return self.say("Finish your current delivery first.")
        if self.data["money"] < 50:
            return self.say("You need $50 for a new job list.")
        self.data["money"] -= 50
        self.new_jobs()
        self.refresh_all()
        self.save()
        self.say(f"New jobs posted. {len(self.data['jobs'])} jobs available. "
                 f"First: {self.job_text(self.data['jobs'][0])}")

    def town_refuel(self):
        if self.trip:
            return self.say("You are on the road. Use R at a fuel station.")
        need = self.tank_size() - self.data["fuel"]
        if need < 1:
            return self.say("Your tank is already full.")
        litres = min(need, self.data["money"] / FUEL_PRICE)
        if litres < 1:
            return self.say("You cannot afford any fuel.")
        cost = litres * FUEL_PRICE
        self.data["money"] -= cost
        self.data["fuel"] += litres
        self.save()
        self.refresh_all()
        self.say(f"Bought {litres:.0f} litres for {money(cost)}. Tank {self.data['fuel']:.0f} "
                 f"of {self.tank_size()} litres.")

    def accept_job(self):
        if self.trip:
            return self.say("You already have a delivery. Finish it or abandon it first.")
        row = self.job_list.get_selected_row()
        if row is None:
            return self.say("Choose a job first.")
        job = self.data["jobs"][row.get_index()]
        if job["class"] > self.truck_def()[1]:
            return self.say(f"Your truck is too small for {job['cargo']}. You need the "
                            f"{TRUCKS[job['class'] - 1][0]} or bigger. Visit the Garage.")
        est = job["km"] * self.truck_stats()["lpk"] * (0.6 + 0.8 * job["weight"]) * 0.8
        if self.data["fuel"] < 5:
            return self.say("Your tank is nearly empty. Press Buy fuel first.")
        self.data["jobs"].remove(job)
        self.trip = Trip(job, self.truck_stats(), self.data["settings"], self.data["fuel"])
        self.paused = False
        self.notebook.set_current_page(0)
        self.road.grab_focus()
        if self.snd():
            self.sound.engine_start()
        extra = []
        if self.trip.rain:
            extra.append("It is raining, so braking takes longer.")
        if self.trip.night:
            extra.append("It is night time.")
        if est > self.data["fuel"]:
            extra.append("Warning: you may not have enough fuel. Stop at a fuel station on the way.")
        if job["fragile"]:
            extra.append("This cargo is fragile. Avoid crashes and sudden stops.")
        self.say(f"Job accepted: {job['cargo']} to {job['to']}, {job['km']} km. "
                 f"You are in the right lane. Speed limit 50. Press Up arrow to set your speed. "
                 + " ".join(extra))
        self.refresh_all()

    def abandon(self):
        if not self.trip:
            return self.say("You have no delivery to abandon.")
        fee = int(self.trip.job["pay"] * 0.2)
        self.data["money"] -= fee
        self.data["fuel"] = self.trip.fuel
        self.trip = None
        self.sound.silence()
        self.new_jobs()
        self.save()
        self.refresh_all()
        self.say(f"Job abandoned. You paid a {money(fee)} fee and drove back to {self.data['city']}.")

    # ---- Garage page -----------------------------------------------------
    def build_garage(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, border_width=10)
        self.garage_title = Gtk.Label(xalign=0)
        self.garage_title.get_style_context().add_class("title")
        box.pack_start(self.garage_title, False, False, 0)
        self.garage_info = Gtk.Label(xalign=0, wrap=True, selectable=True)
        box.pack_start(self.garage_info, False, False, 0)
        row = Gtk.Box(spacing=8)
        row.pack_start(big_button("_Repair truck", "Fix all damage on your truck", self.repair),
                       False, False, 0)
        box.pack_start(row, False, False, 0)
        box.pack_start(Gtk.Label(label="Upgrades for your current truck:", xalign=0), False, False, 0)
        self.upgrade_box = Gtk.Box(spacing=8)
        box.pack_start(self.upgrade_box, False, False, 0)
        box.pack_start(Gtk.Label(label="Truck dealer. Buy a truck, or switch to one you own:", xalign=0),
                       False, False, 0)
        self.dealer_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.pack_start(self.dealer_box, False, False, 0)
        return box

    def refresh_garage(self):
        t = self.truck_def()
        st = self.truck_stats()
        u = self.upgrades()
        self.garage_title.set_text(f"Garage  -  {money(self.data['money'])}")
        self.garage_info.set_text(
            f"Your truck: {t[0]}, class {t[1]}. {t[8]} Top speed {st['top']} km/h, "
            f"fuel tank {self.tank_size()} litres, uses {st['lpk']:.2f} litres per km. "
            f"Damage {self.data['damage']:.0f} percent. Upgrades: engine {u['engine']}, "
            f"tank {u['tank']}, eco {u['eco']} (of {MAX_UPGRADE} each).")
        for c in self.upgrade_box.get_children():
            self.upgrade_box.remove(c)
        for key, (title, desc, base) in UPGRADES.items():
            lvl = u[key]
            if lvl >= MAX_UPGRADE:
                label = f"{title}: maxed"
            else:
                label = f"{title} {lvl + 1}: {money(base * (lvl + 1))}"
            b = big_button(label, desc, self.buy_upgrade, key)
            b.set_sensitive(lvl < MAX_UPGRADE)
            self.upgrade_box.pack_start(b, False, False, 0)
        for c in self.dealer_box.get_children():
            self.dealer_box.remove(c)
        for i, tr in enumerate(TRUCKS):
            if i == self.data["truck"]:
                label = f"{tr[0]} (driving now)"
            elif i in self.data["owned"]:
                label = f"Drive the {tr[0]}"
            else:
                label = f"Buy {tr[0]} for {money(tr[2])}"
            tip = (f"Class {tr[1]}, top speed {tr[3]} km/h, tank {tr[5]} litres, "
                   f"{tr[6]} litres per km. {tr[8]}")
            b = big_button(label, tip, self.buy_truck, i)
            b.set_halign(Gtk.Align.START)
            b.set_sensitive(i != self.data["truck"])
            self.dealer_box.pack_start(b, False, False, 0)
        self.upgrade_box.show_all()
        self.dealer_box.show_all()

    def repair(self):
        if self.trip:
            return self.say("Finish the delivery before going to the garage.")
        d = self.data["damage"]
        if d < 0.5:
            return self.say("Your truck has no damage.")
        cost = d * REPAIR_PRICE
        if cost > self.data["money"]:
            return self.say(f"Repairs cost {money(cost)}. You do not have enough money.")
        self.data["money"] -= cost
        self.data["damage"] = 0
        self.save()
        self.refresh_all()
        self.say(f"Truck repaired for {money(cost)}. Good as new!")

    def buy_upgrade(self, key):
        if self.trip:
            return self.say("Finish the delivery before going to the garage.")
        u = self.upgrades()
        title, _d, base = UPGRADES[key]
        if u[key] >= MAX_UPGRADE:
            return self.say(f"{title} is already at the top level.")
        cost = base * (u[key] + 1)
        if cost > self.data["money"]:
            return self.say(f"{title} costs {money(cost)}. You have {money(self.data['money'])}.")
        self.data["money"] -= cost
        u[key] += 1
        self.sound.cash()
        self.save()
        self.refresh_all()
        self.say(f"Installed {title} level {u[key]}. You have {money(self.data['money'])} left.")

    def buy_truck(self, i):
        if self.trip:
            return self.say("Finish the delivery before going to the garage.")
        tr = TRUCKS[i]
        if i not in self.data["owned"]:
            if tr[2] > self.data["money"]:
                return self.say(f"The {tr[0]} costs {money(tr[2])}. You have "
                                f"{money(self.data['money'])}. Keep delivering!")
            self.data["money"] -= tr[2]
            self.data["owned"].append(i)
            self.sound.cash()
            msg = f"You bought the {tr[0]}! "
        else:
            msg = ""
        self.data["truck"] = i
        self.data["fuel"] = min(self.data["fuel"], self.tank_size()) if msg == "" else self.tank_size()
        self.new_jobs()
        self.save()
        self.refresh_all()
        self.say(msg + f"You are now driving the {tr[0]}. The job board has new jobs for it.")

    # ---- Map, stats, settings, help --------------------------------------
    def build_map(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, border_width=10)
        t = Gtk.Label(label="Towns and distances", xalign=0)
        t.get_style_context().add_class("title")
        box.pack_start(t, False, False, 0)
        self.map_area = Gtk.DrawingArea()
        self.map_area.set_size_request(400, 300)
        self.map_area.connect("draw", self.draw_map)
        name_widget(self.map_area, "Map picture. The list below says the same thing in words.")
        box.pack_start(self.map_area, True, True, 0)
        self.map_text = Gtk.Label(xalign=0, wrap=True, selectable=True)
        self.map_text.set_can_focus(True)
        box.pack_start(self.map_text, False, False, 0)
        return box

    def draw_map(self, w, cr):
        W, H = w.get_allocated_width(), w.get_allocated_height()
        cr.set_source_rgb(0.85, 0.92, 0.8)
        cr.paint()
        xs = [p[0] for p in CITIES.values()]
        ys = [p[1] for p in CITIES.values()]

        def pt(c):
            x, y = CITIES[c]
            return (40 + (x - min(xs)) / (max(xs) - min(xs)) * (W - 160),
                    30 + (max(ys) - y) / (max(ys) - min(ys)) * (H - 60))
        here = self.data["city"]
        cr.set_source_rgba(0.4, 0.4, 0.4, 0.5)
        cr.set_line_width(2)
        for c in CITIES:
            if c != here:
                cr.move_to(*pt(here))
                cr.line_to(*pt(c))
        cr.stroke()
        if self.trip:
            cr.set_source_rgb(0.9, 0.5, 0)
            cr.set_line_width(5)
            cr.move_to(*pt(here))
            cr.line_to(*pt(self.trip.job["to"]))
            cr.stroke()
        for c in CITIES:
            x, y = pt(c)
            cr.set_source_rgb(0.8, 0.1, 0.1) if c == here else cr.set_source_rgb(0.1, 0.2, 0.5)
            cr.arc(x, y, 8 if c == here else 6, 0, 2 * math.pi)
            cr.fill()
            RoadView.label(cr, c, x + 10, y + 5, 14, (0, 0, 0))

    def refresh_map(self):
        here = self.data["city"]
        parts = [f"You are in {here}."]
        for c in sorted(CITIES, key=lambda c: city_distance(here, c)):
            if c != here:
                parts.append(f"{c}: {city_distance(here, c)} km.")
        self.map_text.set_text(" ".join(parts))
        self.map_area.queue_draw()

    def build_stats(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, border_width=10)
        t = Gtk.Label(label="Your trucking career", xalign=0)
        t.get_style_context().add_class("title")
        box.pack_start(t, False, False, 0)
        self.stats_label = Gtk.Label(xalign=0, wrap=True, selectable=True)
        self.stats_label.set_can_focus(True)
        box.pack_start(self.stats_label, False, False, 0)
        box.pack_start(big_button("_Read aloud", "Speak your stats", lambda: self.say(
            self.stats_label.get_text())), False, False, 0)
        return box

    def refresh_stats(self):
        s = self.data["stats"]
        rank = ["Rookie", "Driver", "Road Pro", "Highway Legend", "Trucking Tycoon"][
            min(4, s["deliveries"] // 8)]
        self.stats_label.set_text(
            f"Driver {self.data['driver']}, rank {rank}. Money {money(self.data['money'])}. "
            f"Deliveries {s['deliveries']}, on time {s['on_time']}. "
            f"Distance driven {s['km']:.1f} km. Total earned {money(s['earned'])}. "
            f"Speeding fines {money(s['fines'])}. Crashes {s['crashes']}. "
            f"Trucks owned: {', '.join(TRUCKS[i][0] for i in self.data['owned'])}.")

    def build_settings(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, border_width=10)
        s = self.data["settings"]

        def check(label, key, tip):
            cb = Gtk.CheckButton.new_with_mnemonic(label)
            cb.set_active(s[key])
            name_widget(cb, label.replace("_", ""), tip)
            cb.connect("toggled", lambda b: self.set_setting(key, b.get_active()))
            box.pack_start(cb, False, False, 0)

        check("Built-in _voice", "speech",
              "Speak messages aloud. Best for driving, even with a screen reader.")
        check("_Sound effects and traffic beeps", "sounds", "Beeps for traffic ahead and beside you")
        check("_Engine sound", "engine", "A hum that rises with your speed")
        check("_Auto brake assist", "autobrake", "The truck slows down for traffic ahead by itself")
        check("Speak road _signs and stops", "chatty", "Announce signs, cameras and fuel stations ahead")
        check("_Large text", "large", "Make all text bigger")
        check("_High contrast", "contrast", "Yellow on black colours")

        box.pack_start(app_voices.voice_row(before=self.speaker.stop, get_rate=lambda: self.speaker.rate),
                       False, False, 0)
        for label, key, lo, hi, step, tip in (
            ("Speech _rate", "rate", 100, 320, 10, "Words per minute for the built-in voice"),
            ("_Traffic amount", "traffic", 1, 3, 1, "1 light, 2 normal, 3 heavy")):
            row = Gtk.Box(spacing=8)
            lab = Gtk.Label.new_with_mnemonic(label)
            spin = Gtk.SpinButton.new_with_range(lo, hi, step)
            spin.set_value(s[key])
            lab.set_mnemonic_widget(spin)
            name_widget(spin, label.replace("_", ""), tip)
            spin.connect("value-changed", lambda b, k=key: self.set_setting(k, int(b.get_value())))
            row.pack_start(lab, False, False, 0)
            row.pack_start(spin, False, False, 0)
            box.pack_start(row, False, False, 0)
        box.pack_start(big_button("Start a _new game", "Erase your progress and start over",
                                  self.reset_game), False, False, 12)
        if not self.speaker.exe:
            box.pack_start(Gtk.Label(label="Note: espeak-ng was not found, so the built-in voice is off.",
                                     xalign=0, wrap=True), False, False, 0)
        if not self.sound.ok:
            box.pack_start(Gtk.Label(label="Note: GStreamer sound is not available, so beeps are off.",
                                     xalign=0, wrap=True), False, False, 0)
        return box

    def set_setting(self, key, value):
        self.data["settings"][key] = value
        if key == "rate":
            self.speaker.rate = value
        if key in ("large", "contrast"):
            self.apply_style()
            self.road.queue_draw()
        if key in ("engine", "sounds") and not value:
            self.sound.silence()
        self.save()

    def reset_game(self):
        dlg = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.QUESTION,
                                buttons=Gtk.ButtonsType.YES_NO,
                                text="Erase all progress and start a new game?")
        ok = dlg.run() == Gtk.ResponseType.YES
        dlg.destroy()
        if ok:
            settings = self.data["settings"]
            self.trip = None
            self.data = new_save()
            self.data["settings"] = settings
            self.new_jobs()
            self.save()
            self.refresh_all()
            GLib.idle_add(self.first_run)

    def build_help(self):
        sc = Gtk.ScrolledWindow()
        lab = Gtk.Label(label=HELP_TEXT, xalign=0, yalign=0, wrap=True, selectable=True, margin=12)
        lab.set_can_focus(True)
        sc.add(lab)
        return sc

    def refresh_all(self):
        self.refresh_jobs()
        self.refresh_garage()
        self.refresh_map()
        self.refresh_stats()
        self.update_hud_labels()
        self.road.queue_draw()

    # ---- keyboard --------------------------------------------------------
    def on_switch_page(self, _nb, _page, num):
        if hasattr(self, "data") and self.snd():
            self.sound.menu_click()
        if self.trip and num != 0 and not self.paused:
            self.paused = True
            self.sound.silence()
            self.say("Paused while you look at another tab.", urgent=True)

    def on_key(self, _w, ev):
        k = ev.keyval
        if k == Gdk.KEY_F1:
            self.notebook.set_current_page(6)
            self.say(HELP_TEXT.split("\n\n")[0].replace("\n", " "))
            return True
        if k == Gdk.KEY_F6 and self.trip:
            self.notebook.set_current_page(0)
            self.road.grab_focus()
            self.say("Road focused. You can drive.")
            return True
        return False

    def on_road_key(self, _w, ev):
        t = self.trip
        k = ev.keyval
        if ev.state & (Gdk.ModifierType.MOD1_MASK | Gdk.ModifierType.CONTROL_MASK):
            return False
        if t is None:
            if k in (Gdk.KEY_Up, Gdk.KEY_Down, Gdk.KEY_space):
                self.say("No job yet. Press Alt+J for the job board.")
                return True
            return False
        if k in (Gdk.KEY_p, Gdk.KEY_P, Gdk.KEY_Escape):
            self.toggle_pause()
            return True
        if self.paused:
            if k in (Gdk.KEY_Up, Gdk.KEY_Down, Gdk.KEY_Left, Gdk.KEY_Right, Gdk.KEY_space):
                self.say("Paused. Press P to drive.")
                return True
            return False
        top = t.top_speed()
        if k in (Gdk.KEY_Up, Gdk.KEY_Page_Up, Gdk.KEY_Down, Gdk.KEY_Page_Down):
            step = {Gdk.KEY_Up: 5, Gdk.KEY_Page_Up: 20, Gdk.KEY_Down: -5, Gdk.KEY_Page_Down: -20}[k]
            new = max(0, min(top, round((t.target + step) / 5) * 5))
            if new == t.target and step > 0:
                self.say(f"Top speed {top}.")
            else:
                t.target = new
                lim = t.limit_at(t.pos)
                warn = f" Over the limit of {lim}!" if new > lim + 2 else ""
                self.say(f"{new}.{warn}" if new else "Stopping.")
                self.sound.tone(500 + new * 4, 40, volume=0.2) if self.snd() else None
            return True
        if k == Gdk.KEY_space:
            t.target = 0
            if self.snd():
                self.sound.air_brake()
            if t.speed > 60 and t.job["fragile"]:
                t.damage_cargo = min(100, t.damage_cargo + 4)
                self.say("Hard braking! The fragile cargo shifted.")
            else:
                self.say("Braking to a stop.")
            return True
        if k in (Gdk.KEY_Left, Gdk.KEY_Right):
            ok, msg = t.change_lane(-1 if k == Gdk.KEY_Left else 1)
            if self.snd():
                if ok:
                    self.sound.indicator(-1 if k == Gdk.KEY_Left else 1)
                else:
                    self.sound.rumble(-0.8 if k == Gdk.KEY_Left else 0.8)
            self.say(msg)
            return True
        if k in (Gdk.KEY_h, Gdk.KEY_H):
            if self.snd():
                self.sound.horn()
            if t.horn_cool <= 0:
                gap, c = t.gap_ahead()
                if c is not None and gap < 60 and c.lane != 0:
                    # the car ahead moves over if it can
                    for nl in (c.lane - 1, c.lane + 1):
                        if 0 <= nl < LANES and not t.lane_closed(nl, c.pos) and not any(
                                o.lane == nl and abs(o.pos - c.pos) < 25 for o in t.cars if o is not c) \
                                and not (nl == t.lane):
                            c.lane = nl
                            self.say(f"Honk! The {c.kind} moved over.", urgent=False)
                            if self.snd():
                                self.sound.indicator(-1 if nl < t.lane else 1)
                            break
                t.horn_cool = 3
            return True
        if k in (Gdk.KEY_r, Gdk.KEY_R):
            self.try_refuel()
            return True
        toggles = {Gdk.KEY_m: ("sounds", "Sound effects"), Gdk.KEY_e: ("engine", "Engine sound"),
                   Gdk.KEY_v: ("speech", "Built-in voice")}
        if k in toggles or k in (Gdk.KEY_M, Gdk.KEY_E, Gdk.KEY_V):
            key, name = toggles[Gdk.keyval_to_lower(k)]
            self.set_setting(key, not self.data["settings"][key])
            on = self.data["settings"][key]
            if key == "speech" and not on:
                self.speaker.stop()
                self.status.set_text(f"{name} off.")
            else:
                self.say(f"{name} {'on' if on else 'off'}.")
            return True
        if k in (Gdk.KEY_s, Gdk.KEY_S):
            self.save()
            self.say("Game saved.")
            return True
        if k in (Gdk.KEY_f, Gdk.KEY_F):
            j = t.job
            self.say(f"Taking {j['cargo']} from {self.data['city']} to {j['to']}, {j['km']} km. "
                     f"Pays {money(j['pay'])}.")
            return True
        if k == Gdk.KEY_8:
            self.say("Keys: Up and Down for speed, Page Up and Page Down for 20, Space to stop, "
                     "Left and Right for lanes, H horn, R refuel, 1 speed, 2 fuel, 3 distance, "
                     "4 traffic, 5 time, 6 next sign, 7 damage and money, F destination, "
                     "M sounds, E engine, V voice, S save, P pause, F1 help.")
            return True
        info = {Gdk.KEY_1: self.info_speed, Gdk.KEY_2: self.info_fuel, Gdk.KEY_3: self.info_left,
                Gdk.KEY_4: self.info_traffic, Gdk.KEY_5: self.info_time, Gdk.KEY_6: self.info_next,
                Gdk.KEY_7: self.info_money}
        if k in info:
            self.say(info[k]())
            return True
        return False

    def snd(self):
        return self.data["settings"]["sounds"]

    def toggle_pause(self):
        if not self.trip:
            return self.say("Nothing to pause.")
        self.paused = not self.paused
        if self.paused:
            self.sound.silence()
            if self.snd():
                self.sound.seq([660, 440], gap=120)
            self.say("Paused. Press P to carry on.")
        else:
            self.notebook.set_current_page(0)
            self.road.grab_focus()
            self.say("Driving again.")
        self.road.queue_draw()

    # ---- spoken info -----------------------------------------------------
    def info_speed(self):
        t = self.trip
        lim = t.limit_at(t.pos)
        return f"Speed {t.speed:.0f}, target {t.target:.0f}, limit {lim}, {t.zone_label(t.pos)}."

    def info_fuel(self):
        t = self.trip
        km = t.fuel / (t.stats["lpk"] * (0.6 + 0.8 * t.weight) * 0.85)
        st = [s - t.pos for s in t.stations if s > t.pos]
        extra = f" Next fuel station in {Trip.round_dist(st[0])}." if st else " No more fuel stations."
        return f"Fuel {t.fuel:.0f} litres, about {km:.1f} km of driving.{extra}"

    def info_left(self):
        t = self.trip
        return f"{Trip.round_dist(max(0, t.length - t.pos))} to the depot in {t.job['to']}."

    def info_traffic(self):
        t = self.trip
        parts = [f"You are in the {SIDE_NAMES[t.lane]}."]
        gap, c = t.gap_ahead()
        if c is not None and gap < 250:
            parts.append(f"A {c.kind} ahead in {gap:.0f} metres going {c.speed:.0f}.")
        else:
            parts.append("Your lane is clear ahead.")
        for side, lane in (("left", t.lane - 1), ("right", t.lane + 1)):
            if 0 <= lane < LANES:
                if t.lane_closed(lane, t.pos + 30):
                    parts.append(f"The {side} lane is closed.")
                    continue
                b = t.beside(lane)
                if b:
                    parts.append(f"A {b.kind} is beside you on the {side}.")
                else:
                    ahead = t.car_ahead(lane, t.pos)
                    if ahead and ahead.pos - t.pos < 120:
                        parts.append(f"{side.capitalize()} lane: {ahead.kind} {ahead.pos - t.pos:.0f} metres ahead.")
                    else:
                        parts.append(f"{side.capitalize()} lane is clear.")
        return " ".join(parts)

    def info_time(self):
        t = self.trip
        rem = t.job["deadline"] - t.elapsed
        if rem >= 0:
            return f"{self.fmt_time(rem)} left to deliver on time."
        return f"You are {self.fmt_time(-rem)} late. Pay drops the later you are."

    def info_next(self):
        t = self.trip
        nxt = [u for u in t.upcoming() if u[0] > 0][:2]
        if not nxt:
            return "Nothing ahead."
        return " Then ".join(f"{text} in {Trip.round_dist(d)}." for d, _k, text in nxt)

    def info_money(self):
        t = self.trip
        return (f"Truck damage {t.damage_truck + self.data['damage']:.0f} percent, cargo damage "
                f"{t.damage_cargo:.0f} percent. Fines this trip {money(t.fines)}. "
                f"Job pays {money(t.job['pay'])}. You have {money(self.data['money'])}.")

    # ---- on the road -----------------------------------------------------
    def try_refuel(self):
        t = self.trip
        ok, msg = t.can_refuel()
        if not ok:
            return self.say(msg)
        need = self.tank_size() - t.fuel
        litres = min(need, max(0, self.data["money"]) / FUEL_PRICE)
        if litres < 1:
            return self.say("Your tank is full." if need < 1 else "You cannot afford fuel.")
        cost = litres * FUEL_PRICE
        self.data["money"] -= cost
        t.fuel += litres
        t.fuel_cost += cost
        t.refuelling = 4.0
        if self.snd():
            self.sound.air_brake()
            self.sound.later(700, self.sound.glug)
        t.target = 0
        t.speed = 0
        self.say(f"Pulling in. Filling {litres:.0f} litres for {money(cost)}. Please wait.")

    def tick(self):
        now = time.monotonic()
        dt = min(0.1, now - self.last_tick)
        self.last_tick = now
        self.speaker.pump()
        t = self.trip
        if t is None or self.paused:
            return True
        events = []
        t.update(dt, events)
        self.handle_events(events)
        if self.trip is None:
            return True
        s = self.data["settings"]
        self.sound.engine(t.speed, getattr(t, "throttle", 0), s["engine"] and s["sounds"])
        if s["sounds"]:
            self.traffic_sounds(dt)
        self.hud_timer += dt
        if self.hud_timer > 0.25:
            self.hud_timer = 0
            self.update_hud_labels()
        self.road.queue_draw()
        return True

    def traffic_sounds(self, dt):
        t = self.trip
        self.beep_timer -= dt
        self.side_timer -= dt
        gap, c = t.gap_ahead()
        if c is not None and gap < 90 and (t.speed - c.speed > -3 or gap < 30):
            interval = max(0.09, min(0.9, gap / 90.0))
            if self.beep_timer <= 0:
                self.sound.tone(500 + (90 - gap) * 9, 55)
                self.beep_timer = interval
        if self.side_timer <= 0:
            self.side_timer = 0.8
            for d in (-1, 1):
                if t.beside(t.lane + d):
                    self.sound.effect("triangle", 140, 90, 0.35, pan=0.9 * d)
                    break

    def handle_events(self, events):
        t = self.trip
        s = self.data["settings"]
        for kind, text in events:
            if kind == "crash":
                if s["sounds"]:
                    self.sound.crash()
                    self.sound.later(650, lambda: self.sound.tone(220, 300, 0, 0.3))
                self.say(text)
            elif kind == "gear":
                if s["sounds"] and s["engine"]:
                    self.sound.gear()
            elif kind == "lowfuel":
                if s["sounds"]:
                    self.sound.warning()
                self.say(text)
            elif kind == "fine":
                if s["sounds"]:
                    self.sound.flash()
                self.say(text)
            elif kind == "camera_ok":
                if s["chatty"]:
                    self.say(text, urgent=False)
            elif kind in ("ahead", "limit", "fuelhere"):
                if s["chatty"] or kind != "ahead":
                    if s["sounds"]:
                        self.sound.ding()
                    self.say(text, urgent=kind != "ahead")
            elif kind == "missed":
                self.say(text)
            elif kind == "refuelled":
                if s["sounds"]:
                    self.sound.chime()
                self.say(f"Tank full: {t.fuel:.0f} litres. Back on the road. Set your speed with Up arrow.")
            elif kind == "empty":
                self.out_of_fuel()
            elif kind == "arrived":
                self.finish_trip()
                return

    def out_of_fuel(self):
        t = self.trip
        cost = 300
        litres = min(self.tank_size() * 0.25, self.tank_size() - t.fuel)
        self.data["money"] -= cost + litres * FUEL_PRICE
        t.fuel += litres
        t.fuel_cost += cost + litres * FUEL_PRICE
        t.elapsed += 90
        t.towed = False
        self.say(f"Out of fuel! Roadside help brought {litres:.0f} litres for "
                 f"{money(cost + litres * FUEL_PRICE)} and you lost 90 seconds. Set your speed again.")

    def finish_trip(self):
        t = self.trip
        job = t.job
        pay = job["pay"]
        lines = [f"Delivered {job['cargo']} to {job['to']}!"]
        late = t.elapsed - job["deadline"]
        bonus = 0
        if late <= 0:
            bonus = int(pay * 0.2)
            lines.append(f"On time bonus {money(bonus)}.")
            self.data["stats"]["on_time"] += 1
        else:
            cut = min(0.5, late / 10 * 0.02)
            lines.append(f"{self.fmt_time(late)} late, pay cut {cut * 100:.0f} percent.")
            pay = int(pay * (1 - cut))
        cargo_cut = int(pay * t.damage_cargo / 100)
        if cargo_cut:
            lines.append(f"Cargo damage costs {money(cargo_cut)}.")
        if t.fines:
            lines.append(f"Speeding fines {money(t.fines)}.")
        total = pay + bonus - cargo_cut - t.fines
        lines.append(f"You earned {money(total)}.")
        self.data["money"] += total
        self.data["city"] = job["to"]
        self.data["fuel"] = t.fuel
        self.data["damage"] = min(100, self.data["damage"] + t.damage_truck)
        st = self.data["stats"]
        st["deliveries"] += 1
        st["km"] += job["km"]
        st["earned"] += max(0, total)
        st["fines"] += t.fines
        st["crashes"] += t.crashes
        if self.data["damage"] > 40:
            lines.append(f"Your truck is {self.data['damage']:.0f} percent damaged. Visit the Garage.")
        nxt = [tr for i, tr in enumerate(TRUCKS) if i not in self.data["owned"]]
        if nxt and self.data["money"] >= nxt[0][2]:
            lines.append(f"You can afford the {nxt[0][0]} at the Garage!")
        lines.append(f"You now have {money(self.data['money'])}. Press Alt+J for new jobs.")
        self.trip = None
        self.sound.silence()
        if self.data["settings"]["sounds"]:
            self.sound.air_brake()
            self.sound.later(800, self.sound.fanfare)
            self.sound.later(1800, self.sound.cash)
        self.new_jobs()
        self.save()
        self.refresh_all()
        self.say(" ".join(lines))

    def on_destroy(self, *_):
        if self.trip:
            # keep the fuel you have; the job goes back on the board
            self.data["jobs"].insert(0, self.trip.job)
            self.data["fuel"] = self.trip.fuel
        write_save(self.data)
        self.speaker.stop()
        self.sound.shutdown()


class TruckApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="io.github.carolweeks.OpenRoadTrucker")

    def do_activate(self):
        win = self.get_active_window() or TruckWindow(self)
        win.present()


if __name__ == "__main__":
    sys.exit(TruckApp().run(sys.argv))
