// Runs the bots' own Python in a web page, off the page's thread: Pyodide, numpy and a
// game's engine (tabletop_rl/ui/browser.py says what is what), then tabletop_rl/ui/in_page.py.
// python.js talks to it.

let bot = null, page = null;       // in_page.Bot and in_page
let play = null;                   // what bot.play gave, while several workers share the thinking

async function get(url) {
  const res = await fetch(url, { priority: "low" });      // after what the page itself needs
  if (!res.ok) throw new Error(`${url}: ${res.status}`);
  return new Uint8Array(await res.arrayBuffer());
}

// What every game needs, once. dense_core has to be there before the first import: rl/npolicy.py
// looks for it then, and makes do with numpy, which is several times slower, if it isn't.
let base = null;
async function boot(files, code) {
  const { loadPyodide } = await import(`${files}pyodide.mjs`);
  const [py, numpy, source, dense] = await Promise.all([
    loadPyodide({ indexURL: files }), get(`${files}numpy.zip`), get(code), get(`${files}dense_core.wasm`)]);
  const home = py.runPython("import site; site.getsitepackages()[0]");
  for (const zip of [numpy, source]) py.unpackArchive(zip, "zip", { extractDir: home });
  py.FS.writeFile(`${home}/dense_core.abi3.so`, dense);
  page = py.pyimport("tabletop_rl.ui.in_page");
  return { py, home };
}

// Makes `bot`. May be asked again, for another game: the last one counts.
let last = 0;
async function start({ game, engines, files, code, network, samples, seconds }) {
  const turn = ++last;
  files = new URL(files, self.location?.href).href;      // Pyodide wants a whole address
  base ??= boot(files, code);
  const [{ py, home }, weights, ...modules] = await Promise.all([base, get(network), ...engines.map((e) => get(`${files}${e}.wasm`))]);
  if (turn !== last) return;
  engines.forEach((e, i) => { if (!py.FS.analyzePath(`${home}/${e}.abi3.so`).exists) py.FS.writeFile(`${home}/${e}.abi3.so`, modules[i]); });
  py.runPython("import importlib; importlib.invalidate_caches()");
  bot?.destroy();
  bot = page.Bot(game, weights);
  if (samples) bot.ahead(samples, seconds);
  return { shares: bot.shares() };
}

// Lets other questions in between two steps of a long answer.
const channel = new MessageChannel(), waiting = [];
channel.port1.onmessage = () => waiting.shift()();
const breath = () => new Promise((done) => { waiting.push(done); channel.port2.postMessage(0); });

const does = {
  start,
  async review({ log, worker, workers, known }, tell) {
    const steps = bot.review(log, worker, workers, known, worker);
    for (let x = steps.next(); !x.done; x = steps.next()) {
      tell(x.value);
      await breath();
    }
    steps.destroy();
  },
  playOn: ({ table }) => bot.play_on(table),
  // The same with others: begin, then say each time what all of them have found.
  play({ table, worker, workers }) {
    play?.destroy();
    play = bot.play(table, worker, workers);
    return play.next().value;
  },
  found: ({ found }) => play.next(found).value,
  fast: () => page.fast(),
  shown: ({ log, rows, names, block }) => page.shown(log, rows, names, block),
};

// Pyodide never answers if its own files don't arrive: end the worker, which python.js hears of.
self.onunhandledrejection = (e) => { self.postMessage({ failed: String(e.reason?.message || e.reason) }); };
self.onerror = (e) => { self.postMessage({ failed: String(e?.message || e) }); };

self.onmessage = async ({ data: { id, ask, body } }) => {
  try {
    self.postMessage({ id, reply: await does[ask](body, (part) => self.postMessage({ id, part })) });
  } catch (e) {
    self.postMessage({ id, error: String(e?.message || e) });
  }
};
