// What happens between two views of Ticket to Ride's table, shown with motion.js: `view.happened` has
// the step's events (games/ticket_to_ride/engine.py), and places are the data-at names in
// ticket_to_ride.js.

import { stage } from "./motion.js";

export const SOUNDS = ["card", "tuck", "shuffle", "train", "score", "yes", "whistle", "turn", "won", "lost"];
const GAP = 110;

// `art`: the pictures, as ticket_to_ride.js draws them.
export function motion(a, b, was, root, { ctx, me, spectator, quick, art }) {
  const s = stage(root, was, "game-ticket_to_ride", "map");
  const own = (p) => p === me && !spectator, LOCO = art.loco;
  const hand = (p, c) => (own(p) && c != null ? (s.now(`hand-${c}`) || was.get(`hand-${c}`) ? `hand-${c}` : "hand") : `seat-${p}`);
  let t = 0;
  for (const e of b.happened) {
    const p = e.p, dur = own(p) || quick ? 480 : 750;
    if (e.kind === "draw") {
      const from = e.open ? `market-${a.market.indexOf(e.card)}` : "deck";
      s.play("card", t);
      s.fly(e.card == null ? art.back("deck") : art.card(e.card), "ttr-mv-card", from, hand(p, e.card), t, { dur, size: own(p) ? 1 : 0.5 });
      if (e.open && !b.happened.some((x) => x.kind === "replaced") && b.market.length === a.market.length) {
        const i = b.market.length - 1;      // the new one lies last
        s.play("tuck", t + 330);
        s.land(`market-${i}`, s.fly(art.back("deck"), "ttr-mv-card", "deck", `market-${i}`, t + 300, { dur: 360 }));
      }
      t += dur;
    }
    if (e.kind === "replaced") {
      s.play("shuffle", t);
      b.market.forEach((_, i) => s.land(`market-${i}`, s.fly(art.back("deck"), "ttr-mv-card", "deck", `market-${i}`, t + 250 + i * 90, { dur: 380 })));
      t += 1000;
    }
    if (e.kind === "tickets") {
      for (let i = 0; i < e.n; i++) {
        s.play("tuck", t + i * 140);
        s.fly(art.back("tickets"), "ttr-mv-card", "tickets", own(p) ? "offer" : `seat-${p}`, t + i * 140, { dur, size: own(p) ? 1 : 0.5 });
      }
      t += 140 * e.n + 300;
    }
    if (e.kind === "keep" && p === b.happened[0].p) { s.play("tuck", t); t += 200; }
    if (e.kind === "build") {
      // the cards go, then the trains come one by one
      const cards = [...Array(e.real).fill(e.color), ...Array(e.locos).fill(LOCO)];
      cards.forEach((c, i) => s.fly(art.card(c), "ttr-mv-card", hand(p, c), "map", t + i * 70, { dur: 420, size: 0.4 }));
      s.play("card", t);
      t += 260 + cards.length * 30;
      const cars = root.querySelectorAll(`[data-route="${e.route}"] [data-car]`);
      cars.forEach((g, i) => {
        const at = t + i * GAP, r = g.querySelector("rect").getBoundingClientRect(), [, turn] = g.getAttribute("transform").match(/rotate\(([-\d.]+)\)/);
        const k = g.getScreenCTM(), size = g.querySelector("rect"), scale = Math.hypot(k.a, k.b);
        const to = { x: r.left + r.width / 2 - s.base.left, y: r.top + r.height / 2 - s.base.top };
        const car = `<i class="ttr-s${p}" style="width:${size.getAttribute("width") * scale}px;height:${size.getAttribute("height") * scale}px;transform:rotate(${turn}deg)"></i>`;
        const lands = s.fly(car, "ttr-mv-car", `seat-${p}`, to, at, { dur: 520 });
        s.land(g, lands);
        s.play("train", lands - 20);
      });
      t += cars.length * GAP + 420;
      s.say(`+${ctx.routes[e.route].points}`, `points-${p}`, t, "", (p + 0.5) / b.players.length);
      if (e.done?.length) { s.play("yes", t + 100); t += 300; }
      s.until(t + 700);
    }
    if (e.kind === "last_call") { s.play("whistle", t); t += 600; }
  }
  return s.end;
}
