// What happens between two views of Azul's table, shown with motion.js: `view.happened` has the step's
// events (rust/azul_core/src/python.rs), and places are the data-at names in azul.js.

import { stage } from "./motion.js";

export const SOUNDS = ["tile", "bag", "score", "no", "round", "turn", "won", "lost"];
const GAP = 90, FLOOR = 5, SIDE = 5;
const range = (n) => [...Array(n).keys()];

// `art`: the pictures, as azul.js draws them.
export function motion(a, b, was, root, { ctx, me, spectator, quick, art }) {
  const s = stage(root, was, "game-azul", "offer");
  const slow = (p) => !quick && (spectator || p !== me);
  // a tile is as large as where it lands
  const fly = (html, from, to, t, more) => {
    const lands = s.fly(`<div style="--t:${s.el(to)?.getBoundingClientRect().width || 30}px">${html}</div>`, "az-mv", from, to, t, more);
    s.play("tile", lands - 30);
    return lands;
  };
  let t = 0;
  for (const e of b.happened) {
    const p = e.p;
    if (e.kind === "take") {
      const from = `src-${e.source}-${e.color}`, dur = slow(p) ? 700 : 480, q = a.players[p];
      const have = e.line === FLOOR ? 0 : q.lines[e.line][1], ended = b.happened.length > 1;
      let down = q.floor.length;
      const go = (html, place, i, start) => { const lands = fly(html, start, place, t + i * GAP, { dur }); if (!ended) s.land(place, lands); };
      let i = 0;
      if (e.marker) go(art.first(), `floor-${p}-${down++}`, i++, "first");
      range(e.n - e.fallen).forEach((k) => go(art.tile(e.color), `line-${p}-${e.line}-${have + k}`, i++, from));
      range(e.fallen).forEach(() => go(art.tile(e.color), `floor-${p}-${Math.min(down++, ctx.floor.length - 1)}`, i++, from));
      // the others slide to the center
      if (e.source) a.factories[e.source - 1].forEach((n, c) => {
        if (!n || c === e.color) return;
        range(n).forEach(() => fly(art.tile(c), `src-${e.source}-${c}`, ended ? "center" : `src-0-${c}`, t + 120, { dur }));
        if (!ended && !a.center[c]) s.land(`src-0-${c}`, t + 120 + dur);
      });
      t += i * GAP + dur;
      if (ended) t += 250;
    }
    if (e.kind === "place") {
      const to = `wall-${p}-${e.row}-${(e.row + e.color) % SIDE}`;
      const lands = fly(art.tile(e.color), `line-${p}-${e.row}-0`, to, t, { dur: 420 });
      s.land(to, lands);
      s.say(`+${e.points}`, to, lands, "", (p + 0.5) / b.players.length);
      t += quick ? 160 : 300;
    }
    if (e.kind === "floor" && e.lost) { s.play("no", t + 200); s.say(`−${e.lost}`, `floor-${p}-0`, t + 200, "less", (p + 0.5) / b.players.length); t += 400; }
    if (e.kind === "bonus") {
      const more = e.rows * ctx.bonus.row + e.columns * ctx.bonus.column + e.colors * ctx.bonus.color;
      if (more) { s.play("score", t + 300); s.say(`+${more}`, `score-${p}`, t + 300, "", (p + 0.5) / b.players.length); t += 700; }
    }
    if (e.kind === "deal") {
      t += 350;
      s.play("round", t);
      s.play("bag", t + 150);
      b.factories.forEach((_, i) => s.el(`factory-${i + 1}`).querySelectorAll(".az-tile").forEach((g, k) => s.land(g, t + 250 + i * 70 + k * 30)));
      t += 250 + b.factories.length * 70;
      s.until(t + 250);
    }
  }
  return s.end;
}
