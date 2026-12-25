// The games page (/games): what is being played right now, then every game.

import { $, esc } from "./common.js";
import { friendsHref, getJSON, listedGames, LOAD_ERROR, playHref, shortTitle } from "./site.js";

const LIVE_EVERY = 15;          // seconds between looks at the live games, while the tab is in view
const LIVE_FOR = 20 * 60;       // and for how long, until someone comes back to the tab
const LIVE_SHOWN = 6;

const picture = (g) => g?.about?.tile || g?.about?.image;

// ------------------------------------------------------------------ the games
const item = (g) => {
  const a = g.about, name = esc(shortTitle(g)), pic = picture(g);
  const facts = [esc(a.players), esc(a.length), g.rules && `<a href="${esc(g.rules)}" target="_blank" rel="noopener">Rules</a>`].filter(Boolean);
  return `<article class="g-card">
    <a class="g-pic" href="${esc(g.hub)}" tabindex="-1" aria-hidden="true">${pic ? `<img src="${esc(pic)}" alt="" loading="lazy">` : esc(g.title[0])}</a>
    <h3><a href="${esc(g.hub)}">${name}</a></h3>
    <p class="g-tag">${esc(a.tagline)}</p>
    <p class="g-facts">${facts.map((x) => `<span>${x}</span>`).join("")}</p>
    <div class="s-acts">
      <a class="s-act main" href="${esc(playHref(g))}" aria-label="Play ${name} against the AI">Play the AI</a>
      <a class="s-act" href="${esc(friendsHref(g))}" aria-label="Play ${name} with friends">With friends</a>
    </div>
  </article>`;
};

// ------------------------------------------------------------------ live now
const list = (names) => (names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names.at(-1)}` : names[0]);

function whoPlays(seats) {
  const people = seats.filter((s) => s.kind === "human").map((s) => s.name), bots = seats.length - people.length;
  const some = bots === 1 ? "a bot" : `${bots} bots`;
  if (!people.length) return some;
  if (!bots) return people.length === 2 ? people.join(" against ") : list(people);
  return people.length === 1 ? `${people[0]} against ${some}` : list([...people, some]);
}

function since(seconds) {
  const min = Math.round(seconds / 60);
  return min < 1 ? "Just started" : min < 60 ? `Started ${min} min ago` : `Started ${Math.floor(min / 60)} h ${min % 60} min ago`;
}

// A game this browser is playing opens as its own, not as a watcher sees it.
function isMine(id) {
  try { return localStorage.getItem(`play.token.${id}`) !== null; } catch { return false; }
}

const liveItem = (l, g) => {
  const mine = isMine(l.id), pic = picture(g);
  return `<li><a href="/play#${mine ? "play" : "watch"}=${esc(encodeURIComponent(l.id))}">
    <span class="l-pic" aria-hidden="true">${pic ? `<img src="${esc(pic)}" alt="">` : ""}</span>
    <span class="l-text"><strong>${esc(shortTitle({ title: l.game_title }))}</strong>
      <span class="l-who">${esc(whoPlays(l.seats))}</span>
      <span class="l-when">${since(l.seconds)}<span class="l-go">${mine ? "Your game" : "Watch"}</span></span></span></a></li>`;
};

let games = new Map(), all = false, drawn = "";

function drawLive(live) {
  const box = $("live"), some = live.length > 0;
  const more = live.length > LIVE_SHOWN && !all;
  const html = `<h2>${some ? `<i class="l-dot"></i>` : ""}Live now</h2>
    ${some ? `<ul class="live">${(more ? live.slice(0, LIVE_SHOWN) : live).map((l) => liveItem(l, games.get(l.game))).join("")}</ul>
      ${more ? `<button class="s-act" type="button" id="live-all">Show all ${live.length}</button>` : ""}`
    : `<p class="note">Nobody is playing right now. Start a game and it shows up here for others to watch. Or see the <a href="/watch">latest finished games</a>.</p>`}`;
  if (html !== drawn) {         // don't take a link away from under a pointer or the keyboard for nothing
    const at = document.activeElement?.closest?.("#live a")?.getAttribute("href");
    box.innerHTML = drawn = html;
    if (at) [...box.querySelectorAll("a")].find((a) => a.getAttribute("href") === at)?.focus();
  }
  box.hidden = false;
  $("live-all")?.addEventListener("click", () => { all = true; drawLive(live); });
}

let timer = null, until = 0;
async function look() {
  clearTimeout(timer);
  try {
    drawLive(await getJSON("/api/live"));
  } catch (e) {
    console.error(e);           // what is shown stays; the next look may work
  }
  clearTimeout(timer);
  if (!document.hidden && Date.now() < until) timer = setTimeout(look, LIVE_EVERY * 1000);
}
function watchLive() {
  until = Date.now() + LIVE_FOR * 1000;
  look();
}
document.addEventListener("visibilitychange", () => (document.hidden ? clearTimeout(timer) : watchLive()));

try {
  const listed = await listedGames();
  games = new Map(listed.map((g) => [g.name, g]));
  $("game-list").innerHTML = listed.map(item).join("") || `<p class="note">No games are installed on this server yet.</p>`;
} catch {
  $("game-list").innerHTML = `<p class="note">The games didn't load. ${LOAD_ERROR}</p>`;
}
watchLive();
