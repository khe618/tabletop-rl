// Wingspan's sounds: one short recording each in wingspan_sounds/, already at the
// loudness it plays at. `sound(name, after)` plays one `after` ms from now. A browser
// allows sound only once the page has been clicked; until then, and while it is off,
// nothing plays.

const KEY = "sound.off";
const LATE = 1000;      // ms: a sound that loads later than this after its moment is dropped
const NAMES = ["card", "tuck", "place", "egg", "eggOff", "food", "spend", "dice", "power", "row", "turn", "round", "won", "lost",
  // a bird comes into play: a call by its kind (`shapeOf` in wingspan.js)
  "songbird", "hummingbird", "woodpecker", "owl", "raptor", "duck", "wader", "seabird", "swallow", "gamebird"];
const clips = new Map();      // name: a promise of its audio
let ac = null;
let off = false;
try { off = localStorage.getItem(KEY) === "1"; } catch { /* no storage: on */ }

export const soundOn = () => !off;
export function setSound(on) {
  off = !on;
  try { if (off) localStorage.setItem(KEY, "1"); else localStorage.removeItem(KEY); } catch { /* for this page only */ }
  if (on) { loadSounds(); sound("egg"); }
  else ac?.suspend();
}

// Fetches every sound ahead of its first use, unless sound is off.
export function loadSounds() {
  if (!off && typeof AudioContext !== "undefined") NAMES.forEach(clip);
}
function clip(name) {
  if (!clips.has(name)) {
    const got = fetch(new URL(`./wingspan_sounds/${name}.mp3`, import.meta.url))
      .then((r) => { if (!r.ok) throw new Error(`${name}: ${r.status}`); return r.arrayBuffer(); })
      // an offline context decodes before the first click, when a live one may not start
      .then((bytes) => new OfflineAudioContext(1, 1, 44100).decodeAudioData(bytes));
    got.catch(() => clips.delete(name));      // silent now; the next use tries again
    clips.set(name, got);
  }
  return clips.get(name);
}

function ready() {
  if (off || typeof AudioContext === "undefined" || navigator.userActivation?.hasBeenActive === false) return false;
  ac ??= new AudioContext();
  if (ac.state === "suspended") ac.resume();
  return true;
}

export function sound(name, after = 0) {
  if (!NAMES.includes(name) || !ready()) return;
  const due = performance.now() + after;
  clip(name).then((audio) => {
    const wait = due - performance.now();
    if (off || wait < -LATE) return;
    const s = ac.createBufferSource();
    s.buffer = audio;
    s.connect(ac.destination);
    s.start(ac.currentTime + 0.01 + Math.max(0, wait) / 1000);
  }, () => {});
}
