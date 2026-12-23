// The Watch page: the newest games anyone finished here.

import { $ } from "./common.js";
import { drawReplays, latestGames, listedGames, LOAD_ERROR } from "./site.js";

listedGames().catch(() => {});     // the footer's credits
try {
  const games = await latestGames();
  if (games.length) drawReplays($("replays"), games);
  else $("replays").innerHTML = `<p class="note">No finished games yet. <a href="/play#play">Play one</a></p>`;
} catch (e) {
  console.error(e);
  $("replays").innerHTML = `<p class="note">The games didn't load. ${LOAD_ERROR}</p>`;
}
