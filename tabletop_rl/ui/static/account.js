// Who is signed in (accounts are optional: tabletop_rl/ui/accounts.py), and the
// link for it in the header of every page.

// {available, user: {name, suggested?} | null}; never fails: without an answer you're a guest.
export const account = fetch("/api/me").then((r) => (r.ok ? r.json() : null)).catch(() => null)
  .then((a) => a || { available: false, user: null });
export const accountName = async () => (await account).user?.name || "";
export const signInHref = (next = location.pathname + location.search + location.hash) => `/auth/google?next=${encodeURIComponent(next)}`;

// Browsers used to keep a list of the games played in them.
try { localStorage.removeItem("logs.mine"); } catch { /* storage is blocked */ }

// POST to the account's own API.
export async function change(what, body = {}) {
  const r = await fetch(`/api/me/${what}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.detail || r.statusText);
  return d;
}

account.then(({ available, user }) => {
  const nav = document.querySelector("header nav");
  if (!available || !nav) return;
  const a = document.createElement("a");
  a.className = "account";
  a.textContent = user ? "Your games" : "Sign in";
  a.href = user ? "/me" : signInHref();
  if (location.pathname === "/me") a.setAttribute("aria-current", "page");
  // the address at the time of the click: the app's changes without a page load
  if (!user) a.addEventListener("click", () => { a.href = signInHref(); });
  nav.append(a);
});
