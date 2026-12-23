// The Watch page: the newest games anyone finished here. A server that isn't
// public (your own machine) also lists every other log it has, to search.

import { $, esc, fetchLogs, replayHref } from "./common.js";
import { drawReplays, listedGames, LOAD_ERROR, newest } from "./site.js";

function others(logs) {
  if (!logs.length) return;
  const box = document.createElement("section");
  box.className = "w-all";
  box.innerHTML = `<h2>All logs on this server</h2>
    <label class="note">Search <input type="search" autocomplete="off"></label><ul></ul>`;
  const find = box.querySelector("input");
  const draw = () => {
    const q = find.value.trim().toLowerCase();
    const hit = logs.filter((l) => [l.path, l.title, l.winner, l.seed].join(" ").toLowerCase().includes(q));
    box.querySelector("ul").innerHTML = hit.map((l) => `<li><a href="${esc(replayHref(l.path))}">${esc(l.note || l.title || l.path)}</a>
      <span class="note">${esc(l.error || l.path)}</span></li>`).join("") || `<li class="note">No log matches.</li>`;
  };
  find.addEventListener("input", draw);
  draw();
  $("replays").after(box);
}

listedGames().catch(() => {});     // the footer's credits
try {
  const logs = await fetchLogs();
  const games = newest(logs);
  if (games.length) drawReplays($("replays"), games);
  else $("replays").innerHTML = `<p class="note">No finished games yet. <a href="/play#play">Play one</a></p>`;
  others(logs.filter((l) => !l.latest));
} catch (e) {
  console.error(e);
  $("replays").innerHTML = `<p class="note">The games didn't load. ${LOAD_ERROR}</p>`;
}
