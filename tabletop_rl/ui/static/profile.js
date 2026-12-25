// A player's profile, their own (/me) or for anyone to see (/players/<id>): how
// their games went, one game at a time (tabletop_rl/ui/profile.py), and the list.
// Knows nothing about any game: a card whose
// numbers a game doesn't have is left out.

import { $, esc, EV_HELP, evLoss } from "./common.js";
import { drawReplays, logHref, reviewHref } from "./site.js";

const AGAINST = { trained: "Self-taught bots", scripted: "Scripted bots", people: "Other people" };
const LATELY = 5;       // games in "lately"
const nth = (n) => `${n}${{ 1: "st", 2: "nd", 3: "rd" }[n] || "th"}`;       // places at a table: never 11th
const count = (n, what) => `${n} ${what}${n === 1 ? "" : "s"}`;
const share = (a, b) => (b ? `${Math.round((100 * a) / b)}%` : "");
const day = (path) => {
  const m = path.match(/(\d{4})(\d\d)(\d\d)-/);
  return m ? new Date(Date.UTC(m[1], m[2] - 1, m[3])).toLocaleDateString("en", { month: "short", day: "numeric", timeZone: "UTC" }) : "";
};
const mean = (list) => list.reduce((a, x) => a + x, 0) / list.length;
const tile = (name, value, note = "") => `<div><dt>${name}</dt><dd>${value}</dd>${note ? `<dd class="note">${note}</dd>` : ""}</div>`;
const card = (title, note, body) => `<section class="fig"><h3>${title}</h3><p class="note">${note}</p>${body}</section>`;

// Everything played, whatever the game.
function totalsHtml(games) {
  const sum = (k) => games.reduce((a, g) => a + g[k], 0);
  const played = sum("played"), decisions = sum("decisions");
  if (!played) return "";
  return `<dl class="me-numbers">${tile("Finished games", played)}
    ${tile("Won", `${sum("won")} <small>${share(sum("won"), played)}</small>`, `An even share is ${share(sum("even"), played)}`)}
    ${decisions ? tile("Same move as the bot", share(sum("agreed"), decisions), `${sum("agreed")} of ${decisions} moves`) : ""}</dl>`;
}

function places(g, name) {
  const most = Math.max(...g.places);
  return card(name ? "Places" : "Where you finish", `${name ? "Won" : "You won"} ${g.won} of ${count(g.played, "game")}. An even share is what anyone would win if everyone at the table played equally well.`, `<ul class="pf-bars">${g.places.map((n, i) =>
    `<li><span>${nth(i + 1)}</span><i><i style="width:${(100 * n) / most}%"></i></i><b>${n}</b></li>`).join("")}</ul>
    ${g.against.length ? `<table><thead><tr><th>Against</th><th>Games</th><th>Won</th><th>Even share</th></tr></thead><tbody>${g.against.map((a) =>
      `<tr><td>${AGAINST[a.who]}</td><td>${a.played}</td><td>${share(a.won, a.played)}</td><td>${share(a.even, a.played)}</td></tr>`).join("")}</tbody></table>` : ""}`);
}

function points(g, name) {
  if (!g.score) return "";
  const most = Math.max(1, ...g.parts.flatMap((p) => [p.mine, p.theirs]));
  const w = (v) => `width:${(100 * Math.max(0, v)) / most}%`;
  return card(name ? "Points" : "Where your points come from", `${name ? "Average" : "You average"} ${g.score.average} points. ${name ? "The" : "Your"} best is <a href="${esc(logHref(g.score.path))}">${g.score.best}</a>.`,
    g.parts.length ? `<div class="legend pf-key"><span style="--c:var(--brand)"><i></i>${esc(name || "You")}</span><span style="--c:var(--pf-them)"><i></i>The others, on average</span></div>
    <ul class="pf-parts">${g.parts.map((p) => `<li><span>${esc(p.label)}</span><div><i style="${w(p.mine)}"></i><b>${p.mine}</b></div><div class="them"><i style="${w(p.theirs)}"></i><b>${p.theirs}</b></div></li>`).join("")}</ul>` : "");
}

function costly(g, name) {
  const c = g.costly;
  if (!c) return "";
  const most = Math.max(0.1, ...c.recent.map((r) => r.loss)), loss = c.recent.map((r) => r.loss);
  const late = loss.slice(-LATELY), before = loss.slice(-2 * LATELY, -LATELY);
  const trend = before.length === LATELY ? ` ${name ? "The" : "Your"} last ${LATELY} games averaged <b>${evLoss(mean(late))}</b>, the ${LATELY} before them <b>${evLoss(mean(before))}</b>.` : "";
  return card(name ? "What costly moves cost" : "What your costly moves cost", `EV lost per game: <b>${evLoss(c.loss)}</b>, over ${c.per_game.toFixed(1)} costly moves.${trend}`,
    `<div class="pf-cost"><span class="pf-top">${evLoss(most)}</span><ol>${c.recent.map((r) => {
      const text = `${day(r.path)}, finished ${nth(r.place)}: ${evLoss(r.loss)} over ${count(r.n, "costly move")}`;
      return `<li><a href="${esc(reviewHref(r.path, r.seat))}" aria-label="${esc(text)}" data-tip="${esc(text)}"><i style="height:${(100 * r.loss) / most}%"></i></a></li>`;
    }).join("")}</ol><div class="hover-tip" hidden></div><div class="pf-ends"><span>${day(c.recent[0].path)}</span>${c.recent.length > 1 ? `<span>${day(c.recent[c.recent.length - 1].path)}</span>` : ""}</div></div>
    <p class="mv-note">Each bar adds up one game's costly moves: shorter is better. Pick one to review that game. ${EV_HELP}</p>`);
}

function worst(g, name) {
  if (!g.costly?.worst.length) return "";
  return card("Moves worth another look", `The most expensive ones in ${name ? "" : "your "}recent games.`, `<ol class="pf-worst">${g.costly.worst.map((m) =>
    `<li><a href="${esc(reviewHref(m.path, m.seat, m.step))}"><span class="note">${esc(day(m.path))} · ${esc(m.when)}</span><b>${evLoss(m.loss)}</b>
      <span>${esc(m.played)} <em aria-label="better:">→</em> ${esc(m.better)}</span></a></li>`).join("")}</ol>`);
}

// games: the server's list, the most played first; name: null for your own.
function drawProfile(box, games, name, chosen = games[0]?.name) {
  const g = games.find((x) => x.name === chosen) || games[0];
  if (!g) { box.innerHTML = ""; return; }
  box.innerHTML = `${games.length > 1 ? `<div class="pf-games" role="group" aria-label="Game">${games.map((x) =>
      `<button class="s-act small" data-game="${esc(x.name)}" aria-pressed="${x === g}">${esc(x.title)}</button>`).join("")}</div>` : `<h2>${esc(g.title)}</h2>`}
    <div class="pf-cards">${places(g, name)}${points(g, name)}${costly(g, name)}${worst(g, name)}</div>`;
  box.querySelectorAll("[data-game]").forEach((b) => {
    b.onclick = () => { drawProfile(box, games, name, b.dataset.game); box.querySelector('[aria-pressed="true"]').focus(); };
  });
  const plot = box.querySelector(".pf-cost"), tip = plot?.querySelector(".hover-tip");
  const show = (e) => {
    const a = e.target.closest?.("[data-tip]");
    tip.hidden = !a;
    if (!a) return;
    tip.textContent = a.dataset.tip;
    const r = plot.getBoundingClientRect(), at = a.getBoundingClientRect();
    tip.style.left = `${Math.max(0, Math.min(r.width - tip.offsetWidth, at.left + at.width / 2 - r.left - tip.offsetWidth / 2))}px`;
  };
  if (plot) {
    plot.onpointerover = show;
    plot.addEventListener("focusin", show);
    plot.onpointerleave = () => { tip.hidden = true; };
    plot.addEventListener("focusout", () => { tip.hidden = true; });
  }
}

async function ask(url) {
  const r = await fetch(url);
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(d.detail || r.statusText), { status: r.status });
  return d;
}

// Fills #me-name, #since, #numbers, #profile and #replays from the server's
// answers under `base`. me: it's your own.
export async function showProfile(base, { profile = "", me = false, onGone = null } = {}) {
  $("numbers").innerHTML = `<p class="note" role="status">Adding up the games…</p>`;
  // the first visit after many games takes the server a few requests
  for (let left = Infinity; ;) {
    let d;
    try { d = await ask(base + profile); } catch (err) {
      if (err.status === 404 && onGone) { onGone(); return; }
      $("numbers").innerHTML = `<p class="note" role="status">The numbers didn't load: ${esc(err.message)}</p>`;
      return;
    }
    if (left === Infinity) listGames(`${base}/games`, me);
    $("me-name").textContent = d.name;
    $("since").innerHTML = `Playing since ${new Date(d.since).toLocaleDateString("en", { month: "long", year: "numeric", timeZone: "UTC" })}.${me ? ` Anyone can see <a href="${esc(d.link)}">your public profile</a>.` : ""}`;
    if (!me) document.title = `${d.name}: tabletop-rl`;
    if (!d.pending || d.pending >= left) {       // stops at games it can't read
      $("numbers").innerHTML = totalsHtml(d.games) + (d.pending ? `<p class="note">${count(d.pending, "game")} not counted yet.</p>` : "");
      drawProfile($("profile"), d.games, me ? null : d.name);
      return;
    }
    $("numbers").innerHTML = `<p class="note" role="status">Adding up the games… ${d.pending} to go</p>`;
    left = d.pending;
  }
}

async function listGames(url, me) {
  const box = $("replays");
  const failed = (err) => { box.insertAdjacentHTML("beforeend", `<p class="note" role="status">The games didn't load: ${esc(err.message)}</p>`); };
  let d, games = [];
  const more = async () => {
    d = await ask(url + (d ? `?${new URLSearchParams({ before: d.last })}` : ""));
    games = [...games, ...d.games];
    if (!games.length) { box.innerHTML = `<p class="note">${me ? `Games you finish while signed in show up here. <a href="/play#play">Play one</a>` : "No finished games yet."}</p>`; return; }
    box.innerHTML = `<div></div>${d.more ? `<button class="s-act" id="more">Show more</button>` : ""}`;
    drawReplays(box.firstElementChild, games);
    if (d.more) $("more").onclick = () => more().catch(failed);
  };
  box.innerHTML = `<p class="note">Loading the games…</p>`;
  await more().catch((err) => { box.innerHTML = ""; failed(err); });
}
