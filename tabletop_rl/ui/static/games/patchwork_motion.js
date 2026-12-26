// What happens between two views of Patchwork's table, shown with motion.js: `view.happened` has the
// step's events (rust/patchwork_core), and places are the data-at names in patchwork.js.

import { stage } from "./motion.js";

export const SOUNDS = ["button", "cloth", "card", "meeple", "score", "power", "round", "turn", "won", "lost"];
const GAP = 80;

// `art`: the pictures, as patchwork.js draws them.
export function motion(a, b, was, root, { ctx, me, spectator, quick, art }) {
  const s = stage(root, was, "game-patchwork", null);
  const own = (p) => p === me && !spectator;
  const buttons = (n, from, to, t) => {
    const k = Math.min(n, 8);
    for (let i = 0; i < k; i++) {
      s.fly(art.button, "pw-mv-button", from, to, t + i * GAP);
      if (i % 2 === 0) s.play("button", t + i * GAP + 440);
    }
    return t + k * GAP;
  };
  // the time token goes along the board
  const walk = (p, t) => {
    const from = was.get(`man-${p}`), to = s.now(`man-${p}`);
    if (!from || !to || a.players[p].time === b.players[p].time) return t;
    const dur = 420 + Math.min(500, 60 * (b.players[p].time - a.players[p].time));
    const lands = s.fly(art.man(p), "pw-mv-man", from, to, t, { dur });
    s.land(`man-${p}`, lands);
    s.play("meeple", lands - 30);
    return lands + 100;
  };
  let t = 0;
  const walked = new Set(), step = (p) => { if (!walked.has(p)) { walked.add(p); t = walk(p, t); } };
  for (const e of b.happened) {
    const p = e.p;
    if (e.kind === "advance") { step(p); t = buttons(e.spaces, `man-${p}`, `buttons-${p}`, t) + 200; }
    if (e.kind === "buy") {
      const { cost } = ctx.pieces[e.patch];
      s.play("card", t);
      // your own is on your quilt already
      if (!own(p)) s.hold(art.patch(e.patch), "pw-mv-patch", `slot-${e.slot}`, `quilt-${p}`, t, quick ? 300 : 900);
      buttons(cost, `buttons-${p}`, `slot-${e.slot}`, t + 100);
      t += own(p) ? 300 : quick ? 700 : 1300;
    }
    if (e.kind === "place") {
      const i = b.players[p].sewn.length - 1, at = `patch-${p}-${i}`, el = s.el(at);
      let lands = t;
      if (!own(p) && el) {
        const px = s.el(`quilt-${p}`).getBoundingClientRect().width / ctx.side;
        lands = s.fly(art.sewn(e.piece, e.cells, px), "pw-mv-patch", "prompt", at, t, { dur: 650 });
      }
      s.land(at, lands + 1);
      s.play("cloth", lands);
      t = lands + 350;
    }
    if (e.kind === "income" && e.buttons) { step(p); t = buttons(e.buttons, `man-${p}`, `buttons-${p}`, t) + 250; }
    if (e.kind === "leather") {
      step(p);
      s.play("power", t);
      const at = a.leathers.find((h) => !b.leathers.includes(h));
      t = s.fly(art.leather, "pw-mv-leather", `leather-${at}`, e.lost ? null : own(p) ? "prompt" : `quilt-${p}`, t, { dur: 700 });
    }
    if (e.kind === "square") {
      s.play("score", t);
      s.say(`+${ctx.square[1]}`, `quilt-${p}`, t, "", (p + 0.5) / 2);
      t += 800;
    }
    if (e.kind === "end") { step(p); s.play("round", t); t += 200; }
  }
  b.players.forEach((_, p) => step(p));
  return s.end;
}
