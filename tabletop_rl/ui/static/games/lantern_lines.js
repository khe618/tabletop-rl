// Lantern Lines: the table for replays (render) and play (renderPlay). The views come
// from tabletop_rl/games/lantern_lines/plugin.py; ctx is its static data (map, cargoes,
// contracts, seats). Everything is drawn here as SVG, no image files.
//
// A move is a click on the thing itself: a card, a pile, or a track (then on what to
// pay with). Only moves in view.legal can be clicked. Towns on the seat's open
// contracts are lit.

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const cap = (s) => s[0].toUpperCase() + s.slice(1);
const many = (n, what) => `${n} ${what}${n === 1 ? "" : "s"}`;
const LANTERN = 6;

// A shape for every card, so that no cargo is told by its colour alone (24 x 24, drawn in currentColor).
const ICONS = [
  `<path d="M4 15 7 7l7-3 6 6-1 8-9 3z"/>`,                                                           // coal: a lump
  `<path fill-rule="evenodd" d="M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zm0 3a6 6 0 1 1 0 12 6 6 0 0 1 0-12z"/><circle cx="12" cy="12" r="3"/>`,   // timber: a log's end
  `<path d="M11 22h2V8h-2z"/><path d="M12 1q3 3 0 7-3-4 0-7zM11 13Q5 13 5 7q6 0 6 6zm2 0q6 0 6-6-6 0-6 6zm-2 6q-6 0-6-6 6 0 6 6zm2 0q6 0 6-6-6 0-6 6z"/>`,   // grain: an ear
  `<path d="m12 2 8 10-8 10L4 12z"/>`,                                                                  // ore: a crystal
  `<path d="M3 12h8v8H3zM13 12h8v8h-8zM8 3h8v8H8z"/>`,                                                  // salt: blocks
  `<path d="M7 19a5 5 0 0 1-1-9.9 6 6 0 0 1 11.5-1A5.5 5.5 0 0 1 17 19z"/>`,                    // wool: a fleece
  `<path fill-rule="evenodd" d="M9 2h6v3h2l1 4v9l-2 4H8l-2-4V9l1-4h2zm3 7q-4 5 0 8 4-3 0-8z"/>`,        // lantern
];
const icon = (c, cls = "") => `<svg class="ll-i ${cls}" viewBox="0 0 24 24" aria-hidden="true">${ICONS[c]}</svg>`;

const ui = { box: null, ctx: null, view: null, me: 0, play: false, spectator: false, onAct: null, legal: [], picked: null, keep: new Set(), step: null, opts: {} };

// ------------------------------------------------------------------ the map
const COAST = [[20, 60], [130, 34], [270, 18], [420, 52], [590, 10], [760, 48], [930, 22], [985, 110], [930, 215], [988, 330], [962, 440],
  [890, 540], [850, 655], [720, 672], [560, 664], [440, 580], [330, 660], [200, 672], [130, 600], [62, 520], [14, 400], [66, 270], [10, 160]];

function smooth(pts) {
  const at = (i) => pts[(i + pts.length) % pts.length];
  return `M${at(0)}` + pts.map((_, i) => {
    const [a, b, c, d] = [at(i - 1), at(i), at(i + 1), at(i + 2)];
    const k = (i0, i1, o, s) => [0, 1].map((j) => (o[j] + s * (i1[j] - i0[j]) / 6).toFixed(1));
    return `C${k(a, c, b, 1)} ${k(b, d, c, -1)} ${c}`;
  }).join("") + "Z";
}
const LAND = smooth(COAST);
const HILLS = [[330, 135], [352, 142], [655, 130], [150, 440], [168, 447], [585, 430], [604, 436], [850, 420], [505, 160], [60, 200], [410, 440], [745, 410]];

function trackSvg(ctx, view, i, { open, next }) {
  const t = ctx.tracks[i], a = ctx.towns[t.a], b = ctx.towns[t.b], owner = view.owner[i];
  const dx = b.x - a.x, dy = b.y - a.y, long = Math.hypot(dx, dy), pad = 15, gap = 4;
  const w = (long - 2 * pad - gap * (t.length - 1)) / t.length, h = 13;
  let turn = Math.atan2(dy, dx) * 180 / Math.PI;
  const slots = Array.from({ length: t.length }, (_, k) => {
    const x = pad + k * (w + gap), mid = x + w / 2;
    const mark = owner < 0 && t.cargo != null
      ? `<g transform="translate(${mid.toFixed(1)} 0) rotate(${(-turn).toFixed(1)}) scale(.42) translate(-12 -12)" class="ll-slot-i">${ICONS[t.cargo]}</g>` : "";
    return `<rect x="${x.toFixed(1)}" y="${-h / 2}" width="${w.toFixed(1)}" height="${h}" rx="3"/>${mark}`;
  }).join("");
  const cls = ["ll-track", owner >= 0 ? `ll-s${owner}` : t.cargo == null ? "ll-any" : `ll-c${t.cargo}`,
    owner >= 0 ? "ll-owned" : "", open ? "ll-can" : "", ui.picked === i ? "ll-picked" : "", next ? "ll-next" : "", view.fresh.includes(i) ? "ll-fresh" : ""].join(" ");
  const what = `${a.name} to ${b.name}, ${t.length} ${t.cargo == null ? "of any one cargo" : ctx.cards[t.cargo]}, ${many(t.points, "point")}`
    + (owner >= 0 ? `, built by ${ctx.seats[owner].name}` : "");
  return `<g class="${cls}" transform="translate(${a.x} ${a.y}) rotate(${turn.toFixed(2)})" data-track="${i}"${open ? ` role="button" tabindex="0" aria-label="Build ${esc(what)}"` : ""}>
    <title>${esc(what)}</title><rect class="ll-hit" x="${pad - 3}" y="-19" width="${long - 2 * pad + 6}" height="38"/>
    <rect class="ll-bed" x="${pad - 3}" y="${-h / 2 - 3}" width="${(long - 2 * pad + 6).toFixed(1)}" height="${h + 6}" rx="5"/>${slots}</g>`;
}

function mapSvg(ctx, view, me, canBuild, next) {
  const lit = new Set();
  for (const c of [...(me?.contracts || []).filter((c) => c.left !== 0 && c.left !== null), ...(me?.offer || [])]) {
    lit.add(ctx.contracts[c.id].a); lit.add(ctx.contracts[c.id].b);
  }
  const towns = ctx.towns.map((t, i) => `<g class="ll-town${lit.has(i) ? " ll-lit" : ""}" data-town="${i}" transform="translate(${t.x} ${t.y})">
    <circle class="ll-glow" r="21"/><circle class="ll-dot" r="8.5"/><text y="27">${esc(t.name)}</text></g>`).join("");
  return `<svg viewBox="-14 -6 1022 700" role="group" aria-label="Map of the island">
    <path class="ll-shoal" d="${LAND}"/><path class="ll-land" d="${LAND}"/>
    ${HILLS.map(([x, y]) => `<path class="ll-hill" d="M${x - 13} ${y}q13-22 26 0"/>`).join("")}
    ${ctx.tracks.map((_, i) => trackSvg(ctx, view, i, { open: canBuild.has(i), next: next.has(i) })).join("")}
    ${towns}</svg>`;
}

// ------------------------------------------------------------------ cards and seats
const card = (ctx, c, { n = null, tag = "div", attrs = "", cls = "" } = {}) =>
  `<${tag} class="ll-card ll-c${c} ${cls}" title="${n == null ? "" : `${n} `}${esc(ctx.cards[c])}" ${attrs}>${icon(c)}<span>${esc(cap(ctx.cards[c]))}</span>${n == null ? "" : `<b>${n}</b>`}</${tag}>`;

function contractHtml(ctx, c, { pick = null, on = false } = {}) {
  const k = ctx.contracts[c.id];
  const state = c.left === 0 ? "Joined" : c.left == null ? "Out of reach" : `${many(c.left, "piece")} to go`;
  const inner = `<span class="ll-ct">${esc(ctx.towns[k.a].name)}<i>to</i>${esc(ctx.towns[k.b].name)}</span><span class="ll-cs">${state}</span><b>${k.points}</b>`;
  const cls = `ll-contract${c.left === 0 ? " ll-done" : c.left == null ? " ll-lost" : ""}${on ? " ll-on" : ""}`;
  return pick == null ? `<li class="${cls}" tabindex="0" data-ends="${k.a},${k.b}">${inner}</li>`
    : `<li><button type="button" class="${cls}" aria-pressed="${on}" data-keep="${pick}" data-ends="${k.a},${k.b}">${inner}</button></li>`;
}

function seatHtml(ctx, view, p, meSeat) {
  const pl = view.players[p], acting = view.to_act.includes(p);
  const tag = ui.play ? "div" : "button";
  return `<${tag} class="ll-seat ll-s${p}${acting ? " ll-acting" : ""}${p === meSeat ? " ll-me" : ""}"${ui.play ? "" : ` type="button" data-seat="${p}" title="Look from this seat"`}>
    <span class="ll-name">${esc(ctx.seats[p].name)}</span><span class="ll-pts"><b>${pl.total ?? pl.points}</b> ${pl.total != null ? "in all" : "points"}</span>
    <span class="ll-bar" title="${many(pl.pieces, "track piece")} left"><i style="width:${(100 * pl.pieces / ctx.pieces).toFixed(1)}%"></i></span>
    <span class="ll-facts">${many(pl.pieces, "piece")} left, ${many(pl.cards, "card")}, ${many(pl.contract_count, "contract")}, network of ${pl.network}</span>
    <span class="ll-recent">${pl.recent.length ? esc(cap(pl.recent.join(", then "))) : ""}</span>
  </${tag}>`;
}

// ------------------------------------------------------------------ what to do now
function promptHtml(ctx, view, legal, me) {
  const names = view.to_act.map((p) => ctx.seats[p].name);
  const last = view.last_turns ? `<em>Last call: ${many(view.last_turns, "turn")} left in the game.</em> ` : "";
  if (view.phase === "over") return "The game is over.";
  if (!legal.length) {
    const who = (ui.opts.waiting || view.to_act).filter((p) => p !== ui.opts.seat).map((p) => ctx.seats[p].name);
    return `${last}${ui.play ? `Waiting for ${esc((who.length ? who : names).join(" and "))}.` : esc(view.title.split(" · ").pop())}`;
  }
  if (ui.picked != null) {
    const t = ctx.tracks[ui.picked];
    const pays = legal.filter((m) => m.kind === "build" && m.track === ui.picked);
    return `<span>Build ${esc(ctx.towns[t.a].name)} to ${esc(ctx.towns[t.b].name)} for ${many(t.points, "point")}. Pay with</span>
      ${pays.map((m) => `<button type="button" class="ll-pay ll-c${m.cargo}" data-act="${m.index}">${icon(m.cargo)}${m.real} ${esc(ctx.cards[m.cargo])}${m.lanterns ? ` + ${icon(LANTERN)}${many(m.lanterns, "lantern")}` : ""}</button>`).join("")}
      <button type="button" class="ll-quiet" data-cancel>Cancel</button>`;
  }
  if (view.phase === "setup" || view.phase === "choose") {
    const mask = [...ui.keep].reduce((a, i) => a | 1 << i, 0);
    const move = legal.find((m) => m.mask === mask), least = view.phase === "setup" ? 2 : 1;
    return `${last}<span>Choose at least ${least === 2 ? "two contracts" : "one contract"} to keep. Joining both towns earns the points; failing costs as many.</span>
      <button type="button" class="ll-go" ${move ? `data-act="${move.index}"` : "disabled"}>Keep ${ui.keep.size ? many(ui.keep.size, "contract") : "contracts"}</button>`;
  }
  if (view.phase === "second") return `${last}Take your second card.`;
  if (legal[0].kind === "pass") return `${last}<span>There is nothing you can do this turn.</span> <button type="button" class="ll-go" data-act="${legal[0].index}">Pass</button>`;
  const builds = new Set(legal.filter((m) => m.kind === "build").map((m) => m.track)).size;
  return `${last}Your turn: take two cards, look at new contracts${builds ? `, or build one of the ${many(builds, "outlined track")}` : ""}.`;
}

function draw() {
  const { box, ctx, view, opts } = ui;
  const meSeat = ui.spectator ? null : ui.me;
  const me = meSeat == null ? null : view.players[meSeat];
  const legal = ui.legal;
  const by = (kind) => legal.find((m) => m.kind === kind);
  const canBuild = new Set(legal.filter((m) => m.kind === "build").map((m) => m.track));
  const demo = opts.demo, nexts = !ui.play && (!demo || demo.reveal) ? Object.entries(view.next || {}).filter(([p]) => !demo || +p === meSeat).map(([, m]) => m) : [];
  const nextTracks = new Set(nexts.filter((m) => m.kind === "build").map((m) => m.track));
  const nextKeep = view.next?.[meSeat]?.kind === "keep" && nexts.length ? view.next[meSeat].mask : 0;
  const nextIs = (kind, c) => nexts.some((m) => m.kind === kind && (c == null || m.card === c));
  const choosing = me?.offer?.length > 0;

  let marked = false;         // of equal cards only the first is marked as the one taken
  const market = view.market.map((c) => {
    const m = legal.find((x) => x.kind === "open" && x.card === c);
    const next = !marked && nextIs("open", c);
    marked ||= next;
    const cls = next ? "ll-next" : "";
    return m ? card(ctx, c, { tag: "button", cls, attrs: `type="button" data-act="${m.index}" aria-label="Take ${esc(ctx.cards[c])}"` }) : card(ctx, c, { cls });
  }).join("");
  const pile = (kind, label, n) => {
    const m = by(kind), tag = m ? "button" : "div";
    return `<${tag} class="ll-pile ll-p-${kind}${nextIs(kind) ? " ll-next" : ""}"${m ? ` type="button" data-act="${m.index}"` : ""}><span>${label}</span><b>${n}</b></${tag}>`;
  };
  const hand = me?.hand ? me.hand.map((n, c) => (n ? card(ctx, c, { n }) : "")).join("") || `<p class="ll-none">No cards</p>` : "";
  const contracts = me?.contracts?.length ? `<ul>${me.contracts.map((c) => contractHtml(ctx, c)).join("")}</ul>` : `<p class="ll-none">None yet</p>`;
  const offer = choosing ? `<section class="ll-offer" aria-label="Contracts to choose from"><h3>Contracts on offer</h3><ul>${me.offer.map((c, i) =>
    contractHtml(ctx, c, { pick: legal.length ? i : null, on: legal.length ? ui.keep.has(i) : !!(nextKeep >> i & 1) })).join("")}</ul></section>` : "";

  const root = document.createElement("div");
  root.className = `game-lantern_lines ll${ui.spectator ? " ll-watching" : ""}${demo ? " ll-demo" : ""}`;
  root.innerHTML = `<div class="ll-grid">
    <div class="ll-map">${mapSvg(ctx, view, me, canBuild, nextTracks)}</div>
    <div class="ll-prompt${legal.length ? " ll-yours" : ""}" aria-live="polite">${promptHtml(ctx, view, legal, me)}</div>
    <div class="ll-seats">${view.players.map((_, p) => seatHtml(ctx, view, p, meSeat)).join("")}</div>
    <section class="ll-table" aria-label="Cards on the table"><h3>On the table</h3><div class="ll-row">${market}${pile("deck", "Deck", view.deck)}${pile("contracts", "Contracts", view.contract_deck)}</div></section>
    ${me ? `<section class="ll-hand"><h3>${ui.play ? "Your cards" : `Cards: ${esc(ctx.seats[meSeat].name)}`}</h3><div class="ll-row">${hand}</div></section>
    ${offer || `<section class="ll-contracts"><h3>${ui.play ? "Your contracts" : "Contracts"}</h3>${contracts}</section>`}` : ""}
  </div>`;
  const old = box.querySelector(":scope > .game-lantern_lines");
  const scroll = old?.scrollTop || 0;
  if (old) old.replaceWith(root); else box.replaceChildren(root);
  root.scrollTop = scroll;
  root.addEventListener("click", click);
  root.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && ui.picked != null) { ui.picked = null; draw(); }
    const track = e.target.closest?.("[data-track][role=button]");
    if (track && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); pick(+track.dataset.track); }
  });
  for (const [on, off] of [["pointerover", "pointerout"], ["focusin", "focusout"]]) {
    root.addEventListener(on, (e) => point(root, e.target.closest?.("[data-ends]")));
    root.addEventListener(off, () => point(root, null));
  }
}

// A contract under the pointer shows its two towns.
function point(root, el) {
  const ends = el ? el.dataset.ends.split(",") : [];
  root.querySelectorAll("[data-town]").forEach((t) => t.classList.toggle("ll-point", ends.includes(t.dataset.town)));
}

function pick(track) {
  ui.picked = track;
  draw();
  ui.box.querySelector(".ll-prompt [data-act]")?.focus();
}

function click(e) {
  const el = e.target.closest("[data-act], [data-keep], [data-cancel], [data-seat], [data-track][role=button]");
  if (!el) return;
  if (el.dataset.act != null) {
    const act = ui.onAct;
    ui.onAct = null;                    // one move at a time; the next view brings it back
    act?.(+el.dataset.act);
  } else if (el.dataset.keep != null) {
    const i = +el.dataset.keep;
    if (!ui.keep.delete(i)) ui.keep.add(i);
    draw();
    ui.box.querySelector(`[data-keep="${i}"]`)?.focus();
  } else if (el.dataset.cancel != null) { ui.picked = null; draw(); }
  else if (el.dataset.seat != null) { ui.me = +el.dataset.seat; draw(); }
  else pick(+el.dataset.track);
}

function show(box, view, ctx, state) {
  if (ui.ctx !== ctx || ui.step !== view.step || ui.play !== state.play || state.me !== ui.me) { ui.picked = null; ui.keep = new Set(); }
  Object.assign(ui, { box, view, ctx, step: view.step }, state);
  draw();
}

// opts: {seat, odds, final} from the replay viewer, {demo: {odds, reveal}} from the home page.
export function render(box, view, ctx, opts = {}) {
  show(box, view, ctx, { play: false, spectator: false, me: opts.demo ? 0 : opts.seat ?? (ui.ctx === ctx ? ui.me : 0), legal: [], onAct: null, opts });
}

// seat null: a spectator, who sees the table and nobody's cards.
export function renderPlay(box, view, ctx, opts = {}) {
  const spectator = opts.seat == null;
  show(box, view, ctx, { play: true, spectator, me: spectator ? 0 : opts.seat, legal: opts.locked || spectator ? [] : view.legal || [], onAct: opts.onAct, opts });
}
