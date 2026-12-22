// A game's hub page (/games/<name>): what the game is, how to play the bot,
// its replays (the featured sample plus the games this browser played) and
// how the bot plays it. Everything comes from /api/games and /api/logs.

import { strategyChart } from "./chart.js";
import { esc, myLogs } from "./common.js";
import { creditHtml, drawReplays, friendsHref, getJSON, LOAD_ERROR, playHref, replays, shortTitle } from "./site.js";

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
  document.title = `${shortTitle(game)}: play against a self-taught bot · tabletop-rl`;
  document.querySelector('meta[name="description"]').content = `${a.tagline} Play against a bot that taught itself by self-play, or watch annotated replays.`;
  document.getElementById("credits").innerHTML = creditHtml(game);

  let logs = [];
  const own = myLogs();     // everyone's newest games are on the Watch page
  try { logs = (await replays()).filter((l) => l.game === name && (l.dir === "samples" ? !l.review : own.includes(l.path))); } catch { /* the list stays empty */ }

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
          ${game.rules ? `<a href="${esc(game.rules)}">Rules and card reference</a>` : ""}
        </p>
    </section>

    <section class="sec" id="f-strategy" hidden>
      <figure class="fig"><h3 id="s-title"></h3><p class="note" id="s-note"></p><div id="strategy"></div></figure>
    </section>

    <section class="sec">
      <h2>Watch it play</h2>
      <div id="replays"></div>
    </section>

    <section class="sec">
      <h2>How the bot learned</h2>
      <p>It began knowing only the rules, and learned by playing, mostly against itself. Before it picks a card, it plays its likeliest choices out to the end a few times, guessing the cards it can’t see.</p>
      <p><a class="s-link" href="/how-it-learns">How the bots learn</a></p>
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
  if (logs.length) drawReplays(document.getElementById("replays"), logs);
  else document.getElementById("replays").innerHTML = `<p class="note">No replays yet. Games you finish show up here.</p>`;
}
main();
