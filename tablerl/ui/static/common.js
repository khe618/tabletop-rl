// Small helpers shared by the generic shell modules (replay and play).

export const $ = (id) => document.getElementById(id);

export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => (
  { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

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
