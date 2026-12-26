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

import { clear } from "./motion.js";
import { hush } from "./sound.js";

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
