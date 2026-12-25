// What happens between two views of Wingspan's table, shown: things fly from where
// they were to where they are, with a sound (wingspan_sound.js).
//
//   changes(a, b)            what differs, as a list (no DOM)
//   places(root)             where everything is, taken before the table is drawn anew
//   motion(a, b, was, on)    plays it over the table drawn for `b`; how long it takes, in ms
//
// The table always holds the settled state: flights are laid over it in a layer of
// their own, and what they bring is hidden only until it lands. Things are found by
// data attributes: data-seat (a player's part of the table), data-key (a bird:
// "seat-habitat:column"), data-fc (a food count), data-die, data-tray, data-row.
// One that isn't on screen (another tab of the narrow layout) is where its tab is.

import { sound } from "./wingspan_sound.js";

const HABITATS = ["forest", "grassland", "wetland"];
const FLY = 520, GAP = 130, SHOWN = 1700;
export const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

// ------------------------------------------------------------------ what changed
const birds = (pl) => new Map(HABITATS.flatMap((h) => pl.board[h].map((x, col) => [x.bird, { ...x, h, col }])));
// Dice of `a` that are not in `b`, by face; null if they were rolled again.
function taken(a, b) {
  const gone = {};
  for (const f of new Set([...Object.keys(a), ...Object.keys(b)])) {
    const n = (a[f] || 0) - (b[f] || 0);
    if (n < 0) return null;
    if (n) gone[f] = n;
  }
  return gone;
}

export function changes(a, b) {
  if (a.setup) return b.setup ? [] : [{ what: "deal" }];
  const out = [];
  const c = b.cause;
  if (c?.bird) out.push({ what: "power", seat: c.owner, at: c.place, bird: c.bird });
  if (c?.kind === "turn" && c.answer) out.push({ what: "row", seat: c.seat, answer: c.answer });
  const dice = taken(a.dice, b.dice);
  if (!dice || c?.answer === "reroll") out.push({ what: "roll" });
  const left = { ...dice };
  // a die that shows two foods can have been either
  const fromDie = (f) => { const face = [f, "invertebrate_or_seed"].find((k) => left[k] && (k === f || ["invertebrate", "seed"].includes(f))); if (face) left[face]--; return face || null; };
  // the cards that left the tray, but not those swept away as it is laid out anew
  const tray = a.tray.flatMap((id, i) => (id && !b.tray.includes(id) ? [i] : []));
  if (c?.answer?.startsWith("tray:")) { const i = Number(c.answer.slice(5)); tray.sort((x, y) => (y === i) - (x === i)); }
  b.players.forEach((y, seat) => {
    const x = a.players[seat], old = birds(x), now = birds(y);
    let spare = (x.hand_n ?? 0) - (y.hand_n ?? 0);      // cards that left the hand
    for (const [bird, z] of now) {
      const o = old.get(bird), at = `${z.h}:${z.col}`;
      if (!o) { out.push({ what: "play", seat, at, bird }); spare--; } else if (o.h !== z.h) out.push({ what: "move", seat, at, bird, from: `${o.h}:${o.col}` });
    }
    for (const [bird, z] of now) {
      const o = old.get(bird) || { eggs: 0, cached: 0, tucked: 0 }, at = `${z.h}:${z.col}`;
      if (z.eggs !== o.eggs) out.push({ what: "eggs", seat, at, bird, n: z.eggs - o.eggs });
      if (z.cached > o.cached) out.push({ what: "cache", seat, at, bird, n: z.cached - o.cached, dice: Object.keys(left).filter((k) => left[k]).slice(0, z.cached - o.cached).map((k) => { left[k]--; return k; }) });
      if (z.tucked > o.tucked) { const n = z.tucked - o.tucked, hand = Math.max(0, Math.min(n, spare)); spare -= hand; out.push({ what: "tuck", seat, at, bird, n, hand }); }
    }
    for (const f of Object.keys(y.food || {})) {
      const n = y.food[f] - (x.food?.[f] ?? 0);
      if (n) out.push({ what: "food", seat, food: f, n, dice: n > 0 ? Array.from({ length: n }, () => fromDie(f)).filter(Boolean) : [] });
    }
    if (spare < 0) {
      const own = y.hand && x.hand ? y.hand.filter((id) => !x.hand.includes(id)) : [];
      out.push({ what: "draw", seat, cards: Array.from({ length: -spare }, (_, i) => {
        const k = own[i] ? tray.findIndex((t) => a.tray[t] === own[i]) : c?.answer === "deck" ? -1 : 0;
        return { from: k >= 0 && k < tray.length ? tray.splice(k, 1)[0] : "deck", bird: own[i] || null };
      }) });
    } else if (spare > 0) out.push({ what: "discard", seat, n: spare });
    if (y.score.total !== x.score.total) out.push({ what: "score", seat, n: y.score.total - x.score.total });
  });
  b.tray.forEach((id, i) => { if (id && !a.tray.includes(id)) out.push({ what: "refill", slot: i }); });
  b.goals.forEach((g, i) => { if (g.over && !a.goals[i].over) out.push({ what: "goal", round: i }); });
  if (b.over && !a.over) out.push({ what: "over" });
  return out;
}

// ------------------------------------------------------------------ where things are
const seatPart = (seat, s) => [`[data-seat="${seat}"] ${s}`];
const spots = {
  bird: (seat, at) => [`[data-key="${seat}-${at}"]`],
  row: (seat, h) => [`[data-seat="${seat}"] [data-row="${h}"]`],
  food: (seat, f) => seatPart(seat, `[data-fc="${f}"]`),
  hand: (seat, bird) => [...(bird ? [`[data-seat="${seat}"] .bcard[data-bird="${bird}"]`] : []), ...seatPart(seat, ".hn")],
  score: (seat) => seatPart(seat, ".hd-s"),
  die: (f) => [`[data-die="${f}"]`, ".dice"],
  tray: (i) => [`[data-tray="${i}"]`],
  deck: () => [".deck"],
};
const tabOf = (kind, seat, on) => (["die", "tray", "deck"].includes(kind) ? "table" : seat !== on.seat ? "opp" : ["food", "hand"].includes(kind) ? "hand" : "mat");

function boxOf(el, base) {
  const r = el?.getBoundingClientRect();
  if (!r?.width) return null;
  // the middle stays on the table: a card scrolled away comes from its edge
  const x = Math.min(Math.max(r.left + r.width / 2 - base.left, 16), base.width - 16);
  const y = Math.min(Math.max(r.top + r.height / 2 - base.top, 16), base.height - 16);
  return { x, y, w: r.width, h: r.height };
}

export function places(root) {
  const base = root.getBoundingClientRect(), all = new Map();
  for (const el of root.querySelectorAll("[data-key],[data-fc],[data-die],[data-tray],[data-tab],.deck,.dice,.hn,.hd-s,[data-seat] .bcard")) all.set(el, boxOf(el, base));
  // the old elements can still be asked what they were once they are off the page
  return { find: (sel) => { for (const s of sel) for (const [el, box] of all) if (box && el.matches(s)) return box; return null; } };
}

// ------------------------------------------------------------------ showing it
function layerOf(root) {
  const c = root.parentElement;
  let l = c.querySelector(":scope > .ws-mv");
  if (!l) { l = document.createElement("div"); l.className = "ws-mv game-wingspan"; l.setAttribute("aria-hidden", "true"); c.appendChild(l); }
  return l;
}
export const clear = (root) => { if (root?.parentElement) layerOf(root).replaceChildren(); };

// `on`: {root, seat, quiet, art: {food, egg, card, back}, call(bird), show: whether a
// played card is held up first}
export function motion(a, b, was, on) {
  const { root, art } = on;
  const base = root.getBoundingClientRect(), layer = layerOf(root), still = calm();
  const play = on.quiet ? () => {} : sound;
  const list = changes(a, b);
  let end = 0;
  const now = (kind, ...k) => { for (const s of spots[kind](...k)) { const el = root.querySelector(s); if (el && el.getBoundingClientRect().width) return el; } return null; };
  const there = (kind, ...k) => boxOf(now(kind, ...k), base) || boxOf(root.querySelector(`[data-tab="${tabOf(kind, k[0], on)}"]`), base);
  const before = (kind, ...k) => was.find(spots[kind](...k)) || there(kind, ...k);
  const until = (el, ms) => { if (!el || still) return; el.style.visibility = "hidden"; setTimeout(() => { el.style.visibility = ""; glow(el); }, ms); };
  const glow = (el) => { if (!el) return; for (const k of ["fresh", "changed"]) if (el.classList.contains(k)) { el.classList.remove(k); void el.offsetWidth; el.classList.add(k); } };
  const mark = (el, cls, ms) => { if (!el) return; el.classList.add(cls); setTimeout(() => el.classList.remove(cls), ms); };

  function put(html, cls, box) {
    const g = document.createElement("div");
    g.className = `mv ${cls}`;
    g.innerHTML = html;
    g.style.left = `${box.x}px`;
    g.style.top = `${box.y}px`;
    g.style.opacity = 0;          // until its flight begins
    layer.appendChild(g);
    return g;
  }
  // from `p` to `q` starting at `t`; without a start it drops in, without an end it falls away
  function fly(html, cls, p, q, t, { grow = 1, dur = FLY } = {}) {
    end = Math.max(end, t + dur);
    if (still || (!p && !q)) return t + dur;
    const from = p || { x: q.x, y: q.y - 46 }, to = q || { x: p.x, y: p.y + 40 };
    const dx = from.x - to.x, dy = from.y - to.y, lift = Math.min(60, Math.hypot(dx, dy) / 5);
    const g = put(html, cls, to);
    g.animate([
      { transform: `translate(-50%, -50%) translate(${dx}px, ${dy}px)`, opacity: p ? 1 : 0 },
      { transform: `translate(-50%, -50%) translate(${dx * 0.4}px, ${dy * 0.4 - lift}px) scale(1.15)`, opacity: 1, offset: 0.55 },
      { transform: `translate(-50%, -50%) scale(${grow})`, opacity: q ? 1 : 0 },
    ], { duration: dur, delay: t, easing: "cubic-bezier(.35,.1,.25,1)", fill: "forwards" }).onfinish = () => g.remove();
    return t + dur;
  }

  const ORDER = { row: 0, power: 1, roll: 2, play: 3, move: 4 };     // what comes first; the rest follow as listed
  list.sort((x, y) => (ORDER[x.what] ?? 9) - (ORDER[y.what] ?? 9));
  let t = 0;            // when the next thing sets off
  for (const e of list) {
    if (e.what === "deal") { [0, 1, 2, 3].forEach((i) => play("card", i * 110)); end = 600; }
    if (e.what === "row") {
      play("row");
      mark(now("row", e.seat, HABITATS[["gain_food", "lay_eggs", "draw_cards"].indexOf(e.answer)]), "mv-used", 1100);
      t = Math.max(t, 250); end = Math.max(end, 700);
    }
    if (e.what === "power" && list.some((x) => !["power", "score"].includes(x.what))) {
      play("power", t);
      mark(now("bird", e.seat, e.at), "mv-power", 1500);
      t += 220;
    }
    if (e.what === "roll") {
      play("dice", t);
      if (!still) mark(root.querySelector(".dice"), "mv-roll", 700);
      t += 450; end = Math.max(end, t + 200);
    }
    if (e.what === "play") {
      const el = now("bird", e.seat, e.at), to = there("bird", e.seat, e.at), p = before("hand", e.seat, e.bird);
      play("card", t);
      if (on.show(e.seat)) {
        // held up for everyone to read, then laid down
        const mid = { x: base.width / 2, y: base.height * 0.42 };
        const g = put(art.card(e.bird), "mv-show", mid);
        const at = "translate(-50%, -50%)", far = (z, s) => (z ? `${at} translate(${z.x - mid.x}px, ${z.y - mid.y}px) scale(${s})` : at);
        const all = SHOWN + FLY;
        if (still) { g.style.opacity = 1; setTimeout(() => g.remove(), all); }
        else {
          g.animate([
            { transform: far(p, 0.2), opacity: 0.4 }, { transform: at, opacity: 1, offset: 0.18, easing: "linear" },
            { transform: at, opacity: 1, offset: SHOWN / all, easing: "ease-in" }, { transform: far(to, 0.25), opacity: 0.5 },
          ], { duration: all, delay: t, easing: "ease-out", fill: "forwards" }).onfinish = () => g.remove();
        }
        play(on.call(e.bird), t + 350);
        t += all;
      } else {
        t = fly(art.pic(e.bird), "mv-bird", p, to, t);
        play(on.call(e.bird), t + 60);
      }
      play("place", t - 40);
      until(el, t - 60);
      end = Math.max(end, t + 300);
    }
    if (e.what === "move") {
      const at = fly(art.pic(e.bird), "mv-bird", was.find(spots.bird(e.seat, e.from)), there("bird", e.seat, e.at), t);
      until(now("bird", e.seat, e.at), at - 60);
      play("place", at - 40);
      t = at;
    }
    if (e.what === "eggs") {
      const el = now("bird", e.seat, e.at), box = there("bird", e.seat, e.at);
      const c = b.cause, from = c?.bird ? there("bird", c.owner, c.place) : boxOf(now("row", e.seat, "grassland"), base);
      const self = c?.bird && c.owner === e.seat && c.place === e.at;
      const drawn = el ? [...el.querySelectorAll(".eggs .yes")] : [];
      for (let i = 0; i < Math.abs(e.n); i++) {
        if (e.n > 0) {
          const at = fly(art.egg, "mv-egg", self ? null : from, box, t);
          until(drawn[drawn.length - e.n + i], at - 40);
          play("egg", at - 40);
        } else { fly(art.egg, "mv-egg", box, null, t); play("eggOff", t); }
        t += GAP;
      }
    }
    if (e.what === "food") {
      const box = there("food", e.seat, e.food);
      for (let i = 0; i < Math.abs(e.n); i++) {
        if (e.n > 0) { const at = fly(art.food(e.food), "mv-food", e.dice[i] ? before("die", e.dice[i]) : null, box, t); play("food", at - 60); }
        else { fly(art.food(e.food), "mv-food", box, null, t); play("spend", t); }
        t += GAP;
      }
    }
    if (e.what === "cache") for (let i = 0; i < e.n; i++) {
      const f = e.dice[i];
      const at = fly(art.food(f === "invertebrate_or_seed" ? "seed" : f || "wild"), "mv-food", f ? before("die", f) : null, there("bird", e.seat, e.at), t);
      play("food", at - 60);
      t += GAP;
    }
    if (e.what === "tuck") for (let i = 0; i < e.n; i++) {
      fly(art.back, "mv-back", i < e.hand ? before("hand", e.seat) : there("deck"), there("bird", e.seat, e.at), t, { grow: 0.5 });
      play("tuck", t + FLY - 160);
      t += GAP;
    }
    if (e.what === "draw") for (const { from, bird } of e.cards) {
      const id = from !== "deck" ? a.tray[from] : null;
      const at = fly(id ? art.pic(id) : art.back, id ? "mv-bird" : "mv-back", from === "deck" ? before("deck") : before("tray", from), there("hand", e.seat, bird), t);
      if (bird) until(now("hand", e.seat, bird), at - 60);
      play("card", t);
      t += GAP;
    }
    if (e.what === "discard") { fly(art.back, "mv-back", before("hand", e.seat), null, t); play("card", t); t += GAP; }
    if (e.what === "score") {
      const box = there("score", e.seat);
      if (box && !still && now("score", e.seat)) {
        const g = put(`${e.n > 0 ? "+" : "−"}${Math.abs(e.n)}`, `mv-pts${e.n < 0 ? " less" : ""}`, box);
        g.animate([{ transform: "translate(-50%, -20%)", opacity: 0 }, { transform: "translate(-50%, 60%)", opacity: 1, offset: 0.2 }, { transform: "translate(-50%, 60%)", opacity: 1, offset: 0.75 }, { transform: "translate(-50%, 110%)", opacity: 0 }],
          { duration: 1300, delay: t + 200, fill: "forwards" }).onfinish = () => g.remove();
      }
    }
    if (e.what === "refill" && now("tray", e.slot)) {
      const at = fly(art.back, "mv-back", there("deck"), there("tray", e.slot), t);
      until(now("tray", e.slot), at - 60);
      play("card", t);
      t += GAP;
    }
    if (e.what === "goal") { if (!list.some((x) => x.what === "over")) play("round", t); }
    if (e.what === "over") {
      const s = b.players.map((x) => x.score.total);
      play(on.seat === null || s[on.seat] === Math.max(...s) ? "won" : "lost", t);
    }
  }
  return end;
}
