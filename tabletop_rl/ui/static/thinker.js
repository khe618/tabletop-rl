// Bots that think in this browser instead of on the server, which is slower and
// shared by everyone. Knows nothing about any game: the server says which engine
// and network a bot has (`brains`), and what to think about (`thinking` in a
// game's status; see ui/play.py). Whatever goes wrong here, the server thinks.

// Does this browser run the engines (WebAssembly with 128-bit vectors)?
export const VECTORS = new Uint8Array([0, 97, 115, 109, 1, 0, 0, 0, 1, 5, 1, 96, 0, 1, 123, 3, 2, 1, 0, 10, 10, 1, 8, 0, 65, 0, 253, 15, 253, 98, 11]);
let able = typeof Worker === "function" && typeof WebAssembly === "object" && WebAssembly.validate(VECTORS);

const LOADING = 8000;       // ms to wait for a bot that is still on its way
const LATE = 4000;          // ms beyond its time after which a move isn't coming
const workers = new Map();  // engine and network -> {worker, ready, loaded, asked}

const within = (promise, ms) => new Promise((done, fail) => {
  const t = setTimeout(() => fail(new Error("too slow")), ms);
  promise.then((x) => { clearTimeout(t); done(x); }, (e) => { clearTimeout(t); fail(e); });
});

function giveUp(why) {
  console.warn("The bot thinks on the server:", why);
  able = false;
  workers.forEach((w) => w.worker.terminate());
  workers.clear();
}

function brain({ module, network }) {
  const key = `${module} ${network}`;
  let w = workers.get(key);
  if (w) return w;
  workers.forEach((old) => old.worker.terminate());       // one game at a time
  workers.clear();
  w = { worker: new Worker("/static/thinker_worker.js"), loaded: false, asked: new Map(), next: 1 };
  w.ask = (body) => new Promise((done, fail) => {
    const id = w.next++;
    w.asked.set(id, { done, fail });
    w.worker.postMessage({ id, ...body });
  });
  w.worker.onmessage = ({ data }) => {
    const a = w.asked.get(data.id);
    w.asked.delete(data.id);
    if (data.error) a?.fail(new Error(data.error)); else a?.done(data.reply);
  };
  w.worker.onerror = (e) => { w.asked.forEach((a) => a.fail(new Error(e.message || "the worker failed"))); w.asked.clear(); };
  w.ready = w.ask({ start: { module, network } }).then(() => { w.loaded = true; });
  w.ready.catch((e) => { if (workers.get(key) === w) giveUp(e.message); });
  workers.set(key, w);
  return w;
}

// A game begins: fetch what its bots need. One kind of bot per game, for now.
let wanted = null;
export function prepare(brains = []) {
  wanted = brains.length && brains.every((b) => b.network === brains[0].network) ? brains[0] : null;
  if (able && wanted) brain(wanted);
}

// Can the bots of this game think here from now on?
export const ready = () => able && !!wanted && brain(wanted).loaded;

// The bot's move for the server, {action, value, probs}, or null: the server should think.
export async function think({ module, network, position, positions, ms }) {
  if (!able) return null;
  try {
    const w = brain({ module, network });
    await within(w.ready, LOADING);
    const bytes = Uint8Array.from(atob(position), (c) => c.charCodeAt(0));
    const x = await within(w.ask({ position: bytes, positions, ms }), ms + LATE);
    if (x.slow) { giveUp("this device is too slow"); return null; }
    return { action: x.action, value: x.value, probs: x.probs };
  } catch (e) {
    if (able) giveUp(e.message);
    return null;
  }
}
