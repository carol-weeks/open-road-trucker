#!/usr/bin/env python3
# Open Road Trucker: an accessible truck driving game you play by ear.
#
# Haul cargo between ten towns. Buy four trucks and upgrade them. Watch for
# traffic, speed cameras, roadworks, rain and night, and keep an eye on the
# fuel. Everything is played with the keyboard; the game speaks through
# speech-dispatcher (so Linda's voice and settings are used) and plays an
# engine that follows your speed, traffic beeps from the side the traffic is
# on, and sound effects.
#
# The game itself (the Game and Drive classes) has no screen and no sound,
# so it can be tested on its own:  open_road_trucker.py --self-test
# The window is GTK 3, so Linda reads every button and heading.
#
# Copyright 2026 Josh. GPL-3.0-or-later. The sounds are made by this file.

import json
import math
import os
import random
import shutil
import struct
import subprocess
import sys
import wave

VERSION = "1.0"

# How much faster than real life the road goes by. At 15, an hour on the
# road takes four minutes, and a 100-mile haul about seven.
TIME_SCALE = 15

TOWNS = {
    # name: (x, y) in miles on the map
    "Cedar Falls": (0, 0),
    "Millbrook": (48, 22),
    "Harbor City": (110, -15),
    "Pine Ridge": (35, 80),
    "Dry Creek": (-60, 40),
    "Granite Peak": (90, 95),
    "Riverside": (-30, -55),
    "Sandy Hollow": (150, 40),
    "Fort Lowell": (-95, -10),
    "Maple Junction": (60, -70),
}

TRUCKS = [
    # id, name, price, top speed, acceleration (mph per second),
    # tank (gallons), miles per gallon, most cargo (tons), about
    ("hauler", "Old Hauler", 0, 62, 2.0, 90, 5.5, 18,
     "Your uncle's old truck. Slow and thirsty, but it runs."),
    ("runner", "Road Runner", 28000, 68, 2.6, 120, 6.5, 22,
     "A light, quick day truck. Good on fuel."),
    ("king", "Highway King", 65000, 75, 3.2, 150, 7.0, 26,
     "A long-haul sleeper truck. Fast and comfortable."),
    ("titan", "Titan Heavy", 120000, 72, 3.0, 200, 6.0, 40,
     "Built for the heaviest loads, like steel and machinery."),
]

UPGRADES = [
    # id, name, price, most levels, what it does
    ("engine", "Engine tune", 4000, 3, "Each level adds 10 percent more pull and 3 miles per hour of top speed."),
    ("tank", "Bigger fuel tank", 2500, 1, "Holds a quarter more fuel."),
    ("tires", "Rain tires", 3000, 1, "Brakes almost as well in the rain as in the dry."),
    ("lights", "Bright headlights", 1500, 1, "At night you hear about traffic and hazards as early as in daylight."),
]

CARGO = [
    # name, tons, dollars per mile, fragile, urgent
    ("furniture", 8, 9, False, False),
    ("fresh produce", 12, 11, False, True),
    ("steel coils", 30, 14, False, False),
    ("electronics", 6, 13, True, False),
    ("lumber", 20, 10, False, False),
    ("medical supplies", 4, 15, True, True),
    ("canned food", 16, 9, False, False),
    ("machine parts", 34, 15, False, False),
    ("glass panels", 14, 13, True, False),
    ("mail and parcels", 10, 12, False, True),
]

KEYS_HELP = [
    ("Up arrow, held", "gas"),
    ("Down arrow, held", "brake"),
    ("Left and Right arrows", "change lane"),
    ("C", "cruise control on or off, at your speed"),
    ("Space", "horn"),
    ("L", "headlights on or off"),
    ("W", "wipers on or off"),
    ("F", "pull into a fuel station, below 30 miles per hour"),
    ("S", "speed and speed limit"),
    ("D", "distance to go"),
    ("T", "time, and time left for the delivery"),
    ("G", "fuel gauge"),
    ("I", "everything at once"),
    ("N", "what's next on the road"),
    ("R", "repeat the last message"),
    ("Escape or P", "pause"),
    ("F1", "this list"),
]


def truck_by_id(tid):
    return next(t for t in TRUCKS if t[0] == tid)


def town_distance(a, b):
    (x1, y1), (x2, y2) = TOWNS[a], TOWNS[b]
    # Roads wind, so a road is about a fifth longer than a straight line.
    return round(math.hypot(x2 - x1, y2 - y1) * 1.2)


def money(n):
    return ("minus " if n < 0 else "") + "$" + format(abs(int(round(n))), ",")


def clock_text(minutes):
    m = int(minutes) % (24 * 60)
    h, mm = divmod(m, 60)
    suffix = "AM" if h < 12 else "PM"
    h12 = h % 12 or 12
    return f"{h12}:{mm:02d} {suffix}"


def duration_text(minutes):
    minutes = int(round(minutes))
    h, m = divmod(abs(minutes), 60)
    parts = []
    if h:
        parts.append(f"{h} hour" + ("s" if h != 1 else ""))
    if m or not h:
        parts.append(f"{m} minute" + ("s" if m != 1 else ""))
    return " and ".join(parts)


def miles_text(m):
    if m < 0.15:
        return "just ahead"
    if m < 0.35:
        return "a quarter mile"
    if m < 0.7:
        return "half a mile"
    if m < 1.25:
        return "1 mile"
    return f"{round(m)} miles"


# ---------------------------------------------------------------- the game

class Game:
    """Everything that is saved: money, trucks, where you are, the clock."""

    def __init__(self):
        self.money = 2500
        self.town = "Cedar Falls"
        self.owned = {"hauler": {"engine": 0, "tank": 0, "tires": 0, "lights": 0}}
        self.truck = "hauler"
        self.fuel = 60.0
        self.damage = 0.0
        self.minutes = 8 * 60          # game clock, minutes since day 1 began
        self.deliveries = 0
        self.miles = 0.0
        self.fines = 0
        self.settings = {"voice_rate": 0, "engine_volume": 60, "effects_volume": 80,
                         "speak": True}
        self.jobs = []
        self.new_jobs()

    # --- saving
    def to_json(self):
        d = dict(self.__dict__)
        d.pop("jobs", None)
        return d

    @classmethod
    def from_json(cls, d):
        g = cls()
        for k, v in d.items():
            if hasattr(g, k):
                setattr(g, k, v)
        if g.town not in TOWNS:
            g.town = "Cedar Falls"
        g.new_jobs()
        return g

    # --- your truck
    def spec(self, tid=None):
        """The truck's numbers with its upgrades."""
        tid = tid or self.truck
        t = truck_by_id(tid)
        up = self.owned.get(tid, {})
        eng = up.get("engine", 0)
        return {
            "id": tid, "name": t[1], "top": t[3] + 3 * eng, "accel": t[4] * (1 + 0.1 * eng),
            "tank": t[5] * (1.25 if up.get("tank") else 1), "mpg": t[6], "cargo": t[7],
            "tires": bool(up.get("tires")), "lights": bool(up.get("lights")),
        }

    @property
    def day(self):
        return int(self.minutes // (24 * 60)) + 1

    def is_night(self, minutes=None):
        h = ((self.minutes if minutes is None else minutes) // 60) % 24
        return h >= 20 or h < 6

    # --- jobs
    def new_jobs(self):
        rng = random.Random()
        others = [t for t in TOWNS if t != self.town]
        rng.shuffle(others)
        self.jobs = []
        for dest in others[:5]:
            name, tons, rate, fragile, urgent = rng.choice(CARGO)
            miles = town_distance(self.town, dest)
            pay = round(miles * rate * (1.3 if urgent else 1.0) / 10) * 10 + 150
            hours = miles / 50 * (1.15 if urgent else 1.6) + 0.5
            self.jobs.append({"cargo": name, "tons": tons, "from": self.town, "to": dest,
                              "miles": miles, "pay": pay, "fragile": fragile, "urgent": urgent,
                              "hours": round(hours, 1)})

    def job_text(self, j):
        bits = [f"{j['cargo'].capitalize()} to {j['to']}, {j['miles']} miles, pays {money(j['pay'])}",
                f"{j['tons']} tons", f"deliver within {duration_text(j['hours'] * 60)}"]
        if j["urgent"]:
            bits.append("urgent")
        if j["fragile"]:
            bits.append("fragile")
        if j["tons"] > self.spec()["cargo"]:
            bits.append(f"too heavy for your truck, which carries {self.spec()['cargo']} tons")
        return ", ".join(bits) + "."

    # --- garage and dealer
    def repair_cost(self):
        return int(round(self.damage * 25))

    def repair(self):
        cost = self.repair_cost()
        if cost == 0:
            return "Your truck has no damage."
        if self.money < cost:
            return f"Repairs cost {money(cost)}. You have {money(self.money)}."
        self.money -= cost
        self.damage = 0
        return f"Repaired for {money(cost)}. Your truck is like new."

    def fuel_price(self):
        return 4.20

    def refuel(self):
        need = self.spec()["tank"] - self.fuel
        if need < 0.5:
            return 0, "The tank is already full."
        cost = need * self.fuel_price()
        if self.money < cost:
            need = max(0, self.money / self.fuel_price())
            cost = need * self.fuel_price()
        self.money -= cost
        self.fuel += need
        return cost, f"Filled up with {round(need)} gallons for {money(cost)}."

    def buy_truck(self, tid):
        t = truck_by_id(tid)
        if tid in self.owned:
            self.truck = tid
            self.fuel = min(self.fuel, self.spec()["tank"])
            return True, f"You're now driving your {t[1]}."
        if self.money < t[2]:
            return False, f"The {t[1]} costs {money(t[2])}. You have {money(self.money)}."
        self.money -= t[2]
        self.owned[tid] = {"engine": 0, "tank": 0, "tires": 0, "lights": 0}
        self.truck = tid
        self.fuel = self.spec()["tank"]
        self.damage = 0
        return True, f"You bought the {t[1]} for {money(t[2])}. It comes with a full tank."

    def buy_upgrade(self, uid):
        u = next(x for x in UPGRADES if x[0] == uid)
        have = self.owned[self.truck].get(uid, 0)
        if have >= u[3]:
            return False, f"Your truck already has the best {u[1].lower()}."
        price = u[2] * (have + 1)
        if self.money < price:
            return False, f"{u[1]} costs {money(price)}. You have {money(self.money)}."
        self.money -= price
        self.owned[self.truck][uid] = have + 1
        return True, f"{u[1]} fitted for {money(price)}."

    def status_text(self):
        s = self.spec()
        return (f"Day {self.day}, {clock_text(self.minutes)}, in {self.town}. "
                f"Money {money(self.money)}. Truck: {s['name']}. "
                f"Fuel {round(self.fuel)} of {round(s['tank'])} gallons. "
                f"Damage {round(self.damage)} percent. "
                f"{self.deliveries} deliveries, {round(self.miles)} miles driven, {money(self.fines)} in fines.")


class Drive:
    """One haul from town to town. tick() moves time on; the screen calls
    the control methods, and say() and sound() are how the drive talks."""

    def __init__(self, game, job, say=None, sound=None, seed=None):
        self.g = game
        self.job = job
        self.spec = game.spec()
        self.rng = random.Random(seed)
        self.say_cb = say or (lambda text, urgent=False: None)
        self.sound_cb = sound or (lambda name, pan=0.0, vol=1.0: None)
        self.length = float(job["miles"])
        self.pos = 0.0
        self.speed = 0.0
        self.lane = 0                    # 0 the right lane, 1 the left lane
        self.gas = False
        self.brake = False
        self.cruise = None
        self.lights = False
        self.wipers = False
        self.start_minutes = game.minutes
        self.deadline = game.minutes + job["hours"] * 60
        self.fines = 0
        self.crashes = 0
        self.damage_start = game.damage
        self.finished = False
        self.result = None
        self.last = ""
        self.paused = False
        self.at_station = None
        self.limit = 35
        self.events = self.make_events()
        self.traffic = []
        self.next_traffic = 2.0
        self.beep_wait = 0.0
        self.warned_fuel = set()
        self.reminder = 0.0
        self.raining = self.rng.random() < 0.3
        self.rain_change = self.rng.uniform(15, 60)
        self.night = game.is_night()

    # --- talking
    def say(self, text, urgent=False):
        self.last = text
        self.say_cb(text, urgent)

    def sound(self, name, pan=0.0, vol=1.0):
        self.sound_cb(name, pan, vol)

    # --- the road
    def make_events(self):
        ev = []
        L = self.length
        # Town streets at both ends.
        ev.append({"type": "limit", "at": 0.0, "limit": 35, "said": True})
        ev.append({"type": "limit", "at": 2.0, "limit": 65})
        ev.append({"type": "limit", "at": L - 2.0, "limit": 35})
        x = 6.0
        while x < L - 6:
            kind = self.rng.choices(["camera", "roadworks", "fuel", "nothing"], [3, 2, 2, 2])[0]
            if kind == "camera":
                ev.append({"type": "camera", "at": x, "limit": self.rng.choice([55, 65])})
            elif kind == "roadworks":
                ev.append({"type": "roadworks", "at": x, "end": x + 1.5, "closed": self.rng.choice([0, 1])})
            elif kind == "fuel":
                ev.append({"type": "fuel", "at": x})
            x += self.rng.uniform(7, 16)
        # Always a fuel station near halfway on long hauls.
        if L > 60 and not any(e["type"] == "fuel" and abs(e["at"] - L / 2) < 15 for e in ev):
            ev.append({"type": "fuel", "at": L / 2})
        ev.append({"type": "depot", "at": L})
        ev.sort(key=lambda e: e["at"])
        for e in ev:
            e.setdefault("said", False)
            e.setdefault("done", False)
        return ev

    def warn_distance(self):
        """How far ahead you hear about things: less at night without good
        lights, and in rain without wipers."""
        d = 1.0
        if self.night and not (self.lights and self.spec["lights"]):
            d = 0.6 if self.lights else 0.3
        if self.raining and not self.wipers:
            d = min(d, 0.4)
        return d

    def current_limit(self):
        lim = 65
        for e in self.events:
            if e["type"] == "limit" and e["at"] <= self.pos:
                lim = e["limit"]
        for e in self.events:
            if e["type"] == "roadworks" and e["at"] <= self.pos <= e["end"]:
                lim = min(lim, 45)
        return lim

    def in_roadworks(self):
        return next((e for e in self.events if e["type"] == "roadworks" and e["at"] <= self.pos <= e["end"]), None)

    # --- controls
    def press_gas(self, down):
        self.gas = down
        if down and self.cruise is not None:
            self.cruise = None
            self.say("Cruise control off.")

    def press_brake(self, down):
        self.brake = down
        if down and self.cruise is not None:
            self.cruise = None
            self.say("Cruise control off.")
        if down and self.speed > 25:
            self.sound("air_brake", 0, 0.6)

    def toggle_cruise(self):
        if self.cruise is not None:
            self.cruise = None
            self.say("Cruise control off.")
        elif self.speed < 20:
            self.say("Cruise control works above 20 miles per hour.")
        else:
            self.cruise = round(self.speed)
            self.say(f"Cruise control on, at {self.cruise}.")

    def change_lane(self, direction):
        """direction -1 left, +1 right."""
        want = self.lane + (1 if direction < 0 else -1)
        if want not in (0, 1):
            self.sound("rumble", -1 if direction < 0 else 1, 0.7)
            self.say("There's no lane on that side." if self.speed < 5 else "That's the edge of the road.")
            return
        if self.speed < 5:
            self.say("Get moving first.")
            return
        beside = next((v for v in self.traffic if v["lane"] == want and abs(v["pos"] - self.pos) < 0.025), None)
        if beside:
            self.sound("horn_car", -0.8 if want == 1 else 0.8)
            side = "left" if want == 1 else "right"
            self.say(f"A {beside['kind']} is beside you in the {side} lane and honks. You stay in your lane.", True)
            return
        self.lane = want
        self.sound("whoosh", -0.6 if want == 1 else 0.6, 0.5)
        rw = self.in_roadworks()
        self.say("Left lane." if want == 1 else "Right lane.")
        if rw and rw["closed"] == want:
            self.hit_cones()

    def horn(self):
        self.sound("horn_truck")

    def toggle_lights(self):
        self.lights = not self.lights
        self.sound("click")
        self.say("Headlights on." if self.lights else "Headlights off.")

    def toggle_wipers(self):
        self.wipers = not self.wipers
        self.sound("click")
        self.say("Wipers on." if self.wipers else "Wipers off.")

    def pull_in(self):
        st = next((e for e in self.events if e["type"] == "fuel" and not e["done"]
                   and -0.15 <= self.pos - e["at"] <= 0.15), None)
        if not st:
            nxt = next((e for e in self.events if e["type"] == "fuel" and e["at"] > self.pos), None)
            self.say("There's no fuel station here." +
                     (f" The next one is in {miles_text(nxt['at'] - self.pos)}." if nxt else " There are no more on this road."))
            return False
        if self.speed > 30:
            self.say("Too fast to pull in. Slow below 30 first.")
            return False
        st["done"] = True
        self.speed = 0
        self.cruise = None
        self.gas = self.brake = False
        self.at_station = st
        self.sound("air_brake")
        self.say("You pull into the fuel station and stop at a pump.")
        return True

    def leave_station(self):
        self.at_station = None
        self.g.minutes += 10
        self.say("Back on the highway, in the right lane. Press Up to get going.")
        self.lane = 0

    # --- reports
    def speed_text(self):
        t = f"{round(self.speed)} miles per hour, limit {self.current_limit()}."
        if self.cruise is not None:
            t += f" Cruise control at {self.cruise}."
        return t

    def distance_text(self):
        left = max(0, self.length - self.pos)
        return f"{miles_text(left) if left < 1.25 else str(round(left, 1)) + ' miles'} to {self.job['to']}."

    def time_text(self):
        left = self.deadline - self.g.minutes
        t = f"It's {clock_text(self.g.minutes)}. "
        if left >= 0:
            t += f"{duration_text(left)} left to deliver."
        else:
            t += f"The delivery is {duration_text(-left)} late."
        return t

    def fuel_text(self):
        pct = self.g.fuel / self.spec["tank"] * 100
        miles = self.g.fuel * self.mpg()
        return f"Fuel {round(pct)} percent, {round(self.g.fuel)} gallons, enough for about {round(miles)} miles."

    def mpg(self):
        return self.spec["mpg"] / (1 + self.job["tons"] / 60)

    def next_text(self):
        for e in self.events:
            if e["at"] > self.pos and e["type"] != "limit":
                return self.event_text(e) + f", in {miles_text(e['at'] - self.pos)}."
        return "Nothing more ahead."

    def event_text(self, e):
        if e["type"] == "camera":
            return f"Speed camera, limit {e['limit']}"
        if e["type"] == "roadworks":
            return f"Roadworks, {'left' if e['closed'] == 1 else 'right'} lane closed, limit 45"
        if e["type"] == "fuel":
            return "Fuel station"
        if e["type"] == "depot":
            return f"The {self.job['to']} depot"
        return ""

    def all_text(self):
        lane = "left" if self.lane else "right"
        extra = []
        if self.raining:
            extra.append("It's raining" + ("" if self.wipers else " and your wipers are off") + ".")
        if self.night:
            extra.append("It's night" + ("" if self.lights else " and your headlights are off") + ".")
        return " ".join([self.speed_text(), f"In the {lane} lane.", self.distance_text(), self.time_text(),
                         self.fuel_text(), f"Damage {round(self.g.damage)} percent."] + extra)

    # --- what happens
    def hit_cones(self):
        self.sound("crash", -0.5 if self.lane else 0.5, 0.6)
        self.g.damage += 3
        self.speed = min(self.speed, 30)
        self.cruise = None
        other = 1 - self.lane
        self.lane = other
        self.say(f"You hit the cones in the closed lane! Damage now {round(self.g.damage)} percent. "
                 f"You swerve into the {'left' if other else 'right'} lane.", True)

    def crash_into(self, v):
        self.crashes += 1
        self.sound("crash", 0, 1.0)
        dmg = 6 + min(14, (self.speed - v["speed"]) / 3)
        self.g.damage = min(100, self.g.damage + dmg)
        self.speed = max(0, v["speed"] - 15)
        self.cruise = None
        self.fines += 500
        self.traffic.remove(v)
        self.say(f"Crash! You ran into the back of a {v['kind']}. Insurance costs you $500, "
                 f"and the truck is {round(self.g.damage)} percent damaged.", True)

    def spawn_traffic(self):
        kind = self.rng.choice(["car", "car", "van", "pickup", "truck", "camper"])
        speed = self.rng.uniform(42, 58) if kind in ("truck", "camper") else self.rng.uniform(48, 62)
        lane = self.rng.choice([0, 0, 1])
        ahead = self.warn_distance() + self.rng.uniform(0.3, 1.0)
        pos = self.pos + ahead
        if pos > self.length - 2.5 or any(abs(v["pos"] - pos) < 0.3 for v in self.traffic):
            return
        rw = next((e for e in self.events if e["type"] == "roadworks" and e["at"] - 0.2 <= pos <= e["end"] + 0.2), None)
        if rw:
            lane = 1 - rw["closed"]
        self.traffic.append({"kind": kind, "lane": lane, "pos": pos, "speed": speed, "said": False})

    def tick(self, dt):
        """Move on by dt real seconds."""
        if self.finished or self.paused or self.at_station:
            return
        g = self.g
        limit = self.current_limit()
        if limit != self.limit:
            self.limit = limit
            self.say(f"Speed limit {limit}.")
        # Pedals.
        grip = 1.0 if not self.raining or self.spec["tires"] else 0.65
        load = 1 - min(0.4, self.job["tons"] / 100)
        if g.fuel <= 0:
            self.speed = max(0, self.speed - 3 * dt)
        elif self.brake:
            self.speed = max(0, self.speed - 9 * grip * dt)
        elif self.gas:
            top = self.spec["top"]
            if self.speed < top:
                self.speed = min(top, self.speed + self.spec["accel"] * load * dt * (1 - self.speed / (top * 1.4)))
        elif self.cruise is not None:
            if self.speed < self.cruise:
                self.speed = min(self.cruise, self.speed + self.spec["accel"] * load * dt)
            else:
                self.speed = max(self.cruise, self.speed - 3 * dt)
        else:
            self.speed = max(0, self.speed - 0.6 * dt)
        # Distance and time.
        moved = self.speed * dt * TIME_SCALE / 3600
        self.pos += moved
        g.miles += moved
        g.minutes += dt * TIME_SCALE / 60
        if self.speed > 0:
            g.fuel = max(0, g.fuel - moved / self.mpg())
        self.check_fuel()
        self.weather(dt)
        self.check_events()
        self.move_traffic(dt)
        self.reminders(dt)
        if not self.finished and self.pos > self.length + 0.3:
            self.missed_depot()

    def check_fuel(self):
        g = self.g
        pct = g.fuel / self.spec["tank"] * 100
        for mark in (25, 10):
            if pct <= mark and mark not in self.warned_fuel:
                self.warned_fuel.add(mark)
                nxt = next((e for e in self.events if e["type"] == "fuel" and e["at"] > self.pos), None)
                where = f" The next fuel station is in {miles_text(nxt['at'] - self.pos)}." if nxt else ""
                self.sound("warn")
                self.say(f"Fuel low, {mark} percent.{where}", mark == 10)
        if g.fuel <= 0 and "empty" not in self.warned_fuel and self.speed < 1:
            self.warned_fuel.add("empty")
            g.fuel = 15
            cost = 400 + 15 * g.fuel_price()
            self.fines += cost
            g.minutes += 60
            self.warned_fuel.discard(10)
            self.warned_fuel.discard(25)
            self.say(f"You ran out of fuel. A tow service brings 15 gallons. That cost {money(cost)} and an hour.", True)

    def weather(self, dt):
        self.rain_change -= dt * TIME_SCALE / 60
        if self.rain_change <= 0:
            self.rain_change = self.rng.uniform(20, 70)
            was = self.raining
            self.raining = self.rng.random() < 0.35
            if self.raining and not was:
                self.say("It's starting to rain. " + ("" if self.wipers else "Turn on the wipers with W. ") +
                         ("" if self.spec["tires"] else "Braking takes longer in the rain."))
            elif was and not self.raining:
                self.say("The rain has stopped.")
        night = self.g.is_night()
        if night != self.night:
            self.night = night
            self.say("It's getting dark. Turn on the headlights with L." if night and not self.lights
                     else "It's getting dark." if night else "The sun is up.")

    def reminders(self, dt):
        self.reminder -= dt
        if self.reminder > 0:
            return
        self.reminder = 45
        if self.raining and not self.wipers and self.speed > 5:
            self.say("You can hardly see in this rain. Turn on the wipers with W.")
        elif self.night and not self.lights and self.speed > 5:
            self.say("It's dark. Turn on the headlights with L.")

    def check_events(self):
        warn = self.warn_distance()
        for e in self.events:
            if e["done"]:
                continue
            ahead = e["at"] - self.pos
            t = e["type"]
            if t == "limit":
                if not e["said"] and 0 < ahead <= 0.5 and e["limit"] < self.limit:
                    e["said"] = True
                    self.say(f"Speed limit {e['limit']} in {miles_text(ahead)}.")
                continue
            if not e["said"] and 0 < ahead <= (2.0 if t in ("fuel", "depot") else warn):
                e["said"] = True
                if t == "camera":
                    self.sound("tick")
                    self.say(f"Speed camera in {miles_text(ahead)}. Limit {e['limit']}.")
                elif t == "roadworks":
                    side = "left" if e["closed"] == 1 else "right"
                    self.sound("warn", -0.5 if e["closed"] else 0.5, 0.6)
                    self.say(f"Roadworks in {miles_text(ahead)}. The {side} lane is closed. Limit 45."
                             + (f" Move to the {'right' if side == 'left' else 'left'} lane." if self.lane == e["closed"] else ""))
                elif t == "fuel":
                    self.say(f"Fuel station in {miles_text(ahead)}. To pull in, slow below 30 and press F as you reach it.")
                elif t == "depot":
                    self.say(f"{self.job['to']} in {miles_text(ahead)}. The depot is at the end of the road. Slow down and stop there.")
            if t == "fuel" and not e.get("near") and 0 < ahead <= 0.25:
                e["near"] = True
                self.sound("tick")
                self.say("The fuel station is here. Press F now to pull in, or drive on.")
            if t == "fuel" and ahead < -0.15:
                e["done"] = True
            if t == "camera" and ahead <= 0:
                e["done"] = True
                over = self.speed - e["limit"]
                self.sound("camera")
                if over > 3:
                    fine = 150 + 15 * round(over)
                    self.fines += fine
                    self.say(f"Flash! The camera caught you at {round(self.speed)} in a {e['limit']}. Fine {money(fine)}.", True)
                else:
                    self.say("You pass the speed camera. No fine.")
            if t == "roadworks":
                if not e.get("entered") and ahead <= 0:
                    e["entered"] = True
                    if self.lane == e["closed"]:
                        self.hit_cones()
                if self.pos > e["end"]:
                    e["done"] = True
                    self.say("End of roadworks.")
            if t == "depot" and ahead <= 0.3 and self.speed < 2 and not self.finished:
                self.deliver()

    def move_traffic(self, dt):
        self.next_traffic -= self.speed * dt * TIME_SCALE / 3600 + dt * 0.01
        if self.next_traffic <= 0:
            self.next_traffic = self.rng.uniform(1.5, 4.0)
            self.spawn_traffic()
        warn = min(0.35, self.warn_distance() * 0.35)
        closest = None
        for v in list(self.traffic):
            v["pos"] += v["speed"] * dt * TIME_SCALE / 3600
            gap = v["pos"] - self.pos
            if gap < -1.5 or gap > 4:
                self.traffic.remove(v)
                continue
            rw = next((e for e in self.events if e["type"] == "roadworks" and e["at"] - 0.3 <= v["pos"] <= e["end"]), None)
            if rw and v["lane"] == rw["closed"]:
                v["lane"] = 1 - rw["closed"]
            if v["lane"] != self.lane:
                if gap < 0 and not v.get("passed") and gap > -0.05:
                    v["passed"] = True
                    self.sound("whoosh", -0.7 if v["lane"] == 1 else 0.7, 0.4)
                continue
            if 0 <= gap <= warn and (closest is None or gap < closest[1]):
                closest = (v, gap)
            if not v["said"] and 0 < gap <= warn and self.speed > v["speed"] + 2:
                v["said"] = True
                self.say(f"Slow {v['kind']} ahead in your lane, going {round(v['speed'])}.")
            if -0.01 < gap <= 0.012 and self.speed > v["speed"]:
                self.crash_into(v)
                return
        self.beep_wait -= dt
        if closest and self.speed > closest[0]["speed"] and self.beep_wait <= 0:
            gap = closest[1]
            self.sound("beep", 0, 0.5)
            self.beep_wait = 0.15 + 1.2 * gap / max(0.05, warn)

    def deliver(self):
        g = self.g
        self.finished = True
        self.speed = 0
        self.sound("air_brake")
        late = g.minutes - self.deadline
        pay = self.job["pay"]
        notes = []
        if late > 0:
            cut = min(0.75, 0.25 * math.ceil(late / 60))
            pay *= 1 - cut
            notes.append(f"You were {duration_text(late)} late, so the pay is cut by {round(cut * 100)} percent.")
        new_damage = max(0, g.damage - self.damage_start)
        if new_damage > 0:
            cut = min(0.8, new_damage / 100 * (2 if self.job["fragile"] else 1))
            pay *= 1 - cut
            notes.append(f"Some of the cargo was damaged, so the pay is cut by {round(cut * 100)} percent.")
        if late <= 0 and new_damage == 0 and self.fines == 0:
            bonus = round(self.job["pay"] * 0.1)
            pay += bonus
            notes.append(f"A clean, on-time delivery: a {money(bonus)} bonus.")
        pay = round(pay)
        g.money += pay - self.fines
        g.fines += self.fines
        g.deliveries += 1
        g.town = self.job["to"]
        g.new_jobs()
        self.result = {"pay": pay, "fines": self.fines, "notes": notes}
        self.sound("cash")
        fines = f" Fines and costs on the road: {money(self.fines)}." if self.fines else ""
        self.say(f"Delivered to {self.job['to']}! You earn {money(pay)}.{fines} " + " ".join(notes) +
                 f" You now have {money(g.money)}.", True)

    def missed_depot(self):
        self.pos = self.length - 0.6
        self.speed = 0
        self.cruise = None
        self.g.minutes += 15
        self.say("You drove past the depot. You turn around and come back, which takes 15 minutes. "
                 "The depot is just ahead: drive slowly and stop.", True)


# ------------------------------------------------------------------ sounds

def make_sounds(folder):
    """Make the game's sound effects as WAV files."""
    os.makedirs(folder, exist_ok=True)
    rate = 22050
    rng = random.Random(7)

    def write(name, samples):
        with wave.open(os.path.join(folder, name + ".wav"), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(b"".join(struct.pack("<h", int(max(-1, min(1, s)) * 30000)) for s in samples))

    def env(i, n, attack=0.01, release=0.1):
        t, d = i / rate, n / rate
        a = min(1, t / attack) if attack else 1
        r = min(1, (d - t) / release) if release else 1
        return max(0, a * r)

    def tone(freqs, secs, shape="sine", vol=0.5, attack=0.01, release=0.1):
        n = int(rate * secs)
        out = []
        for i in range(n):
            s = 0
            for f in freqs:
                ph = (i * f / rate) % 1
                s += math.sin(2 * math.pi * ph) if shape == "sine" else (1 if ph < 0.5 else -1) * 0.6 if shape == "square" else 2 * ph - 1
            out.append(s / len(freqs) * vol * env(i, n, attack, release))
        return out

    def noise(secs, vol=0.5, decay=3.0, lowpass=0.2):
        n = int(rate * secs)
        out, last = [], 0
        for i in range(n):
            last += lowpass * (rng.uniform(-1, 1) - last)
            out.append(last * vol * math.exp(-decay * i / rate) * 3)
        return out

    def mix(*parts):
        n = max(len(p) for p in parts)
        return [sum(p[i] for p in parts if i < len(p)) for i in range(n)]

    write("horn_truck", tone([155, 196, 233], 0.9, "saw", 0.6, 0.03, 0.08))
    write("horn_car", tone([400, 500], 0.35, "square", 0.5, 0.01, 0.05))
    write("air_brake", noise(0.7, 0.4, 4, 0.6))
    write("crash", mix(noise(1.2, 0.9, 3, 0.35), tone([55], 0.6, "sine", 0.8, 0.001, 0.5)))
    write("beep", tone([1050], 0.07, "sine", 0.6, 0.002, 0.02))
    write("tick", tone([1500], 0.03, "sine", 0.5, 0.001, 0.02))
    write("click", tone([2200], 0.015, "square", 0.4, 0.001, 0.01))
    write("warn", tone([660, 990], 0.25, "sine", 0.5, 0.01, 0.08) + tone([660, 990], 0.25, "sine", 0.5, 0.01, 0.08))
    write("camera", mix(noise(0.08, 0.6, 30, 0.9), tone([3000], 0.12, "sine", 0.3, 0.001, 0.05)))
    write("cash", tone([1319], 0.12, "sine", 0.5, 0.002, 0.08) + tone([1760], 0.35, "sine", 0.5, 0.002, 0.3))
    write("whoosh", [s * math.sin(math.pi * i / (rate * 0.6)) for i, s in enumerate(noise(0.6, 0.5, 0, 0.15))])
    write("rumble", [s * (1 if (i // 900) % 2 else 0.3) for i, s in enumerate(tone([45], 0.5, "square", 0.6, 0.01, 0.1))])
    write("fuel_pump", mix(noise(1.6, 0.25, 0, 0.1), tone([90], 1.6, "sine", 0.2, 0.1, 0.3)))
    write("start", [s * min(1, i / (rate * 1.2)) for i, s in enumerate(tone([38, 76], 1.4, "saw", 0.5, 0.2, 0.2))])
    write("success", tone([523], 0.15) + tone([659], 0.15) + tone([784], 0.3, release=0.25))


class Audio:
    """The engine, the rain, and sound effects, through GStreamer. Quiet if
    GStreamer isn't there."""

    def __init__(self, folder, settings):
        self.folder = folder
        self.settings = settings
        self.ok = False
        self.engine = self.rain = None
        self.playing = []
        if os.environ.get("OPEN_ROAD_TRUCKER_QUIET"):   # for tests: no sound at all
            return
        try:
            import gi
            gi.require_version("Gst", "1.0")
            from gi.repository import Gst
            Gst.init(None)
            self.Gst = Gst
            self.ok = True
        except Exception:  # noqa: BLE001
            pass

    def _launch(self, desc):
        p = self.Gst.parse_launch(desc)
        p.set_state(self.Gst.State.PLAYING)
        return p

    def engine_on(self):
        if not self.ok or self.engine:
            return
        try:
            self.engine = self._launch(
                "audiotestsrc name=src wave=saw freq=40 volume=0.5 ! audiocheblimit mode=low-pass cutoff=500 poles=4 "
                "! volume name=vol volume=0 ! audioconvert ! autoaudiosink")
            self.rain = self._launch(
                "audiotestsrc wave=pink-noise volume=0.4 ! audiocheblimit mode=low-pass cutoff=3000 "
                "! volume name=vol volume=0 ! audioconvert ! autoaudiosink")
        except Exception:  # noqa: BLE001
            self.engine = self.rain = None

    def engine_off(self):
        for p in (self.engine, self.rain):
            if p:
                p.set_state(self.Gst.State.NULL)
        self.engine = self.rain = None

    def update(self, speed, gas, raining, paused):
        if not self.engine:
            return
        # Gears: the engine note climbs in each gear, then drops back.
        gear_top = [12, 24, 38, 52, 66, 80]
        low = 0
        for top in gear_top:
            if speed <= top:
                break
            low = top
        frac = (speed - low) / 14
        freq = 38 + 30 * frac + (6 if gas else 0)
        vol = 0 if paused else self.settings["engine_volume"] / 100 * (0.35 + (0.15 if gas else 0))
        self.engine.get_by_name("src").set_property("freq", freq)
        self.engine.get_by_name("vol").set_property("volume", vol)
        rain_vol = 0 if paused or not raining else self.settings["effects_volume"] / 100 * 0.12
        self.rain.get_by_name("vol").set_property("volume", rain_vol)

    def play(self, name, pan=0.0, vol=1.0):
        if not self.ok:
            return
        path = os.path.join(self.folder, name + ".wav")
        if not os.path.exists(path):
            return
        v = vol * self.settings["effects_volume"] / 100
        try:
            p = self._launch(f'filesrc location="{path}" ! wavparse ! audioconvert ! audiopanorama panorama={pan:.2f} '
                             f'! volume volume={v:.2f} ! audioconvert ! autoaudiosink')
        except Exception:  # noqa: BLE001
            return
        bus = p.get_bus()
        bus.add_signal_watch()
        bus.connect("message::eos", lambda *_: self._done(p))
        bus.connect("message::error", lambda *_: self._done(p))
        self.playing.append(p)

    def _done(self, p):
        p.set_state(self.Gst.State.NULL)
        if p in self.playing:
            self.playing.remove(p)


class Voice:
    """Speaks through speech-dispatcher, with the same voice as Linda."""

    def __init__(self, settings):
        self.settings = settings
        self.spd = None if os.environ.get("OPEN_ROAD_TRUCKER_QUIET") else shutil.which("spd-say")
        self.log = os.environ.get("OPEN_ROAD_TRUCKER_SPEECH_LOG")   # for tests: what would be said

    def say(self, text, urgent=False):
        if self.log:
            with open(self.log, "a") as f:
                f.write(text + "\n")
        if not self.spd or not self.settings.get("speak", True):
            return
        args = [self.spd, "-P", "important" if urgent else "message",
                "-r", str(self.settings.get("voice_rate", 0)), "--", text]
        try:
            subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass


# -------------------------------------------------------------- the window

def save_path():
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(base, "open-road-trucker", "save.json")


def load_game():
    try:
        with open(save_path()) as f:
            return Game.from_json(json.load(f))
    except (OSError, ValueError):
        return None


def save_game(g):
    p = save_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".new", "w") as f:
        json.dump(g.to_json(), f, indent=1)
    os.replace(p + ".new", p)


def sounds_folder():
    env = os.environ.get("OPEN_ROAD_TRUCKER_SOUNDS")
    if env and os.path.isdir(env):
        return env
    base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    folder = os.path.join(base, "open-road-trucker", "sounds-" + VERSION)
    if not os.path.exists(os.path.join(folder, "success.wav")):
        make_sounds(folder)
    return folder


def run_window():
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gtk, Gdk, GLib
    GLib.set_prgname("open-road-trucker")
    GLib.set_application_name("Open Road Trucker")

    class App:
        def __init__(self):
            self.game = load_game()
            self.settings = (self.game.settings if self.game else Game().settings)
            self.voice = Voice(self.settings)
            self.audio = Audio(sounds_folder(), self.settings)
            self.drive = None
            self.timer = None
            self.win = Gtk.Window(title="Open Road Trucker")
            self.win.set_default_size(720, 560)
            self.win.connect("delete-event", self.on_close)
            self.win.connect("key-press-event", self.on_key)
            self.win.connect("key-release-event", self.on_key_release)
            self.box = None
            self.title_screen()
            self.win.show_all()

        # --- helpers
        def say(self, text, urgent=False):
            self.voice.say(text, urgent)
            if self.drive and hasattr(self, "log"):
                row = Gtk.Label(label=text, xalign=0)
                row.set_line_wrap(True)
                self.log.insert(row, 0)
                row.show()
                kids = self.log.get_children()
                for k in kids[30:]:
                    self.log.remove(k)

        def screen(self, title, intro=None):
            if self.box:
                self.win.remove(self.box)
            self.win.set_title(title if title == "Open Road Trucker" else f"{title} - Open Road Trucker")
            outer = Gtk.ScrolledWindow()
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=16)
            outer.add(box)
            h = Gtk.Label(xalign=0)
            h.set_markup(f"<big><b>{GLib.markup_escape_text(title)}</b></big>")
            h.get_accessible().set_role(_heading_role())
            box.pack_start(h, False, False, 0)
            if intro:
                box.pack_start(self.para(intro), False, False, 0)
            self.box = outer
            self.win.add(outer)
            self.content = box
            return box

        def para(self, text):
            lab = Gtk.Label(label=text, xalign=0)
            lab.set_line_wrap(True)
            lab.set_selectable(False)
            return lab

        def button(self, box, label, cb, focus=False):
            b = Gtk.Button(label=label)
            b.get_child().set_xalign(0)
            b.get_child().set_line_wrap(True)
            b.connect("clicked", lambda *_: cb())
            box.pack_start(b, False, False, 0)
            if focus:
                GLib.idle_add(b.grab_focus)
            return b

        def show(self, focus_first=True):
            self.win.show_all()
            if focus_first:
                for w in self.content.get_children():
                    if isinstance(w, Gtk.Button):
                        GLib.idle_add(w.grab_focus)
                        break

        def save(self):
            if self.game:
                self.game.settings = self.settings
                save_game(self.game)

        # --- screens
        def title_screen(self):
            b = self.screen("Open Road Trucker",
                            "Haul cargo between ten towns. Earn money, buy trucks and upgrade them. "
                            "Watch out for traffic, speed cameras and roadworks, and keep an eye on your fuel.")
            if self.game:
                self.button(b, f"Continue: day {self.game.day}, in {self.game.town}, {money(self.game.money)}",
                            self.town_screen)
            self.button(b, "New game", self.new_game)
            self.button(b, "How to play", lambda: self.help_screen(self.title_screen))
            self.button(b, "Settings", lambda: self.settings_screen(self.title_screen))
            self.button(b, "Quit", self.quit)
            self.show()

        def new_game(self):
            if self.game and not getattr(self, "_confirm_new", False):
                self._confirm_new = True
                b = self.screen("Start a new game?", "Your saved game will be replaced. This can't be undone.")
                self.button(b, "Yes, start over", self.new_game)
                self.button(b, "No, go back", lambda: (setattr(self, "_confirm_new", False), self.title_screen()))
                self.show()
                return
            self._confirm_new = False
            self.game = Game()
            self.game.settings = self.settings
            self.save()
            self.say("Welcome to Cedar Falls. Your uncle left you his Old Hauler and $2,500. "
                     "Pick a job from the job board to get started.")
            self.town_screen()

        def town_screen(self):
            g = self.game
            b = self.screen(g.town, f"Day {g.day}, {clock_text(g.minutes)}. You have {money(g.money)}. "
                                    f"Fuel {round(g.fuel)} of {round(g.spec()['tank'])} gallons, "
                                    f"damage {round(g.damage)} percent.")
            self.button(b, "Job board", self.jobs_screen)
            self.button(b, "Garage: fuel, repairs and upgrades", self.garage_screen)
            self.button(b, "Truck dealer", self.dealer_screen)
            self.button(b, "Your status", lambda: self.message_screen("Your status", g.status_text(), self.town_screen))
            self.button(b, "Rest until morning", self.rest)
            self.button(b, "How to play", lambda: self.help_screen(self.town_screen))
            self.button(b, "Settings", lambda: self.settings_screen(self.town_screen))
            self.button(b, "Save and go to the title screen", lambda: (self.save(), self.title_screen()))
            self.show()

        def rest(self):
            g = self.game
            h = (g.minutes // 60) % 24
            wait = ((24 - h + 7) % 24 or 24) * 60 - g.minutes % 60
            g.minutes += wait
            g.new_jobs()
            self.save()
            self.say(f"You rest at a motel. It's {clock_text(g.minutes)}, day {g.day}. There are new jobs on the board.")
            self.town_screen()

        def message_screen(self, title, text, back):
            b = self.screen(title)
            b.pack_start(self.para(text), False, False, 0)
            self.button(b, "Back", back)
            self.show()

        def jobs_screen(self):
            g = self.game
            b = self.screen("Job board", f"Jobs from {g.town}. Your truck carries up to {g.spec()['cargo']} tons.")
            for j in g.jobs:
                self.button(b, g.job_text(j), lambda j=j: self.job_detail(j))
            self.button(b, "Back to town", self.town_screen)
            self.show()

        def job_detail(self, j):
            g = self.game
            b = self.screen(f"{j['cargo'].capitalize()} to {j['to']}")
            b.pack_start(self.para(g.job_text(j)), False, False, 0)
            s = g.spec()
            need = j["miles"] / (s["mpg"] / (1 + j["tons"] / 60))
            b.pack_start(self.para(f"The trip needs about {round(need)} gallons of fuel. You have {round(g.fuel)}."
                                   + (" You'll need to stop for fuel on the way, or fill up in the garage first."
                                      if need > g.fuel * 0.9 else "")), False, False, 0)
            if j["tons"] > s["cargo"]:
                self.button(b, "Back to the job board", self.jobs_screen)
            else:
                self.button(b, "Take this job and start driving", lambda: self.start_drive(j))
                self.button(b, "Back to the job board", self.jobs_screen)
            self.show()

        def garage_screen(self):
            g = self.game
            s = g.spec()
            b = self.screen("Garage", f"You have {money(g.money)}. Diesel is ${g.fuel_price():.2f} a gallon.")
            need = s["tank"] - g.fuel
            self.button(b, f"Fill the tank: {round(need)} gallons, {money(need * g.fuel_price())}", self.do_refuel)
            self.button(b, f"Repair the truck: {round(g.damage)} percent damage, {money(g.repair_cost())}", self.do_repair)
            for u in UPGRADES:
                have = g.owned[g.truck].get(u[0], 0)
                if have >= u[3]:
                    label = f"{u[1]}: fitted" + (f", level {have}" if u[3] > 1 else "") + f". {u[4]}"
                else:
                    label = f"{u[1]}" + (f", level {have + 1} of {u[3]}" if u[3] > 1 else "") + \
                            f": {money(u[2] * (have + 1))}. {u[4]}"
                self.button(b, label, lambda u=u: self.do_upgrade(u[0]))
            self.button(b, "Back to town", self.town_screen)
            self.show()

        def do_refuel(self):
            cost, text = self.game.refuel()
            if cost:
                self.audio.play("fuel_pump")
            self.say(text)
            self.save()
            self.garage_screen()

        def do_repair(self):
            self.say(self.game.repair())
            self.save()
            self.garage_screen()

        def do_upgrade(self, uid):
            ok, text = self.game.buy_upgrade(uid)
            if ok:
                self.audio.play("cash")
            self.say(text)
            self.save()
            self.garage_screen()

        def dealer_screen(self):
            g = self.game
            b = self.screen("Truck dealer", f"You have {money(g.money)}. You drive the {g.spec()['name']}.")
            for t in TRUCKS:
                tid, name, price, top, accel, tank, mpg, cargo, about = t
                if tid == g.truck:
                    label = f"{name}: you're driving it."
                elif tid in g.owned:
                    label = f"{name}: yours. Switch to it."
                else:
                    label = f"{name}, {money(price)}."
                label += f" {about} Top speed {top}, carries {cargo} tons, tank {tank} gallons, {mpg} miles a gallon."
                self.button(b, label, lambda tid=tid: self.do_buy(tid))
            self.button(b, "Back to town", self.town_screen)
            self.show()

        def do_buy(self, tid):
            ok, text = self.game.buy_truck(tid)
            if ok:
                self.audio.play("cash")
            self.say(text)
            self.save()
            self.dealer_screen()

        def help_screen(self, back):
            b = self.screen("How to play")
            for p in [
                "Pick a job on the job board. Each pays more for longer, heavier and urgent loads. "
                "Deliver within the time, without damage or fines, for a 10 percent bonus.",
                "On the road, hold Up for gas and Down to brake. Left and Right change lanes. "
                "C turns cruise control on at your speed; gas or brake turns it off.",
                "Beeps mean you're closing in on slower traffic in your lane: the faster the beeps, the closer it is. "
                "Change lanes or slow down. A whoosh on the left or right is traffic you pass.",
                "Speed cameras flash if you pass them over the limit. In roadworks one lane is closed: "
                "move to the open lane, and keep to 45.",
                "Watch the fuel. To fill up on the way, slow below 30 as you reach a fuel station and press F.",
                "Rain makes braking slower: turn on the wipers with W. At night turn on the headlights with L, "
                "or you'll hear about traffic and hazards late.",
                "At the end of the road is the depot. Slow down and stop there to deliver.",
            ]:
                b.pack_start(self.para(p), False, False, 0)
            h = Gtk.Label(label="Keys while driving", xalign=0)
            h.get_accessible().set_role(_heading_role())
            b.pack_start(h, False, False, 0)
            for k, what in KEYS_HELP:
                b.pack_start(self.para(f"{k}: {what}."), False, False, 0)
            self.button(b, "Back", back)
            self.show()

        def settings_screen(self, back):
            b = self.screen("Settings")
            s = self.settings
            self.button(b, f"Spoken messages: {'on' if s['speak'] else 'off'}. "
                           "Turn off if you'd rather read the message list with your screen reader.",
                        lambda: self.set("speak", not s["speak"], back))
            for key, label in (("engine_volume", "Engine volume"), ("effects_volume", "Sound effects volume")):
                self.button(b, f"{label}: {s[key]} percent. Press to change by 20.",
                            lambda key=key: self.set(key, (s[key] + 20) % 120, back))
            self.button(b, f"Speech speed: {s['voice_rate']}. Press to change.",
                        lambda: self.set("voice_rate", {0: 25, 25: 50, 50: -25, -25: 0}.get(s["voice_rate"], 0), back))
            self.button(b, "Back", back)
            self.show()

        def set(self, key, value, back):
            self.settings[key] = value
            self.save()
            self.settings_screen(back)
            self.say("Saved.")

        # --- driving
        def start_drive(self, job):
            g = self.game
            self.drive = Drive(g, job, say=self.say, sound=self.audio.play)
            self.start_drive_screen_only(job)
            self.audio.engine_on()
            self.audio.play("start", 0, 0.8)
            d = self.drive
            night = " It's night: turn on your headlights with L." if d.night else ""
            rain = " It's raining: turn on the wipers with W." if d.raining else ""
            self.say(f"You pick up {job['tons']} tons of {job['cargo']} in {job['from']} and start the engine. "
                     f"{job['miles']} miles to {job['to']}. Deliver by {clock_text(d.deadline)}.{night}{rain} "
                     f"Hold Up for gas. Press F1 for the keys.")
            self.timer = GLib.timeout_add(100, self.on_tick)

        def on_tick(self):
            d = self.drive
            if not d:
                return False
            d.tick(0.1)
            self.audio.update(d.speed, d.gas, d.raining, d.paused or bool(d.at_station))
            self.status.set_text(f"{round(d.speed)} mph, limit {d.current_limit()}, "
                                 f"{'left' if d.lane else 'right'} lane. {round(max(0, d.length - d.pos), 1)} miles to go. "
                                 f"Fuel {round(self.game.fuel)} gallons.")
            if d.at_station and not getattr(self, "_station_open", False):
                self._station_open = True
                self.station_screen()
            if d.finished:
                self.timer = None
                self.audio.engine_off()
                GLib.timeout_add(600, self.delivered_screen)
                return False
            return True

        def station_screen(self):
            g = self.game
            self.audio.update(0, False, False, True)
            b = self.screen("Fuel station", f"Fuel {round(g.fuel)} of {round(g.spec()['tank'])} gallons. "
                                            f"You have {money(g.money)}.")
            def fill():
                cost, text = g.refuel()
                if cost:
                    self.audio.play("fuel_pump")
                self.say(text)
                self.station_screen()
            need = g.spec()["tank"] - g.fuel
            self.button(b, f"Fill the tank: {round(need)} gallons, {money(need * g.fuel_price())}", fill)
            self.button(b, "Back on the road", self.leave_station)
            self.show()

        def leave_station(self):
            self._station_open = False
            d = self.drive
            job = d.job
            self.drive.leave_station()
            # Rebuild the driving screen around the same drive.
            log_items = []
            self.start_drive_screen_only(job)
            return log_items

        def start_drive_screen_only(self, job):
            b = self.screen(f"Driving to {job['to']}")
            # A button that does nothing when pressed: it holds the focus, so
            # the driving keys reach the game and Linda says where you are.
            area = Gtk.Button(label="Driving. Hold Up for gas, Down to brake. F1 lists the keys.")
            area.get_child().set_xalign(0)
            b.pack_start(area, False, False, 0)
            self.status = Gtk.Label(xalign=0)
            self.status.set_line_wrap(True)
            b.pack_start(self.status, False, False, 0)
            h = Gtk.Label(label="Recent messages", xalign=0)
            h.get_accessible().set_role(_heading_role())
            b.pack_start(h, False, False, 0)
            self.log = Gtk.ListBox()
            self.log.set_selection_mode(Gtk.SelectionMode.NONE)
            b.pack_start(self.log, False, False, 0)
            self.win.show_all()
            area.grab_focus()

        def delivered_screen(self):
            d = self.drive
            self.drive = None
            self.save()
            self.audio.play("success")
            r = d.result
            b = self.screen(f"Delivered to {self.game.town}")
            b.pack_start(self.para(f"You earned {money(r['pay'])}."
                                   + (f" Fines and costs on the road: {money(r['fines'])}." if r["fines"] else "")
                                   + " " + " ".join(r["notes"])
                                   + f" You now have {money(self.game.money)}."), False, False, 0)
            self.button(b, "Continue", self.town_screen)
            self.show()
            return False

        def pause_screen(self):
            d = self.drive
            d.paused = True
            d.gas = d.brake = False
            self.audio.update(0, False, False, True)
            b = self.screen("Paused")
            self.button(b, "Back to driving", self.resume)
            self.button(b, "What are the keys?", lambda: self.say(
                ". ".join(f"{k}: {w}" for k, w in KEYS_HELP)))
            self.button(b, "Give up this job and go back to town (the cargo goes back, and you pay $200)", self.abandon)
            self.show()
            self.say("Paused.")

        def resume(self):
            self.drive.paused = False
            self.start_drive_screen_only(self.drive.job)
            self.say("Back on the road.")

        def abandon(self):
            g = self.game
            g.money -= 200 + self.drive.fines
            g.fines += self.drive.fines
            self.drive = None
            self.audio.engine_off()
            if self.timer:
                GLib.source_remove(self.timer)
                self.timer = None
            g.new_jobs()
            self.save()
            self.say(f"You give up the job and head back into {g.town}.")
            self.town_screen()

        # --- keys
        def on_key(self, w, ev):
            d = self.drive
            if not d or d.paused or d.at_station or d.finished:
                return False
            name = Gdk.keyval_name(ev.keyval) or ""
            k = name.lower()
            if k == "up":
                if not d.gas:
                    d.press_gas(True)
            elif k == "down":
                if not d.brake:
                    d.press_brake(True)
            elif k == "left":
                d.change_lane(-1)
            elif k == "right":
                d.change_lane(1)
            elif k == "c":
                d.toggle_cruise()
            elif k == "space":
                d.horn()
            elif k == "l":
                d.toggle_lights()
            elif k == "w":
                d.toggle_wipers()
            elif k == "f":
                d.pull_in()
            elif k == "s":
                self.say(d.speed_text())
            elif k == "d":
                self.say(d.distance_text())
            elif k == "t":
                self.say(d.time_text())
            elif k == "g":
                self.say(d.fuel_text())
            elif k == "i":
                self.say(d.all_text())
            elif k == "n":
                self.say(d.next_text())
            elif k == "r":
                self.say(d.last or "Nothing yet.")
            elif k in ("escape", "p"):
                self.pause_screen()
            elif k == "f1":
                self.say(". ".join(f"{a}: {b}" for a, b in KEYS_HELP))
            else:
                return False
            return True

        def on_key_release(self, w, ev):
            d = self.drive
            if not d:
                return False
            k = (Gdk.keyval_name(ev.keyval) or "").lower()
            if k == "up":
                d.press_gas(False)
                return True
            if k == "down":
                d.press_brake(False)
                return True
            return False

        def on_close(self, *_):
            self.quit()
            return True

        def quit(self):
            if self.drive:
                # Leaving mid-drive: the job is given up for free, so nothing is lost by closing.
                self.drive = None
                self.game.new_jobs()
            self.save()
            self.audio.engine_off()
            Gtk.main_quit()

    def _heading_role():
        from gi.repository import Atk
        return Atk.Role.HEADING

    App()
    Gtk.main()


# ------------------------------------------------------------- self-test

def self_test():
    """Play hauls with a robot driver, with no screen and no sound."""
    problems = []
    said = []

    def say(text, urgent=False):
        said.append(text)

    g = Game()
    g.fuel = g.spec()["tank"]
    total_minutes = 0
    for trip in range(6):
        job = min((j for j in g.jobs if j["tons"] <= g.spec()["cargo"]), key=lambda j: j["miles"])
        d = Drive(g, job, say=say, seed=trip)
        d.lights = d.wipers = True
        t = 0
        while not d.finished and t < 4000:
            t += 0.1
            # Robot: keep to 3 under the limit, slower for cameras and the depot.
            target = d.current_limit() - 3
            for e in d.events:
                ahead = e["at"] - d.pos
                if e["done"] or ahead < 0:
                    continue
                if e["type"] == "camera" and ahead < 1.2:
                    target = min(target, e["limit"] - 4)
                if e["type"] == "roadworks" and ahead < 1.0:
                    target = min(target, 40)
                    if d.lane == e["closed"]:
                        d.change_lane(-1 if d.lane == 0 else 1)
                if e["type"] == "depot" and ahead < 0.6:
                    target = 0 if ahead < 0.25 else 10
                if e["type"] == "fuel" and g.fuel < g.spec()["tank"] * 0.35 and -0.1 < ahead < 0.6:
                    target = min(target, 20)
                    if ahead < 0.1 and d.speed <= 30:
                        if d.pull_in():
                            g.refuel()
                            d.leave_station()
            for v in d.traffic:
                gap = v["pos"] - d.pos
                if v["lane"] == d.lane and 0 < gap < 0.3:
                    other = 1 - d.lane
                    rw = d.in_roadworks()
                    clear = not any(o["lane"] == other and abs(o["pos"] - d.pos) < 0.06 for o in d.traffic)
                    if clear and not (rw and rw["closed"] == other) and d.speed > 5:
                        d.change_lane(-1 if other == 1 else 1)
                        break
                    else:
                        target = min(target, v["speed"] - 3)
            d.press_gas(d.speed < target - 1)
            d.press_brake(d.speed > target + 2)
            d.tick(0.1)
        total_minutes += t / 60
        if not d.finished:
            problems.append(f"trip {trip}: did not finish (at {d.pos:.1f} of {d.length})")
            break
        print(f"trip {trip + 1}: {job['cargo']} {job['from']} to {job['to']}, {job['miles']} miles, "
              f"{t / 60:.1f} real minutes, paid {money(d.result['pay'])}, fines {money(d.result['fines'])}, "
              f"crashes {d.crashes}, fuel left {round(g.fuel)}")
    if g.deliveries < 6:
        problems.append(f"only {g.deliveries} deliveries")
    # Buying and upgrades.
    g.money = 200000
    ok, _ = g.buy_truck("titan")
    ok2, _ = g.buy_upgrade("engine")
    if not (ok and ok2 and g.truck == "titan" and g.spec()["accel"] > 3.0):
        problems.append("buying a truck or an upgrade failed")
    # Save and load.
    g2 = Game.from_json(json.loads(json.dumps(g.to_json())))
    if g2.truck != "titan" or g2.deliveries != g.deliveries:
        problems.append("saving and loading lost something")
    # Sounds.
    import tempfile
    tmp = tempfile.mkdtemp()
    make_sounds(tmp)
    n = len([f for f in os.listdir(tmp) if f.endswith(".wav")])
    shutil.rmtree(tmp)
    if n < 15:
        problems.append(f"only {n} sounds made")
    print(f"{len(said)} messages spoken, about {len(said) / max(1, total_minutes):.1f} a minute")
    print(f"sounds made: {n}. money now {money(g.money)}, {round(g.miles)} miles driven, fines {money(g.fines)}")
    if problems:
        print("PROBLEMS:\n - " + "\n - ".join(problems))
        return 1
    print("ALL PASSED")
    return 0


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        sys.exit(self_test())
    if "--make-sounds" in sys.argv:
        make_sounds(sys.argv[sys.argv.index("--make-sounds") + 1])
        sys.exit(0)
    if "--check-sound" in sys.argv:
        # Build every sound the game uses, into a silent sink, and say if each starts.
        import gi
        gi.require_version("Gst", "1.0")
        from gi.repository import Gst
        Gst.init(None)
        folder = sounds_folder()
        tests = {
            "engine": "audiotestsrc wave=saw freq=40 ! audiocheblimit mode=low-pass cutoff=500 poles=4 ! volume ! audioconvert ! fakesink",
            "rain": "audiotestsrc wave=pink-noise ! audiocheblimit mode=low-pass cutoff=3000 ! volume ! audioconvert ! fakesink",
            "effect": f'filesrc location="{folder}/horn_truck.wav" ! wavparse ! audioconvert ! audiopanorama panorama=0.5 '
                      "! volume ! audioconvert ! fakesink",
        }
        bad = 0
        for name, desc in tests.items():
            pipe = Gst.parse_launch(desc)
            pipe.set_state(Gst.State.PLAYING)
            r = pipe.get_state(3 * Gst.SECOND)[0]
            pipe.set_state(Gst.State.NULL)
            print(name, r.value_nick)
            bad += r != Gst.StateChangeReturn.SUCCESS
        print("speakers:", "found" if Gst.ElementFactory.find("autoaudiosink") else "MISSING")
        sys.exit(1 if bad or not Gst.ElementFactory.find("autoaudiosink") else 0)
    if "--version" in sys.argv:
        print(VERSION)
        sys.exit(0)
    run_window()
