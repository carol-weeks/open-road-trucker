/* Open Road Trucker - game rules, road and traffic (no screen code, so it can be tested).
 * A JavaScript port of open_road_trucker.py for phones.
 * Copyright (C) 2026 carol. GNU AGPL v3 or later.
 */
"use strict";

const CITIES = {
  "Maple Ridge": [0, 0], "Ironport": [9, 2], "Cedar Falls": [4, 8],
  "Sunvale": [13, 9], "Harbor Point": [-6, 6], "Redstone": [7, -6],
  "Lakeshore": [-4, -7], "Pine Junction": [15, -3], "Granite City": [-10, -1],
  "Westbrook": [2, 14],
};

// name, class needed, pay per km, weight (0-1), fragile, hazardous
const CARGO = [
  ["Groceries", 1, 260, 0.30, false, false],
  ["Furniture", 1, 280, 0.35, true, false],
  ["Mail and parcels", 1, 250, 0.20, false, false],
  ["Fresh fruit", 1, 300, 0.30, true, false],
  ["Lumber", 2, 330, 0.55, false, false],
  ["Fuel tanker", 2, 420, 0.60, false, true],
  ["Glass panels", 2, 400, 0.45, true, false],
  ["New cars", 3, 470, 0.65, true, false],
  ["Steel beams", 3, 450, 0.80, false, false],
  ["Chemicals", 3, 540, 0.60, false, true],
  ["Wind turbine blade", 4, 650, 0.85, true, false],
  ["Mining excavator", 4, 700, 1.00, false, false],
];

const TRUCKS = [
  { name: "Rookie 200", cls: 1, price: 0, top: 95, accel: 7.0, tank: 120, lpk: 7.5,
    colour: "#d92626", about: "A small red starter truck. Slow but reliable." },
  { name: "Road Hauler", cls: 2, price: 14000, top: 105, accel: 8.5, tank: 160, lpk: 7.0,
    colour: "#1a59d9", about: "A blue mid-size truck that can pull lumber, glass and fuel tankers." },
  { name: "Highway King", cls: 3, price: 38000, top: 115, accel: 10.0, tank: 200, lpk: 6.5,
    colour: "#f2b30d", about: "A big yellow rig for cars, steel and chemicals." },
  { name: "Titan XL", cls: 4, price: 85000, top: 125, accel: 11.5, tank: 260, lpk: 6.0,
    colour: "#26993f", about: "A huge green heavy-haul tractor for oversized loads." },
];

const UPGRADES = {
  engine: ["Engine tune", "Faster acceleration and plus 5 km/h top speed per level.", 3000],
  tank: ["Bigger fuel tank", "Plus 40 litres of fuel per level.", 2000],
  eco: ["Eco kit", "Uses 8 percent less fuel per level.", 2500],
};
const MAX_UPGRADE = 3;
const FUEL_PRICE = 2.10;
const REPAIR_PRICE = 45;
const LANES = 3;
const SIDE_NAMES = ["left lane", "middle lane", "right lane"];

function money(v) {
  const n = Math.round(v);
  return (n < 0 ? "-$" : "$") + Math.abs(n).toLocaleString("en-US");
}

function cityDistance(a, b) {
  const [x1, y1] = CITIES[a], [x2, y2] = CITIES[b];
  return Math.round(Math.max(2.5, Math.hypot(x1 - x2, y1 - y2) * 0.55) * 10) / 10;
}

function rand(a, b) { return a + Math.random() * (b - a); }
function pick(list) { return list[Math.floor(Math.random() * list.length)]; }

function roundDist(m) {
  if (m >= 1000) return (m / 1000).toFixed(1) + " kilometres";
  return (Math.round(m / 50) * 50 || 10) + " metres";
}

function fmtTime(s) {
  s = Math.floor(s);
  return s >= 60 ? `${Math.floor(s / 60)} min ${s % 60} s` : `${s} s`;
}

function newSave() {
  return {
    driver: "", money: 2000, city: "Maple Ridge", owned: [0], truck: 0,
    fuel: TRUCKS[0].tank, damage: 0,
    upgrades: { "0": { engine: 0, tank: 0, eco: 0 } },
    stats: { deliveries: 0, km: 0, earned: 0, fines: 0, crashes: 0, on_time: 0 },
    settings: { speech: true, talkback: true, rate: 1.0, sounds: true, engine: true,
                vibrate: true, large: false, contrast: false, autobrake: true,
                traffic: 2, chatty: true },
    jobs: [],
  };
}

function makeJobs(city, cls) {
  const others = Object.keys(CITIES).filter(c => c !== city);
  others.sort(() => Math.random() - 0.5);
  const jobs = others.slice(0, 7).map(dest => {
    let options = CARGO.filter(c => c[1] <= cls);
    if (Math.random() < 0.25) {
      const up = CARGO.filter(c => c[1] === Math.min(4, cls + 1));
      if (up.length) options = up;
    }
    const c = pick(options);
    const km = cityDistance(city, dest);
    return {
      to: dest, km, cargo: c[0], cls: c[1],
      pay: Math.floor(km * c[2] * rand(0.9, 1.15) / 10) * 10,
      weight: c[3], fragile: c[4], hazard: c[5],
      deadline: Math.floor(km * 1000 / (72 / 3.6) * 1.3 + 30),
    };
  });
  jobs.sort((a, b) => a.km - b.km);
  return jobs;
}

class Car {
  constructor(lane, pos, speed, kind) {
    this.lane = lane;
    this.pos = pos;
    this.want = speed;
    this.speed = speed;
    this.kind = kind;
    this.length = { car: 4.5, van: 6.0, lorry: 12.0 }[kind];
    this.colour = pick(["#e6e6e6", "#33333f", "#bf1a1a", "#1a4db3", "#f2cc33", "#4d994d", "#9999a6"]);
  }
}

class Trip {
  constructor(job, stats, settings, fuel) {
    this.TRUCK_LEN = 16;
    this.job = job;
    this.length = job.km * 1000;
    this.stats = stats;
    this.settings = settings;
    this.weight = job.weight;
    this.pos = 0; this.speed = 0; this.target = 0;
    this.lane = 2; this.laneAnim = 2;
    this.fuel = fuel;
    this.elapsed = 0;
    this.damageTruck = 0; this.damageCargo = 0;
    this.fines = 0; this.fuelCost = 0; this.crashes = 0;
    this.cars = [];
    this.rain = Math.random() < 0.25;
    this.night = Math.random() < 0.3;
    this.done = false;
    this.crashCool = 0; this.refuelling = 0; this.hornCool = 0;
    this.throttle = 0; this.autobraking = false; this.gear = 0;
    this.lastLimit = null; this.towed = false;
    this.buildRoad();
  }

  buildRoad() {
    const L = this.length;
    this.zones = []; this.roadworks = []; this.cameras = []; this.stations = [];
    this.zones.push([0, 700, 50, "town"]);
    let cursor = 700;
    while (cursor < L - 1200) {
      const end = Math.min(cursor + rand(1200, 2600), L - 900);
      this.zones.push([cursor, end, 90, "highway"]);
      if (Math.random() < 0.45 && end - cursor > 1500) {
        const rs = cursor + rand(500, end - cursor - 900);
        this.roadworks.push([rs, rs + rand(350, 600)]);
      }
      if (Math.random() < 0.5) this.cameras.push(cursor + rand(300, end - cursor - 100));
      cursor = end;
      if (cursor < L - 1800 && Math.random() < 0.35) {
        this.zones.push([cursor, cursor + 600, 60, "village"]);
        this.cameras.push(cursor + 300);
        cursor += 600;
      }
    }
    this.zones.push([cursor, L + 2000, 50, "town"]);
    this.cameras.push(cursor + 250);
    let p = rand(1500, 2500);
    while (p < L - 1000) { this.stations.push(p); p += rand(3000, 4500); }
    if (!this.stations.length && L > 2500) this.stations.push(L / 2);
    this.cameras.sort((a, b) => a - b);
    this.announced = new Set();
    this.passedCameras = new Set();
  }

  limitAt(pos) {
    let limit = 90;
    for (const [s, e, lim] of this.zones) if (s <= pos && pos < e) limit = lim;
    for (const [s, e] of this.roadworks) if (s <= pos && pos < e) limit = Math.min(limit, 60);
    return limit;
  }

  zoneLabel(pos) {
    for (const [s, e, , lab] of this.zones) if (s <= pos && pos < e) return lab;
    return "highway";
  }

  laneClosed(lane, pos) {
    return lane === 0 && this.roadworks.some(([s, e]) => s - 10 <= pos && pos <= e);
  }

  upcoming() {
    const out = [], p = this.pos;
    for (const [s, , lim, lab] of this.zones) if (s > p) out.push([s - p, "zone", `Speed limit ${lim}, entering ${lab}`]);
    for (const [s, e] of this.roadworks) {
      if (s > p) out.push([s - p, "works", "Roadworks, left lane closed, speed limit 60"]);
      else if (s <= p && p < e) out.push([0, "worksend", `Roadworks end in ${Math.round(e - p)} metres`]);
    }
    for (const c of this.cameras) if (c > p) out.push([c - p, "camera", "Speed camera"]);
    for (const st of this.stations) if (st > p - 30) out.push([Math.max(0, st - p), "fuel", "Fuel station on the right"]);
    out.push([this.length - p, "depot", `Depot at ${this.job.to}`]);
    out.sort((a, b) => a[0] - b[0]);
    return out;
  }

  spawnTraffic() {
    const density = [4, 7, 11][(this.settings.traffic || 2) - 1];
    const ahead = this.cars.filter(c => c.pos > this.pos + 60);
    if (ahead.length >= density || Math.random() >= 0.08) return;
    const lane = Math.floor(Math.random() * LANES);
    const pos = this.pos + rand(300, 520);
    if (this.laneClosed(lane, pos) || pos > this.length - 150) return;
    if (this.cars.some(c => c.lane === lane && Math.abs(c.pos - pos) < 40)) return;
    const r = Math.random() * 10;
    const kind = r < 6 ? "car" : r < 8 ? "van" : "lorry";
    let base = [95, 82, 70][lane] + rand(-10, 8);
    if (kind === "lorry") base = Math.min(base, 78);
    const car = new Car(lane, pos, base, kind);
    car.speed = Math.min(base, this.limitAt(pos) + 5);
    this.cars.push(car);
  }

  carAhead(lane, pos, exclude) {
    let best = null;
    for (const c of this.cars) {
      if (c === exclude || c.lane !== lane) continue;
      if (c.pos - c.length > pos && (!best || c.pos < best.pos)) best = c;
    }
    return best;
  }

  beside(lane) {
    if (lane < 0 || lane >= LANES) return null;
    for (const c of this.cars) {
      if (c.lane === lane && this.pos - this.TRUCK_LEN - 3 < c.pos && c.pos < this.pos + c.length + 3) return c;
    }
    return null;
  }

  gapAhead() {
    const c = this.carAhead(this.lane, this.pos);
    if (!c) return [null, null];
    return [c.pos - c.length - this.pos, c];
  }

  moveTraffic(dt) {
    for (const c of this.cars) {
      let want = Math.min(c.want, this.limitAt(c.pos) + 6);
      if (this.laneClosed(c.lane, c.pos + 80)) c.lane = 1;
      let front = this.carAhead(c.lane, c.pos, c);
      let gap = front ? front.pos - front.length - c.pos : null;
      let leadSpeed;
      if (this.lane === c.lane && this.pos - this.TRUCK_LEN > c.pos) {
        const pg = this.pos - this.TRUCK_LEN - c.pos;
        if (gap === null || pg < gap) { gap = pg; leadSpeed = this.speed; }
        else leadSpeed = front.speed;
      } else {
        leadSpeed = front ? front.speed : want;
      }
      if (gap !== null && gap < 45) want = Math.min(want, leadSpeed - (gap < 15 ? 8 : 0));
      if (c.speed < want) c.speed = Math.min(want, c.speed + 10 * dt);
      else c.speed = Math.max(Math.max(want, 0), c.speed - 25 * dt);
      c.pos += c.speed / 3.6 * dt;
    }
    this.cars = this.cars.filter(c => this.pos - 200 < c.pos && c.pos < this.pos + 700);
  }

  topSpeed() { return this.stats.top; }

  changeLane(d) {
    const nl = this.lane + d;
    if (nl < 0 || nl >= LANES) return [false, "No more lanes that way."];
    if (this.speed < 3) return [false, "Get moving before you change lanes."];
    if (this.laneClosed(nl, this.pos) || this.laneClosed(nl, this.pos + 40)) return [false, "That lane is closed for roadworks."];
    const c = this.beside(nl);
    if (c) return [false, `Blocked. A ${c.kind} is beside you in the ${SIDE_NAMES[nl]}.`];
    this.lane = nl;
    return [true, `Moved to the ${SIDE_NAMES[nl]}.`];
  }

  update(dt, events) {
    if (this.done) return;
    this.elapsed += dt;
    this.crashCool = Math.max(0, this.crashCool - dt);
    this.hornCool = Math.max(0, this.hornCool - dt);
    if (this.refuelling > 0) {
      this.refuelling -= dt;
      this.speed = 0;
      if (this.refuelling <= 0) events.push(["refuelled", null]);
      this.moveTraffic(dt);
      return;
    }
    let target = Math.min(this.target, this.topSpeed());
    if (this.fuel <= 0) target = 0;
    const [gap, front] = this.gapAhead();
    let autobraking = false;
    if (this.settings.autobrake && front) {
      const closing = this.speed - front.speed;
      const stopDist = (this.speed / 3.6) ** 2 / (2 * 5.0) + 12;
      if (gap < 25 || (closing > 0 && gap < stopDist)) {
        if (target > front.speed - 3) { target = Math.max(0, front.speed - 3); autobraking = true; }
      }
    }
    const accel = this.stats.accel * (1 - 0.45 * this.weight);
    let brake = 18 * (this.rain ? 0.7 : 1);
    if (autobraking || this.target === 0) brake *= 1.6;
    if (this.speed < target) { this.speed = Math.min(target, this.speed + accel * dt); this.throttle = 1; }
    else { this.speed = Math.max(target, this.speed - brake * dt); this.throttle = 0; }
    this.autobraking = autobraking;

    const dist = this.speed / 3.6 * dt;
    this.pos += dist;
    const use = this.stats.lpk * (0.6 + 0.8 * this.weight) * (0.5 + 0.5 * this.throttle) * dist / 1000;
    const before = this.fuel;
    this.fuel = Math.max(0, this.fuel - use);
    if (before >= this.stats.tank * 0.15 && this.stats.tank * 0.15 > this.fuel) {
      events.push(["lowfuel", "Low fuel! Under 15 percent. Find a fuel station."]);
    }
    const gear = Math.floor(this.speed / 22);
    if (gear !== this.gear) { if (gear > this.gear) events.push(["gear", null]); this.gear = gear; }
    this.laneAnim += (this.lane - this.laneAnim) * Math.min(1, dt * 6);

    this.moveTraffic(dt);
    this.spawnTraffic();
    this.checkCollisions(events);
    this.checkRoad(events);
  }

  checkCollisions(events) {
    if (this.crashCool > 0) return;
    let hit = null;
    for (const c of this.cars) {
      if (c.lane === this.lane && c.pos - c.length <= this.pos && c.pos >= this.pos - this.TRUCK_LEN) { hit = c; break; }
    }
    const cone = this.lane === 0 && this.laneClosed(0, this.pos);
    if (!hit && !cone) return;
    const impact = Math.max(10, this.speed - (hit ? hit.speed : 0));
    this.damageTruck = Math.min(100, this.damageTruck + impact * 0.35);
    this.damageCargo = Math.min(100, this.damageCargo + impact * 0.3 * (this.job.fragile ? 2 : 1));
    this.crashes += 1;
    this.crashCool = 2;
    let what;
    if (hit) {
      hit.pos = this.pos + hit.length + 6;
      hit.speed = Math.max(hit.speed, this.speed * 0.6 + 10);
      what = `Crash! You hit a ${hit.kind}.`;
    } else {
      this.lane = 1;
      what = "Crash! You drove into the roadworks cones.";
    }
    this.speed = Math.max(0, this.speed * 0.35);
    this.target = Math.min(this.target, this.speed);
    events.push(["crash", `${what} Cargo damage now ${Math.round(this.damageCargo)} percent.`]);
  }

  checkRoad(events) {
    const p = this.pos;
    for (const [d, kind, text] of this.upcoming()) {
      if (d <= 0) continue;
      const where = Math.round((p + d) / 10);
      for (const mark of [600, 200]) {
        if (kind === "zone" && mark === 600) continue;
        const key = `${kind}|${text}|${where}`;
        if (d <= mark && !this.announced.has(key + "|" + mark)) {
          this.announced.add(key + "|600");
          this.announced.add(key + "|200");
          events.push(["ahead", `${text} in ${roundDist(d)}.`]);
        }
      }
    }
    const lim = this.limitAt(p);
    if (this.lastLimit !== lim) {
      if (this.lastLimit !== null) events.push(["limit", `Speed limit now ${lim}.`]);
      this.lastLimit = lim;
    }
    for (const cpos of this.cameras) {
      if (cpos <= p && !this.passedCameras.has(cpos)) {
        this.passedCameras.add(cpos);
        const limC = this.limitAt(cpos);
        if (this.speed > limC + 5) {
          const fine = Math.floor(100 + (this.speed - limC) * 15);
          this.fines += fine;
          events.push(["fine", `Flash! Speed camera caught you at ${Math.round(this.speed)} in a ${limC} zone. Fine ${money(fine)}.`]);
        } else {
          events.push(["camera_ok", "Passed the speed camera. Good driving."]);
        }
      }
    }
    for (const st of this.stations) {
      const key = "fuelhere|" + st;
      if (st - 120 <= p && p <= st + 30 && !this.announced.has(key)) {
        this.announced.add(key);
        events.push(["fuelhere", "Fuel station here. Right lane, 40 or slower, then tap Fuel stop."]);
      }
    }
    if (this.length - 150 <= p && p <= this.length + 25 && this.speed < 0.5) {
      this.done = true;
      events.push(["arrived", null]);
    } else if (p > this.length + 60) {
      this.pos = this.length - 450;
      this.elapsed += 60;
      this.cars = [];
      for (const k of [...this.announced]) if (k.startsWith("depot")) this.announced.delete(k);
      events.push(["missed", "You drove past the depot. You turned around, which cost one minute."]);
    }
    if (this.fuel <= 0 && this.speed < 0.5 && !this.towed) {
      this.towed = true;
      events.push(["empty", null]);
    }
  }

  canRefuel() {
    for (const st of this.stations) {
      if (st - 150 <= this.pos && this.pos <= st + 40) {
        if (this.lane !== 2) return [false, "Move into the right lane to reach the fuel station."];
        if (this.speed > 40) return [false, "Too fast to pull in. Slow to 40 or less."];
        return [true, ""];
      }
    }
    return [false, "There is no fuel station here."];
  }
}

if (typeof module !== "undefined") {
  module.exports = { CITIES, CARGO, TRUCKS, UPGRADES, Trip, makeJobs, newSave, cityDistance, money, roundDist, fmtTime };
}
