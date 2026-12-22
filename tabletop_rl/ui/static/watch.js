// The Watch page: the last games played in this browser, to go over with the
// bot, then recorded games between bots.

import { $, myLogs } from "./common.js";
import { drawReplays, listedGames, LOAD_ERROR, replays } from "./site.js";

const MINE = 5;      // the rest are in the viewer's list of replays

try {
  const [logs] = await Promise.all([replays(), listedGames()]);
  // (the example review is a sample too, but the home page's, not a bots' game)
  const samples = logs.filter((l) => l.dir === "samples" && !l.review);
  const mine = myLogs().map((p) => logs.find((l) => l.path === p)).filter(Boolean).slice(0, MINE);
  $("replays").innerHTML = mine.length ? `<section class="w-mine"><h2>Your last games</h2><div></div></section><h2 class="w-bots">Bots against bots</h2><div></div>` : "<div></div>";
  if (mine.length) drawReplays($("replays").querySelector("section > div"), mine);
  drawReplays($("replays").lastElementChild, samples);
} catch (e) {
  console.error(e);
  $("replays").innerHTML = `<p class="note">The games didn't load. ${LOAD_ERROR}</p>`;
}
