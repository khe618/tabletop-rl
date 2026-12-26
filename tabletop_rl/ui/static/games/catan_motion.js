// What happens between two views of Catan's table, shown with motion.js: `view.happened` has the
// step's events, [what, seat, a, b, n] (rust/catan_core), and places are the data-at names in catan.js.

import { cardIcon, die, icon, robber, seatIcon, strip } from "./catan_art.js";
import { stage } from "./motion.js";

export const SOUNDS = ["dice", "card", "tuck", "spend", "place", "build", "road", "robber", "offer", "yes", "no", "deal", "power", "round", "turn", "won", "lost"];
const GAP = 90, ROLL = 800;

// Where a player's cards of a kind come from, one place for each card.
function sources(a, b, ctx, p, r) {
  const roll = b.happened.find(([what]) => what === "roll"), house = b.happened.find(([what]) => what === "house");
  return ctx.hexes.flatMap((_, h) => {
    if (b.terrain[h] !== r) return [];
    if (house) return ctx.hex_nodes[h].includes(house[2]) ? [`hex-${h}`] : [];
    if (!roll || b.tokens[h] !== roll[4] || b.robber === h) return [];
    return ctx.hex_nodes[h].flatMap((i) => (b.houses[i] === p ? Array(b.cities[i] ? 2 : 1).fill(`hex-${h}`) : []));
  });
}

// A road as it will lie on the island: at its angle and in its size all the way there.
function roadPiece(p, g) {
  const line = g?.querySelector("path"), m = line?.getScreenCTM();
  if (!m) return seatIcon(p, "road");
  const [a, b] = [0, line.getTotalLength()].map((d) => line.getPointAtLength(d).matrixTransform(m));
  const x = (b.x - a.x) / 2, y = (b.y - a.y) / 2, k = Math.hypot(m.a, m.b), r = Math.hypot(x, y) + 10 * k;
  return `<svg class="ct-mv-strip" viewBox="${-r} ${-r} ${2 * r} ${2 * r}" width="${2 * r}" height="${2 * r}">${strip(p, `M${-x} ${-y}L${x} ${y}`, k)}</svg>`;
}

// `quick`: for a replay, which goes on by itself. `seat`: whose place the table is seen from, null for
// a spectator. How long it takes, in ms.
export function motion(a, b, was, root, { ctx, seat, quick = false }) {
  const s = stage(root, was, "game-catan", "map");
  const hand = (p, r) => (s.el(`hand-${p}-${r}`) ? `hand-${p}-${r}` : `hand-${p}`);
  const cards = (list, from, to, t) => {      // [kind or null, ...]: when the last one lands
    list.forEach((r, i) => s.fly(r == null ? cardIcon() : icon(r), "ct-mv-card", from(r, i), to(r), t + i * GAP));
    return list.length ? t + (list.length - 1) * GAP + 480 : t;
  };
  const kinds = (amounts) => amounts.flatMap((n, r) => Array(n).fill(r));
  const banner = (html, p, t, ms) => s.hold(html, "ct-mv-big", `seat-${p}`, `seat-${p}`, t, quick ? 500 : ms);
  const bubble = (html, p, t, kind) => s.say(`${seatIcon(p, "house")}${html}`, `seat-${p}`, t, `ct-mv-says ${kind}`, 0.22 + (0.56 * p) / (b.seats.length - 1));
  let t = 0, last = 0;       // when the next thing sets off, and when the cards of a roll have landed
  for (const [what, p, x, y, n] of b.happened) {
    if (what === "roll") {
      s.play("dice", t);
      s.hold(`${die(x)}${die(y)}`, "ct-mv-dice", null, "dice", t, quick ? 400 : ROLL);
      t += quick ? 400 : ROLL;
      ctx.hexes.forEach((_, h) => { if (b.tokens[h] === n && b.robber !== h) s.mark(`hex-${h}`, "ct-lit", t, 1300); });
    }
    if (what === "gain") {
      const from = sources(a, b, ctx, p, x);
      cards(Array(n).fill(x), (_, i) => from[i] || `bank-${x}`, (r) => hand(p, r), t);
      s.play("card", t + 300);
      t += GAP;
    }
    if (what === "house" || what === "city" || what === "road") {
      const at = `${what === "road" ? "edge" : "node"}-${x}`;
      const lands = s.fly(what === "road" ? roadPiece(p, s.el(at)) : seatIcon(p, what === "city" ? "town" : what), "ct-mv-piece", `seat-${p}`, at, t);
      s.land(at, lands - 40);
      s.play(what === "road" ? "road" : "build", lands - 60);
      t = s.until(lands + 120);
    }
    if (what === "robber") {
      const lands = s.fly(`<svg viewBox="-18 -24 36 42">${robber()}</svg>`, "ct-mv-robber", "robber", "robber", t, { dur: 700 });
      s.land("robber", lands - 40);
      s.play("robber", lands - 120);
      t = s.until(lands + 150);
    }
    if (what === "steal") { s.play("tuck", t); t = cards([x], (r) => (r == null ? `hand-${y}` : hand(y, r)), (r) => (r == null ? `hand-${p}` : hand(p, r)), t); }
    if (what === "monopoly" && n) { s.play("tuck", t); cards(Array(n).fill(x), (r) => hand(y, r), (r) => hand(p, r), t); t += 200; }
    if (what === "discard") { s.play("spend", t); cards(Array(n).fill(x), (r) => hand(p, r), (r) => `bank-${r}`, t); t += GAP; }
    if (what === "bank") {
      s.play("spend", t);
      t = cards(Array(n).fill(x), (r) => hand(p, r), (r) => `bank-${r}`, t);
      s.play("card", t);
      t = cards([y], (r) => `bank-${r}`, (r) => hand(p, r), t);
    }
    if (what === "offer") {
      const pics = (amounts) => amounts.map((k, r) => (k ? `${k}${icon(r)}` : "")).join("");
      s.play("offer", t);
      bubble(`${pics(b.give)}<i>for</i>${pics(b.get)}`, p, t, "");
      t += 500;
    }
    if (what === "yes" || what === "no") { s.play(what, t); bubble(what === "yes" ? "Yes" : "No", p, t, what === "yes" ? "ct-mv-yes" : ""); t += 220; }
    if (what === "deal") {
      s.play("deal", t);
      cards(kinds(b.give), (r) => hand(p, r), (r) => hand(x, r), t);
      t = cards(kinds(b.get), (r) => hand(x, r), (r) => hand(p, r), t);
    }
    if (what === "buy") { s.play("card", t); t = s.fly(cardIcon(), "ct-mv-dev", "deck", `seat-${p}`, t); }
    if (what === "play") { s.play("power", t); t = banner(`${cardIcon()}<b>${ctx.devs[x]}</b>`, p, t, 900); }
    if (what === "longestroad" || what === "largestarmy") {
      s.play("round", t);
      t = banner(`${seatIcon(p, what === "longestroad" ? "road" : "town")}<b>${what === "longestroad" ? "Longest road" : "Largest army"}</b>`, p, t, 1000);
    }
    last = Math.max(last, t);
  }
  b.seats.forEach((q, p) => {
    const more = q.points - a.seats[p].points;
    if (more) s.say(`${more > 0 ? "+" : "−"}${Math.abs(more)}`, `points-${p}`, last, more > 0 ? "" : "less");
  });
  return s.end;
}
