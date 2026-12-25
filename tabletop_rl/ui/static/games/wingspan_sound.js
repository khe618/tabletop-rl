// Wingspan's sounds, all made here with Web Audio: there are no files to load.
// `sound(name, after)` plays one `after` ms from now. A browser allows sound only
// once the page has been clicked; until then, and while it is off, nothing plays.

const KEY = "sound.off";
let ac = null, out = null, hiss = null;
let off = false;
try { off = localStorage.getItem(KEY) === "1"; } catch { /* no storage: on */ }

export const soundOn = () => !off;
export function setSound(on) {
  off = !on;
  try { if (off) localStorage.setItem(KEY, "1"); else localStorage.removeItem(KEY); } catch { /* for this page only */ }
  if (on) sound("egg");
  else ac?.suspend();
}

function ready() {
  if (off || typeof AudioContext === "undefined" || navigator.userActivation?.hasBeenActive === false) return false;
  if (!ac) {
    ac = new AudioContext();
    out = ac.createDynamicsCompressor();
    const level = ac.createGain();
    level.gain.value = 0.5;
    out.connect(level).connect(ac.destination);
    hiss = ac.createBuffer(1, ac.sampleRate, ac.sampleRate);
    const d = hiss.getChannelData(0);
    for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
  }
  if (ac.state === "suspended") ac.resume();
  return true;
}

// Loudness from nothing to `v` and back within `len` seconds.
function shape(t, len, v, rise) {
  const g = ac.createGain();
  g.gain.setValueAtTime(0.0001, t);
  g.gain.exponentialRampToValueAtTime(v, t + rise);
  g.gain.exponentialRampToValueAtTime(0.0001, t + len);
  g.connect(out);
  return g;
}
function tone(t, from, to, len, v = 0.2, type = "sine", rise = 0.008) {
  const o = ac.createOscillator();
  o.type = type;
  o.frequency.setValueAtTime(from, t);
  o.frequency.exponentialRampToValueAtTime(to, t + len);
  o.connect(shape(t, len, v, rise));
  o.start(t);
  o.stop(t + len + 0.02);
}
function rustle(t, from, to, len, v = 0.2, q = 1) {
  const n = ac.createBufferSource(), f = ac.createBiquadFilter();
  n.buffer = hiss;
  f.type = "bandpass";
  f.Q.value = q;
  f.frequency.setValueAtTime(from, t);
  f.frequency.exponentialRampToValueAtTime(to, t + len);
  n.connect(f).connect(shape(t, len, v, 0.01));
  n.start(t, Math.random() * 0.5, len + 0.02);
}
const bell = (t, hz, v = 0.14) => { tone(t, hz, hz, 0.7, v); tone(t, hz * 2, hz * 2, 0.35, v / 3); };
const times = (n, gap, f) => { for (let i = 0; i < n; i++) f(i * gap, i); };

const SOUNDS = {
  card: (t) => rustle(t, 3200, 1100, 0.13, 0.32),
  tuck: (t) => rustle(t, 1100, 2600, 0.15, 0.26),
  place: (t) => { rustle(t, 1800, 500, 0.1, 0.4); tone(t, 150, 90, 0.12, 0.3); },
  egg: (t) => { tone(t, 620, 380, 0.09, 0.3); tone(t + 0.012, 1240, 900, 0.04, 0.08); },
  eggOff: (t) => tone(t, 380, 640, 0.1, 0.22),
  food: (t) => { tone(t, 740, 700, 0.1, 0.22, "triangle"); tone(t + 0.05, 990, 960, 0.12, 0.16, "triangle"); },
  spend: (t) => tone(t, 480, 300, 0.13, 0.2, "triangle"),
  dice: (t) => times(8, 0.055, (d) => rustle(t + d + Math.random() * 0.03, 2600, 1500, 0.035, 0.55, 3)),
  power: (t) => { tone(t, 587, 587, 0.22, 0.1); tone(t + 0.09, 880, 880, 0.3, 0.1); },
  row: (t) => { tone(t, 220, 165, 0.14, 0.28, "triangle"); rustle(t, 900, 500, 0.06, 0.2); },
  turn: (t) => { bell(t, 659); bell(t + 0.14, 988); },
  round: (t) => [523, 659, 784].forEach((hz, i) => bell(t + i * 0.13, hz)),
  won: (t) => [523, 659, 784, 1047, 1319].forEach((hz, i) => bell(t + i * 0.14, hz, 0.17)),
  lost: (t) => [523, 440, 349].forEach((hz, i) => bell(t + i * 0.22, hz, 0.11)),
  // a bird comes into play: a call by its kind (`shapeOf` in wingspan.js)
  songbird: (t) => [[2600, 3500], [3300, 2500], [2800, 3900], [3600, 3000]].forEach(([a, b], i) => tone(t + i * 0.11, a, b, 0.09, 0.1)),
  hummingbird: (t) => times(9, 0.035, (d) => tone(t + d, 4200, 3300, 0.03, 0.08)),
  woodpecker: (t) => times(9, 0.05, (d) => { tone(t + d, 900, 500, 0.03, 0.22, "triangle"); rustle(t + d, 2000, 1200, 0.02, 0.3); }),
  owl: (t) => { tone(t, 330, 300, 0.22, 0.24, "sine", 0.05); tone(t + 0.34, 350, 285, 0.5, 0.26, "sine", 0.07); },
  raptor: (t) => tone(t, 2500, 1250, 0.6, 0.09, "sawtooth", 0.04),
  duck: (t) => times(3, 0.17, (d) => tone(t + d, 330, 210, 0.12, 0.12, "sawtooth", 0.015)),
  wader: (t) => times(3, 0.15, (d) => tone(t + d, 1500, 2100, 0.12, 0.11, "triangle", 0.02)),
  seabird: (t) => times(3, 0.2, (d) => tone(t + d, 1700, 950, 0.17, 0.08, "sawtooth", 0.03)),
  swallow: (t) => times(7, 0.06, (d, i) => tone(t + d, i % 2 ? 4300 : 3300, i % 2 ? 3400 : 4400, 0.05, 0.08)),
  gamebird: (t) => { tone(t, 900, 960, 0.16, 0.13, "triangle", 0.03); tone(t + 0.24, 1000, 1900, 0.22, 0.13, "triangle", 0.03); },
};

export function sound(name, after = 0) {
  if (!SOUNDS[name] || !ready()) return;
  SOUNDS[name](ac.currentTime + 0.01 + after / 1000);
}
