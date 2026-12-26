// What happens between two views of Terraforming Mars's table, shown with motion.js: `view.happened`
// has the step's events, [what, seat, card, x, n] (rust/terraforming_mars_core), and places are the
// data-at names in terraforming_mars.js.

import { stage } from "./motion.js";
import { GOOD, picture, tile } from "./terraforming_mars_art.js";

export const SOUNDS = ["card", "tuck", "shuffle", "coin", "gem", "tile", "power", "attack", "score", "round", "turn", "won", "lost"];
const GAP = 110, READ = 1300, CELLS = 61;
const back = "<i></i>", small = (k) => (k == null ? back : picture(k)), kindOf = (k) => (k == null ? "tm-mv-back" : "tm-mv-card");
const hex = (kind) => `<svg viewBox="-50 -58 100 116">${tile(kind)}</svg>`;

// `me`: whose hand lies open; `quick`: for a replay, which goes on by itself. How long it takes, in ms.
export function motion(a, b, was, root, { ctx, me, spectator = false, quick = false }) {
  const s = stage(root, was, "game-terraforming_mars"), own = (p) => p === me && !spectator;
  const hand = (p, k) => (k != null && (was.get(`hand-${k}`) || s.el(`hand-${k}`)) ? `hand-${k}` : `seat-${p}`);
  const held = (k) => `${picture(k)}<b>${ctx.cards[k].name}</b><span>${ctx.cards[k].text}</span>`;
  let t = 0;      // when the next thing sets off
  const everyone = b.happened.some(([what]) => what === "generation");      // then all produce at once
  for (const [what, p, k, x, n] of b.happened) {
    if (what === "play" || what === "corporation") {
      s.play("card", t);
      t = own(p) || quick ? s.fly(small(k), "tm-mv-card", hand(p, k), `play-${p}`, t) : s.hold(held(k), "tm-mv-held", `seat-${p}`, `play-${p}`, t, READ);
    }
    if (what === "buy" || what === "draw") {
      s.play("card", t);
      s.fly(small(k), kindOf(k), what === "buy" ? hand(p, k) : null, k != null && s.el(`hand-${k}`) ? `hand-${k}` : `seat-${p}`, t);
      t += GAP;
    }
    if (what === "sell" || what === "reject") { s.play("tuck", t); s.fly(small(k), kindOf(k), hand(p, k), null, t); t += GAP; }
    if (what === "reveal") { s.play("card", t); t = s.hold(small(k), "tm-mv-card tm-mv-shown", `seat-${p}`, null, t, quick ? 400 : 900); }
    if (what === "use") { s.play("power", t); s.mark(`card-${k}`, "tm-mv-used", t, 700); t += 200; }
    if (what === "get" || what === "lose") {
      const good = `good-${p}-${x}`;
      s.fly(GOOD[x], "tm-mv-good", what === "get" ? null : good, what === "get" ? good : null, t);
      if (!everyone || own(p)) s.play(x ? "gem" : "coin", t + 200);
      t += everyone ? GAP / 3 : GAP;
    }
    if (what === "production" || what === "less") { s.say(`${what === "less" ? "−" : "+"}${n} ${GOOD[x]}`, `good-${p}-${x}`, t, what === "less" ? "less" : ""); s.play("power", t); t += 2 * GAP; }
    if (what === "mark" || what === "unmark") { s.say(`${what === "mark" ? "+" : "−"}${n}`, `card-${k}`, t, what === "mark" ? "" : "less"); s.play("gem", t); t += GAP; }
    if (what === "temperature" || what === "oxygen") { s.mark(`gauge-${what === "oxygen" ? 1 : 0}`, "tm-mv-up", t, 900); s.play("power", t); t += 2 * GAP; }
    if (what === "tile" && x < CELLS) {
      const lands = s.fly(hex(n), "tm-mv-hex", `seat-${p}`, `cell-${x}`, t, { dur: 620 });
      s.land(`cell-${x}`, lands);
      s.play("tile", lands - 60);
      if (n === 0) s.mark("gauge-2", "tm-mv-up", lands, 900);
      t = lands;
    }
    if (what === "milestone" || what === "award") { s.play("score", t); t += 300; }
    if (what === "shuffle") { s.play("shuffle", t); t += 300; }
    if (what === "generation") { s.play("round", t); t += 200; }
  }
  b.seats.forEach((q, p) => {
    const more = q.points - a.seats[p].points;
    if (more) s.say(`${more > 0 ? "+" : "−"}${Math.abs(more)}`, `points-${p}`, Math.max(0, t - 200), more > 0 ? "" : "less", (p + 0.5) / b.seats.length);
  });
  return s.end;
}
