// What happens between two views of Dominion's table, shown with motion.js: `view.happened` has
// the step's events, [what, seat, card, n] (rust/dominion_core), and places are the data-at names in
// dominion.js.

import { ICON, picture } from "./dominion_art.js";
import { stage } from "./motion.js";

export const SOUNDS = ["card", "tuck", "shuffle", "coin", "buy", "trash", "attack", "power", "round", "turn", "won", "lost"];
const GAP = 110, READ = 1500;
const small = (k) => (k == null ? "<i></i>" : picture(k));
const kindOf = (k) => (k == null ? "do-mv-back" : "do-mv-card");

// `me`: whose hand lies open; `held(card)`: a card to read; `quick`: for a replay, which goes on by
// itself. How long it takes, in ms.
export function motion(a, b, was, root, { ctx, me, spectator = false, held, quick = false }) {
  const s = stage(root, was, "game-dominion");
  const mine = (p) => p === me;
  // a player's cards: a seat has no hand that others see
  const lost = {}, got = [];
  const hand = (p, k) => {
    if (!mine(p)) return `seat-${p}`;
    const i = lost[k] = (lost[k] ?? -1) + 1;
    return was.get(`hand-${k}-${i}`) || "hand";
  };
  const deck = (p) => `deck-${p}`, discards = (p) => (s.el(`discard-${p}`) ? `discard-${p}` : `seat-${p}`);
  const each = (n, go, t) => { for (let i = 0; i < n; i++) go(t + i * GAP, i); return t + n * GAP; };
  let t = 0;      // when the next thing sets off
  for (const [what, p, k, n] of b.happened) {
    if (what === "play") {
      const attack = ctx.cards[k].attack;
      s.play("card", t);
      s.play(attack ? "attack" : "power", t + 120);
      if (mine(p) && !spectator || quick) t = s.fly(small(k), "do-mv-card", hand(p, k), "table", t);
      else t = s.hold(held(k), "do-mv-held", `seat-${p}`, "table", t, READ);
    }
    if (what === "pay") t = each(Math.min(n, 5), (at) => { s.fly(ICON.coin, "do-mv-coin", hand(p, k), "table", at); s.play("coin", at + 380); }, t);
    if (["buy", "gain", "fetch", "ontop"].includes(what)) {
      const to = what === "fetch" ? (mine(p) ? "hand" : `seat-${p}`) : what === "ontop" ? deck(p) : discards(p);
      s.play(what === "buy" ? "buy" : "card", t);
      each(n, (at) => s.fly(small(k), "do-mv-card do-mv-got", `supply-${k}`, to, at, { dur: mine(p) || quick ? 560 : 900 }), t);
      t += mine(p) || quick ? 420 : 800;
    }
    if (what === "trash") t = each(n, (at) => { s.fly(small(k), "do-mv-card do-mv-gone", hand(p, k), null, at, { dur: 700 }); s.play("trash", at + 80); }, t) + 200;
    if (what === "discard" || what === "aside") t = each(n, (at) => { s.fly(small(k), kindOf(k), hand(p, k), what === "aside" ? "table" : discards(p), at); s.play("tuck", at); }, t);
    if (what === "topdeck" || what === "recall") t = each(n, (at) => { s.fly(small(k), kindOf(k), what === "recall" ? discards(p) : hand(p, k), deck(p), at); s.play("tuck", at); }, t);
    if (what === "reveal" || what === "moat") {
      const card = what === "moat" ? ctx.cards.findIndex((c) => c.name === "Moat") : k;
      s.play("card", t);
      t = s.hold(small(card), "do-mv-card do-mv-shown", `seat-${p}`, `seat-${p}`, t, quick ? 300 : 700);
    }
    if (what === "cleanup") { s.play("tuck", t); t += 160; }
    if (what === "shuffle") { s.play("shuffle", t); s.mark(deck(p), "do-mv-mix", t, 600); t += 420; }
    if (what === "draw" && mine(p)) t = each(n, (at) => {
      s.play("card", at);
      got.push([k, s.fly(small(k), kindOf(k), deck(p), "hand", at)]);
    }, t);
    if (what === "draw" && !mine(p)) t = each(n, (at) => s.fly(small(null), "do-mv-back", deck(p), `seat-${p}`, at, { dur: 300 }), t) - n * 60;
  }
  // the cards just drawn are the last of their kind in the hand
  const count = {};
  for (const [k, lands] of got.reverse()) {
    const all = root.querySelectorAll(`[data-at^="hand-${k}-"]`), i = count[k] = (count[k] ?? all.length) - 1;
    if (all[i]) s.land(all[i], lands - 40);
  }
  b.seats.forEach((q, p) => {
    const more = q.points - a.seats[p].points;
    if (more) s.say(`${more > 0 ? "+" : "−"}${Math.abs(more)}`, `points-${p}`, Math.max(0, t - 200), more > 0 ? "" : "less");
  });
  if (b.over && !a.over) s.play(spectator || quick || b.winners.includes(me) ? "won" : "lost", s.until(t + 300));
  return s.end;
}
