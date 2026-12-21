// A game's hub page (/games/<name>): what the game is, how to play the bot,
// its replays (the featured sample plus the games this browser played) and
// how well the bot does. Everything comes from /api/games and /api/logs.

import { myLogs } from "./common.js";

const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const name = decodeURIComponent(location.pathname.split("/").filter(Boolean)[1] || "");
const short = (t) => String(t).replace(/\s*\(.*\)$/, "");
const watchHref = (path) => `/play#log=${encodeURIComponent(path)}&step=0`;

async function getJSON(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${r.status}`);
  return r.json();
}

function winsHtml(b) {
  if (!b?.wins?.length) return "";
  return `<p class="note">How often bot ${esc(b.name)} finishes first at a table of scripted bots:</p>
    <ul class="wins">${b.wins.map((w) => `<li><span class="lbl">vs ${esc(w.vs)}<i><b style="width:${Math.round(w.rate * 100)}%"></b></i></span><span class="pct">${Math.round(w.rate * 100)}%</span></li>`).join("")}</ul>
    <p class="note" style="margin-top:12px">Trained on ${Number(b.trained_games).toLocaleString("en")} games against itself. It averages ${esc(b.avg_score)} points to its opponents' ${esc(b.opp_avg_score)}.</p>`;
}

function replaysHtml(logs, mine) {
  if (!logs.length) return `<p class="note">No replays yet. Finished games you play show up here.</p>`;
  return `<ol class="reps">${logs.map((l) => {
    const yours = mine.has(l.path);
    const players = (l.players || []).map((p) => String(p).replace(/^P\d+\s*/, "")).join(", ");
    return `<li>
      <a class="t" href="${esc(watchHref(l.path))}">${esc(l.title)}</a>
      <span class="res">${l.winner ? `won by ${esc(String(l.winner).replace(/^P\d+\s*/, ""))}` : ""}</span>
      <span class="who">${esc(players)}${l.annotated ? `<span class="mark" title="Shows the bot's odds for every move">annotated</span>` : ""}${yours ? `<span class="mark">yours</span>` : ""}</span>
    </li>`;
  }).join("")}</ol>`;
}

async function main() {
  const hub = document.getElementById("hub");
  let game;
  try {
    game = (await getJSON("/api/games")).find((g) => g.name === name && g.about);
  } catch (e) {
    hub.innerHTML = `<p class="note" style="padding-top:40px">The page didn't load (${esc(e.message)}). The server may be waking up; reload in a few seconds.</p>`;
    return;
  }
  if (!game) { hub.innerHTML = `<p class="note" style="padding-top:40px">There's no game called ${esc(name)}. <a href="/#games">See the games</a>.</p>`; return; }
  const a = game.about;
  document.title = `${short(game.title)}: play against a self-taught bot · tabletop-rl`;
  document.querySelector('meta[name="description"]').content = `${a.tagline} Play against a bot that taught itself by self-play, or watch annotated replays.`;
  if (a.credit) document.getElementById("credit").innerHTML = esc(a.credit) + (a.official_rules ? ` Read the <a href="${esc(a.official_rules)}" rel="noopener">official rules</a>.` : "");

  const mine = myLogs();
  let logs = [];
  try {
    logs = (await getJSON(mine.length ? `/api/logs?mine=${encodeURIComponent(mine.join(","))}` : "/api/logs"))
      .filter((l) => l.game === name);
  } catch { /* the list stays empty */ }

  hub.innerHTML = `
    <section class="head grid">
      <div>
        <h1>${esc(short(game.title))}</h1>
        <p class="stand">${esc(a.tagline)}</p>
        <p class="facts-row">${esc(a.players)}, ${esc(a.length)}.</p>
        <div class="s-acts">
          <a class="s-act main" href="/play#play">Play against the bot</a>
          <a class="s-act" href="/play#play">Start an online room</a>
          ${a.sample ? `<a class="s-act" href="${esc(watchHref(a.sample))}">Watch a game</a>` : ""}
          ${game.rules ? `<a class="s-act" href="${esc(game.rules)}">Rules and card reference</a>` : ""}
        </div>
      </div>
      <div>${winsHtml(a.bot)}</div>
    </section>

    <section class="sec">
      <div class="grid"><h2>Replays</h2><div></div></div>
      <div class="grid">
        <div>${replaysHtml(logs, new Set(mine))}</div>
        <p class="note">An annotated replay shows, beside every move, the odds the bot gave each option and its estimate of how the game would end for it. Games you finish in this browser are added to the list.</p>
      </div>
    </section>

    <section class="sec">
      <div class="grid"><h2>How the bot learned</h2><div></div></div>
      <div class="grid">
        <div>
          <p>The bot is a neural network that reads what its seat can see (its hand, every city on the table, and which cards it has already watched go past) and gives each legal move a probability. It began knowing only the rules and the final score.</p>
          <p>It learned with proximal policy optimisation, playing millions of games against copies of itself and of its earlier versions. The only feedback was where it finished (first, second or third) and by how much, given at the end of each game.</p>
          <p>It doesn't search ahead during a game; every move is one look at the position. That makes it fast, and it means its mistakes are the kind a quick, experienced player makes.</p>
        </div>
        <p class="note">Want to train your own, or play it from code? See the <a href="/developers">developers page</a>.</p>
      </div>
    </section>`;
}
main();
