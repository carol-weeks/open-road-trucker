/* Open Road Trucker sound effects, made live with the Web Audio API (no sound files).
 * Engine drone, traffic beeps (panned left/right), horn, indicators, air brake, crash,
 * camera flash, low-fuel alarm, refuelling glugs and a delivery tune. Also phone vibration.
 * Copyright (C) 2026 carol. GNU AGPL v3 or later.
 */
"use strict";
window.Sfx = (() => {
  let ctx = null, master = null, noiseBuf = null;
  let eng = null; // {osc, osc2, filter, gain}
  let enabled = true, vibrate = true;

  function ac() {
    if (!ctx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return null;
      ctx = new AC();
      master = ctx.createGain();
      master.gain.value = 0.9;
      master.connect(ctx.destination);
      noiseBuf = ctx.createBuffer(1, ctx.sampleRate, ctx.sampleRate);
      const d = noiseBuf.getChannelData(0);
      for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
    }
    if (ctx.state === "suspended") ctx.resume();
    return ctx;
  }

  function out(pan) {
    if (ctx.createStereoPanner) {
      const p = ctx.createStereoPanner();
      p.pan.value = Math.max(-1, Math.min(1, pan || 0));
      p.connect(master);
      return p;
    }
    return master;
  }

  function tone(freq, ms = 70, pan = 0, vol = 0.3, wave = "sine", delay = 0) {
    if (!enabled || !ac()) return;
    const t = ctx.currentTime + delay / 1000;
    const o = ctx.createOscillator(), g = ctx.createGain();
    o.type = wave;
    o.frequency.value = freq;
    g.gain.setValueAtTime(0, t);
    g.gain.linearRampToValueAtTime(vol, t + 0.008);
    g.gain.setValueAtTime(vol, t + ms / 1000 - 0.015);
    g.gain.linearRampToValueAtTime(0, t + ms / 1000);
    o.connect(g).connect(out(pan));
    o.start(t);
    o.stop(t + ms / 1000 + 0.02);
  }

  function noise(ms, vol = 0.4, pan = 0, cutoff = 4000, delay = 0, type = "lowpass") {
    if (!enabled || !ac()) return;
    const t = ctx.currentTime + delay / 1000;
    const s = ctx.createBufferSource(), f = ctx.createBiquadFilter(), g = ctx.createGain();
    s.buffer = noiseBuf;
    s.loop = true;
    f.type = type;
    f.frequency.value = cutoff;
    g.gain.setValueAtTime(vol, t);
    g.gain.exponentialRampToValueAtTime(0.001, t + ms / 1000);
    s.connect(f).connect(g).connect(out(pan));
    s.start(t);
    s.stop(t + ms / 1000 + 0.05);
  }

  function seq(notes, gap = 110, ms = 90, vol = 0.3, wave = "sine") {
    notes.forEach((f, i) => { if (f) tone(f, ms, 0, vol, wave, i * gap); });
  }

  function buzz(pattern) {
    if (vibrate && navigator.vibrate) {
      try { navigator.vibrate(pattern); } catch (e) { /* not supported */ }
    }
  }

  // ---- engine ---------------------------------------------------------
  function engineStart() {
    if (!ac() || eng) return;
    const osc = ctx.createOscillator(), osc2 = ctx.createOscillator();
    const filter = ctx.createBiquadFilter(), gain = ctx.createGain();
    osc.type = "sawtooth"; osc2.type = "square";
    osc.frequency.value = 40; osc2.frequency.value = 20;
    filter.type = "lowpass"; filter.frequency.value = 450;
    gain.gain.value = 0;
    const g2 = ctx.createGain(); g2.gain.value = 0.35;
    osc.connect(filter); osc2.connect(g2).connect(filter);
    filter.connect(gain).connect(master);
    osc.start(); osc2.start();
    eng = { osc, osc2, filter, gain };
  }

  function engine(speed, throttle, on) {
    if (!ctx) return;
    if (!on || !enabled) { if (eng) eng.gain.gain.setTargetAtTime(0, ctx.currentTime, 0.05); return; }
    if (!eng) engineStart();
    if (!eng) return;
    const within = (speed % 22) / 22;
    const f = 38 + speed * 0.45 + within * 18;
    const t = ctx.currentTime;
    eng.osc.frequency.setTargetAtTime(f, t, 0.05);
    eng.osc2.frequency.setTargetAtTime(f / 2, t, 0.05);
    eng.filter.frequency.setTargetAtTime(350 + throttle * 300 + speed * 3, t, 0.1);
    eng.gain.gain.setTargetAtTime(0.10 + 0.07 * throttle, t, 0.08);
  }

  function engineOff() {
    if (eng && ctx) eng.gain.gain.setTargetAtTime(0, ctx.currentTime, 0.05);
  }

  return {
    unlock() { ac(); },
    setEnabled(v) { enabled = v; if (!v) engineOff(); },
    setVibrate(v) { vibrate = v; },
    tone, engine, engineOff, buzz,
    startEngine() {
      [30, 45, 38, 60, 50].forEach((f, i) => tone(f, 130, 0, 0.45, "sawtooth", i * 140));
      buzz([60, 80, 60]);
    },
    beep(gap) { tone(500 + (90 - gap) * 9, 55, 0, 0.32); if (gap < 30) buzz(30); },
    sideKnock(dir) { tone(140, 90, 0.9 * dir, 0.35, "triangle"); },
    indicator(dir) {
      for (let i = 0; i < 3; i++) {
        tone(1800, 18, 0.8 * dir, 0.3, "square", i * 260);
        tone(1400, 18, 0.8 * dir, 0.25, "square", i * 260 + 130);
      }
      buzz(25);
    },
    rumble(dir) { noise(220, 0.6, 0.8 * dir, 180); buzz([40, 30, 40, 30, 40]); },
    speedClick(v) { tone(500 + v * 4, 40, 0, 0.18); },
    airBrake() { noise(700, 0.35, 0, 6000, 0, "highpass"); },
    horn() { tone(311, 450, 0, 0.18, "square"); tone(370, 450, 0, 0.14, "square"); buzz(200); },
    crash() {
      noise(650, 0.8, 0, 2500); tone(70, 300, 0, 0.5, "sawtooth");
      tone(220, 300, 0, 0.3, "sine", 650); buzz([300, 100, 200]);
    },
    flash() { noise(90, 0.5, 0, 8000); tone(1600, 140, 0, 0.3, "sine", 120); buzz([50, 50, 50]); },
    gear() { tone(90, 60, 0, 0.22, "sawtooth"); },
    ding() { tone(1175, 90, 0, 0.22); },
    warning() { seq([880, 0, 880, 0, 880], 120, 90, 0.35); buzz([150, 100, 150, 100, 150]); },
    chime() { tone(880, 120); tone(1320, 160, 0, 0.3, "sine", 150); },
    glug() { for (let i = 0; i < 8; i++) tone(320 - i * 12, 120, 0.6, 0.3, "sine", 700 + i * 380); },
    fanfare() { seq([523, 659, 784, 0, 659, 1047], 140, 120, 0.3, "triangle"); buzz([100, 80, 100, 80, 300]); },
    cash() { [660, 880, 1100, 1320].forEach((f, i) => tone(f, 90, 0, 0.3, "sine", i * 110)); },
    pause() { seq([660, 440], 120); },
    click() { tone(1500, 25, 0, 0.12); },
    error() { tone(160, 160, 0, 0.35, "triangle"); },
  };
})();
