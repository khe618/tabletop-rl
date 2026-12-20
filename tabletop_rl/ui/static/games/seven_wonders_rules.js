// 7 Wonders rules page: the free-build chart, the wonder boards and the card
// list, all drawn from the engine's card data (GET /api/games/<name>/reference)
// with the table's own card components.

import {
  attachTips, cardTipHtml, chainToken, ensureSprite, hideTip, renderCard, renderWonderSide,
} from "./seven_wonders.js";

const GAME = "seven_wonders";
const ROMAN = ["I", "II", "III"];
const COLOR_ORDER = ["brown", "grey", "blue", "yellow", "red", "green", "purple"];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => (
  { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const ctx = { cards: {}, seats: [], stageRef: null };

// one card id per name (some names come in several copies)
function byName(cards) {
  const out = new Map();
  for (const [id, c] of Object.entries(cards)) if (!out.has(c.name)) out.set(c.name, { id, ...c });
  return out;
}

// ------------------------------------------------------------------ chart
function chainGraph(cards) {
  const names = byName(cards);
  const edges = [];   // [fromName, toName, symbol]
  for (const c of names.values()) {
    for (const [sym, targets] of Object.entries(c.chain_to || {})) {
      for (const t of targets) edges.push([c.name, t, sym]);
    }
  }
  const inChain = new Set(edges.flatMap(([a, b]) => [a, b]));
  const cols = [1, 2, 3].map((age) => [...names.values()].filter((c) => c.age === age && inChain.has(c.name)));
  // Age I by colour; later Ages by the average row of the cards that unlock
  // them (fewer crossings), cards with no parent after the rest, by colour
  const colourKey = (c) => COLOR_ORDER.indexOf(c.color);
  cols[0].sort((a, b) => colourKey(a) - colourKey(b) || a.name.localeCompare(b.name));
  for (let k = 1; k < 3; k++) {
    const rowOf = new Map();
    cols[k - 1].forEach((c, i) => rowOf.set(c.name, i));
    const bary = (c) => {
      const rows = edges.filter(([a, b]) => b === c.name && rowOf.has(a)).map(([a]) => rowOf.get(a));
      return rows.length ? rows.reduce((x, y) => x + y, 0) / rows.length : 1e3 + colourKey(c);
    };
    cols[k].sort((a, b) => bary(a) - bary(b) || colourKey(a) - colourKey(b));
  }
  return { cols, edges };
}

function drawChart(cards) {
  const { cols, edges } = chainGraph(cards);
  const chart = document.getElementById("chart");
  chart.innerHTML = `<svg class="r-lines" aria-hidden="true"></svg>${cols.map((col, k) => `
    <div class="r-col">
      <h3 class="r-colh"><span class="r-age a${k + 1}">${ROMAN[k]}</span>Age ${ROMAN[k]}</h3>
      <ol class="r-nodes">${col.map((c) => `<li>${renderCard(c.id, ctx, {
        size: "chart", interactive: false,
        attrs: `data-node="${esc(c.name)}" tabindex="0" role="button" aria-label="${esc(`${c.name}: ${c.label}`)}. Show details"`,
      })}</li>`).join("")}</ol>
    </div>`).join("")}`;
  const svg = chart.querySelector(".r-lines");
  const node = (name) => chart.querySelector(`[data-node="${CSS.escape(name)}"]`);
  const lay = () => {
    const box = chart.getBoundingClientRect();
    svg.setAttribute("width", box.width);
    svg.setAttribute("height", box.height);
    svg.innerHTML = edges.map(([a, b, sym]) => {
      const A = node(a)?.getBoundingClientRect();
      const B = node(b)?.getBoundingClientRect();
      if (!A || !B) return "";
      const pa = node(a).querySelector(".c-plaque").getBoundingClientRect();
      const pb = node(b).querySelector(".c-plaque").getBoundingClientRect();
      const x1 = A.right - box.left;
      const y1 = pa.top + pa.height / 2 - box.top;
      const x2 = B.left - box.left;
      const y2 = pb.top + pb.height / 2 - box.top;
      const mx = (x1 + x2) / 2;
      return `<path data-from="${esc(a)}" data-to="${esc(b)}" data-sym="${esc(sym)}" d="M${x1} ${y1} C${mx} ${y1} ${mx} ${y2} ${x2} ${y2}"/>`;
    }).join("");
  };
  lay();
  new ResizeObserver(lay).observe(chart);
  document.fonts?.ready.then(lay);

  // highlight a card's chain (ancestors and descendants)
  const walk = (start, dir) => {   // dir 0: descendants, 1: ancestors
    const seen = new Set([start]);
    const todo = [start];
    while (todo.length) {
      const x = todo.pop();
      for (const e of edges) {
        const [from, to] = dir ? [e[1], e[0]] : [e[0], e[1]];
        if (from === x && !seen.has(to)) { seen.add(to); todo.push(to); }
      }
    }
    return seen;
  };
  const related = (name) => new Set([...walk(name, 0), ...walk(name, 1)]);
  const focus = (name) => {
    chart.classList.toggle("focusing", !!name);
    const set = name ? related(name) : new Set();
    chart.querySelectorAll("[data-node]").forEach((el) => el.classList.toggle("lit", set.has(el.dataset.node)));
    svg.querySelectorAll("path").forEach((p) => p.classList.toggle("lit", set.has(p.dataset.from) && set.has(p.dataset.to)));
  };
  chart.addEventListener("pointerover", (e) => { const n = e.target.closest("[data-node]"); if (n) focus(n.dataset.node); });
  chart.addEventListener("pointerleave", () => focus(null));
  chart.addEventListener("focusin", (e) => { const n = e.target.closest("[data-node]"); if (n) focus(n.dataset.node); });
  chart.addEventListener("focusout", () => focus(null));
  chart.addEventListener("click", (e) => { const n = e.target.closest("[data-node]"); if (n) openCard(n.dataset.card); });
  chart.addEventListener("keydown", (e) => {
    const n = e.target.closest("[data-node]");
    if (n && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); openCard(n.dataset.card); }
  });
}

function openCard(id) {
  hideTip();
  const dlg = document.getElementById("card-dialog");
  dlg.querySelector(".r-dialog-body").innerHTML = cardTipHtml(id, ctx);
  dlg.showModal();
}

// ------------------------------------------------------------------ wonders
function drawWonders(wonders) {
  const refs = new Map();
  ctx.stageRef = (ref) => {
    const [key, i] = ref.split(",");
    const seat = refs.get(key);
    return seat ? { seat, i: Number(i) } : null;
  };
  document.getElementById("wonder-list").innerHTML = wonders.map((w) => `
    <article class="r-wonder">
      <h3 class="r-vh">${esc(w.name)}</h3>
      <div class="r-sides">${["day", "night"].map((sd) => {
        const side = w.sides[sd];
        const key = `${w.id}-${sd}`;
        refs.set(key, { wonder: side.name, side: sd, stages: side.stages });
        return renderWonderSide(w.id, sd, side, { tipRef: key });
      }).join("")}</div>
    </article>`).join("");
}

// ------------------------------------------------------------------ cards
function drawCards(cards) {
  const names = [...byName(cards).values()];
  document.getElementById("card-list").innerHTML = [1, 2, 3].map((age) => {
    const list = names.filter((c) => c.age === age)
      .sort((a, b) => COLOR_ORDER.indexOf(a.color) - COLOR_ORDER.indexOf(b.color) || a.name.localeCompare(b.name));
    return `<div class="r-age-row">
      <h3 class="r-colh"><span class="r-age a${age}">${ROMAN[age - 1]}</span>Age ${ROMAN[age - 1]} <small>${list.length} cards</small></h3>
      <div class="r-grid">${list.map((c) => renderCard(c.id, ctx, { size: "ref", attrs: 'tabindex="0"' })).join("")}</div>
    </div>`;
  }).join("");
}

// ------------------------------------------------------------------ legend
function drawKey() {
  const el = document.querySelector(".r-chainkey");
  el.removeAttribute("aria-hidden");
  el.innerHTML = `<p>${chainToken("hammer", "out")}<span><b>Unlocks</b>: a light token on the right of a card's footer.</span></p>
    <p>${chainToken("hammer", "in")}<span><b>Free with</b>: a ringed token on the left; you need a card that unlocks the same symbol.</span></p>`;
}

async function main() {
  ensureSprite();
  attachTips(document.body, () => ctx);
  drawKey();
  let ref;
  try {
    const res = await fetch(`/api/games/${GAME}/reference`);
    if (!res.ok) throw new Error(res.statusText);
    ref = await res.json();
  } catch (e) {
    for (const id of ["chart", "wonder-list", "card-list"]) {
      document.getElementById(id).innerHTML = `<p class="r-loading">Could not load the card data (${esc(e.message || e)}). Reload the page to try again.</p>`;
    }
    return;
  }
  ctx.cards = ref.cards;
  drawChart(ref.cards);
  drawWonders(ref.wonders);
  drawCards(ref.cards);
}

main();
