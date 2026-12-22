// The Watch page: the last games played in this browser, to go over with the
// bot, the newest games anyone finished here, then a few picked bot games.

import { $, myLogs } from "./common.js";
import { account } from "./account.js";
import { drawReplays, listedGames, LOAD_ERROR, replays } from "./site.js";

const MINE = 5;      // the rest are in the viewer's list of replays

// The account's last games, from any device; null for a guest.
async function accountGames() {
  if (!(await account).user) return null;
  const r = await fetch("/api/me/games").catch(() => null);
  const games = r?.ok ? (await r.json()).games : [];
  return games.length ? games.slice(0, MINE) : null;
}

try {
  const [logs] = await Promise.all([replays(), listedGames()]);
  // (the example review is a sample too, but the home page's, not a bots' game)
  const samples = logs.filter((l) => l.dir === "samples" && !l.review);
  const here = myLogs().map((p) => logs.find((l) => l.path === p)).filter(Boolean).slice(0, MINE);
  const mine = (await accountGames()) || here;
  const latest = logs.filter((l) => l.latest && !mine.some((m) => m.path === l.path));
  const lists = [["Your last games", mine], ["Latest games", latest], ["Notable games between bots", samples]].filter(([, l]) => l.length);
  $("replays").innerHTML = lists.map(([title]) => `<section class="w-list"><h2>${title}</h2><div></div></section>`).join("");
  lists.forEach(([, l], i) => drawReplays($("replays").children[i].querySelector("div"), l));
} catch (e) {
  console.error(e);
  $("replays").innerHTML = `<p class="note">The games didn't load. ${LOAD_ERROR}</p>`;
}
