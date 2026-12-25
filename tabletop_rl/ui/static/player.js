// Another player's public profile (/players/<id>).

import { showProfile } from "./profile.js";
import { listedGames } from "./site.js";

listedGames().catch(() => {});     // the footer's credits
const id = location.pathname.split("/").pop();
showProfile(`/api/players/${id}`, { onGone: () => {
  document.getElementById("me").innerHTML = `<section class="head"><h1>No such player</h1><p class="stand">The account may have been deleted. <a href="/watch">Watch recent games</a></p></section>`;
} });
