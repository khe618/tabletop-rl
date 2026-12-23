// Figures of "What a self-taught bot says about three-player 7 Wonders".
// The numbers come from scripts/wonders_study.py figures.

import { esc } from "../common.js";
import { bars, columns, DOWN, figure, MUTED, signed, tips, UP } from "./figures.js";

const CARD = { brown: "#8a5a2b", grey: "#8a9096", blue: "#3279bd", yellow: "#d9a21b", red: "#c0392f", green: "#23854a", purple: "#8a5bb5" };
const d = await (await fetch("/static/blog/seven-wonders.json")).json();
const says = Object.fromEntries(d.map.cards.map((c) => [c.name, c.say]));
const pct = (v) => `${Math.round(v)}%`;

// ------------------------------------------------------------------ the quiz
const NOTES = [
  "It makes wood or stone, whichever you need that turn, and neighbours pay you to use it.",
  "This Babylon wants science, and six of the twelve science cards need papyrus. Press makes it.",
  "Clay Pit and Timber Yard are both strong. Which one is better depends on the wonder.",
  "The bot starts on science at once. Babylon is built for it, and the neighbour with Halikarnassos often wants it too.",
  "The bot gets this one wrong. It is 92% sure of Scriptorium, which does less than half as well as Timber Yard.",
];
figure("quiz", (box) => {
  let at = 0, lost = 0;
  const draw = (mine = -1) => {
    const q = d.quiz[at], done = mine >= 0, [me, left, right] = q.boards.map((b) => d.boards[b]);
    const top = Math.max(...q.cards.map((c) => c.won[0])), likes = Math.max(...q.cards.map((c) => c.odds));
    const best = q.cards.find((c) => c.won[0] === top);
    if (done) lost += top - q.cards[mine].won[0];
    box.innerHTML = `<p class="note">Hand ${at + 1} of ${d.quiz.length}. You have <b>${esc(me)}</b>. On your left is ${esc(left)}, on your right ${esc(right)}. Which card do you build?</p>
      <div class="b-hand">${q.cards.map((c, i) => `<button type="button" class="b-card${i === mine ? " b-mine" : ""}${done && c === best ? " b-best" : ""}" style="--c:${CARD[c.color]}" data-k="${i}"${done ? " disabled" : ""}>
        <span><strong>${esc(c.name)}</strong></span><span>${esc(says[c.name])}</span>${done ? `<em>${pct(c.won[0])}<small>${c.odds === likes ? "the bot’s choice" : "wins"}</small></em>` : ""}</button>`).join("")}</div>
      <p class="b-say" aria-live="polite">${done ? `${q.cards[mine] === best ? `<b>${esc(best.name)} is the best card here.</b>` : `<b>${esc(q.cards[mine].name)} wins ${pct(q.cards[mine].won[0])}; ${esc(best.name)} wins ${pct(top)}.</b>`} ${NOTES[at]}` : `Cards you couldn’t afford on the first turn are left out.`}</p>
      ${done ? (at + 1 < d.quiz.length ? `<button type="button" class="s-act" data-next>Next hand</button>` : `<p><b>Over five hands you gave up ${Math.round(lost)} points of win chance.</b> Picking at random would give up about ${Math.round(luck)}.</p><button type="button" class="s-act" data-again>Start again</button>`) : ""}`;
    box.querySelectorAll("[data-k]").forEach((b) => b.addEventListener("click", () => { draw(+b.dataset.k); box.querySelector("[data-next],[data-again]").focus(); }));
    box.querySelector("[data-next]")?.addEventListener("click", () => { at++; draw(); box.querySelector("[data-k]").focus(); });
    box.querySelector("[data-again]")?.addEventListener("click", () => { at = 0; lost = 0; draw(); box.querySelector("[data-k]").focus(); });
  };
  const luck = d.quiz.reduce((s, q) => { const w = q.cards.map((c) => c.won[0]); return s + Math.max(...w) - w.reduce((a, b) => a + b) / w.length; }, 0);
  draw();
});

// ------------------------------------------------------------------ opening cards
figure("open", (box) => {
  box.innerHTML = `<div class="b-ctl"><div class="b-seg" role="group" aria-label="Age">${["I", "II", "III"].map((r, i) => `<button type="button" data-age="${i + 1}">Age ${r}</button>`).join("")}</div>
    <label>Your wonder <select><option value="">Any</option>${d.boards.map((b, i) => `<option value="${i}">${esc(b)}</option>`).join("")}</select></label></div><div></div>`;
  const pick = box.querySelector("select"), out = box.lastElementChild;
  let age = 1;
  const draw = () => {
    pick.disabled = age !== 1;
    pick.parentNode.title = age === 1 ? "" : "Only Age I has enough games to split by wonder";
    if (age !== 1) pick.value = "";
    const by = pick.value === "" ? null : d.open_by_board[+pick.value];
    const rows = d.open[age].cards.map((c) => (by ? { ...c, v: by[c.name][0], ci: by[c.name][1], picked: by[c.name][2] } : c)).sort((a, b) => b.v - a.v);
    out.innerHTML = bars(rows.map((c) => ({ name: c.name, swatch: CARD[c.color], v: c.v, ci: c.ci, text: signed(c.v),
      tip: `${c.name}: ${says[c.name]}. ${signed(c.v, 1)} ± ${c.ci} points. The bot builds it in ${Math.round(c.picked)}% of the hands where it can.` })), { min: -20, max: 30 });
    box.querySelectorAll("[data-age]").forEach((b) => b.setAttribute("aria-pressed", String(+b.dataset.age === age)));
  };
  box.querySelectorAll("[data-age]").forEach((b) => b.addEventListener("click", () => { age = +b.dataset.age; draw(); }));
  pick.addEventListener("change", draw);
  draw();
  tips(out.parentNode);
});

// ------------------------------------------------------------------ neighbours by side
figure("beside", (box) => {
  const lo = 24, hi = 44, at = (v) => `${((v - lo) / (hi - lo)) * 100}%`;
  const rows = d.wonders.map((w, i) => ({ w, l: d.beside[i].left, r: d.beside[i].right })).sort((a, b) => (b.r[0] - b.l[0]) - (a.r[0] - a.l[0]));
  box.innerHTML = `<div class="b-key"><span><i style="background:${DOWN}"></i>on your left</span><span><i style="background:${UP}"></i>on your right</span></div>
    <div class="b-dots" role="list">${rows.map((q) => `<div role="listitem" tabindex="0" data-tip="${esc(`${q.w} on your left: you win ${q.l[0]}% ± ${q.l[1]}. On your right: ${q.r[0]}% ± ${q.r[1]}.`)}"><span>${esc(q.w)}</span>
      <span class="b-line" style="--even:${at(100 / 3)}"><u style="left:${at(Math.min(q.l[0], q.r[0]))};right:calc(100% - ${at(Math.max(q.l[0], q.r[0]))})"></u><i style="left:${at(q.l[0])};background:${DOWN}"></i><i style="left:${at(q.r[0])};background:${UP}"></i></span>
      <b>${pct(q.l[0])} / ${pct(q.r[0])}</b></div>`).join("")}</div>`;
  tips(box);
});

// ------------------------------------------------------------------ one habit changed
const changes = (id, list, range) => figure(id, (box) => {
  box.innerHTML = bars(list.map(([key, name]) => { const [v, ci] = d.changed[key]; return { name, v, ci, text: signed(v), tip: `${signed(v, 1)} ± ${ci} points` }; }), range);
  tips(box);
});
changes("stage", [["rush", "As soon as it can"], ["late-wonder-2", "Not before Age II"], ["late-wonder-3", "Not before Age III"]], { min: -20, max: 2 });
changes("red", [["no-red-1", "No red in Age I"], ["no-red-2", "No red in Age II"], ["no-red-3", "No red in Age III"]], { min: -20, max: 2 });
changes("hide", [["secret", "Hide your science"], ["army-hidden", "Hide your army"], ["army-4", "Pretend to have 4 more shields"], ["bluff", "Pretend to have 3 more science cards"]], { min: -5, max: 12 });

figure("gifts", (box) => {
  const name = (g) => (g.what.startsWith("coins ") ? `${g.what.slice(6)} ${g.what === "coins 1" ? "coin" : "coins"}` : g.what);
  box.innerHTML = bars(d.gifts.map((g) => ({ name: name(g), swatch: CARD[g.color] || "#10231d", v: g.worth, text: g.worth.toFixed(1),
    tip: `${name(g)}: wins ${signed(g.won[0], 1)} ± ${g.won[1]} points more often` })), { max: 6 });
  tips(box);
});

// ------------------------------------------------------------------ science
figure("split", (box) => {
  const row = (who, name) => {
    const [a, b, c] = d.split[who].held, small = [b, c].map((v) => v.toFixed(1));
    return `<h4 class="b-h4">${name}</h4><div class="b-share"><i style="--n:${a};background:${UP}">${a.toFixed(1)}</i><i style="--n:${b};background:#61746c;color:#fff">${b > 1 ? small[0] : ""}</i><i style="--n:${Math.max(c, .01)};background:${MUTED};color:var(--ink)">${c > 1 ? small[1] : ""}</i></div>
      <p class="note">Most: ${a.toFixed(1)}. Second: ${small[0]}. Least: ${c < .05 ? "almost none" : small[1]}.</p>`;
  };
  box.innerHTML = row("bot", "What the bots do") + row("chance", "The same cards handed out at random");
});
figure("science", (box) => {
  box.innerHTML = columns(d.greens.map((g) => ({ label: g.n, v: g.won[0], text: Math.round(g.won[0]), color: g.won[0] >= 100 / 3 ? UP : DOWN,
    tip: `${g.n} science cards: wins ${g.won[0]}% ± ${g.won[1]}. ${g.players}% of players end up here.` })), { max: 92, even: 100 / 3 });
  tips(box);
});
figure("deny", (box) => {
  box.innerHTML = bars([["scientist", "The scientist"], ["me", "You, who buried it"], ["third", "The third player"]].map(([k, name]) => ({ name, v: d.deny[k][0], ci: d.deny[k][1], text: signed(d.deny[k][0]),
    tip: `${signed(d.deny[k][0], 1)} ± ${d.deny[k][1]} points` })), { min: -17, max: 12 });
  tips(box);
});

// ------------------------------------------------------------------ what it looks at
figure("blind", (box) => {
  const label = { both: "Both neighbours, entirely", science: "Their science", army: "Their armies", wonders: "Their wonders", goods: "Their resources", memory: "Cards it saw go past", scores: "Their scores", coins: "Their coins" };
  box.innerHTML = bars(Object.keys(label).map((k) => ({ name: label[k], v: d.blind[k][0], ci: d.blind[k][1], text: signed(d.blind[k][0]), tip: `${signed(d.blind[k][0], 1)} ± ${d.blind[k][1]} points` })), { min: -23, max: 2 });
  tips(box);
});

// ------------------------------------------------------------------ which way the cards go
figure("pass", (box) => {
  let age = 2;
  const draw = () => {
    const L = d.shown[`${age}-left`].map(pct), R = d.shown[`${age}-right`].map(pct), left = age === 3;
    const seat = (x, y, a, b) => `<rect x="${x - 95}" y="${y - 32}" width="190" height="66" rx="10" fill="#fff" stroke="#d3dcd6"/><text class="b-strong" x="${x}" y="${y - 3}" text-anchor="middle">${a}</text><text x="${x}" y="${y + 17}" text-anchor="middle">${b}</text>`;
    const effect = (x, [a, b], on) => `<text x="${x}" y="24" text-anchor="middle">throws away science</text><text class="b-big" x="${x}" y="56" text-anchor="middle" style="fill:${on ? UP : "var(--ink)"}">${a} to ${b}</text>`;
    box.innerHTML = `<div class="b-ctl"><div class="b-seg" role="group" aria-label="Age">${[2, 3].map((a) => `<button type="button" data-age="${a}" aria-pressed="${a === age}">Age ${a === 2 ? "II" : "III"}</button>`).join("")}</div></div>
      <svg class="b-svg b-pass" viewBox="0 0 440 330" role="img" aria-label="Age ${age === 2 ? "II" : "III"}: hands go ${left ? "left" : "right"}. Science shown on the left moves the bot from ${L[0]} to ${L[1]}; on the right from ${R[0]} to ${R[1]}.">
        <defs><marker id="b-tip" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10z" fill="${UP}"/></marker></defs>
        <path d="${left ? "M170 260 C130 240 104 205 101 148" : "M270 260 C310 240 336 205 339 148"}" fill="none" stroke="${UP}" stroke-width="3" marker-end="url(#b-tip)"/>
        <text x="220" y="212" text-anchor="middle">hands go ${left ? "left" : "right"}</text>
        ${effect(98, L, left)}${effect(342, R, !left)}${seat(98, 108, "Left neighbour", "if given science")}${seat(342, 108, "Right neighbour", "if given science")}${seat(220, 293, "The bot", "little or no science")}</svg>`;
    box.querySelectorAll("[data-age]").forEach((b) => b.addEventListener("click", () => { age = +b.dataset.age; draw(); box.querySelector(`[data-age="${age}"]`).focus(); }));
  };
  draw();
});
figure("push", (box) => {
  const X = (v) => 20 + ((v + 12) / 38) * 590, piles = {};
  const dots = [...d.push.random].sort((a, b) => a - b).map((v) => { const k = Math.round(v / .8); piles[k] = (piles[k] || 0) + 1; return `<circle cx="${X(k * .8)}" cy="${176 - piles[k] * 5}" r="2.4" fill="${MUTED}"/>`; });
  const mark = (v, name, c) => `<path d="M${X(v)} 176 V42" stroke="${c}" stroke-width="2.5"/><text class="b-strong" x="${X(v)}" y="30" text-anchor="middle">${name}: ${signed(v)}</text>`;
  box.innerHTML = `<svg class="b-svg b-push" viewBox="0 0 620 212" role="img" aria-label="Adding the right-hand signal changes how often science is thrown away by ${signed(d.push.right)} points, the left-hand signal by ${signed(d.push.left)}. 200 random signals change it by at most 9.">
    ${dots.join("")}<path d="M20 176 H610" stroke="#8a9c93"/>${[-10, 0, 10, 20].map((v) => `<text x="${X(v)}" y="198" text-anchor="middle">${signed(v)}</text>`).join("")}
    ${mark(d.push.left, "Left", DOWN)}${mark(d.push.right, "Right", UP)}</svg>`;
});

// ------------------------------------------------------------------ the map
figure("map", (box) => {
  const W = 880, H = 640, cards = d.map.cards;
  // nudge the dots apart until no name covers another
  const at = cards.map((c) => ({ x: 14 + c.x * (W - 150), y: 20 + c.y * (H - 40), w: 24 + c.name.length * 6.6 }));
  for (let pass = 0; pass < 400; pass++) for (const a of at) for (const b of at) {
    if (a === b || a.x + a.w < b.x || b.x + b.w < a.x) continue;
    const gap = 17 - Math.abs(a.y - b.y);
    if (gap <= 0) continue;
    const s = (a.y < b.y ? 1 : -1) * gap * .26;
    a.y = Math.min(H - 10, Math.max(10, a.y - s));
    b.y = Math.min(H - 10, Math.max(10, b.y + s));
  }
  const X = (c) => at[cards.indexOf(c)].x, Y = (c) => at[cards.indexOf(c)].y;
  box.innerHTML = `<svg class="b-svg b-map" viewBox="0 0 ${W} ${H}" role="group" aria-label="Map of the cards"><g class="b-lines"></g>${cards.map((c, i) => `<g data-i="${i}" tabindex="0" role="button" aria-label="${esc(`${c.name}, ${c.color}. Nearest: ${c.near.slice(0, 3).map(([j]) => cards[j].name).join(", ")}`)}">
    <circle cx="${X(c)}" cy="${Y(c)}" r="16" fill="transparent"/><circle cx="${X(c)}" cy="${Y(c)}" r="7" fill="${CARD[c.color]}" stroke="#fff" stroke-width="2"/><text x="${X(c) + 11}" y="${Y(c) + 4}">${esc(c.name)}</text></g>`).join("")}</svg><p class="b-near note" aria-live="polite"></p>`;
  const nodes = [...box.querySelectorAll("[data-i]")], lines = box.querySelector(".b-lines"), say = box.querySelector(".b-near");
  const pick = (i) => {
    const c = cards[i], near = c.near.slice(0, 3).map(([j]) => j);
    nodes.forEach((n, k) => { n.classList.toggle("b-on", k === i || near.includes(k)); n.classList.toggle("b-off", k !== i && !near.includes(k)); });
    lines.innerHTML = near.map((j) => `<line x1="${X(c)}" y1="${Y(c)}" x2="${X(cards[j])}" y2="${Y(cards[j])}" stroke="#61746c" stroke-width="1.5"/>`).join("");
    say.innerHTML = `<b>${esc(c.name)}</b> (${esc(c.say)}). Most alike: ${near.map((j) => `<b>${esc(cards[j].name)}</b> (${esc(cards[j].say)})`).join(", ")}.`;
  };
  nodes.forEach((n, i) => { for (const ev of ["pointerenter", "focus", "click"]) n.addEventListener(ev, () => pick(i)); });
  const clear = () => {
    nodes.forEach((n) => n.classList.remove("b-on", "b-off"));
    lines.innerHTML = "";
    say.textContent = "Try Workers Guild, Scientists Guild or Timber Yard.";
  };
  box.querySelector("svg").addEventListener("pointerleave", (e) => { if (e.pointerType === "mouse") clear(); });
  clear();
});
