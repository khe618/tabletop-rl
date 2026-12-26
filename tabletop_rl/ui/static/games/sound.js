// The games' sounds: one short recording each in sounds/, already at the loudness it plays
// at (scripts/make_sounds.py made those that aren't Wingspan's). A renderer that has any
// exports their names as SOUNDS; the page then loads them and shows its sound button
// (`offerSound`). `sound(name, after)` plays one `after` ms from now. A browser allows sound
// only once the page has been clicked; until then, and while it is off, nothing plays.

const KEY = "sound.off";
const LATE = 1000;      // ms: a sound that loads later than this after its moment is dropped
const clips = new Map();      // name: a promise of its audio
const live = new Set();       // playing, or about to
let ac = null;
let hushed = 0;               // how often everything was cut short
let off = false;
try { off = localStorage.getItem(KEY) === "1"; } catch { /* no storage: on */ }

function clip(name) {
  if (!clips.has(name)) {
    const got = fetch(new URL(`./sounds/${name}.mp3`, import.meta.url))
      .then((r) => { if (!r.ok) throw new Error(`${name}: ${r.status}`); return r.arrayBuffer(); })
      // an offline context decodes before the first click, when a live one may not start
      .then((bytes) => new OfflineAudioContext(1, 1, 44100).decodeAudioData(bytes));
    got.catch(() => clips.delete(name));      // silent now; the next use tries again
    clips.set(name, got);
  }
  return clips.get(name);
}
// Fetches sounds ahead of their first use, unless sound is off.
const load = (names) => { if (!off && typeof AudioContext !== "undefined") names.forEach(clip); };

function ready() {
  if (off || typeof AudioContext === "undefined" || navigator.userActivation?.hasBeenActive === false) return false;
  ac ??= new AudioContext();
  if (ac.state === "suspended") ac.resume();
  return true;
}

export function sound(name, after = 0) {
  if (!ready()) return;
  const due = performance.now() + after, before = hushed;
  clip(name).then((audio) => {
    const wait = due - performance.now();
    if (off || before !== hushed || wait < -LATE) return;
    const s = ac.createBufferSource();
    s.buffer = audio;
    s.connect(ac.destination);
    s.onended = () => live.delete(s);
    live.add(s);
    s.start(ac.currentTime + 0.01 + Math.max(0, wait) / 1000);
  }, () => {});
}
// Stops what plays and what was still to come.
export function hush() {
  hushed++;
  live.forEach((s) => s.stop());
  live.clear();
}

// The page's sound button, for a renderer that has sounds.
export function offerSound(button, names) {
  button.hidden = !names;
  if (!names) return;
  const tell = () => { button.setAttribute("aria-pressed", String(!off)); button.title = `Sound is ${off ? "off" : "on"}`; };
  button.onclick = () => {
    off = !off;
    try { if (off) localStorage.setItem(KEY, "1"); else localStorage.removeItem(KEY); } catch { /* for this page only */ }
    if (off) { hush(); ac?.suspend(); } else { load(names); sound("place"); }
    tell();
  };
  tell();
  load(names);
}
