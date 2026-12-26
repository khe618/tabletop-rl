// Moves things over a table when it changes: from where they were to where they are.
//
//   const was = places(root);          // before the table is drawn anew
//   const s = stage(newRoot, was, "game-x");
//   const lands = s.fly(html, "x-card", "deck", "hand-0", 0);
//   s.land("hand-0", lands);
//   return s.end;                      // ms until everything has come to rest
//
// A place is a data-at name. The table always holds the settled state: what flies is laid
// over it, and what it brings is hidden only until it lands. A place that is off the
// screen counts as the nearest point of the table's edge, one that isn't there as null.

import { sound } from "./sound.js";

const FLY = 480;
export const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
const named = (root) => root.querySelectorAll("[data-at]");
const find = (root, at) => root.querySelector(`[data-at="${at}"]`);

function boxOf(el, base) {
  const r = el?.getBoundingClientRect();
  if (!r?.width && !r?.height) return null;
  const x = r.left + r.width / 2 - base.left, y = r.top + r.height / 2 - base.top;
  const near = { x: Math.min(Math.max(x, 20), base.width - 20), y: Math.min(Math.max(y, 20), base.height - 20) };
  return { ...near, off: Math.abs(near.y - y) > 20 };
}

export function places(root) {
  const base = root.getBoundingClientRect(), all = new Map();
  for (const el of named(root)) if (!all.has(el.dataset.at)) all.set(el.dataset.at, boxOf(el, base));
  return all;
}

// The layer lies beside the table, so that drawing the table anew leaves it alone.
function layerOf(root, cls) {
  let l = root.parentElement.querySelector(":scope > .fly-layer");
  if (!l) { l = document.createElement("div"); l.setAttribute("aria-hidden", "true"); root.parentElement.appendChild(l); }
  l.className = `fly-layer ${cls}`;
  return l;
}
export const clear = (box) => box?.querySelector(":scope > .fly-layer")?.remove();

// `cls` is the class that the game's styles are written for; `middle`, the place over which
// things are held up, if not the whole table.
export function stage(root, was, cls, middle = null) {
  const base = root.getBoundingClientRect(), layer = layerOf(root, cls), still = calm();
  const el = (at) => find(root, at);
  const now = (at) => boxOf(el(at), base);
  const old = (at) => was.get(at) || now(at);
  const put = (html, kind, { x, y }) => {
    const g = document.createElement("div");
    g.className = `fly ${kind}`;
    g.innerHTML = html;
    Object.assign(g.style, { left: `${x}px`, top: `${y}px`, opacity: 0 });      // until its flight begins
    layer.appendChild(g);
    return g;
  };
  const run = (g, frames, more) => { g.animate(frames, { fill: "forwards", ...more }).onfinish = () => g.remove(); };
  const mid = "translate(-50%, -50%)", shift = (a, b, k = 1) => `translate(${(a.x - b.x) * k}px, ${(a.y - b.y) * k}px)`;

  const s = {
    end: 0, base, el, now, old,
    // Something ends no sooner than `t`.
    until(t) { s.end = Math.max(s.end, t); return t; },
    play(name, t = 0) { sound(name, t); },

    // From one place (as it was) to another, setting off at `t`; when it lands. Without a start
    // it drops in, without an end it falls away.
    fly(html, kind, from, to, t, { dur = FLY, size = 1, spread = 0 } = {}) {
      const p = typeof from === "string" ? old(from) : from, q = typeof to === "string" ? now(to) : to;
      s.until(t + dur);
      if (still || (!p && !q)) return t + dur;
      const a = p ? { x: p.x + spread, y: p.y } : { x: q.x, y: q.y - 46 }, b = q || { x: p.x, y: p.y + 40 };
      const lift = Math.min(60, Math.hypot(a.x - b.x, a.y - b.y) / 5);
      run(put(html, kind, b), [
        { transform: `${mid} ${shift(a, b)}`, opacity: p ? 1 : 0 },
        { transform: `${mid} ${shift(a, b, 0.4)} translateY(${-lift}px) scale(1.12)`, opacity: 1, offset: 0.55 },
        { transform: `${mid} scale(${size})`, opacity: q ? 1 : 0 },
      ], { duration: dur, delay: t, easing: "cubic-bezier(.35,.1,.25,1)" });
      return t + dur;
    },

    // Held up for everyone to see for `ms`, on its way from one place to another; when it is there.
    hold(html, kind, from, to, t, ms) {
      const c = (middle && now(middle)) || { x: base.width / 2, y: base.height * 0.42 }, p = old(from), q = now(to), all = ms + FLY;
      s.until(t + all);
      const g = put(html, kind, c), far = (z) => (z ? `${mid} ${shift(z, c)} scale(.2)` : `${mid} scale(.6)`);
      run(g, still ? [{ opacity: 1 }, { opacity: 1 }] : [
        { transform: far(p), opacity: 0.3 }, { transform: mid, opacity: 1, offset: 0.18, easing: "linear" },
        { transform: mid, opacity: 1, offset: ms / all, easing: "ease-in" }, { transform: far(q), opacity: q ? 0.4 : 0 },
      ], { duration: all, delay: t, easing: "ease-out" });
      return t + all;
    },

    // A few words or a number that rise from a place. Those of several places off the screen keep
    // clear of each other: `lane` (0 to 1) is how far across the table they are then.
    say(text, at, t, kind = "", lane = null) {
      let box = now(at);
      if (box?.off && lane !== null) box = { x: base.width * lane, y: box.y };
      s.until(t + 1000);     // it only fades after that
      if (!box) return;
      const up = (y) => `translate(-50%, ${y}%)`;
      run(put(text, `fly-num ${kind}`, box), still ? [{ opacity: 1 }, { opacity: 1 }] : [
        { transform: up(20), opacity: 0 }, { transform: up(-60), opacity: 1, offset: 0.18 },
        { transform: up(-60), opacity: 1, offset: 0.75 }, { transform: up(-110), opacity: 0 }], { duration: 1300, delay: t });
    },

    // What is drawn at a place stays hidden until `t`, then pops in.
    land(at, t) {
      const g = typeof at === "string" ? el(at) : at;
      if (!g || still) return;
      g.style.visibility = "hidden";
      setTimeout(() => {
        g.style.visibility = "";
        // a drawing that is put in its place by a transform has a part that can grow
        (g.querySelector("[data-pop]") || g).animate([{ scale: 1.25 }, { scale: 1 }], { duration: 220, easing: "ease-out" });
      }, t);
    },

    // A class for a while.
    mark(at, kind, t, ms) {
      const g = typeof at === "string" ? el(at) : at;
      if (!g) return;
      setTimeout(() => g.classList.add(kind), t);
      setTimeout(() => g.classList.remove(kind), t + ms);
    },
  };
  return s;
}
