// Shared by the public pages (home, games, a game's hub, blog).
// Everything about a game comes from /api/games, so a new game appears on
// each page as soon as its plugin has an `about`.

import { $, esc, fetchLogs, replayHref } from "./common.js";
import { movesHtml } from "./chart.js";

export async function getJSON(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url}: ${r.status}`);
  return r.json();
}

export const shortTitle = (g) => g.title.replace(/\s*\(.*\)$/, "");
export const playHref = (g) => `/play#new=${encodeURIComponent(g.name)}`;          // deals a game at once
export const friendsHref = (g) => `/play#friends=${encodeURIComponent(g.name)}`;   // online room form
export const logHref = (path) => replayHref(path, { auto: true });
export const reviewHref = (path, seat, step = null) => replayHref(path, { step, seat });
export const getLog = (path) => getJSON(`/api/logs/${path.split("/").map(encodeURIComponent).join("/")}`);
export const sampleLog = (g) => getLog(g.about.sample);
export const stepName = (view) => String(view.title || "").split(" · ").slice(0, 2).join(", ");
export const percent = (p) => (p > 0.99 && p < 1 ? "over 99%" : p < 0.01 ? "under 1%" : `${Math.round(p * 100)}%`);
export const LOAD_ERROR = "The server may be waking up; reload in a few seconds.";

// The listed games, the featured one first; also fills the footer's credits.
export async function listedGames() {
  const games = (await getJSON("/api/games")).filter((g) => g.about);
  games.sort((x, y) => !!y.about.featured - !!x.about.featured);
  if ($("credits")) $("credits").innerHTML = games.map((g) => creditHtml(g)).join("");
  return games;
}

export function creditHtml({ about }) {
  if (!about.credit) return "";
  return `<p>${esc(about.credit)}${about.official_rules ? ` <a href="${esc(about.official_rules)}" rel="noopener">Official rules</a>` : ""}</p>`;
}

// The newest finished games, newest first (a path starts with the time the game ended).
export const newest = (logs) => logs.filter((l) => l.latest).sort((a, b) => (a.path < b.path ? 1 : -1));
export const latestGames = async () => newest(await fetchLogs());

// A list of replays, each with its closest call: the decision a bot was least sure of.
export function drawReplays(box, logs) {
  const seat = (l) => (l.review.find((p) => p.seat === l.seat) || l.review[0]).seat;      // l.seat: the account's
  const plain = (s) => String(s ?? "").replace(/^P\d+\s*/, "");
  const several = new Set(logs.map((l) => l.game)).size > 1;       // then say which game
  box.innerHTML = `<ol class="reps">${logs.map((l) => `<li><a href="${esc(l.review ? reviewHref(l.path, seat(l)) : logHref(l.path))}">
      <span class="r-text"><strong>${esc(l.note || l.title)}</strong>
        ${several ? `<span>${esc(l.game_title)}</span>` : ""}
        <span>${l.winner ? `Won by ${esc(plain(l.winner))}` : ""}</span>
        ${(l.review || []).map((p) => `<span>${esc(plain(p.name).split(" · ")[0])} matched the bot ${p.agreed} of ${p.decisions} times</span>`).join("")}</span>
      ${l.closest ? `<div class="r-call"><span>The closest call, ${esc(plain(l.players?.[l.closest.seat]).split(" · ")[0])} at step ${l.closest.step}</span>${movesHtml(l.closest.moves, { count: 3 })}</div>` : ""}
    </a></li>`).join("")}</ol>`;
}
