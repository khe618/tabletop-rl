// What happens between two views of Splendor's table, shown with motion.js: `view.happened` has the
// step's events (games/splendor/engine.py), and places are the data-at names in splendor.js.

import { stage } from "./motion.js";

export const SOUNDS = ["gem", "card", "tuck", "score", "round", "turn", "won", "lost"];
const GAP = 120, READ = 900, GOLD = 5, ROW = 4;

// `art`: the pictures, as splendor.js draws them.
export function motion(a, b, was, root, { me, spectator, quick, art }) {
  const s = stage(root, was, "game-splendor", "board");
  const own = (p) => p === me && !spectator, slow = (p) => !own(p) && !quick;
  const pile = (p, c) => (own(p) ? `pile-${c}` : `chip-${p}-${c}`);
  const gems = (cs, from, to, t) => {
    cs.forEach((c, i) => {
      s.fly(art.gem(c), "spl-mv-gem", from(c), to(c), t + i * GAP);
      s.play("gem", t + i * GAP + 440);
    });
    return t + cs.length * GAP;
  };
  // where a card lay: on the table, or in a hand
  const placeOf = (p, card) => {
    const i = a.board.indexOf(card), h = a.players[p].hand.findIndex((x) => x.card === card);
    return i >= 0 ? `card-${i}` : own(p) && h >= 0 ? `hand-${h}` : `seat-${p}`;
  };
  // others' cards are held up to be read
  const move = (html, kind, p, from, to, t) => (slow(p) && kind === "spl-mv-card" ? s.hold(html, kind, from, to, t, READ)
    : s.fly(html, kind, from, to, t, { dur: 600, size: 0.3 }));

  let t = 0, gone = 0;       // when the next thing sets off, and when a card left the table
  for (const e of b.happened) {
    const p = e.p;
    if (e.kind === "take") t = gems(e.gems, (c) => `bank-${c}`, (c) => pile(p, c), t) + 300;
    if (e.kind === "give") t = gems([e.token], (c) => pile(p, c), (c) => `bank-${c}`, t) + 300;
    if (e.kind === "buy") {
      t = gems(e.pay.flatMap((n, c) => Array(n).fill(c)), (c) => pile(p, c), (c) => `bank-${c}`, t);
      s.play("card", t);
      gone = t;
      t = move(art.card(e.card), "spl-mv-card", p, placeOf(p, e.card), pile(p, art.colorOf(e.card)), t);
    }
    if (e.kind === "reserve") {
      const level = a.decks.findIndex((n, i) => n !== b.decks[i]), hand = own(p) ? `hand-${b.players[p].hand.length - 1}` : `seat-${p}`;
      const from = e.seen ? placeOf(p, e.card) : `deck-${level}`;
      s.play("card", t);
      const lands = e.card == null ? move(art.back(level), "spl-mv-back", p, from, hand, t) : move(art.card(e.card), "spl-mv-card", p, from, hand, t);
      if (own(p)) s.land(hand, lands);
      gone = t;
      t = e.gold ? gems([GOLD], (c) => `bank-${c}`, (c) => pile(p, c), lands - 200) + 300 : lands;
    }
    if (e.kind === "noble") {
      s.play("score", t + 100);
      t = s.hold(art.noble(e.noble), "spl-mv-noble", `noble-${a.nobles.indexOf(e.noble)}`, `points-${p}`, t, quick ? 600 : 1300);
    }
    if (e.kind === "last_round") s.play("round", t);
  }
  b.board.forEach((card, i) => {
    if (card == null || card === a.board[i]) return;
    const level = Math.floor(i / ROW), at = gone + (quick ? 200 : 450);
    s.play("tuck", at);
    s.land(`card-${i}`, s.fly(art.back(level), "spl-mv-back", `deck-${level}`, `card-${i}`, at));
  });
  b.players.forEach((q, p) => {
    const more = q.points - a.players[p].points;
    if (more) s.say(`+${more}`, `points-${p}`, Math.max(0, t - 100), "", (p + 0.5) / b.players.length);
  });
  return s.end;
}
