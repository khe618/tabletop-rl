// The play app (/play): the bar, the board and the game-log drawer around a
// game in progress. Knows nothing about any game; the game's renderer owns the
// board. Finished games are watched on a page of their own (/watch/game,
// replay.js).
//
// "#play" (or no hash) is the new-game form, "#setup=<game>" the same with that game
// chosen ("#friends=<game>" in older links), "#new=<game>" deals a game with the usual
// seats at once, "#play=<id>" a game in progress (play.js), "#room=<id>" an online
// room (room.js), "#watch=<id>" somebody else's game as it is played (spectate.js).

import { $ } from "./common.js";
import { initPlay, isPlaying, leave as leavePlay, quickStart, resumeGame, showSetup } from "./play.js";
import { initRoom, leaveRoom, openRoom } from "./room.js";
import { stopWatching, watchLive } from "./spectate.js";

// ------------------------------------------------------------------ rules link
// A game plugin may ship a rules page (GET /api/games -> rules URL). The bar
// links to the page of the game on screen, and hides the link when there is
// none: another game's rules are worse than no link.
const rules = { byGame: new Map(), game: null };
async function loadRules() {
  try {
    const games = await (await fetch("/api/games")).json();
    for (const g of games) if (g.rules) rules.byGame.set(g.name, g.rules);
  } catch { /* no link */ }
  setRulesGame(rules.game);      // a game may have opened meanwhile
}
function setRulesGame(game) {
  rules.game = game;
  const href = rules.byGame.get(game);
  const a = $("rules-link");
  a.hidden = !href;
  if (href) a.href = href;
}

// ------------------------------------------------------------------ drawer
function setDrawer(open) {
  $("drawer").hidden = !open;
  $("toggle-drawer").setAttribute("aria-expanded", String(open));
}
$("toggle-drawer").addEventListener("click", () => setDrawer($("drawer").hidden));
$("close-drawer").addEventListener("click", () => setDrawer(false));

// ------------------------------------------------------------------ routes
const enter = () => setDrawer(false);
initPlay({ enterPlay: enter, setRulesGame });
initRoom({ enterRoom: enter, setRulesGame });
$("btn-mode-play").addEventListener("click", () => {
  if (location.hash === "#play") showSetup();
  else location.hash = "play";
});

function route() {
  const h = new URLSearchParams(location.hash.slice(1));
  stopWatching();
  if (h.has("log")) { location.replace(`/watch/game${location.hash}`); return undefined; }    // where replays used to be
  if (h.get("room")) {
    if (isPlaying()) leavePlay();
    return openRoom(h.get("room"));
  }
  leaveRoom();
  if (h.get("watch")) {
    if (isPlaying()) leavePlay();
    enter();
    return watchLive(h.get("watch"), { setRulesGame });
  }
  if (h.get("new")) return quickStart(h.get("new"));
  return h.get("play") ? resumeGame(h.get("play")) : showSetup({ name: h.get("setup") || h.get("friends") || "" });
}

// Follow hand-edited or pasted deep links. Our own replaceState calls don't fire hashchange.
window.addEventListener("hashchange", route);
loadRules();
route();
