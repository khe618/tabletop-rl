// Runs a bot off the page's own thread: the game's engine as WebAssembly
// (rust/browser says what it exports) with the bot's network. thinker.js talks to it.

let engine = null;      // {room, load, think, memory}
let speed = 0;          // positions looked at per millisecond, on this device
let measured = false;

const TRY = 300;        // positions of the first look, which only measures the speed
const FEWEST = 3000;    // positions a move below which the server is the better thinker

async function start({ module, network }) {
  const get = async (url) => {
    const res = await fetch(url);
    if (!res.ok) throw new Error(`${url}: ${res.status}`);
    return res.arrayBuffer();
  };
  const [code, weights] = await Promise.all([get(module), get(network)]);
  const { instance } = await WebAssembly.instantiate(code, { page: { now: () => performance.now() } });
  engine = instance.exports;
  put(new Uint8Array(weights));
  if (!engine.load(weights.byteLength)) throw new Error("the network doesn't fit the engine");
}

function put(bytes) {
  const at = engine.room(bytes.length);       // may move the memory: ask for it afterwards
  new Uint8Array(engine.memory.buffer, at, bytes.length).set(bytes);
}

function look(position, positions, ms) {
  put(position);
  const from = performance.now();
  const n = engine.think(position.length, positions, ms) / 4;
  if (!n) throw new Error("no such position");
  const at = engine.room(4 * n);
  const [action, value, done, ...shares] = new Float32Array(engine.memory.buffer.slice(at, at + 4 * n));
  const took = performance.now() - from;
  const probs = {};
  for (let i = 0; i < shares.length; i += 2) probs[shares[i]] = shares[i + 1];
  const forced = shares.length === 2;             // the only move takes no search, so no time
  if (!forced) speed = done / Math.max(took, 1);
  return { action, value, probs, forced };
}

// A search spends its positions by a plan made at the start, so ask only for
// as many as there is time for.
function think({ position, positions, ms }) {
  for (let i = 0; !measured && i < 3; i++) {      // slow until the browser has compiled it well
    const first = look(position, TRY, ms / 4);
    if (first.forced) return first;
  }
  measured = true;
  const most = Math.floor(Math.min(positions, 0.9 * speed * ms));
  if (most < Math.min(FEWEST, positions)) return { slow: true };
  return look(position, most, ms);
}

self.onmessage = async ({ data }) => {
  const { id, start: at, ...ask } = data;
  try {
    self.postMessage({ id, reply: at ? await start(at) : think(ask) });
  } catch (e) {
    self.postMessage({ id, error: String(e?.message || e) });
  }
};
