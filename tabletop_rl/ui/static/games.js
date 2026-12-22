// The games list (/games).

import { $, esc } from "./common.js";
import { friendsHref, listedGames, LOAD_ERROR, playHref, shortTitle } from "./site.js";

const item = (g) => {
  const a = g.about, name = esc(shortTitle(g));
  return `<article class="g-item">
    <div>
      <h2><a href="${esc(g.hub)}">${name}</a></h2>
      <p>${esc(a.tagline)}</p>
      <p class="note">${esc(a.players)}, ${esc(a.length)}.</p>
      <div class="s-acts">
        <a class="s-act main" href="${esc(playHref(g))}">Play against the AI</a>
        <a class="s-act" href="${esc(friendsHref(g))}">Play with friends</a>
      </div>
      <p class="g-links">
        <a href="${esc(g.hub)}">About this game</a>
        ${a.sample ? `<a href="/watch">Watch bots play</a>` : ""}
        ${g.rules ? `<a href="${esc(g.rules)}">Rules</a>` : ""}
      </p>
    </div>
    ${a.image ? `<a class="g-pic" href="${esc(g.hub)}" tabindex="-1" aria-hidden="true"><img src="${esc(a.image)}" alt="" loading="lazy"></a>` : ""}
  </article>`;
};

try {
  const games = await listedGames();
  $("game-list").innerHTML = games.map(item).join("") || `<p class="note">No games are installed on this server yet.</p>`;
} catch {
  $("game-list").innerHTML = `<p class="note">The games didn't load. ${LOAD_ERROR}</p>`;
}
