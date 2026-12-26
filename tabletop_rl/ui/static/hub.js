// A game's hub page (/games/<name>): what the game is, how to play the bot,
// its latest finished games and
// how the bot plays it. Everything comes from /api/games and /api/logs.

import { strategyChart } from "./chart.js";
import { drawInsight } from "./insights.js";
import { esc } from "./common.js";
import { creditHtml, drawReplays, friendsHref, getJSON, latestGames, LOAD_ERROR, playHref, shortTitle } from "./site.js";

const name = decodeURIComponent(location.pathname.split("/").filter(Boolean)[1] || "");

async function main() {
  const hub = document.getElementById("hub");
  let game;
  try {
    game = (await getJSON("/api/games")).find((g) => g.name === name && g.about);
  } catch (e) {
    hub.innerHTML = `<p class="note" style="padding-top:40px">The page didn't load (${esc(e.message)}). ${LOAD_ERROR}</p>`;
    return;
  }
  if (!game) { hub.innerHTML = `<p class="note" style="padding-top:40px">There's no game called ${esc(name)}. <a href="/games">See the games</a>.</p>`; return; }
  const a = game.about;
  // a game can be listed before its bot is trained
  document.title = `${shortTitle(game)}: play against a ${a.bot ? "self-taught " : ""}bot · tabletop-rl`;
  document.querySelector('meta[name="description"]').content = `${a.tagline} Play against ${a.bot ? "a bot that taught itself by self-play" : "bots or with friends"}, or watch annotated replays.`;
  document.getElementById("credits").innerHTML = creditHtml(game);

  let logs = [];
  try { logs = (await latestGames()).filter((l) => l.game === name); } catch { /* the list stays empty */ }

  hub.innerHTML = `
    <section class="head">
        <h1>${esc(shortTitle(game))}</h1>
        <p class="stand">${esc(a.tagline)}</p>
        <p class="facts-row">${esc(a.players)}, ${esc(a.length)}.</p>
        <div class="s-acts">
          <a class="s-act main big" href="${esc(playHref(game))}">Play against the AI</a>
          <a class="s-act big" href="${esc(friendsHref(game))}">Play with friends</a>
        </div>
        <p class="g-links">
          ${game.rules ? (game.rules.startsWith("/") ? `<a href="${esc(game.rules)}">Rules and card reference</a>` : `<a href="${esc(game.rules)}" target="_blank" rel="noopener">Official rules</a>`) : ""}
        </p>
    </section>

    <section class="sec" id="f-strategy" hidden>
      <figure class="fig"><h3 id="s-title"></h3><p class="note" id="s-note"></p><div id="strategy"></div></figure>
      ${a.article ? `<p style="margin-top:20px"><a class="s-link" href="${esc(a.article.href)}">${esc(a.article.title)}</a></p>` : ""}
    </section>

    <section class="sec" id="f-insight" hidden><figure class="fig"></figure></section>

    <section class="sec">
      <h2>Latest games</h2>
      <div id="replays"></div>
    </section>

    <section class="sec">
      <h2>How the bot learned</h2>
      <p>${esc(a.learned || "It began knowing only the rules, and learned by playing, mostly against itself. Before it picks a card, it plays its likeliest choices out to the end a few times, guessing the cards it can’t see.")}</p>
      <p><a class="s-link" href="/blog/introducing-tabletop-rl">How the training works</a></p>
    </section>`;
  if (a.strategy) {
    try {
      const s = await getJSON(a.strategy);
      document.getElementById("s-title").textContent = s.title;
      document.getElementById("s-note").textContent = s.note;
      document.getElementById("f-strategy").hidden = false;
      strategyChart(document.getElementById("strategy"), s);
    } catch (e) { console.error(e); }
  }
  if (a.insight && !a.strategy) {        // the strategy figure says more
    try {
      const d = await getJSON(a.insight), box = document.getElementById("f-insight");
      box.hidden = false;
      drawInsight(box.firstElementChild, d);
    } catch (e) { console.error(e); }
  }
  if (logs.length) drawReplays(document.getElementById("replays"), logs);
  else document.getElementById("replays").innerHTML = `<p class="note">No finished games yet.</p>`;
}
main();
