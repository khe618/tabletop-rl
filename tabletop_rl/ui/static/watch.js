// The Watch page: recorded games between bots, then the ones played in this browser.

import { $ } from "./common.js";
import { drawReplays, listedGames, LOAD_ERROR, replays } from "./site.js";

try {
  const [logs] = await Promise.all([replays(), listedGames()]);
  const samples = logs.filter((l) => l.dir === "samples"), rest = logs.filter((l) => l.dir !== "samples");
  $("replays").innerHTML = `<div></div>${rest.length ? `<section class="sec"><h2>Your games</h2><div></div></section>` : ""}`;
  drawReplays($("replays").firstElementChild, samples);
  if (rest.length) drawReplays($("replays").querySelector("section > div"), rest);
} catch (e) {
  console.error(e);
  $("replays").innerHTML = `<p class="note">The games didn't load. ${LOAD_ERROR}</p>`;
}
