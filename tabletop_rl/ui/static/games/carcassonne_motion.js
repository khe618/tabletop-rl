// What happens between two views of Carcassonne's table, shown with motion.js: `view.happened` has the
// step's events (rust/carcassonne_core/src/view.rs), and places are the data-at names in carcassonne.js.

import { stage } from "./motion.js";

export const SOUNDS = ["lay", "meeple", "score", "tuck", "turn", "won", "lost"];

// `art`: the pictures, as carcassonne.js draws them.
export function motion(a, b, was, root, { me, spectator, quick, art }) {
  const s = stage(root, was, "game-carcassonne", "land"), n = b.players.length;
  const slow = (p) => !quick && (spectator || p !== me), lane = (p) => (p + 0.5) / n;
  const size = 100 * root.querySelector(".cc-map").getScreenCTM().a;      // a tile's side on the screen
  const man = (p) => `<div style="width:${Math.max(16, size * 0.3)}px">${art.meeple(p)}</div>`;
  let t = 0;
  for (const e of b.happened) {
    const p = e.seat;
    if (e.what === "aside") { s.play("tuck", t); s.fly(art.tile(a.now ?? 0, 0), "cc-mv-tile cc-mv-aside", "now", null, t); t += 500; }
    if (e.what === "laid") {
      const [, , kind, turn] = b.tiles[e.tile];
      // your own lay there already, to be turned
      const lands = !slow(p) && !quick ? t + 1
        : s.fly(`<div style="width:${size}px">${art.tile(kind, turn)}</div>`, "cc-mv-tile", "now", `tile-${e.tile}`, t, { dur: quick ? 420 : 800 });
      s.land(`tile-${e.tile}`, lands);
      s.play("lay", Math.max(t, lands - 60));
      t = lands + 150;
    }
    if (e.what === "settled") {
      const i = b.meeples.findIndex(([q, tile]) => q === p && tile === e.tile), to = i >= 0 ? `meeple-${i}` : `tile-${e.tile}`;
      const lands = s.fly(man(p), "cc-mv-man", `hand-${p}`, to, t, { dur: slow(p) ? 700 : 460 });
      if (i >= 0) s.land(to, lands);
      s.play("meeple", lands - 20);
      t = lands + 200;
    }
    if (e.what === "scored" && (e.points || !e.end)) {
      // all of the city, road or monastery lights up, and its meeples go home
      const held = a.held.find((h) => h.parts.some(([tile, part]) => tile === e.tile && part === e.part));
      const tiles = new Set([e.tile, ...(held?.parts || []).map(([tile]) => tile), ...(e.end ? [] : [b.tiles.length - 1])]);
      const ms = quick ? 700 : e.end ? 800 : 1100;
      if (e.kind !== "field") tiles.forEach((i) => s.mark(`tile-${i}`, "cc-shine", t, ms));
      s.play("score", t);
      s.say(`+${e.points}`, `tile-${e.tile}`, t, "", lane(p));
      if (!e.end) a.meeples.forEach(([q, tile, part], i) => {
        if (q !== p || !held?.parts.some(([x, y]) => x === tile && y === part)) return;
        s.fly(man(p), "cc-mv-man", `meeple-${i}`, `hand-${p}`, t + ms - 300, { size: 0.6 });
        s.play("tuck", t + ms - 100);
      });
      t += e.end ? 450 : ms + 200;
    }
  }
  return s.end;
}
