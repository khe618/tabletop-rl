// The account's own page: how its games went (profile.js), and the list of them.

import { $, esc } from "./common.js";
import { account, change, signInHref } from "./account.js";
import { drawProfile, totalsHtml } from "./profile.js";
import { drawReplays, listedGames } from "./site.js";

const box = $("me");
// where the sign-in started, if not here: a page of this site
const next = (() => {
  try {
    const u = new URL(new URLSearchParams(location.search).get("next") || "/me", location.origin);
    return u.origin === location.origin && u.pathname !== "/me" ? u.pathname + u.search + u.hash : null;
  } catch { return null; }
})();
const PROBLEMS = {
  cancelled: "You're not signed in: the sign-in was cancelled.",
  failed: "The sign-in didn't work. Please try again.",
  down: "Accounts can't be reached right now. Try again in a minute; you can still play.",
};

function signedOut({ available, down }) {
  const why = down ? PROBLEMS.down : PROBLEMS[new URLSearchParams(location.search).get("signin")];
  box.innerHTML = `<section class="head"><h1>Your profile</h1>
    <p class="stand">${available ? "Sign in to see how you're doing and keep your games together on every device." : "This site doesn't have accounts."}</p>
    ${why ? `<p class="me-problem" role="status">${esc(why)}</p>` : ""}
    ${available ? `<div class="s-acts"><a class="s-act main big" href="${esc(signInHref(next || "/me"))}">Sign in with Google</a>${next ? `<a class="s-act big" href="${esc(next)}">Go back</a>` : ""}</div>
    <p class="note">We use your Google first name to suggest a name, which you can change. We don't get your email address. <a href="/privacy">Privacy</a></p>` : ""}</section>`;
}

function askName(name, suggested = "") {
  return `<form class="me-name" id="name-form"><label>${name ? "Your name" : "Choose the name other players will see"}
      <input name="name" maxlength="24" value="${esc(name || suggested)}" required autocomplete="nickname"></label>
    <button class="s-act main">Save</button></form>`;
}

function onName(then) {
  $("name-form").onsubmit = async (e) => {
    e.preventDefault();
    try { then((await change("name", { name: e.target.elements.name.value })).name); } catch (err) { say(err); }
  };
}
const say = (err) => { $("me-says").textContent = err.message; };

function page(user) {
  if (!user.name) {
    box.innerHTML = `<section class="head"><h1>Welcome</h1>${askName("", user.suggested)}<p class="me-problem" id="me-says" role="status"></p></section>`;
    onName((name) => { if (next) { location.replace(next); return; } user.name = name; page(user); });
    return;
  }
  box.innerHTML = `<section class="head"><h1 id="me-name">${esc(user.name)}</h1><p class="note" id="since">Only you can see this page.</p><div id="numbers"></div></section>
    <section class="pf" id="profile"></section>
    <section class="pf"><h2>Your games</h2><div id="replays"><p class="note">Loading your games…</p></div></section>
    <section class="me-account"><h2>Account</h2>
      ${askName(user.name)}
      <div class="s-acts"><button class="s-act" id="sign-out">Sign out</button><button class="s-act" id="delete">Delete account</button></div>
      <div id="really" hidden><p>This can't be undone. Your name changes to "Guest" in the games you played, and those games stay public.</p>
        <div class="s-acts"><button class="s-act main" id="delete-yes">Delete my account</button><button class="s-act" id="delete-no">Keep it</button></div></div>
      <p class="me-problem" id="me-says" role="status"></p></section>`;
  onName((name) => { $("me-name").textContent = name; $("me-says").textContent = `Saved. New games will show ${name}.`; });
  $("sign-out").onclick = () => change("signout").then(() => location.replace("/"), say);
  $("delete").onclick = () => { $("really").hidden = false; $("delete-no").focus(); };
  $("delete-no").onclick = () => { $("really").hidden = true; };
  $("delete-yes").onclick = () => change("delete", { confirm: true }).then(() => location.replace("/"), say);
  loadGames();
  loadProfile();
}

async function fetchGames(before) {
  const r = await fetch(`/api/me/games${before ? `?${new URLSearchParams({ before })}` : ""}`);
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
  return r.json();
}

// The first visit after many games takes the server a few requests to add up.
async function loadProfile() {
  $("numbers").innerHTML = `<p class="note" role="status">Adding up your games…</p>`;
  for (let left = Infinity; ;) {
    let d;
    try {
      const r = await fetch("/api/me/profile");
      d = await r.json();
      if (!r.ok) throw new Error(d.detail || r.statusText);
    } catch (err) {
      $("numbers").innerHTML = `<p class="note" role="status">Your numbers didn't load: ${esc(err.message)}</p>`;
      return;
    }
    if (d.since) $("since").textContent = `Playing since ${new Date(d.since).toLocaleDateString("en", { month: "long", year: "numeric", timeZone: "UTC" })}. Only you can see this page.`;
    const again = d.pending > 0 && d.pending < left;      // stops at games it can't read
    if (!again) {
      $("numbers").innerHTML = totalsHtml(d.games) + (d.pending ? `<p class="note">${d.pending} more couldn't be read.</p>` : "");
      drawProfile($("profile"), d.games);
      return;
    }
    $("numbers").innerHTML = `<p class="note" role="status">Adding up your games… ${d.pending} to go</p>`;
    left = d.pending;
  }
}

async function loadGames() {
  let d;
  try { d = await fetchGames(); } catch (err) {
    $("replays").innerHTML = `<p class="note">Your games didn't load: ${esc(err.message)}</p>`;
    return;
  }
  let games = d.games;
  const draw = () => {
    if (!games.length) { $("replays").innerHTML = `<p class="note">Games you finish while signed in show up here. <a href="/play#play">Play one</a></p>`; return; }
    $("replays").innerHTML = `<div></div>${d.more ? `<button class="s-act" id="more">Show more</button>` : ""}`;
    drawReplays($("replays").firstElementChild, games);
    if (d.more) $("more").onclick = async () => {
      try { d = await fetchGames(d.last); games = [...games, ...d.games]; draw(); } catch (err) { say(err); }
    };
  };
  draw();
}

listedGames().catch(() => {});     // the footer's credits
const a = await account;
if (a.user) page(a.user); else signedOut(a);
