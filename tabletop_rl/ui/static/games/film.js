// Shows a turn move by move. The server answers a move with everything up to the player's
// next question, so the bots' turns arrive at once; `steps` has the views in between (see
// play_past_view in ui/plugins.py). They are shown one at a time before the table is the
// player's again. The player's own moves don't hold anything up.
//
//   const f = makeFilm({ cls, draw, news, read });      cls: the class of the table's root
//   draw(box, view, ctx, opts, from, told)   draws the table; with `from`, the view before, it shows
//                        what changed and returns how long that takes in ms. While the film runs, `told` is
//                        true and nobody can move; at its end the last view is drawn once more, without
//                        `from`, for the player to go on
//   news(view)           whether its step is worth showing
//   read(view, opts)     the least time to give it, in ms; 0 for the player's own move
//   f.play(box, view, ctx, opts)   from renderPlay
//   f.idle()             for whenIdle: a promise for the end, or null
//   f.stop(), f.skip()   drop it; go straight to its end

// makeTable, below, puts a whole renderer together with it.

import { clear, places } from "./motion.js";
import { hush, sound } from "./sound.js";

const LONGEST = 40;      // views: after a long absence only the latest

export function makeFilm({ cls, draw, news, read }) {
  let goal = null;       // what play was last given: the table when it is over
  let left = [], last = null, timer = 0, over = null, done = null, rest = 0;

  const show = (view, from, told) => {
    const { box, ctx, opts } = goal || last;
    clear(box);
    last = { box, ctx, opts, view };
    const took = draw(box, view, ctx, told ? { ...opts, onAct: null, locked: true } : opts, from, told) || 0;
    rest = performance.now() + took;
    return took;
  };
  // the page may show something else by now
  const here = () => last?.box.isConnected && !!last.box.querySelector(`:scope > .${cls}`);

  function stop() {
    clearTimeout(timer);
    goal = null;
    left = [];
    done?.();
    done = null;
  }
  function finish() {
    if (here()) show(goal.view, null, false);
    stop();
  }
  function next() {
    clearTimeout(timer);
    if (!here()) { stop(); return; }
    if (!left.length) { finish(); return; }
    const view = left.shift(), took = show(view, last.view, true), least = read(view, goal.opts);
    timer = setTimeout(next, Math.max(took, least));
  }

  return {
    stop,
    skip() { if (goal) { hush(); clear(goal.box); finish(); } },
    idle() {
      if (goal) return over;
      const ms = here() ? rest - performance.now() : 0;
      return ms > 0 ? new Promise((r) => { setTimeout(r, ms); }) : null;
    },
    play(box, view, ctx, opts) {
      const same = here() && last.box === box && last.ctx === ctx && (last.opts.seat ?? null) === (opts.seat ?? null);
      const steps = [...(opts.steps || []), view];
      if (goal && same && view.step >= goal.view.step) {
        left.push(...steps.filter((v) => v.step > goal.view.step && news(v)));
        goal = { box, view, ctx, opts };
        return;
      }
      stop();
      // from the table that is on the screen, or (the device was passed on) the first of the steps
      const from = same && last.view.step <= view.step ? last.view : same ? null : steps.length > 1 ? steps[0] : null;
      const fresh = from ? steps.filter((v) => v.step > from.step && news(v)).slice(-LONGEST) : [];
      goal = { box, view, ctx, opts };
      if (!fresh.length || (fresh.length === 1 && fresh[0] === view && !read(view, opts))) {
        // nothing, or just the player's own move: they can go on at once
        show(view, fresh.length ? from : null, false);
        goal = null;
        return;
      }
      over = new Promise((r) => { done = r; });
      left = fresh;
      if (!same) show(from, null, true);
      next();
    },
  };
}

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
// What the step did in words, for the table's prompt while the film runs, and the button that ends it.
export function tellHtml({ events }, ctx, cls = "") {
  const words = events.map((e) => e.replace(/^P(\d)\b/, (_, p) => ctx.seats[p - 1].name).replace(/^You is /, "You are ")).join(". ");
  return `<span>${esc(words)}.</span><button type="button" class="${cls}" data-skip>Skip ahead</button>`;
}

// The render, renderPlay and whenIdle of a renderer whose views say in `happened` what their last
// step did. In a replay a step forward is animated; only autoplay waits for it.
//
//   cls                  the class of the table's root
//   show(box, view, ctx, {play, told, spectator, me, legal, onAct, opts})   draws the table (`told`: as
//                        in makeFilm); it can have a button with data-skip
//   motion(from, view, was, root, {ctx, me, spectator, quick})   shows what changed (motion.js) and
//                        returns how long that takes in ms; `quick`: in a replay
//   winners(view)        the seats that won, null while the game goes on
//   own(event, seat)     whether a step that begins with this event was the seat's own move
//   news(view), read(view)   as in makeFilm
//   home(ctx)            the seat a replay is seen from if nobody chose one
export const readTime = (view) => Math.min(2600, 700 + 11 * view.events.join(" ").length);
export function makeTable({ cls, show, motion, winners, own = (e, seat) => e.p === seat, news = (v) => v.events.length > 0, read = readTime, home = () => 0 }) {
  const tableOf = (box) => box.querySelector(`:scope > .${cls}`), heard = new WeakSet();
  let shown = null;      // {box, view, ctx}: the last table of a replay
  let waited = false, until = 0;     // until: when the replay's last step has been shown
  const change = (from, view, was, box, o) => {
    if (!from) return 0;
    const took = motion(from, view, was, tableOf(box), o), won = winners(view);
    if (!won || winners(from)) return took;
    sound(o.spectator || o.quick || won.includes(o.me) ? "won" : "lost", took + 200);
    return took + 200;
  };
  const film = makeFilm({
    cls, news,
    read: (view, opts) => (opts.seat != null && view.happened.length && own(view.happened[0], opts.seat) ? 0 : read(view)),
    draw(box, view, ctx, opts, from, told) {
      const spectator = opts.seat == null, me = opts.seat ?? 0, was = from && places(tableOf(box));
      const legal = opts.locked || spectator ? [] : view.legal || [];
      show(box, view, ctx, { play: true, told, spectator, me, legal, onAct: opts.onAct, opts });
      if (!heard.has(box)) {
        heard.add(box);
        box.addEventListener("click", (e) => { if (e.target.closest("[data-skip]")) film.skip(); });
      }
      if (waited && !told && legal.length) sound("turn");
      waited = told;
      return change(from, view, was, box, { ctx, me, spectator, quick: false });
    },
  });
  return {
    // opts: {seat, odds, final} from the replay viewer, {demo: {odds, reveal}} from the home page.
    render(box, view, ctx, opts = {}) {
      film.stop();
      const me = opts.demo ? 0 : opts.seat ?? home(ctx);
      const from = !opts.demo && shown?.box === box && shown.ctx === ctx && view.step === shown.view.step + 1 && tableOf(box) ? shown.view : null;
      const was = from && places(tableOf(box));
      clear(box);
      show(box, view, ctx, { play: false, told: false, spectator: false, me, legal: [], onAct: null, opts });
      shown = { box, view, ctx };
      until = performance.now() + change(from, view, was, box, { ctx, me, spectator: false, quick: true });
    },
    // seat null: a spectator, who sees the table and nobody's secrets.
    renderPlay(box, view, ctx, opts = {}) {
      shown = null;
      until = 0;
      film.play(box, view, ctx, opts);
    },
    whenIdle() {
      const ms = until - performance.now();
      return ms > 0 ? new Promise((r) => { setTimeout(r, ms); }) : film.idle();
    },
  };
}
