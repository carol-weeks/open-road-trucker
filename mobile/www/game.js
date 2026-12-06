/* Open Road Trucker for phones - screens, controls, speech and drawing.
 * Works with TalkBack (Android) and other screen readers, the phone's own voice,
 * on-screen buttons, swipes and hardware keyboards.
 * Copyright (C) 2026 carol. GNU AGPL v3 or later.
 */
"use strict";

const NATIVE = window.AppNative || null; // set by the Android app
const SAVE_KEY = "open-road-trucker-save";
const $ = id => document.getElementById(id);

let data = null;
let trip = null;
let paused = false;
let page = "drive";
let lastFrame = performance.now();
let beepTimer = 0, sideTimer = 0, hudTimer = 0;

// ---------------------------------------------------------------- save
function screenReaderOn() {
  try { return !!(NATIVE && NATIVE.isScreenReaderOn()); } catch (e) { return false; }
}

function load() {
  let d = null;
  try { d = JSON.parse(localStorage.getItem(SAVE_KEY)); } catch (e) { d = null; }
  const base = newSave();
  if (!d) {
    // With TalkBack on, TalkBack reads messages; the extra voice starts off.
    base.settings.speech = !screenReaderOn();
    return base;
  }
  for (const k in base) if (!(k in d)) d[k] = base[k];
  for (const k in base.settings) if (!(k in d.settings)) d.settings[k] = base.settings[k];
  for (const k in base.stats) if (!(k in d.stats)) d.stats[k] = base.stats[k];
  return d;
}

function save() {
  if (trip) data.fuel = trip.fuel;
  try { localStorage.setItem(SAVE_KEY, JSON.stringify(data)); } catch (e) { /* storage full */ }
}

// ---------------------------------------------------------------- truck stats
function truckDef() { return TRUCKS[data.truck]; }
function upgrades(i) {
  const k = String(i === undefined ? data.truck : i);
  if (!data.upgrades[k]) data.upgrades[k] = { engine: 0, tank: 0, eco: 0 };
  return data.upgrades[k];
}
function tankSize() { return truckDef().tank + 40 * upgrades().tank; }
function truckStats() {
  const t = truckDef(), u = upgrades();
  return { top: t.top + 5 * u.engine, accel: t.accel * (1 + 0.12 * u.engine),
           lpk: t.lpk * (1 - 0.08 * u.eco), tank: tankSize() };
}

// ---------------------------------------------------------------- speech
let webQueue = [];
function say(text, urgent = true) {
  const st = $("status");
  st.textContent = text;
  const s = data ? data.settings : { speech: true, talkback: true, rate: 1 };
  if (NATIVE) {
    try {
      if (s.talkback && NATIVE.isScreenReaderOn()) NATIVE.announce(text);
      if (s.speech) NATIVE.speak(text, s.rate, !!urgent);
    } catch (e) { /* bridge missing a function */ }
  } else if (s.speech && window.speechSynthesis) {
    if (urgent) speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.rate = s.rate;
    speechSynthesis.speak(u);
  }
}

function stopSpeech() {
  if (NATIVE) { try { NATIVE.stop(); } catch (e) { /* ignore */ } }
  else if (window.speechSynthesis) speechSynthesis.cancel();
}

function keepAwake(on) {
  if (NATIVE && NATIVE.keepAwake) { try { NATIVE.keepAwake(on); } catch (e) { /* ignore */ } }
}

const snd = () => data.settings.sounds;

// ---------------------------------------------------------------- pages
function show(name, announce = true) {
  page = name;
  document.querySelectorAll("main > section").forEach(s => { s.hidden = s.id !== "page-" + name; });
  document.querySelectorAll("#tabs button").forEach(b => {
    if (b.dataset.page === name) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  });
  $("tabs").hidden = name === "welcome";
  if (trip && name !== "drive" && !paused) {
    paused = true;
    Sfx.engineOff();
    if (announce) say("Paused while you look at another screen.");
  }
  if (name === "map") drawMap();
  if (name === "drive") resizeRoad();
  if (snd()) Sfx.click();
  const h = document.querySelector("#page-" + name + " h2");
  if (h && announce) { h.tabIndex = -1; h.focus({ preventScroll: true }); }
  window.scrollTo(0, 0);
}

function refreshAll() {
  $("money-line").textContent = money(data.money);
  refreshJobs(); refreshGarage(); refreshMap(); refreshStats(); updateHud();
  $("no-job").hidden = !!trip;
  $("controls").hidden = !trip;
  document.querySelector(".info-row").hidden = !trip;
  $("i-pause").textContent = paused ? "Resume" : "Pause";
}

// ---------------------------------------------------------------- jobs
function jobText(j) {
  const flags = [];
  if (j.fragile) flags.push("fragile");
  if (j.hazard) flags.push("hazardous, pays more");
  const f = flags.length ? ", " + flags.join(", ") : "";
  let need = "";
  if (j.cls > truckDef().cls) need = ` Needs a class ${j.cls} truck: ${TRUCKS[j.cls - 1].name}.`;
  return `${j.cargo} to ${j.to}, ${j.km} km, pays ${money(j.pay)}, time limit ${fmtTime(j.deadline)}${f}.${need}`;
}

function newJobs() { data.jobs = makeJobs(data.city, truckDef().cls); }

function refreshJobs() {
  $("jobs-title").textContent = `Job board in ${data.city}`;
  const ul = $("job-list");
  ul.innerHTML = "";
  data.jobs.forEach((j, i) => {
    const li = document.createElement("li");
    if (j.cls > truckDef().cls) li.className = "locked";
    const p = document.createElement("p");
    p.textContent = jobText(j);
    const b = document.createElement("button");
    b.className = "big primary";
    b.textContent = "Accept";
    b.setAttribute("aria-label", `Accept: ${j.cargo} to ${j.to}`);
    b.addEventListener("click", () => acceptJob(i));
    li.append(p, b);
    ul.append(li);
  });
}

function acceptJob(i) {
  Sfx.unlock();
  if (trip) return say("You already have a delivery. Finish it or abandon it first.");
  const job = data.jobs[i];
  if (job.cls > truckDef().cls) {
    if (snd()) Sfx.error();
    return say(`Your truck is too small for ${job.cargo}. You need the ${TRUCKS[job.cls - 1].name} or bigger. Visit the Garage.`);
  }
  if (data.fuel < 5) return say("Your tank is nearly empty. Tap Buy fuel first.");
  const est = job.km * truckStats().lpk * (0.6 + 0.8 * job.weight) * 0.8;
  data.jobs.splice(i, 1);
  trip = new Trip(job, truckStats(), data.settings, data.fuel);
  paused = false;
  keepAwake(true);
  show("drive", false);
  if (snd()) Sfx.startEngine();
  const extra = [];
  if (trip.rain) extra.push("It is raining, so braking takes longer.");
  if (trip.night) extra.push("It is night time.");
  if (est > data.fuel) extra.push("Warning: you may not have enough fuel. Stop at a fuel station on the way.");
  if (job.fragile) extra.push("This cargo is fragile. Avoid crashes and sudden stops.");
  refreshAll();
  say(`Job accepted: ${job.cargo} to ${job.to}, ${job.km} km. You are in the right lane. ` +
      `Speed limit 50. Tap Faster to set your speed. ${extra.join(" ")}`);
  $("c-faster").focus();
}

function paidNewJobs() {
  if (trip) return say("Finish your current delivery first.");
  if (data.money < 50) return say("You need $50 for a new job list.");
  data.money -= 50;
  newJobs(); save(); refreshAll();
  say(`New jobs posted. ${data.jobs.length} jobs available. First: ${jobText(data.jobs[0])}`);
}

function townRefuel() {
  if (trip) return say("You are on the road. Tap Fuel stop at a fuel station.");
  const need = tankSize() - data.fuel;
  if (need < 1) return say("Your tank is already full.");
  const litres = Math.min(need, data.money / FUEL_PRICE);
  if (litres < 1) return say("You cannot afford any fuel.");
  const cost = litres * FUEL_PRICE;
  data.money -= cost; data.fuel += litres;
  if (snd()) Sfx.glug();
  save(); refreshAll();
  say(`Bought ${Math.round(litres)} litres for ${money(cost)}. Tank ${Math.round(data.fuel)} of ${tankSize()} litres.`);
}

function abandon() {
  if (!trip) return say("You have no delivery to abandon.");
  if (!confirm("Give up this delivery? You pay a fee of 20 percent of the job.")) return;
  const fee = Math.floor(trip.job.pay * 0.2);
  data.money -= fee;
  data.fuel = trip.fuel;
  trip = null; paused = false;
  Sfx.engineOff(); keepAwake(false);
  newJobs(); save(); refreshAll();
  say(`Job abandoned. You paid a ${money(fee)} fee and drove back to ${data.city}.`);
}

// ---------------------------------------------------------------- garage
function refreshGarage() {
  const t = truckDef(), st = truckStats(), u = upgrades();
  $("garage-title").textContent = "Garage";
  $("garage-info").textContent =
    `You have ${money(data.money)}. Your truck: ${t.name}, class ${t.cls}. ${t.about} ` +
    `Top speed ${st.top} km/h, fuel tank ${tankSize()} litres, uses ${st.lpk.toFixed(2)} litres per km. ` +
    `Damage ${Math.round(data.damage)} percent. Upgrades: engine ${u.engine}, tank ${u.tank}, eco ${u.eco} (of ${MAX_UPGRADE} each).`;
  const ub = $("upgrades");
  ub.innerHTML = "";
  for (const key of Object.keys(UPGRADES)) {
    const [title, desc, base] = UPGRADES[key];
    const lvl = u[key];
    const b = document.createElement("button");
    b.className = "big";
    b.textContent = lvl >= MAX_UPGRADE ? `${title}: maxed` : `${title} level ${lvl + 1}: ${money(base * (lvl + 1))}`;
    b.setAttribute("aria-description", desc);
    b.title = desc;
    b.disabled = lvl >= MAX_UPGRADE;
    b.addEventListener("click", () => buyUpgrade(key));
    ub.append(b);
  }
  const dl = $("dealer");
  dl.innerHTML = "";
  TRUCKS.forEach((tr, i) => {
    const b = document.createElement("button");
    b.className = "big";
    if (i === data.truck) b.textContent = `${tr.name} (driving now)`;
    else if (data.owned.includes(i)) b.textContent = `Drive the ${tr.name}`;
    else b.textContent = `Buy ${tr.name} for ${money(tr.price)}`;
    const about = `Class ${tr.cls}, top speed ${tr.top} km/h, tank ${tr.tank} litres. ${tr.about}`;
    b.setAttribute("aria-label", b.textContent + ". " + about);
    b.disabled = i === data.truck;
    b.addEventListener("click", () => buyTruck(i));
    dl.append(b);
  });
}

function garageBusy() {
  if (trip) { say("Finish the delivery before going to the garage."); return true; }
  return false;
}

function repair() {
  if (garageBusy()) return;
  const d = data.damage;
  if (d < 0.5) return say("Your truck has no damage.");
  const cost = d * REPAIR_PRICE;
  if (cost > data.money) return say(`Repairs cost ${money(cost)}. You do not have enough money.`);
  data.money -= cost; data.damage = 0;
  if (snd()) Sfx.chime();
  save(); refreshAll();
  say(`Truck repaired for ${money(cost)}. Good as new!`);
}

function buyUpgrade(key) {
  if (garageBusy()) return;
  const u = upgrades();
  const [title, , base] = UPGRADES[key];
  if (u[key] >= MAX_UPGRADE) return say(`${title} is already at the top level.`);
  const cost = base * (u[key] + 1);
  if (cost > data.money) { if (snd()) Sfx.error(); return say(`${title} costs ${money(cost)}. You have ${money(data.money)}.`); }
  data.money -= cost; u[key] += 1;
  if (snd()) Sfx.cash();
  save(); refreshAll();
  say(`Installed ${title} level ${u[key]}. You have ${money(data.money)} left.`);
}

function buyTruck(i) {
  if (garageBusy()) return;
  const tr = TRUCKS[i];
  let msg = "";
  if (!data.owned.includes(i)) {
    if (tr.price > data.money) {
      if (snd()) Sfx.error();
      return say(`The ${tr.name} costs ${money(tr.price)}. You have ${money(data.money)}. Keep delivering!`);
    }
    data.money -= tr.price;
    data.owned.push(i);
    if (snd()) Sfx.cash();
    msg = `You bought the ${tr.name}! `;
  }
  data.truck = i;
  data.fuel = msg ? tankSize() : Math.min(data.fuel, tankSize());
  newJobs(); save(); refreshAll();
  say(msg + `You are now driving the ${tr.name}. The job board has new jobs for it.`);
}

// ---------------------------------------------------------------- map, stats
function refreshMap() {
  const ul = $("map-list");
  ul.innerHTML = "";
  const li0 = document.createElement("li");
  li0.textContent = `You are in ${data.city}.`;
  ul.append(li0);
  Object.keys(CITIES).filter(c => c !== data.city)
    .sort((a, b) => cityDistance(data.city, a) - cityDistance(data.city, b))
    .forEach(c => {
      const li = document.createElement("li");
      li.textContent = `${c}: ${cityDistance(data.city, c)} km`;
      ul.append(li);
    });
  if (page === "map") drawMap();
}

function drawMap() {
  const cv = $("map");
  const dpr = window.devicePixelRatio || 1;
  const W = cv.clientWidth || 320, H = cv.clientHeight || 260;
  cv.width = W * dpr; cv.height = H * dpr;
  const cr = cv.getContext("2d");
  cr.setTransform(dpr, 0, 0, dpr, 0, 0);
  const xs = Object.values(CITIES).map(p => p[0]), ys = Object.values(CITIES).map(p => p[1]);
  const minX = Math.min(...xs), maxX = Math.max(...xs), minY = Math.min(...ys), maxY = Math.max(...ys);
  const pt = c => [20 + (CITIES[c][0] - minX) / (maxX - minX) * (W - 120),
                   20 + (maxY - CITIES[c][1]) / (maxY - minY) * (H - 40)];
  const contrast = data.settings.contrast;
  cr.fillStyle = contrast ? "#000" : "#d9ebcc";
  cr.fillRect(0, 0, W, H);
  cr.strokeStyle = "rgba(100,100,100,0.5)"; cr.lineWidth = 1.5;
  for (const c in CITIES) {
    if (c === data.city) continue;
    cr.beginPath(); cr.moveTo(...pt(data.city)); cr.lineTo(...pt(c)); cr.stroke();
  }
  cr.font = "bold 12px sans-serif";
  for (const c in CITIES) {
    const [x, y] = pt(c);
    cr.fillStyle = c === data.city ? "#d11" : (contrast ? "#ff0" : "#1a3380");
    cr.beginPath(); cr.arc(x, y, c === data.city ? 7 : 5, 0, Math.PI * 2); cr.fill();
    cr.fillStyle = contrast ? "#fff" : "#000";
    cr.fillText(c, x + 8, y + 4);
  }
}

function refreshStats() {
  const s = data.stats;
  const rank = ["Rookie", "Driver", "Road Pro", "Highway Legend", "Trucking Tycoon"][Math.min(4, Math.floor(s.deliveries / 8))];
  $("stats-text").textContent =
    `Driver ${data.driver}, rank ${rank}. Money ${money(data.money)}. Deliveries ${s.deliveries}, on time ${s.on_time}. ` +
    `Distance driven ${s.km.toFixed(1)} km. Total earned ${money(s.earned)}. Speeding fines ${money(s.fines)}. ` +
    `Crashes ${s.crashes}. Trucks owned: ${data.owned.map(i => TRUCKS[i].name).join(", ")}.`;
}

// ---------------------------------------------------------------- settings
const CHECKS = [
  ["speech", "Built-in voice", "Speak messages with the phone voice. Best for driving."],
  ["talkback", "Send messages to TalkBack", "When TalkBack is on, it reads game messages too."],
  ["sounds", "Sound effects and traffic beeps", ""],
  ["engine", "Engine sound", ""],
  ["vibrate", "Vibration", "Buzz for crashes, close traffic and warnings"],
  ["autobrake", "Auto brake assist", "The truck slows down for traffic ahead by itself"],
  ["chatty", "Speak road signs and stops", ""],
  ["large", "Large text", ""],
  ["contrast", "High contrast", "Yellow on black"],
];

function buildSettings() {
  const box = $("settings-checks");
  box.innerHTML = "";
  for (const [key, label, desc] of CHECKS) {
    const lab = document.createElement("label");
    lab.className = "check";
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.checked = !!data.settings[key];
    if (desc) cb.setAttribute("aria-description", desc);
    cb.addEventListener("change", () => setSetting(key, cb.checked));
    lab.append(cb, document.createTextNode(" " + label));
    box.append(lab);
  }
  $("set-rate").value = String(data.settings.rate);
  if (!$("set-rate").value) $("set-rate").value = "1";
  $("set-traffic").value = String(data.settings.traffic);
}

function setSetting(key, value) {
  data.settings[key] = value;
  applyLook();
  Sfx.setEnabled(data.settings.sounds);
  Sfx.setVibrate(data.settings.vibrate);
  if (key === "engine" && !value) Sfx.engineOff();
  if (key === "speech" && !value) stopSpeech();
  save();
}

function applyLook() {
  document.documentElement.classList.toggle("large", !!data.settings.large);
  document.body.classList.toggle("contrast", !!data.settings.contrast);
}

// ---------------------------------------------------------------- driving controls
function changeSpeed(step) {
  if (!driving()) return;
  const top = trip.topSpeed();
  const nv = Math.max(0, Math.min(top, Math.round((trip.target + step) / 5) * 5));
  if (nv === trip.target && step > 0) return say(`Top speed ${top}.`);
  trip.target = nv;
  const lim = trip.limitAt(trip.pos);
  const warn = nv > lim + 2 ? ` Over the limit of ${lim}!` : "";
  say(nv ? `${nv}.${warn}` : "Stopping.");
  if (snd()) Sfx.speedClick(nv);
}

function brake() {
  if (!driving()) return;
  trip.target = 0;
  if (snd()) Sfx.airBrake();
  if (trip.speed > 60 && trip.job.fragile) {
    trip.damageCargo = Math.min(100, trip.damageCargo + 4);
    say("Hard braking! The fragile cargo shifted.");
  } else say("Braking to a stop.");
}

function laneChange(d) {
  if (!driving()) return;
  const [ok, msg] = trip.changeLane(d);
  if (snd()) { if (ok) Sfx.indicator(d); else Sfx.rumble(d); }
  say(msg);
}

function horn() {
  if (!driving()) return;
  if (snd()) Sfx.horn();
  if (trip.hornCool > 0) return;
  trip.hornCool = 3;
  const [gap, c] = trip.gapAhead();
  if (c && gap < 60) {
    for (const nl of [c.lane - 1, c.lane + 1]) {
      if (nl < 0 || nl >= LANES || nl === trip.lane || trip.laneClosed(nl, c.pos)) continue;
      if (trip.cars.some(o => o !== c && o.lane === nl && Math.abs(o.pos - c.pos) < 25)) continue;
      c.lane = nl;
      if (snd()) Sfx.indicator(nl < trip.lane ? -1 : 1);
      say(`Honk! The ${c.kind} moved over.`, false);
      return;
    }
  }
}

function refuel() {
  if (!driving()) return;
  const [ok, msg] = trip.canRefuel();
  if (!ok) { if (snd()) Sfx.error(); return say(msg); }
  const need = tankSize() - trip.fuel;
  const litres = Math.min(need, Math.max(0, data.money) / FUEL_PRICE);
  if (litres < 1) return say(need < 1 ? "Your tank is full." : "You cannot afford fuel.");
  const cost = litres * FUEL_PRICE;
  data.money -= cost;
  trip.fuel += litres; trip.fuelCost += cost;
  trip.refuelling = 4; trip.target = 0; trip.speed = 0;
  if (snd()) { Sfx.airBrake(); Sfx.glug(); }
  say(`Pulling in. Filling ${Math.round(litres)} litres for ${money(cost)}. Please wait.`);
}

function driving() {
  if (!trip) { say("No job yet. Open the job board."); return false; }
  if (paused) { say("Paused. Tap Resume to drive."); return false; }
  return true;
}

function togglePause() {
  if (!trip) return say("Nothing to pause.");
  paused = !paused;
  if (paused) { Sfx.engineOff(); if (snd()) Sfx.pause(); say("Paused. Tap Resume to carry on."); }
  else { show("drive", false); say("Driving again."); }
  $("i-pause").textContent = paused ? "Resume" : "Pause";
}

// ---------------------------------------------------------------- spoken info
function infoSpeed() {
  return `Speed ${Math.round(trip.speed)}, target ${Math.round(trip.target)}, limit ${trip.limitAt(trip.pos)}, ${trip.zoneLabel(trip.pos)}. You are in the ${SIDE_NAMES[trip.lane]}.`;
}
function infoFuel() {
  const km = trip.fuel / (trip.stats.lpk * (0.6 + 0.8 * trip.weight) * 0.85);
  const st = trip.stations.filter(s => s > trip.pos).map(s => s - trip.pos);
  const extra = st.length ? ` Next fuel station in ${roundDist(st[0])}.` : " No more fuel stations.";
  return `Fuel ${Math.round(trip.fuel)} litres, about ${km.toFixed(1)} km of driving.${extra}`;
}
function infoLeft() { return `${roundDist(Math.max(0, trip.length - trip.pos))} to the depot in ${trip.job.to}.`; }
function infoTraffic() {
  const parts = [`You are in the ${SIDE_NAMES[trip.lane]}.`];
  const [gap, c] = trip.gapAhead();
  parts.push(c && gap < 250 ? `A ${c.kind} ahead in ${Math.round(gap)} metres going ${Math.round(c.speed)}.` : "Your lane is clear ahead.");
  for (const [side, lane] of [["left", trip.lane - 1], ["right", trip.lane + 1]]) {
    if (lane < 0 || lane >= LANES) continue;
    if (trip.laneClosed(lane, trip.pos + 30)) { parts.push(`The ${side} lane is closed.`); continue; }
    const b = trip.beside(lane);
    if (b) { parts.push(`A ${b.kind} is beside you on the ${side}.`); continue; }
    const a = trip.carAhead(lane, trip.pos);
    if (a && a.pos - trip.pos < 120) parts.push(`${side[0].toUpperCase() + side.slice(1)} lane: ${a.kind} ${Math.round(a.pos - trip.pos)} metres ahead.`);
    else parts.push(`${side[0].toUpperCase() + side.slice(1)} lane is clear.`);
  }
  return parts.join(" ");
}
function infoTime() {
  const rem = trip.job.deadline - trip.elapsed;
  return rem >= 0 ? `${fmtTime(rem)} left to deliver on time.` : `You are ${fmtTime(-rem)} late. Pay drops the later you are.`;
}
function infoNext() {
  const nxt = trip.upcoming().filter(u => u[0] > 0).slice(0, 2);
  if (!nxt.length) return "Nothing ahead.";
  return nxt.map(([d, , text]) => `${text} in ${roundDist(d)}.`).join(" Then ");
}
function infoMoney() {
  return `Truck damage ${Math.round(trip.damageTruck + data.damage)} percent, cargo damage ${Math.round(trip.damageCargo)} percent. ` +
         `Fines this trip ${money(trip.fines)}. Job pays ${money(trip.job.pay)}. You have ${money(data.money)}.`;
}
function info(fn) { if (!trip) return say("No job yet."); say(fn()); }

// ---------------------------------------------------------------- game loop
function frame(now) {
  const dt = Math.min(0.1, (now - lastFrame) / 1000);
  lastFrame = now;
  if (trip && !paused) {
    const events = [];
    trip.update(dt, events);
    handleEvents(events);
    if (trip) {
      const s = data.settings;
      Sfx.engine(trip.speed, trip.throttle, s.engine && s.sounds);
      if (s.sounds) trafficSounds(dt);
      hudTimer += dt;
      if (hudTimer > 0.25) { hudTimer = 0; updateHud(); }
    }
  }
  if (page === "drive") drawRoad();
  requestAnimationFrame(frame);
}

function trafficSounds(dt) {
  beepTimer -= dt; sideTimer -= dt;
  const [gap, c] = trip.gapAhead();
  if (c && gap < 90 && (trip.speed - c.speed > -3 || gap < 30) && beepTimer <= 0) {
    Sfx.beep(gap);
    beepTimer = Math.max(0.09, Math.min(0.9, gap / 90));
  }
  if (sideTimer <= 0) {
    sideTimer = 0.8;
    for (const d of [-1, 1]) if (trip.beside(trip.lane + d)) { Sfx.sideKnock(d); break; }
  }
}

function handleEvents(events) {
  const s = data.settings;
  for (const [kind, text] of events) {
    if (kind === "crash") { if (s.sounds) Sfx.crash(); say(text); }
    else if (kind === "gear") { if (s.sounds && s.engine) Sfx.gear(); }
    else if (kind === "lowfuel") { if (s.sounds) Sfx.warning(); say(text); }
    else if (kind === "fine") { if (s.sounds) Sfx.flash(); say(text); }
    else if (kind === "camera_ok") { if (s.chatty) say(text, false); }
    else if (kind === "ahead" || kind === "limit" || kind === "fuelhere") {
      if (s.chatty || kind !== "ahead") { if (s.sounds) Sfx.ding(); say(text, kind !== "ahead"); }
    }
    else if (kind === "missed") say(text);
    else if (kind === "refuelled") { if (s.sounds) Sfx.chime(); say(`Tank full: ${Math.round(trip.fuel)} litres. Back on the road. Tap Faster to set your speed.`); }
    else if (kind === "empty") outOfFuel();
    else if (kind === "arrived") { finishTrip(); return; }
  }
}

function outOfFuel() {
  const litres = Math.min(tankSize() * 0.25, tankSize() - trip.fuel);
  const cost = 300 + litres * FUEL_PRICE;
  data.money -= cost;
  trip.fuel += litres; trip.fuelCost += cost; trip.elapsed += 90; trip.towed = false;
  if (snd()) Sfx.warning();
  say(`Out of fuel! Roadside help brought ${Math.round(litres)} litres for ${money(cost)} and you lost 90 seconds. Set your speed again.`);
}

function finishTrip() {
  const t = trip, job = t.job;
  let pay = job.pay;
  const lines = [`Delivered ${job.cargo} to ${job.to}!`];
  const late = t.elapsed - job.deadline;
  let bonus = 0;
  if (late <= 0) {
    bonus = Math.floor(pay * 0.2);
    lines.push(`On time bonus ${money(bonus)}.`);
    data.stats.on_time += 1;
  } else {
    const cut = Math.min(0.5, late / 10 * 0.02);
    lines.push(`${fmtTime(late)} late, pay cut ${Math.round(cut * 100)} percent.`);
    pay = Math.floor(pay * (1 - cut));
  }
  const cargoCut = Math.floor(pay * t.damageCargo / 100);
  if (cargoCut) lines.push(`Cargo damage costs ${money(cargoCut)}.`);
  if (t.fines) lines.push(`Speeding fines ${money(t.fines)}.`);
  const total = pay + bonus - cargoCut - t.fines;
  lines.push(`You earned ${money(total)}.`);
  data.money += total;
  data.city = job.to;
  data.fuel = t.fuel;
  data.damage = Math.min(100, data.damage + t.damageTruck);
  const st = data.stats;
  st.deliveries += 1; st.km += job.km; st.earned += Math.max(0, total); st.fines += t.fines; st.crashes += t.crashes;
  if (data.damage > 40) lines.push(`Your truck is ${Math.round(data.damage)} percent damaged. Visit the Garage.`);
  const nxt = TRUCKS.filter((tr, i) => !data.owned.includes(i));
  if (nxt.length && data.money >= nxt[0].price) lines.push(`You can afford the ${nxt[0].name} at the Garage!`);
  lines.push(`You now have ${money(data.money)}. Open the job board for new jobs.`);
  trip = null;
  Sfx.engineOff(); keepAwake(false);
  if (snd()) { Sfx.airBrake(); setTimeout(Sfx.fanfare, 800); setTimeout(Sfx.cash, 1800); }
  newJobs(); save(); refreshAll();
  say(lines.join(" "));
  const b = document.querySelector("#no-job button");
  if (b) b.focus();
}

// ---------------------------------------------------------------- HUD and drawing
function updateHud() {
  const set = (id, t) => { $(id).textContent = t; };
  $("money-line").textContent = money(data.money);
  if (!trip) {
    ["hud-speed", "hud-limit", "hud-left", "hud-time", "hud-damage"].forEach(id => set(id, ""));
    set("hud-fuel", `Fuel ${Math.round(data.fuel)} of ${tankSize()} L`);
    return;
  }
  set("hud-speed", `Speed ${Math.round(trip.speed)} (target ${Math.round(trip.target)})`);
  set("hud-limit", `Limit ${trip.limitAt(trip.pos)}`);
  set("hud-fuel", `Fuel ${Math.round(trip.fuel)} L`);
  set("hud-left", `Depot ${(Math.max(0, trip.length - trip.pos) / 1000).toFixed(2)} km`);
  const rem = trip.job.deadline - trip.elapsed;
  set("hud-time", (rem >= 0 ? "Time " : "Late ") + fmtTime(Math.abs(rem)));
  set("hud-damage", `Cargo damage ${Math.round(trip.damageCargo)}%`);
}

let roadW = 0, roadH = 0;
function resizeRoad() {
  const cv = $("road");
  const dpr = window.devicePixelRatio || 1;
  roadW = cv.clientWidth; roadH = cv.clientHeight;
  cv.width = Math.max(1, roadW * dpr); cv.height = Math.max(1, roadH * dpr);
  cv.getContext("2d").setTransform(dpr, 0, 0, dpr, 0, 0);
}

const rainDrops = Array.from({ length: 90 }, () => [Math.random(), Math.random()]);

function roundRect(cr, x, y, w, h, r) {
  cr.beginPath();
  cr.moveTo(x + r, y); cr.arcTo(x + w, y, x + w, y + h, r); cr.arcTo(x + w, y + h, x, y + h, r);
  cr.arcTo(x, y + h, x, y, r); cr.arcTo(x, y, x + w, y, r); cr.closePath();
}

function sign(cr, x, y, lim, r = 16) {
  cr.fillStyle = "#fff"; cr.beginPath(); cr.arc(x, y, r, 0, Math.PI * 2); cr.fill();
  cr.strokeStyle = "#d10d0d"; cr.lineWidth = r / 4; cr.beginPath(); cr.arc(x, y, r - r / 8, 0, Math.PI * 2); cr.stroke();
  cr.fillStyle = "#000"; cr.font = `bold ${Math.round(r * 0.85)}px sans-serif`;
  cr.textAlign = "center"; cr.textBaseline = "middle"; cr.fillText(String(lim), x, y + 1);
  cr.textAlign = "start"; cr.textBaseline = "alphabetic";
}

function text(cr, s, x, y, size, colour) {
  cr.font = `bold ${size}px sans-serif`; cr.fillStyle = colour; cr.fillText(s, x, y);
}

function drawRoad() {
  const cv = $("road");
  if (!cv.clientWidth) return;
  if (cv.clientWidth !== roadW || cv.clientHeight !== roadH) resizeRoad();
  const cr = cv.getContext("2d");
  const w = roadW, h = roadH;
  const t = trip;
  const night = t ? t.night : false;
  const contrast = data.settings.contrast;
  cr.fillStyle = contrast ? "#000" : night ? "#0d260d" : "#5aa64d";
  cr.fillRect(0, 0, w, h);
  if (!t) {
    text(cr, "Pick a job to start driving", 12, h / 2, 18, contrast || night ? "#fff" : "#123");
    return;
  }
  const k = Math.max(2.2, h / 120);
  const laneW = Math.min(80, (w - 110) / LANES);
  const roadWd = laneW * LANES;
  const rx = (w - roadWd) / 2;
  const truckY = h * 0.68;
  const yOf = pos => truckY - (pos - t.pos) * k;
  const topPos = t.pos + truckY / k, bottomPos = t.pos - (h - truckY) / k;

  cr.fillStyle = contrast ? "#333" : "#202024";
  cr.fillRect(rx - 6, 0, roadWd + 12, h);
  cr.strokeStyle = "#fff"; cr.lineWidth = 3;
  cr.beginPath(); cr.moveTo(rx, 0); cr.lineTo(rx, h); cr.moveTo(rx + roadWd, 0); cr.lineTo(rx + roadWd, h); cr.stroke();
  cr.lineWidth = 2.5;
  const off = (t.pos * k) % 36;
  cr.beginPath();
  for (let i = 1; i < LANES; i++) {
    const x = rx + i * laneW;
    for (let y = -36 + off; y < h; y += 36) { cr.moveTo(x, y); cr.lineTo(x, y + 18); }
  }
  cr.stroke();

  for (const [s, e] of t.roadworks) {
    if (e < bottomPos || s > topPos) continue;
    cr.fillStyle = "rgba(230,115,0,0.25)";
    cr.fillRect(rx, yOf(e), laneW, yOf(s) - yOf(e));
    cr.fillStyle = "#ff8000";
    for (let p = Math.max(s, bottomPos - 10); p < Math.min(e, topPos + 10); p += 12) {
      const y = yOf(p), cx = rx + laneW * 0.75;
      cr.beginPath(); cr.moveTo(cx, y - 8); cr.lineTo(cx - 6, y + 5); cr.lineTo(cx + 6, y + 5); cr.closePath(); cr.fill();
    }
  }
  for (const st of t.stations) {
    if (bottomPos - 60 < st && st < topPos + 60) {
      const y = yOf(st);
      cr.fillStyle = "#1a66d9"; cr.fillRect(rx + roadWd + 8, y - 40, 44, 54);
      text(cr, "FUEL", rx + roadWd + 10, y - 8, 12, "#fff");
    }
  }
  for (const cp of t.cameras) {
    if (bottomPos < cp && cp < topPos) {
      const y = yOf(cp);
      cr.fillStyle = "#f2cc1a"; cr.fillRect(rx - 34, y - 14, 22, 18);
      cr.fillStyle = "#000"; cr.beginPath(); cr.arc(rx - 23, y - 5, 5, 0, Math.PI * 2); cr.fill();
    }
  }
  for (const [s, , lim] of t.zones) if (s > 0 && bottomPos < s && s < topPos) sign(cr, rx - 26, yOf(s), lim);
  for (const [s] of t.roadworks) if (bottomPos < s && s < topPos) sign(cr, rx - 26, yOf(s), 60);
  if (t.length - 200 < topPos) {
    const y = yOf(t.length);
    cr.fillStyle = "rgba(255,255,0,0.3)";
    cr.fillRect(rx, yOf(t.length + 25), roadWd, 175 * k);
    cr.fillStyle = "#8c4d26"; cr.fillRect(rx + roadWd + 8, y - 80, 60, 70);
    text(cr, "DEPOT", rx + roadWd + 10, y - 40, 13, "#fff");
    text(cr, "STOP HERE", rx + 6, y + 24, 14, "#ff0");
  }
  for (const c of t.cars) {
    const y = yOf(c.pos);
    if (y < -60 || y > h + 60) continue;
    const x = rx + c.lane * laneW + laneW * 0.2, cw = laneW * 0.6, cl = c.length * k;
    cr.fillStyle = c.colour; roundRect(cr, x, y, cw, cl, 4); cr.fill();
    cr.fillStyle = "#263347"; cr.fillRect(x + 3, y + cl - 10, cw - 6, 5);
    cr.fillStyle = night ? "#ff1a1a" : "#990d0d";
    cr.fillRect(x + 2, y + cl - 3, 5, 3); cr.fillRect(x + cw - 7, y + cl - 3, 5, 3);
  }
  const tx = rx + t.laneAnim * laneW + laneW * 0.14, tw = laneW * 0.72;
  cr.fillStyle = truckDef().colour; roundRect(cr, tx, truckY, tw, 5 * k, 5); cr.fill();
  cr.fillStyle = "#99d9ff"; cr.fillRect(tx + 4, truckY + 3, tw - 8, 6);
  cr.fillStyle = "#ebebeb"; roundRect(cr, tx - 2, truckY + 5 * k + 3, tw + 4, 11 * k, 3); cr.fill();
  text(cr, t.job.cargo.slice(0, 10), tx + 2, truckY + 5 * k + 18, 10, "#111");
  if (night) {
    cr.fillStyle = "rgba(255,255,180,0.18)";
    cr.beginPath(); cr.moveTo(tx + 4, truckY); cr.lineTo(tx - 16, truckY - 130);
    cr.lineTo(tx + tw + 16, truckY - 130); cr.lineTo(tx + tw - 4, truckY); cr.fill();
  }
  if (t.rain) {
    cr.strokeStyle = "rgba(180,205,255,0.5)"; cr.lineWidth = 1.2;
    const tm = performance.now() / 1000;
    cr.beginPath();
    for (const [a, b] of rainDrops) {
      const x = (a * w + tm * 40) % w, y = (b * h + tm * 600) % h;
      cr.moveTo(x, y); cr.lineTo(x - 3, y + 12);
    }
    cr.stroke();
  }
  // HUD
  const lim = t.limitAt(t.pos);
  cr.fillStyle = "rgba(0,0,0,0.6)"; roundRect(cr, 6, 6, 112, 64, 8); cr.fill();
  text(cr, String(Math.round(t.speed)), 12, 44, 32, t.speed > lim + 2 ? "#ff4d4d" : "#fff");
  text(cr, "km/h", 70, 42, 12, "#fff");
  text(cr, `Target ${Math.round(t.target)}`, 12, 62, 12, "#cde");
  sign(cr, w - 26, 30, lim, 18);
  const frac = t.fuel / Math.max(1, tankSize());
  cr.fillStyle = "rgba(0,0,0,0.6)"; cr.fillRect(w - 26, h - 110, 18, 96);
  cr.fillStyle = frac < 0.2 ? "#e63319" : "#33cc4d"; cr.fillRect(w - 23, h - 17 - 90 * frac, 12, 90 * frac);
  text(cr, "FUEL", w - 34, h - 114, 10, "#fff");
  cr.fillStyle = "rgba(0,0,0,0.6)"; cr.fillRect(6, h - 18, w - 44, 12);
  cr.fillStyle = "#ffcc1a"; cr.fillRect(8, h - 16, (w - 48) * Math.min(1, t.pos / t.length), 8);
  if (t.autobraking) text(cr, "AUTO BRAKE", w / 2 - 44, 22, 15, "#ff6633");
  if (t.refuelling > 0) text(cr, "REFUELLING", w / 2 - 50, h / 2, 18, "#fff");
  if (paused) {
    cr.fillStyle = "rgba(0,0,0,0.55)"; cr.fillRect(0, 0, w, h);
    text(cr, "PAUSED", w / 2 - 44, h / 2, 24, "#fff");
  }
}

// ---------------------------------------------------------------- input
function setupInput() {
  document.querySelectorAll("#tabs button").forEach(b => b.addEventListener("click", () => show(b.dataset.page)));
  document.querySelectorAll("[data-goto]").forEach(b => b.addEventListener("click", () => show(b.dataset.goto)));
  const on = (id, fn) => $(id).addEventListener("click", () => { Sfx.unlock(); fn(); });
  on("c-left", () => laneChange(-1));
  on("c-right", () => laneChange(1));
  on("c-faster", () => changeSpeed(5));
  on("c-slower", () => changeSpeed(-5));
  on("c-brake", brake);
  on("c-horn", horn);
  on("c-fuel", refuel);
  on("c-ahead", () => info(infoNext));
  on("c-traffic", () => info(infoTraffic));
  on("i-speed", () => info(infoSpeed));
  on("i-fuel", () => info(infoFuel));
  on("i-left", () => info(infoLeft));
  on("i-time", () => info(infoTime));
  on("i-money", () => info(infoMoney));
  on("i-pause", togglePause);
  on("i-abandon", abandon);
  on("new-jobs", paidNewJobs);
  on("buy-fuel", townRefuel);
  on("repair", repair);
  on("read-stats", () => say($("stats-text").textContent));
  $("set-rate").addEventListener("change", e => { setSetting("rate", parseFloat(e.target.value)); say("Voice speed changed."); });
  $("set-traffic").addEventListener("change", e => setSetting("traffic", parseInt(e.target.value, 10)));
  $("reset").addEventListener("click", () => {
    if (!confirm("Erase all progress and start a new game?")) return;
    const settings = data.settings;
    trip = null; paused = false; Sfx.engineOff(); keepAwake(false);
    data = newSave(); data.settings = settings;
    newJobs(); save(); refreshAll(); buildSettings();
    show("welcome");
  });
  $("start-game").addEventListener("click", () => {
    Sfx.unlock();
    data.driver = $("driver-name").value.trim() || "Driver";
    save(); refreshAll();
    show("jobs", false);
    say(`Hi ${data.driver}! Here is the job board. Pick a job and tap Accept. The Help screen explains the controls.`);
  });

  // Swipes on the road for sighted players.
  let sx = 0, sy = 0, st = 0;
  const road = $("road").parentElement;
  road.addEventListener("touchstart", e => { const p = e.changedTouches[0]; sx = p.clientX; sy = p.clientY; st = Date.now(); }, { passive: true });
  road.addEventListener("touchend", e => {
    const p = e.changedTouches[0], dx = p.clientX - sx, dy = p.clientY - sy;
    if (Date.now() - st > 800) return;
    Sfx.unlock();
    if (Math.abs(dx) > 40 && Math.abs(dx) > Math.abs(dy)) laneChange(dx < 0 ? -1 : 1);
    else if (Math.abs(dy) > 40) changeSpeed(dy < 0 ? 10 : -10);
  });

  // Hardware keyboard (for example a Bluetooth keyboard).
  document.addEventListener("keydown", e => {
    if (e.target && (e.target.tagName === "INPUT" || e.target.tagName === "SELECT")) return;
    if (e.altKey || e.ctrlKey || e.metaKey) return;
    if (page !== "drive" || !trip) return;
    const key = e.key;
    const map = {
      ArrowUp: () => changeSpeed(5), ArrowDown: () => changeSpeed(-5),
      PageUp: () => changeSpeed(20), PageDown: () => changeSpeed(-20),
      ArrowLeft: () => laneChange(-1), ArrowRight: () => laneChange(1),
      " ": brake, h: horn, r: refuel, p: togglePause, Escape: togglePause,
      "1": () => info(infoSpeed), "2": () => info(infoFuel), "3": () => info(infoLeft),
      "4": () => info(infoTraffic), "5": () => info(infoTime), "6": () => info(infoNext),
      "7": () => info(infoMoney),
    };
    const fn = map[key.length === 1 ? key.toLowerCase() : key];
    if (fn) { e.preventDefault(); Sfx.unlock(); fn(); }
  });

  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      if (trip && !paused) { paused = true; $("i-pause").textContent = "Resume"; }
      Sfx.engineOff(); stopSpeech(); save();
    }
  });
  window.addEventListener("pagehide", save);
  window.addEventListener("resize", () => { resizeRoad(); if (page === "map") drawMap(); });
}

// Android Back button: pause, then go back to the job board, then let the app close.
window.truckBack = function () {
  if (page === "welcome") return false;
  if (trip && page === "drive" && !paused) { togglePause(); return true; }
  if (trip && page !== "drive") { show("drive"); return true; }
  if (!trip && page !== "jobs") { show("jobs"); return true; }
  save();
  return false;
};

// ---------------------------------------------------------------- start
function start() {
  data = load();
  if (!data.jobs.length) newJobs();
  if (NATIVE) $("status").setAttribute("aria-live", "off"); // the app announces messages itself
  applyLook();
  Sfx.setEnabled(data.settings.sounds);
  Sfx.setVibrate(data.settings.vibrate);
  buildSettings();
  setupInput();
  refreshAll();
  if (!data.driver) {
    show("welcome", false);
    say("Welcome to Open Road Trucker! Type your driver name, then tap Start driving career.");
  } else {
    show("jobs", false);
    say(`Welcome back, ${data.driver}. You are in ${data.city} with ${money(data.money)}.`);
  }
  requestAnimationFrame(frame);
}

if (typeof module === "undefined") start();
