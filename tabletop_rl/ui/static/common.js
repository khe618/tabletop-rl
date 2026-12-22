// Small helpers shared by the generic shell modules (replay and play).

export const $ = (id) => document.getElementById(id);

export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => (
  { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

// A bot from /api/play/bots in words, and grouped <option>s for a select.
export function botLabel(b) {
  if (b.kind === "agent") return `Self-taught bot ${b.run}${b.file === "latest" ? "" : ` (${b.file})`}`;
  return b.id[0].toUpperCase() + b.id.slice(1).replace(/_/g, " ");
}
export function botOptionsHtml(bots, selected) {
  return [["Self-taught", bots.filter((b) => b.kind === "agent")], ["Scripted", bots.filter((b) => b.kind !== "agent")]]
    .filter(([, list]) => list.length).map(([group, list]) => `<optgroup label="${group}">${list.map((b) =>
      `<option value="${esc(b.id)}"${b.id === selected ? " selected" : ""}>${esc(botLabel(b))}</option>`).join("")}</optgroup>`).join("");
}

// Final contract (plugins.py): {players, rows: [{label, values, total?}], placing}.
export function finalTableHtml(f) {
  if (!f || !f.rows?.length) return `<p class="muted">No final scores in this log.</p>`;
  const winner = f.placing?.[0];
  const head = f.players.map((p, i) => `<th class="${i === winner ? "winner" : ""}">${esc(p)}${i === winner ? " 🏆" : ""}</th>`).join("");
  const body = f.rows.map((r) => `<tr class="${r.total ? "total" : ""}"><td>${esc(r.label)}</td>`
    + r.values.map((v, i) => `<td class="${r.total && i === winner ? "winner" : ""}">${esc(v)}</td>`).join("") + "</tr>").join("");
  const order = f.placing?.length ? `<div class="final-note">Placing: ${f.placing.map((i) => esc(f.players[i].split(" ")[0])).join(" › ")}</div>` : "";
  return `<div class="final-wrap"><table class="final"><thead><tr><th></th>${head}</tr></thead><tbody>${body}</tbody></table>${order}</div>`;
}

const loaded = new Map();
// The game's renderer module and stylesheet (URLs from the server).
export async function loadGame({ renderer, stylesheet }) {
  if (stylesheet) {
    let link = document.querySelector("link[data-game-css]");
    if (!link) {
      link = document.createElement("link");
      link.rel = "stylesheet";
      link.dataset.gameCss = "";
      document.head.appendChild(link);
    }
    if (link.getAttribute("href") !== stylesheet) link.href = stylesheet;
  }
  if (!loaded.has(renderer)) loaded.set(renderer, await import(renderer));
  return loaded.get(renderer);
}

// A short error/notice at the bottom of the screen.
export function toast(msg, kind = "error") {
  const t = document.createElement("div");
  t.className = `toast${kind === "info" ? " info" : ""}`;
  t.setAttribute("role", kind === "info" ? "status" : "alert");
  t.textContent = msg;
  document.body.appendChild(t);
  setTimeout(() => t.remove(), 4500);
}

// Shown wherever someone types a name.
export const SAVED_NOTE = "Finished games are saved with the names you enter, so you can come back to them. Only someone with a game's link can open it.";

// Log paths of the finished games this browser played, newest first
// (localStorage "logs.mine"; a public server lists only these and the samples).
const MINE_KEY = "logs.mine";
const MINE_MAX = 50;
export function myLogs() {
  try {
    const v = JSON.parse(localStorage.getItem(MINE_KEY) || "[]");
    return Array.isArray(v) ? v.filter((x) => typeof x === "string") : [];
  } catch { return []; }
}
// keys ({seat: token}): what proves this browser played those seats, for saying
// whether the site may show the game (review.js).
export function rememberLog(path, keys = null) {
  if (!path) return;
  const list = [path, ...myLogs().filter((p) => p !== path)].slice(0, MINE_MAX);
  try {
    localStorage.setItem(MINE_KEY, JSON.stringify(list));
    const all = logKeys();
    if (keys) all[path] = { ...all[path], ...keys };
    localStorage.setItem(KEYS_KEY, JSON.stringify(Object.fromEntries(Object.entries(all).filter(([p]) => list.includes(p)))));
  } catch { /* ignore */ }
}
const KEYS_KEY = "logs.keys";
function logKeys() {
  try {
    const v = JSON.parse(localStorage.getItem(KEYS_KEY) || "{}");
    return v && typeof v === "object" ? v : {};
  } catch { return {}; }
}
export const logKey = (path, seat) => logKeys()[path]?.[seat] || null;

// The game-over dialog over the board. status: {final, log_path};
// newHref/newLabel: the "play again" link; onClose: "look at the table".
// Resolves once the renderer's must-see moment (whenIdle(), e.g. the final
// military summary) is over, including one started by a render that was
// waiting behind it. Renderers without whenIdle resolve at once.
export async function afterMoment(renderer) {
  for (let i = 0; i < 4; i++) {
    let idle;
    try { idle = renderer?.whenIdle?.(); } catch { idle = null; }
    if (!idle) return;
    await Promise.resolve(idle).catch(() => {});
    await new Promise((r) => setTimeout(r, 0));   // a deferred render draws now
  }
}

// seat: the player looking at it, offered a review of their game if it has one.
export function showOverDialog(container, { final, log_path, reviewed }, { seat = null, newHref = "#play", newLabel = "New game", onClose } = {}) {
  container.querySelector(":scope > .play-over")?.remove();
  const winner = final && final.placing?.length ? final.players[final.placing[0]] : null;
  const box = document.createElement("div");
  box.className = "play-over";
  box.setAttribute("role", "dialog");
  box.setAttribute("aria-label", "Game over");
  box.innerHTML = `<div class="over-card">
    <h2>Game over${winner ? `: ${esc(winner.split(" · ")[0])} wins` : ""}</h2>
    ${final ? finalTableHtml(final) : `<p class="muted">No score table.</p>`}
    <div class="over-actions">
      ${log_path ? `<a class="btn primary" href="#log=${encodeURIComponent(log_path)}&step=0${reviewed?.includes(seat) ? `&review=${seat}">Review your game` : `">Watch the replay`}</a>` : ""}
      <a class="btn" href="${esc(newHref)}">${esc(newLabel)}</a>
      <button class="btn" data-over-close>Look at the table</button>
    </div></div>`;
  container.appendChild(box);
  box.querySelector("[data-over-close]").addEventListener("click", () => { box.remove(); onClose?.(); });
  box.querySelector(".btn")?.focus();
  return box;
}

// The drawer's way into a finished game's review (or its replay).
export function reviewLink({ log_path, reviewed }, seat) {
  const mine = reviewed?.includes(seat);
  return `<p class="muted">${mine ? "See each of your moves next to the one the bot would have made." : "See what the bots were thinking at every move."}</p>
    <a class="link-btn" href="#log=${encodeURIComponent(log_path)}&step=0${mine ? `&review=${seat}` : ""}">${mine ? "Review your game" : "Watch the replay"}</a>`;
}
