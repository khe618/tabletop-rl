// The bots' own Python code in this browser (python_worker.js), so that the small
// server doesn't have to do their work: their moves while someone plays alone against them
// (ui/play.py), and reviews of finished games. Knows nothing about any game. Whatever goes
// wrong here, the server does it.

import { account } from "./account.js";
import { VECTORS } from "./thinker.js";

const LOADING = 90000;      // ms to wait for some 10 MB, the first time
let able = typeof Worker === "function" && typeof WebAssembly === "object" && WebAssembly.validate(VECTORS);

// Can this browser do it, as far as we know?
export const canReview = () => able;

function giveUp(why) {
  console.warn("The server does the bots' work:", why);
  able = false;
}

// One worker with a bot in it. `needs`: from the server (browser.py).
class Helper {
  constructor(needs) {
    this.asked = new Map();
    this.next = 1;
    this.worker = new Worker("/static/python_worker.js", { type: "module" });
    this.worker.onmessage = ({ data }) => {
      if (data.failed) { this.stop(data.failed); return; }
      const a = this.asked.get(data.id);
      if (!a) return;
      if (data.part !== undefined) { a.tell?.(data.part); return; }
      this.asked.delete(data.id);
      if (data.error) a.fail(new Error(data.error)); else a.done(data.reply);
    };
    this.worker.onerror = (e) => { e.preventDefault(); this.stop(e.message || "the worker failed"); };
    this.load(needs);
  }
  // Another bot in its place, without loading again what every game needs.
  load(needs) {
    const ready = this.ask("start", needs).then(({ shares }) => { if (this.ready === ready) Object.assign(this, { loaded: true, shares }); });
    this.loaded = false;
    this.ready = ready;
    ready.catch(() => {});
  }
  ask(ask, body, tell) {
    if (this.over) return Promise.reject(this.over);
    return new Promise((done, fail) => {
      const id = this.next++;
      this.asked.set(id, { done, fail, tell });
      this.worker.postMessage({ id, ask, body });
    });
  }
  stop(why = "stopped") {
    this.over = new Error(why);
    this.worker.terminate();
    this.asked.forEach((a) => a.fail(this.over));
    this.asked.clear();
  }
}

// ------------------------------------------------------------- playing
const PATIENCE = 20000;     // ms for a few moves, which take a second or so
const LONG = 2500;          // ms after which several helpers hand over the moves they have (in_page.py)
let player = null;          // {key, helper, others} for the game being played; the others share the thinking

// A game begins, or somebody is choosing one (`needs`: from the server, null if its bots
// can't think here), or it is over (null).
export function prepareBots(needs) {
  const key = needs && JSON.stringify(needs);
  if (player?.key === key) return;
  dismiss();
  if (!needs || !able) {
    player?.helper.stop();
    player = null;
    return;
  }
  if (player && !player.helper.over && player.code === needs.code) player.helper.load(needs);
  else {
    player?.helper.stop();
    player = { helper: new Helper(needs) };
  }
  Object.assign(player, { key, code: needs.code, others: [] });
  const { helper } = player, { ready } = helper, still = () => player?.helper === helper && helper.ready === ready;
  // the others come after it, and then find the files in the browser's cache
  ready.then(() => {
    if (still() && helper.shares) while (player.others.length < sharers() - 1) player.others.push(new Helper(needs));
  }, (e) => { if (still()) giveUp(e.message); });
}

// The first helper goes on alone.
function dismiss() {
  player?.others.forEach((h) => h.stop());
  if (player) player.others = [];
}

// How many helpers share a bot's thinking: 1, 2 or 4, as they make four lots of samples in some games.
function sharers() {
  const cores = navigator.hardwareConcurrency || 2;
  return cores < 2 ? 1 : cores < 4 || small() ? 2 : 4;
}

// Can the bots of this game think here from now on?
export const botsReady = () => able && !!player?.helper.loaded;

// The bots' next moves in `table`, for the server, or null: it should think.
export async function playOn(table) {
  if (!botsReady()) return null;
  const { helper, others } = player, raw = JSON.stringify(table);
  try {
    let moves = null;
    if (others.length && others.every((h) => h.loaded)) {
      try {
        moves = await Promise.race([playTogether([helper, ...others], raw), slow(PATIENCE)]);
      } catch (e) {
        if (helper.over || player?.helper !== helper) throw e;
        console.warn("One helper has to do:", e.message);
        dismiss();
      }
    }
    moves ??= JSON.parse(await Promise.race([helper.ask("playOn", { table: raw }), slow(PATIENCE)]));
    return moves.length ? moves : null;
  } catch (e) {
    if (player?.helper === helper) { prepareBots(null); giveUp(e.message); }
    return null;
  }
}

// All of them play the same moves, and before each they tell one another what they found.
async function playTogether(team, table) {
  const until = performance.now() + LONG;
  let said = await Promise.all(team.map((h, worker) => h.ask("play", { table, worker, workers: team.length })));
  for (;;) {
    const all = said.map((x) => JSON.parse(x)), { moves, over } = all[0];
    if (over || (moves.length && performance.now() > until)) return moves;
    const found = JSON.stringify(all.map((x) => x.found));
    said = await Promise.all(team.map((h) => h.ask("found", { found })));
  }
}

// ------------------------------------------------------------- reviews
// How many helpers this device has room for: each takes some 150 MB.
const small = () => matchMedia("(pointer: coarse)").matches || (navigator.deviceMemory || 8) < 4;
const room = () => Math.max(1, Math.min((navigator.hardwareConcurrency || 2) - 1, small() ? 2 : 6));

const slow = (ms) => new Promise((_, fail) => { setTimeout(() => fail(new Error("too slow")), ms); });
const url = (path) => `/api/analysis/${path.split("/").map(encodeURIComponent).join("/")}`;
const read = (key) => { try { return JSON.parse(sessionStorage.getItem(key)); } catch { return null; } };
const keep = (key, value) => { try { sessionStorage.setItem(key, JSON.stringify(value)); } catch { /* full or off */ } };

// This tab is about to have played the game saved as `path`; `claim` proves it to the server:
// {play: id, token} or {room: id, token}.
export const played = (path, claim) => keep(`review.claim.${path}`, claim);

// Works out what the moves of the game at `path` were worth, with `job` from the server.
// `page`: {rows, names} of the replay that is open, if one is; then `onStep({progress, wins,
// annotations, review})` gets what it changes there, as the server would send it.
// `alive()`: false once nobody needs it. Resolves to true if it finished.
export async function review(path, job, { page = null, onStep = () => {}, alive = () => true } = {}) {
  const log = JSON.stringify(job.log), key = `review.${path}`;
  const before = read(key);
  const whole = before?.by === job.by ? before : { by: job.by, wins: {}, moves: {}, done: false };
  const team = [], n = whole.done ? 1 : room();
  const stop = setInterval(() => { if (!alive()) team.forEach((h) => h.stop()); }, 500);
  const show = async (progress) => {
    if (!page) return;
    const got = await team[0].ask("shown", { log, rows: JSON.stringify(page.rows), names: JSON.stringify(page.names), block: JSON.stringify(whole) });
    if (alive()) onStep({ progress, ...JSON.parse(got) });
  };
  try {
    team.push(new Helper(job));
    await Promise.race([team[0].ready, slow(LOADING)]);      // the others then find the files in the browser's cache
    if (!whole.done) {
      while (team.length < n) team.push(new Helper(job));
      // rough win chances may still get better, so only moves count as known
      const known = JSON.stringify({ wins: {}, moves: whole.moves });
      const shares = team.map(() => 0);
      let showing = null, saved = 0;
      const tell = (i) => (part) => {
        const [share, block] = JSON.parse(part);
        shares[i] = share;
        Object.assign(whole.wins, block.wins);
        for (const [step, seats] of Object.entries(block.moves)) whole.moves[step] = { ...whole.moves[step], ...seats };
        if (Date.now() - saved > 2000) { saved = Date.now(); keep(key, whole); }
        showing ??= show(shares.reduce((a, b) => a + b, 0) / n).catch(() => {}).then(() => { showing = null; });
      };
      const part = (h, i) => h.ask("review", { log, worker: i, workers: n, known }, tell(i));
      await Promise.all(team.map(async (h, i) => {
        try {
          await h.ready;
          await part(h, i);
        } catch (e) {
          if (!i || !alive()) throw e;
          h.stop();                      // no room for that many: the first one does its part afterwards
          await part(team[0], i);
        }
      }));
      await showing;
      whole.done = true;
      keep(key, whole);
    }
    if (!whole.sent && await offer(path, whole)) {       // again if it didn't arrive the last time
      whole.sent = true;
      keep(key, whole);
    }
    await show(1);
    return true;
  } catch (e) {
    if (alive()) giveUp(e.message);
    return false;
  } finally {
    clearInterval(stop);
    team.forEach((h) => h.stop());
  }
}

// Give the server the result, for whoever opens the game later. It takes it from its players only.
// True if it has answered, with a yes or a no.
async function offer(path, { wins, moves }) {
  const claim = read(`review.claim.${path}`);
  if (!claim && !(await account).user) return false;
  try {
    const res = await fetch(url(path), { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ block: { wins, moves }, ...claim }) });
    return res.status < 500;
  } catch { return false; /* it is still shown here */ }
}

// Ask how far the analysis is; `job` in the answer means that it is ours to do.
export async function analysis(path) {
  const res = await fetch(`${url(path)}${able ? "?here=1" : ""}`);
  return res.ok ? res.json() : null;
}

// A game this page has just finished: begin now, so that the review is there, or nearly, when
// it is opened (the replay page goes on from what `keep` has).
export async function reviewSoon(path, alive) {
  if (!able) return;
  try {
    const got = await analysis(path);
    if (got?.job && alive()) await review(path, got.job, { alive });
  } catch { /* the replay page asks again */ }
}
