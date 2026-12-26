// 7 Wonders table renderer for the generic replay viewer.
//
// Entry point (the shell calls it once per step):
//   render(container, view, ctx)
//     view: one decision point (tabletop_rl/games/seven_wonders/replay_plugin.py)
//     ctx:  static per-log data: ctx.cards (catalog), ctx.colors, ctx.seats
//
// The table always fills its container. It is laid out in "stage" pixels
// (about 1280×760 and up, see fit()) that are zoomed to real ones, so type
// grows with the window; layout() shares the height out:
//   .sw-bar    age, turn, passing direction, discard pile
//   .sw-opps   the other seats side by side in table order, the LEFT
//              neighbour ((p+1)%n) first and the RIGHT one ((p-1)%n) last.
//              With four players or more, only the two neighbours, whose
//              cities matter to yours, are whole panels; the seats beyond
//              them are small cards in between (farSeat), which open the
//              whole city (peek) when clicked
//   .sw-seat.role-me   the perspective seat
//   .sw-hand   its hand (always room for seven cards, so they never change
//              size during an Age) and, in play, the panel with the actions
// Every seat is the same panel: numbers on top, wonder, buildings, and a
// line saying what that seat did last (its space is always kept).
//
// ---------------------------------------------------------------- components
// Every component returns an HTML string; none touches the DOM, so a play
// mode can reuse them with its own state.
//
//   renderCard(id, ctx, {size, cls, tag, interactive, attrs})
//       One card face (our own design): type-colour frame and header with
//       the name, cost tag under it, effect icons + caption (ctx.cards[id]
//       .label, from card_text.py) on a plaque, chain symbols in the footer.
//       size: "hand" | "mini" | "pop" | "tip" | rules-page sizes (CSS var
//       --cw sets the width; everything inside scales in em). tag: a ribbon
//       such as "Build". interactive: adds .is-interactive (hover lift,
//       focusable, data-action-card) — clicks are routed by onClick().
//   renderChip(id, ctx)                    a built card in a city: colour
//                                          strip with effect icon + name.
//   stagePlate(stage, i, {built, isNext})  one wonder-stage slot (rules page).
//   attachTips(root, getCtx)               styled hover / focus / tap
//                                          tooltip for [data-tip-card] and
//                                          [data-tip-stage] elements.
//   renderBack(age, {cls, attrs})          a card back of Age `age`.
//   renderTab(id, ctx, {cls})              the top strip of a card held in an
//                                          opponent's hand (show-all-hands).
//   renderWonder(seat, pl, view, ctx, {role})  wonder board, tucked cards under it.
//   renderCity(p, view, ctx, {role})       one seat's panel.
//   renderHand(p, view, ctx, {interactive}) the perspective seat's hand; under
//                                          each card its price (play) or the
//                                          bot's odds of playing it (replay).
//   renderChooser(p, view, ctx, {interactive}) play: the selected card in
//                                          words and Build / Wonder stage /
//                                          Discard, or the payment splits.
//   renderStatus(view, ctx)                the bar.
//   renderTable(view, ctx, opts)           the whole stage.
//
// Play mode: the generic shell calls
//   renderPlay(container, view, ctx, {seat, onAct, locked, waiting, final})
// with a play view (replay_plugin.py play_view: other seats' hands, held
// picks, tucked cards and discard faces are already removed server-side).
// Hand cards become selectable (click / Enter); the chooser then offers the
// card's legal moves from view.players[seat].legal (Build with its price,
// Build free, Wonder stage, Discard +3; impossible ones disabled with the
// reason from .blocked); a pay decision shows the payment splits
// (.pay_options, cheapest first); for Halikarnassos the discard options take
// the hand's place. Each choice calls onAct(action_index). Keys: 1-7 select
// a card, B / W / D (or Enter: build) play it.
// seat null = spectator: the public view (no hands, no choices), locked,
// with a "view from" switch.
//
// Phone: below PHONE_W (820 px) container width the stage is replaced by a
// vertical layout (renderPhone, see "phone layout" below) for replay, play
// and spectating alike; the switch follows the container's ResizeObserver.

import { hush, sound } from "./sound.js";

export const SOUNDS = ["card", "tuck", "build", "coin", "shuffle", "attack", "round", "turn", "won", "lost"];
// a sound of the step being shown, `t` ms from now; the home page's table is silent
const cue = (name, t) => { if (!ui.demo) sound(name, t); };

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => (
  { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const ROMAN = ["I", "II", "III", "IV", "V"];
const STAGE_W = 1280;
const STAGE_H = 760;
const DEMO_PHONE_W = 560;
const MIN_H = 720;      // the least height the rows fit in, in stage pixels
const PHONE_H = 450;   // ... or below this height: the same with the hand beside the seats, for a phone on its side
const PHONE_W = 820;   // below this container width: the vertical phone layout
const COLOR_NAMES = {
  brown: "raw material", grey: "manufactured good", blue: "civilian", yellow: "commercial",
  red: "military", green: "science", purple: "guild", wonder_stages: "wonder stage",
};
const RAW = ["wood", "stone", "clay", "ore"];
const RARE = ["glass", "papyrus", "loom"];
const KIND_TAG = { build: "Build", build_free: "Build free", wonder: "Wonder", discard: "Discard +3" };
const CARD_SIZE = { pop: 100 };
const RES_NAME = { wood: "Wood", stone: "Stone", clay: "Clay", ore: "Ore", glass: "Glass", papyrus: "Papyrus", loom: "Loom" };

// Every rule of seven_wonders.css applies only inside this class, so everything
// the renderer adds to a page sits in an element that has it.
const ROOT = "game-seven_wonders";

// ---------------------------------------------------------------- module state
const ui = {
  demo: null,         // replay on a page of its own: {odds, reveal}, see render()
  viewAs: 0,          // perspective seat
  locked: false,      // play: the seat has nothing to do (shown, not interactive)
  showHands: false,   // replay: opponents' hands face up
  discardOpen: false,
  peek: null,         // the far seat whose whole city is open (four players or more)
  mode: "replay",     // "replay" | "play"
  onAction: null,
  selected: null,     // play mode: selected hand card id
  container: null,
  view: null,
  ctx: null,
  zoom: 1,
  w: STAGE_W,         // the stage's size in its own pixels, see fit()
  h: STAGE_H,
  final: null,        // the score table once the game is over (from the shell)
  odds: null,         // replay: this step's annotation rows, shown under the hand
  sent: null,         // play: the move just sent, until the server's next view
  ro: null,
  spectator: false,   // play: watching a room without a seat (view has no hand)
  phone: false,       // container narrower than PHONE_W: vertical layout
  expandFlip: new Set(),  // phone: seats whose strip is toggled from its default
  drawnAs: "",        // perspective of the table on screen (see perspective())
  waiting: null,      // play: seats still to choose (from the shell's status), or null
};

export function setInteraction({ mode = "replay", seat, onAction = null } = {}) {
  ui.mode = mode;
  ui.onAction = onAction;
  if (seat !== undefined) ui.viewAs = seat;
  rerender();
}

// ---------------------------------------------------------------- icons
// One inline sprite, our own simple drawings (24×24 boxes).
const OCT = "M7 1h10l6 6v10l-6 6H7l-6-6V7z";
const SPRITE = `<svg xmlns="http://www.w3.org/2000/svg" style="position:absolute;width:0;height:0" aria-hidden="true"><defs>
<symbol id="sw-wood" viewBox="0 0 24 24"><circle cx="12" cy="12" r="11" fill="#4d7a31" stroke="#24401a"/><g fill="#e8c78c" stroke="#6b4320"><circle cx="8" cy="15" r="3.4"/><circle cx="15.5" cy="15" r="3.4"/><circle cx="11.8" cy="8.6" r="3.4"/></g><g fill="#a8743c"><circle cx="8" cy="15" r="1.1"/><circle cx="15.5" cy="15" r="1.1"/><circle cx="11.8" cy="8.6" r="1.1"/></g></symbol>
<symbol id="sw-stone" viewBox="0 0 24 24"><circle cx="12" cy="12" r="11" fill="#7d858c" stroke="#3b4146"/><path d="M4.5 15.5 7.5 8h9.5l2.5 6.5-4 3H7.5z" fill="#dfe3e6" stroke="#454b50"/><path d="M7.5 8l2 4h9.8M9.5 12l-2 5.5" fill="none" stroke="#9aa1a7"/></symbol>
<symbol id="sw-clay" viewBox="0 0 24 24"><circle cx="12" cy="12" r="11" fill="#c45a25" stroke="#6e2a0c"/><path d="M4.5 12h15v5h-15zM6.5 7h11v5h-11z" fill="#f2a46f" stroke="#7a3010"/><path d="M12 12v5M9 7v5M15 7v5" stroke="#7a3010"/></symbol>
<symbol id="sw-ore" viewBox="0 0 24 24"><circle cx="12" cy="12" r="11" fill="#35343c" stroke="#121216"/><path d="M4.5 17.5 8.5 8l5 2.5 2-2 4 9z" fill="#8c8b98" stroke="#1d1d22"/><path d="M9.5 10.5l2.2-.7.5 2.4zM14.5 12l1.5-1 .6 2z" fill="#f5df8e"/></symbol>
<symbol id="sw-glass" viewBox="0 0 24 24"><path d="${OCT}" fill="#2783bf" stroke="#0e4466"/><path d="M10 4.5h4v3c3 1.8 4.2 4.8 3.3 8-.8 3-9.8 3-10.6 0-.9-3.2.3-6.2 3.3-8z" fill="#c4e9fb" stroke="#0f4f78"/></symbol>
<symbol id="sw-papyrus" viewBox="0 0 24 24"><path d="${OCT}" fill="#b98f52" stroke="#5f4219"/><path d="M5.5 6.5h12v11h-12z" fill="#f3e1b6" stroke="#6b4b1e"/><path d="M8 10h7M8 12.5h7M8 15h4.5" stroke="#6b4b1e"/></symbol>
<symbol id="sw-loom" viewBox="0 0 24 24"><path d="${OCT}" fill="#963170" stroke="#4d0f37"/><path d="M4.5 9c4.5-3.4 10.5 3.4 15 0v8c-4.5 3.4-10.5-3.4-15 0z" fill="#f3b8dc" stroke="#5a1240"/></symbol>
<symbol id="sw-shield" viewBox="0 0 24 24"><path d="M12 1.8 20.5 5v6.2c0 5.3-3.8 9.2-8.5 11-4.7-1.8-8.5-5.7-8.5-11V5z" fill="#c0392b" stroke="#5c120b" stroke-width="1.2"/><path d="M12 4.5v15M6.5 10h11" stroke="#f3c9a0" stroke-width="1.6"/></symbol>
<symbol id="sw-compass" viewBox="0 0 24 24"><circle cx="12" cy="12" r="11" fill="#efe4c8" stroke="#2f7a3b" stroke-width="1.4"/><path d="M12 5 7.2 19M12 5l4.8 14M8.7 14.6h6.6" stroke="#23211c" stroke-width="1.8" fill="none" stroke-linecap="round"/><circle cx="12" cy="5" r="1.7" fill="#23211c"/></symbol>
<symbol id="sw-gear" viewBox="0 0 24 24"><circle cx="12" cy="12" r="11" fill="#efe4c8" stroke="#2f7a3b" stroke-width="1.4"/><path d="M10.7 3.8h2.6l.4 2.2 1.6.7 1.9-1.3 1.8 1.8-1.3 1.9.7 1.6 2.2.4v2.6l-2.2.4-.7 1.6 1.3 1.9-1.8 1.8-1.9-1.3-1.6.7-.4 2.2h-2.6l-.4-2.2-1.6-.7-1.9 1.3-1.8-1.8 1.3-1.9-.7-1.6-2.2-.4v-2.6l2.2-.4.7-1.6-1.3-1.9 1.8-1.8 1.9 1.3 1.6-.7z" fill="#23211c"/><circle cx="12" cy="12" r="2.6" fill="#efe4c8"/></symbol>
<symbol id="sw-tablet" viewBox="0 0 24 24"><circle cx="12" cy="12" r="11" fill="#efe4c8" stroke="#2f7a3b" stroke-width="1.4"/><rect x="7" y="4.8" width="10" height="14.4" rx="1.6" fill="#23211c"/><path d="M9 8.5h6M9 11h6M9 13.5h6M9 16h3.5" stroke="#efe4c8" stroke-width="1.1"/></symbol>
<symbol id="sw-laurel" viewBox="0 0 24 24"><g fill="#4f8a3a" stroke="#22431a" stroke-width=".6"><ellipse cx="5" cy="15.5" rx="1.6" ry="3" transform="rotate(-25 5 15.5)"/><ellipse cx="4" cy="10.5" rx="1.5" ry="2.8" transform="rotate(-5 4 10.5)"/><ellipse cx="5.4" cy="5.8" rx="1.4" ry="2.5" transform="rotate(25 5.4 5.8)"/><ellipse cx="8.8" cy="19.4" rx="1.6" ry="2.9" transform="rotate(-60 8.8 19.4)"/><ellipse cx="19" cy="15.5" rx="1.6" ry="3" transform="rotate(25 19 15.5)"/><ellipse cx="20" cy="10.5" rx="1.5" ry="2.8" transform="rotate(5 20 10.5)"/><ellipse cx="18.6" cy="5.8" rx="1.4" ry="2.5" transform="rotate(-25 18.6 5.8)"/><ellipse cx="15.2" cy="19.4" rx="1.6" ry="2.9" transform="rotate(60 15.2 19.4)"/></g><circle cx="12" cy="12" r="6.6" fill="#f6eed8" stroke="#22431a" stroke-width=".7"/></symbol>
<symbol id="sw-arrowL" viewBox="0 0 24 24"><path d="M15.5 4 6.5 12l9 8z" fill="currentColor"/></symbol>
<symbol id="sw-arrowR" viewBox="0 0 24 24"><path d="M8.5 4l9 8-9 8z" fill="currentColor"/></symbol>
<symbol id="sw-arrowD" viewBox="0 0 24 24"><path d="M4 8.5h16l-8 9z" fill="currentColor"/></symbol>
<symbol id="sw-stage" viewBox="0 0 24 24"><path d="M2.5 20.5h19l-2.6-5H5.1zM6.4 14h11.2l-2.4-4.4H8.8zM9.8 8.2h4.4L12 3.6z" fill="#e2c27a" stroke="#5a4214" stroke-width=".9"/></symbol>
<symbol id="sw-card" viewBox="0 0 24 24"><rect x="5.5" y="2.5" width="13" height="19" rx="1.8" fill="#f3e1b6" stroke="#4b3520" stroke-width="1.2"/></symbol>
<symbol id="sw-seventh" viewBox="0 0 24 24"><rect x="3" y="4" width="11" height="16" rx="1.6" fill="#c9b68f" stroke="#4b3520"/><rect x="9" y="2.5" width="12" height="17" rx="1.6" fill="#f3e1b6" stroke="#4b3520" stroke-width="1.2"/><text x="15" y="15.5" text-anchor="middle" font-size="10" font-weight="700" font-family="Georgia,serif" fill="#4b3520">7</text></symbol>
<symbol id="sw-fromdiscard" viewBox="0 0 24 24"><path d="M3 17.5h13l-2 3.5H5zM3.5 14.5h13l-1.5 3H5z" fill="#8a7458" stroke="#3b2a1a" stroke-width=".8"/><rect x="11" y="2" width="10" height="13" rx="1.4" fill="#f3e1b6" stroke="#4b3520" stroke-width="1.1"/><path d="M16 12V5.5M13.5 8l2.5-2.5L18.5 8" fill="none" stroke="#2f7a3b" stroke-width="1.6"/></symbol>
<symbol id="sw-free" viewBox="0 0 24 24"><rect x="5.5" y="2.5" width="13" height="19" rx="1.8" fill="#f3e1b6" stroke="#4b3520" stroke-width="1.2"/><circle cx="12" cy="12" r="4.6" fill="#e9b949" stroke="#8a5c12"/><path d="M8 16 16 8" stroke="#b8352a" stroke-width="1.8"/></symbol>
<symbol id="sw-check" viewBox="0 0 24 24"><path d="M5 12.5l4.5 4.5L19 7.5" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/></symbol>
<symbol id="sw-sun" viewBox="0 0 24 24"><circle cx="12" cy="12" r="5" fill="#f6c851"/><g stroke="#f6c851" stroke-width="2" stroke-linecap="round"><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1 7 17M17 7l2.1-2.1"/></g></symbol>
<symbol id="sw-moon" viewBox="0 0 24 24"><path d="M15.5 3.5a8.6 8.6 0 1 0 5 13.8A7.2 7.2 0 0 1 15.5 3.5z" fill="#d8dcf2"/></symbol>
<g id="sw-chains">
<symbol id="sw-ch-hammer" viewBox="0 0 24 24"><path d="M5 19.5 13.5 11M10.5 7.5l5.5-3.3 3.6 3.6-3.3 5.5z" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linejoin="round"/></symbol>
<symbol id="sw-ch-water_drop" viewBox="0 0 24 24"><path d="M12 3c-4 6-6 9-6 12a6 6 0 0 0 12 0c0-3-2-6-6-12z" fill="currentColor"/></symbol>
<symbol id="sw-ch-star" viewBox="0 0 24 24"><path d="M12 2.5l2.8 6.3 6.8.6-5.2 4.5 1.6 6.7L12 17l-6 3.6 1.6-6.7-5.2-4.5 6.8-.6z" fill="currentColor"/></symbol>
<symbol id="sw-ch-mask" viewBox="0 0 24 24"><path d="M4.5 5.5h15v6a7.5 7.5 0 0 1-15 0z" fill="currentColor"/><path d="M7.5 10h3M13.5 10h3M9.5 15c1.6 1.2 3.4 1.2 5 0" stroke="#fff6e2" stroke-width="1.6" fill="none" stroke-linecap="round"/></symbol>
<symbol id="sw-ch-camel" viewBox="0 0 24 24"><path d="M3 12.5c1-2.4 2.6-3.2 3.8-2.2l1.2-2.8c1.3-1.6 2.7-1.6 3.6.4.8-1.6 2.6-1.6 3.4.4l.8 2.6h2.4l1.8-2.4 1 1-1.8 3.6v7.4h-1.6v-5h-6.8v5H8.2v-6.6L6 14.2z" fill="currentColor"/></symbol>
<symbol id="sw-ch-market_stall" viewBox="0 0 24 24"><path d="M3.5 9.5h17L18 4.5H6z" fill="currentColor"/><path d="M5.8 9.5v10.5M18.2 9.5v10.5M3.5 20h17M8.5 14h7" stroke="currentColor" stroke-width="2" fill="none"/></symbol>
<symbol id="sw-ch-horseshoe" viewBox="0 0 24 24"><path d="M6.5 4v7.5a5.5 5.5 0 0 0 11 0V4" fill="none" stroke="currentColor" stroke-width="3.4" stroke-linecap="round"/></symbol>
<symbol id="sw-ch-mortar" viewBox="0 0 24 24"><path d="M4 11.5h16a8 8 0 0 1-16 0z" fill="currentColor"/><path d="M15 2.5 11.5 11.5" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"/></symbol>
<symbol id="sw-ch-target" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.5" fill="none" stroke="currentColor" stroke-width="2.2"/><circle cx="12" cy="12" r="4.2" fill="none" stroke="currentColor" stroke-width="2.2"/><circle cx="12" cy="12" r="1.4" fill="currentColor"/></symbol>
<symbol id="sw-ch-lamp" viewBox="0 0 24 24"><path d="M3 14.5c1.5-3 9.5-3.5 13-1l4.5-2.5-2.5 5c-4 3.5-12.5 3-15-1.5z" fill="currentColor"/><path d="M5.5 11c.5-2.5 2.5-4 1.5-7 2.5 2 3 4.5 1.5 7z" fill="currentColor"/></symbol>
<symbol id="sw-ch-scales" viewBox="0 0 24 24"><path d="M12 3.5v15.5M5 7.5h14M8 20h8" stroke="currentColor" stroke-width="2" fill="none"/><path d="M5 7.5 2 14h6zM19 7.5 16 14h6z" fill="currentColor"/></symbol>
<symbol id="sw-ch-book" viewBox="0 0 24 24"><path d="M3 5h7a2 2 0 0 1 2 2v13a2 2 0 0 0-2-1.5H3zM21 5h-7a2 2 0 0 0-2 2v13a2 2 0 0 1 2-1.5h7z" fill="currentColor"/></symbol>
<symbol id="sw-ch-lighthouse" viewBox="0 0 24 24"><path d="M8.5 21.5 10 9.5h4l1.5 12zM9 9.5h6l-1-2.5h-4z" fill="currentColor"/><path d="M12 2.5v2.5M5.5 5l3 2M18.5 5l-3 2" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></symbol>
<symbol id="sw-ch-barrel" viewBox="0 0 24 24"><path d="M7 3.5h10c2.4 5.6 2.4 11.4 0 17H7c-2.4-5.6-2.4-11.4 0-17z" fill="currentColor"/><path d="M5.6 9h12.8M5.6 15h12.8" stroke="#fff6e2" stroke-width="1.4"/></symbol>
<symbol id="sw-ch-tower" viewBox="0 0 24 24"><path d="M6 21.5v-14h2v-3h2.4v3h3.2v-3H16v3h2v14z" fill="currentColor"/><path d="M10.5 21.5v-4a1.5 1.5 0 0 1 3 0v4" fill="#fff6e2"/></symbol>
<symbol id="sw-ch-helmet" viewBox="0 0 24 24"><path d="M4.5 18v-5.5a7.5 7.5 0 0 1 15 0V18h-4.5v-5h-6v5z" fill="currentColor"/><path d="M12 2.5v3" stroke="currentColor" stroke-width="2.6"/></symbol>
<symbol id="sw-ch-lightning" viewBox="0 0 24 24"><path d="M13.5 2 5 13.5h6L9.5 22 19 9.5h-6.2z" fill="currentColor"/></symbol>
<symbol id="sw-ch-torch" viewBox="0 0 24 24"><path d="M9.5 10.5h5l-1.4 11h-2.2z" fill="currentColor"/><path d="M12 2c3.2 2.8 3.4 6 0 8-3.4-2-3.2-5.2 0-8z" fill="currentColor"/></symbol>
<symbol id="sw-ch-saw" viewBox="0 0 24 24"><path d="M2.5 13h19v4.5h-19z" fill="currentColor"/><path d="M2.5 13l1.6-3 1.6 3 1.6-3 1.6 3 1.6-3 1.6 3 1.6-3 1.6 3 1.6-3 1.6 3 1.6-3 1.6 3" fill="currentColor"/></symbol>
<symbol id="sw-ch-planet" viewBox="0 0 24 24"><circle cx="12" cy="12" r="5.5" fill="currentColor"/><ellipse cx="12" cy="12" rx="10" ry="3.4" transform="rotate(-20 12 12)" fill="none" stroke="currentColor" stroke-width="1.6"/></symbol>
<symbol id="sw-ch-pillars" viewBox="0 0 24 24"><path d="M3.5 7.5 12 3l8.5 4.5z" fill="currentColor"/><path d="M4 20.5h16M7 9v10M12 9v10M17 9v10" stroke="currentColor" stroke-width="2.4"/></symbol>
<symbol id="sw-ch-scroll" viewBox="0 0 24 24"><path d="M6 4h11a2.5 2.5 0 0 1 0 5h-1v9.5a2.5 2.5 0 0 1-2.5 2.5H6a2.5 2.5 0 0 1 0-5h1V6.5A2.5 2.5 0 0 1 6 4z" fill="currentColor"/><path d="M9.5 10h4M9.5 13h4" stroke="#fff6e2" stroke-width="1.3"/></symbol>
<symbol id="sw-ch-lyre" viewBox="0 0 24 24"><path d="M7 3.5C4 8 5.5 14 9.5 16h5c4-2 5.5-8 2.5-12.5" fill="none" stroke="currentColor" stroke-width="2.2"/><path d="M9 16v4.5h6V16M10.4 7v9M12 6v10M13.6 7v9" stroke="currentColor" stroke-width="1.4" fill="none"/></symbol>
<symbol id="sw-ch-feather" viewBox="0 0 24 24"><path d="M20 3.5C11 4.5 6.5 11 6 19c7.5-.5 13-5.5 14-15.5z" fill="currentColor"/><path d="M3.5 21.5 13 11" stroke="currentColor" stroke-width="1.6"/></symbol>
</g>
</defs></svg>`;

const icon = (name, cls = "") => `<svg class="ic ${cls}" aria-hidden="true"><use href="#sw-${name}"/></svg>`;
const coin = (n, cls = "") => `<span class="coin ${cls}" title="${n} coin${n === 1 ? "" : "s"}"><b>${n}</b></span>`;
const laurel = (n, cls = "") => `<span class="laurel ${cls}" title="${n} victory point${n === 1 ? "" : "s"}">${icon("laurel")}<b>${n}</b></span>`;
const chip = (color, cls = "") => `<span class="cchip k-${color} ${cls}" title="${esc(COLOR_NAMES[color] || color)} cards"></span>`;
const ofIcon = (of) => (of === "wonder_stages" ? icon("stage", "of-stage") : chip(of));
const res = (r, cls = "") => `<span class="res ${cls}" title="${esc(r)}">${icon(r)}</span>`;
const scopeArrows = (scope, inner) => {
  if (scope === "neighbors") return `${icon("arrowL", "dir")}${inner}${icon("arrowR", "dir")}`;
  if (scope === "self_and_neighbors") return `${icon("arrowL", "dir")}${icon("arrowD", "dir")}${inner}${icon("arrowR", "dir")}`;
  return inner;
};
const chainTok = (sym, kind) => `<span class="chn chn-${kind}" title="${
  kind === "in" ? "Free if you own a card with" : "Lets you build later, free:"} ${esc(sym.replace(/_/g, " "))}">${icon(`ch-${sym}`)}</span>`;

// ---------------------------------------------------------------- effects → icons
function costIcons(cost) {
  const out = [];
  if (cost?.coin) out.push(coin(cost.coin, "cost-coin"));
  for (const [r, k] of Object.entries(cost || {})) {
    if (r === "coin") continue;
    for (let i = 0; i < k; i++) out.push(res(r, "cost-res"));
  }
  return out.join("");
}

function effectIcons(effects) {
  // merge what reads as one group on a real card
  const parts = [];
  const list = [...effects];
  // Sawmill & co: two single-resource produce effects → "wood wood"
  const singles = list.filter((e) => e.type === "produce" && e.resources.length === 1);
  if (singles.length === list.length && singles.length > 1) {
    return `<span class="eg">${singles.map((e) => res(e.resources[0], "big2")).join("")}</span>`;
  }
  // coins_per + vp_per of the same thing (Lighthouse, Haven, Arena, ...)
  const cp = list.find((e) => e.type === "coins_per");
  const vp = list.filter((e) => e.type === "vp_per");
  if (cp && vp.length === 1 && vp[0].of === cp.of && vp[0].scope === cp.scope) {
    return `<span class="eg per">${scopeArrows(cp.scope, ofIcon(cp.of))}</span>
            <span class="eg">${coin(cp.n, "big")}${laurel(vp[0].n, "big")}</span>`;
  }
  // several vp_per with the same n (Shipowners)
  if (vp.length > 1 && vp.length === list.length && vp.every((e) => e.n === vp[0].n && e.scope === vp[0].scope)) {
    return `<span class="eg per">${scopeArrows(vp[0].scope, vp.map((e) => ofIcon(e.of)).join(""))}</span>
            <span class="eg">${laurel(vp[0].n, "big")}</span>`;
  }
  for (const e of list) parts.push(effectIcon(e));
  return parts.join("");
}

function effectIcon(e) {
  switch (e.type) {
    case "produce": {
      const many = e.resources.length;
      const size = many >= 4 ? "small" : many === 3 ? "mid" : "big";
      const icons = e.resources.map((r) => res(r, size)).join(`<i class="or">/</i>`);
      return `<span class="eg prod${e.tradable ? "" : " untradable"}" title="${many > 1 ? "Produces one of these" : "Produces"}${e.tradable ? "" : " (for you only, not sold to neighbours)"}">${icons}</span>`;
    }
    case "vp": return `<span class="eg">${laurel(e.n, "big")}</span>`;
    case "coins": return `<span class="eg">${coin(e.n, "big")}</span>`;
    case "shields": return `<span class="eg shields" title="${e.n} shield${e.n > 1 ? "s" : ""}">${icon("shield", "big").repeat(e.n)}</span>`;
    case "science": return `<span class="eg" title="Science: ${esc(e.symbol)}">${icon(e.symbol, "big sci")}</span>`;
    case "science_choice":
      return `<span class="eg" title="Science: any one symbol, chosen at the end">${
        ["compass", "gear", "tablet"].map((s) => icon(s, "sci mid")).join(`<i class="or">/</i>`)}</span>`;
    case "trade_discount": {
      const kinds = e.kinds === "rare" ? RARE : RAW;
      const L = e.directions.includes("left") ? icon("arrowL", "dir") : "";
      const R = e.directions.includes("right") ? icon("arrowR", "dir") : "";
      return `<span class="eg trade" title="Buy ${e.kinds === "rare" ? "manufactured goods" : "raw materials"} for 1 coin from the ${e.directions.join(" and ")} neighbour${e.directions.length > 1 ? "s" : ""}">
        <span class="trade-top">${L}${coin(1, "small")}${R}</span>
        <span class="trade-res">${kinds.map((r) => res(r, "tiny")).join("")}</span></span>`;
    }
    case "coins_per":
      return `<span class="eg per" title="Now: ${e.n} coin per ${esc(COLOR_NAMES[e.of] || e.of)}">${scopeArrows(e.scope, ofIcon(e.of))}${coin(e.n, "mid")}</span>`;
    case "vp_per":
      return `<span class="eg per" title="End: ${e.n} VP per ${esc(COLOR_NAMES[e.of] || e.of)}">${scopeArrows(e.scope, ofIcon(e.of))}${laurel(e.n, "mid")}</span>`;
    case "decorators":
      return `<span class="eg" title="7 VP if your wonder is complete">${icon("stage", "big")}${icon("check", "ok")}${laurel(7, "mid")}</span>`;
    case "play_seventh_card":
      return `<span class="eg" title="Play the seventh card of each Age">${icon("seventh", "big")}</span>`;
    case "build_from_discard":
      return `<span class="eg" title="Build a card from the discard pile for free">${icon("fromdiscard", "big")}</span>`;
    case "free_first_of_each_color":
      return `<span class="eg" title="Build the first card of each colour for free">${icon("free", "big")}<span class="rainbow"></span></span>`;
    case "free_first_of_age":
      return `<span class="eg" title="Build the first card of each Age for free">${icon("free", "big")}<b class="fl">1st</b></span>`;
    case "free_last_of_age":
      return `<span class="eg" title="Build the last card of each Age for free">${icon("free", "big")}<b class="fl">last</b></span>`;
    default:
      return `<span class="eg">${esc(e.type)}</span>`;
  }
}

// ---------------------------------------------------------------- cards
// Our own card face (not the publisher's layout): the type colour is the
// frame and header, with a per-type woven motif; the name sits in the header,
// the cost on a tag just under it (always the same spot), the effect as one
// big icon group on a parchment plaque with a short caption, and the chain
// symbols on the footer: "free with" on the left, "unlocks" on the right.
function cardInfo(ctx, id) {
  return ctx.cards[id] || { name: id, color: "grey", tip: id, age: 1, effects: [], cost_data: {},
    chain_in: [], chain_out: [], label: "", text: [], kind: "" };
}

function costTag(cost) {
  const icons = costIcons(cost);
  return icons ? `<span class="c-cost">${icons}</span>` : `<span class="c-cost free">Free</span>`;
}

const noTitles = (html) => html.replace(/ title="[^"]*"/g, "");

// tip: hover / tap for the card in words (off where a panel says it already).
export function renderCard(id, ctx, opts = {}) { return noTitles(cardFace(id, ctx, opts)); }

function cardFace(id, ctx, { size = "city", cls = "", tag = "", odds = null, interactive = false, tip: hasTip = true, attrs = "" } = {}) {
  const c = cardInfo(ctx, id);
  const chainIn = (c.chain_in || []).map((s) => chainTok(s, "in")).join("");
  const chainOut = (c.chain_out || []).map((s) => chainTok(s, "out")).join("");
  const nEff = (c.effects || []).length;
  const nm = c.name.length;
  return `<div class="card k-${c.color} sz-${size}${interactive ? " is-interactive" : ""} ${cls}" data-card="${esc(id)}" ${hasTip ? `data-tip-card="${esc(id)}"` : ""}
      ${interactive ? `tabindex="0" role="button" data-action-card="${esc(id)}" aria-label="${esc(`${c.name}: ${c.label}`)}"` : `aria-label="${esc(`${c.name}: ${c.label}`)}"`} ${attrs}>
    <div class="c-head${nm > 15 ? " xlong" : nm > 11 ? " long" : ""}"><span class="c-name">${esc(c.name)}</span><span class="c-age">${ROMAN[(c.age || 1) - 1]}</span></div>
    ${costTag(c.cost_data)}
    <div class="c-plaque">
      <div class="c-eff n${Math.min(nEff, 3)}">${effectIcons(c.effects || [])}</div>
      <div class="c-label">${esc(c.label)}</div>
    </div>
    ${chainIn || chainOut ? `<div class="c-foot"><span class="c-in">${chainIn}</span><span class="c-out">${chainOut}</span></div>` : ""}
    ${tag ? `<span class="c-tag">${esc(tag)}</span>` : ""}${odds ? oddsTag(odds) : ""}
  </div>`;
}

// A built card in a city: a compact colour strip with its effect icon and name.
export function renderChip(id, ctx, { cls = "", attrs = "" } = {}) {
  const c = cardInfo(ctx, id);
  return noTitles(`<div class="chip k-${c.color} ${cls}" data-card="${esc(id)}" data-tip-card="${esc(id)}" tabindex="0"
      aria-label="${esc(`${c.name}: ${c.label}`)}" ${attrs}>
    <span class="chip-eff">${effectIcons(c.effects || [])}</span>
    <span class="chip-name${c.name.length > 13 ? " long" : ""}">${esc(c.name)}</span>
  </div>`);
}

export function renderBack(age, { cls = "", attrs = "" } = {}) {
  return `<div class="back age-${age} ${cls}" ${attrs}><span>${ROMAN[age - 1]}</span></div>`;
}

export function renderTab(id, ctx, { cls = "", tag = "" } = {}) {
  const c = cardInfo(ctx, id);
  return `<div class="tab k-${c.color} ${cls}" data-card="${esc(id)}" data-tip-card="${esc(id)}">
    <span class="tab-name">${esc(c.name)}</span>${tag ? `<span class="tab-tag">${esc(tag)}</span>` : ""}</div>`;
}

// ---------------------------------------------------------------- tooltip
// One styled tooltip for every card face, city strip, hand tab and wonder
// stage ([data-tip-card] / [data-tip-stage="seat,i"]): the card drawn large
// beside its rules in plain English. Mouse: hover. Keyboard: focus. Touch:
// tap (a second tap elsewhere closes it). Lives in <body>, outside the zoomed
// table, so it is always full size.
const tip = { el: null, target: null, ctx: null, timer: null };

function chainLines(c) {
  const out = [];
  for (const [sym, names] of Object.entries(c.chain_from || {})) {
    if (names.length) out.push(`<p class="tip-chain">${chainTok(sym, "in")}<span>Free to build if you already have <b>${names.map(esc).join("</b> or <b>")}</b>.</span></p>`);
  }
  for (const [sym, names] of Object.entries(c.chain_to || {})) {
    if (names.length) out.push(`<p class="tip-chain">${chainTok(sym, "out")}<span>Later lets you build <b>${names.map(esc).join("</b> and <b>")}</b> for free.</span></p>`);
  }
  return out.join("");
}

export function cardTipHtml(id, ctx) {
  const c = cardInfo(ctx, id);
  return `<div class="tip-face">${renderCard(id, ctx, { size: "tip" })}</div>
    <div class="tip-body">
      <h4>${esc(c.name)}</h4>
      <p class="tip-kind k-${c.color}"><span class="tip-swatch"></span>Age ${ROMAN[(c.age || 1) - 1]} · ${esc(c.kind || c.color)} card (${esc(c.color)})</p>
      <p class="tip-cost">${esc(c.cost_text || c.cost)}</p>
      ${(c.text || []).map((t) => `<p>${esc(t)}</p>`).join("")}
      ${chainLines(c)}
    </div>`;
}

export function stageTipHtml(seat, i, built) {
  const st = seat.stages[i];
  return `<div class="tip-body wide">
      <h4>${esc(seat.wonder)} <small>${seat.side === "day" ? "day" : "night"} side · stage ${ROMAN[i]} of ${seat.stages.length}</small></h4>
      ${built === null ? "" : `<p class="tip-kind"><b>${built ? "Built" : "Not built yet"}</b></p>`}
      <p class="tip-cost">${esc(st.cost_text || st.cost)} Pay it and tuck any card from your hand under the board.</p>
      ${(st.text || []).map((t) => `<p>${esc(t)}</p>`).join("")}
    </div>`;
}

function tipContent(t, ctx) {
  if (t.dataset.tipCard) return cardTipHtml(t.dataset.tipCard, ctx);
  if (t.dataset.tipStage && ctx.seats) {
    const [seat, i] = t.dataset.tipStage.split(",").map(Number);
    return stageTipHtml(ctx.seats[seat], i, t.classList.contains("built"));
  }
  if (t.dataset.tipStageRef && ctx.stageRef) {
    const ref = ctx.stageRef(t.dataset.tipStageRef);
    return ref ? stageTipHtml(ref.seat, ref.i, null) : "";
  }
  return "";
}

function placeTip(t) {
  const el = tip.el;
  const r = t.getBoundingClientRect();
  const vw = document.documentElement.clientWidth;
  const vh = document.documentElement.clientHeight;
  const w = el.offsetWidth;
  const h = el.offsetHeight;
  const gap = 10;
  let x;
  let y = r.top + r.height / 2 - h / 2;
  if (r.right + gap + w <= vw - 6) x = r.right + gap;            // right of it
  else if (r.left - gap - w >= 6) x = r.left - gap - w;          // left of it
  else {                                                          // above / below
    x = Math.max(6, Math.min(vw - w - 6, r.left + r.width / 2 - w / 2));
    y = r.top - gap - h >= 6 ? r.top - gap - h : r.bottom + gap;
  }
  y = Math.max(6, Math.min(vh - h - 6, y));
  el.style.left = `${Math.round(x)}px`;
  el.style.top = `${Math.round(y)}px`;
}

function showTip(t, ctx) {
  if (!ctx) return;
  const html = tipContent(t, ctx);
  if (!html) return;
  if (!tip.el) {
    tip.el = document.createElement("div");
    tip.el.className = `${ROOT} sw-tip`;
    tip.el.setAttribute("role", "tooltip");
    tip.el.id = "sw-tip";
    document.body.appendChild(tip.el);
  }
  tip.target = t;
  tip.el.innerHTML = html;
  tip.el.hidden = false;
  tip.el.classList.toggle("is-stage", !t.dataset.tipCard);
  t.setAttribute("aria-describedby", "sw-tip");
  placeTip(t);
}

export function hideTip() {
  clearTimeout(tip.timer);
  if (tip.target) tip.target.removeAttribute("aria-describedby");
  tip.target = null;
  if (tip.el) tip.el.hidden = true;
}

const TIP_SEL = "[data-tip-card], [data-tip-stage], [data-tip-stage-ref]";

// Wire tooltips for everything under `root`; getCtx() returns the card
// catalog / seats in use.
export function attachTips(root, getCtx) {
  if (root.dataset.tips) return;
  root.dataset.tips = "1";
  let touch = false;
  root.addEventListener("pointerdown", (e) => { touch = e.pointerType !== "mouse"; }, true);
  root.addEventListener("pointerover", (e) => {
    if (e.pointerType !== "mouse") return;
    const t = e.target.closest(TIP_SEL);
    if (!t || t === tip.target) return;
    clearTimeout(tip.timer);
    tip.timer = setTimeout(() => showTip(t, getCtx()), tip.target ? 0 : 140);
  });
  root.addEventListener("pointerout", (e) => {
    if (e.pointerType !== "mouse") return;
    const t = e.target.closest(TIP_SEL);
    if (t && !t.contains(e.relatedTarget)) hideTip();
  });
  root.addEventListener("focusin", (e) => {
    const t = e.target.closest?.(TIP_SEL);
    if (t && !touch) showTip(t, getCtx());
  });
  root.addEventListener("focusout", () => { if (!touch) hideTip(); });
  root.addEventListener("click", (e) => {
    if (!touch) return;
    const t = e.target.closest(TIP_SEL);
    if (t && t.isConnected && t !== tip.target) showTip(t, getCtx());
    else hideTip();
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") hideTip(); });
  window.addEventListener("scroll", hideTip, true);
  window.addEventListener("resize", hideTip);
}

// ---------------------------------------------------------------- wonder board
// Each board carries a small painted scene of its wonder (our own drawings, in
// the spirit of the printed boards: the monument centred in a landscape, the
// stage slots along the bottom). viewBox 400×120, ground line at y≈68; the
// stage slots cover everything below y≈70, the name row the top ~18 units.
// Classes pick per-wonder tones from CSS: L lit stone, S shade, D dark,
// G ground, F far hills, A foliage, B accent (gold / bronze), W water.
// The glow layer (sun or moon, flames) stays bright on the night side.
const r1 = (n) => Math.round(n * 10) / 10;
const pyramid = (ax, ay, x1, x2, sx, y = 68) =>
  `<path class="L" d="M${ax} ${ay}L${x1} ${y}H${sx}Z"/><path class="S" d="M${ax} ${ay}L${sx} ${y}H${x2}Z"/>`;
const palm = (x, y = 68, h = 26, k = 1) => {
  const t = y - h;
  return `<path class="D" d="M${x - 1.5} ${y}Q${x - 3 * k} ${y - h / 2} ${x + 1} ${t}h2.4Q${x - 0.6 * k} ${y - h / 2} ${x + 1.5} ${y}Z"/>
    <path class="A" d="M${x + 2} ${t}q-11-5-18 3q8-6 18-3zM${x + 2} ${t}q11-5 18 3q-8-6-18-3zM${x + 2} ${t}q-7-10-15-9q9 1 15 9zM${x + 2} ${t}q7-10 15-9q-9 1-15 9zM${x + 2} ${t}q-2-9 1-13q-1 7-1 13z"/>`;
};
const cypress = (x, y = 68, h = 30, w = 5) => `<path class="A" d="M${x} ${y}q-${w} -${h * 0.45} 0-${h}q${w} ${h * 0.55} 0 ${h}z"/>`;
const olive = (x, y = 68) => `<path class="D" d="M${x - 1} ${y}l1-12h2l1 12z"/><g class="A"><circle cx="${x - 6}" cy="${y - 15}" r="7"/><circle cx="${x + 4}" cy="${y - 18}" r="8"/><circle cx="${x + 9}" cy="${y - 12}" r="6"/><circle cx="${x - 1}" cy="${y - 10}" r="6"/></g>`;
const waves = (y0, y1, step = 6) => {
  let d = "";
  for (let y = y0, i = 0; y <= y1; y += step, i++) for (let x = (i % 2) * 14; x < 400; x += 28) d += `M${x} ${y}q4-2 8 0`;
  return `<path class="Wl" d="${d}"/>`;
};
const columns = (x0, x1, n, top, bot, w) => {
  let s = "";
  for (let i = 0; i < n; i++) {
    const x = r1(x0 + (i * (x1 - x0 - w)) / (n - 1));
    s += `<rect class="L" x="${x}" y="${top}" width="${w}" height="${bot - top}"/><rect class="S" x="${r1(x + w * 0.62)}" y="${top}" width="${r1(w * 0.38)}" height="${bot - top}"/>`;
  }
  return s;
};
const steps = (x0, x1, y, n, h = 3, inset = 4) => {
  let s = "";
  for (let i = 0; i < n; i++) s += `<rect class="${i % 2 ? "S" : "L"}" x="${x0 + i * inset}" y="${y - (i + 1) * h}" width="${x1 - x0 - 2 * i * inset}" height="${h}"/>`;
  return s;
};
const temple = (x0, x1, nCols, { top = 26, ped = 6 } = {}) => {
  const mid = (x0 + x1) / 2;
  return `${steps(x0 - 8, x1 + 8, 70, 3)}
    <rect class="D" x="${x0 + 4}" y="${top}" width="${x1 - x0 - 8}" height="${61 - top}"/>
    ${columns(x0 + 4, x1 - 4, nCols, top, 61, 7)}
    <rect class="L" x="${x0}" y="${top - 5}" width="${x1 - x0}" height="5"/><rect class="S" x="${x0}" y="${top - 8}" width="${x1 - x0}" height="3"/>
    <path class="L" d="M${x0 - 3} ${top - 8}L${mid} ${ped}L${x1 + 3} ${top - 8}Z"/><path class="S" d="M${x0 + 10} ${top - 9.5}L${mid} ${ped + 3}L${x1 - 10} ${top - 9.5}Z"/>`;
};
const FAR = {
  dunes: `<path class="F" d="M0 60Q50 48 110 58T230 55T330 52T400 56V70H0Z"/>`,
  hills: `<path class="F" d="M0 58Q40 40 90 52T180 50T280 46T400 54V70H0Z"/>`,
  coast: `<path class="F" d="M0 56Q30 44 70 54L110 60H0ZM300 60Q340 46 400 50V60Z"/>`,
};
const GROUND = `<rect class="G" x="0" y="66" width="400" height="54"/>`;

const SCENES = {
  gizah: () => ({
    art: `${FAR.dunes}${GROUND}
      ${pyramid(286, 26, 236, 338, 298)}${pyramid(124, 36, 90, 160, 134)}${pyramid(205, 4, 120, 292, 224)}
      <path class="Ln" d="M187 20H222M168 34H241M148 48H261M129 62H281"/>
      ${palm(46)}${palm(64, 68, 20, -1)}${palm(354, 68, 24, -1)}`,
    glow: `<circle class="orb" cx="318" cy="46" r="8"/>`,
  }),
  babylon: () => {
    const tiers = [[108, 292, 56, 68], [126, 274, 45, 56], [144, 256, 35, 45], [162, 238, 26, 35], [182, 218, 17, 26]];
    let s = "";
    for (const [x0, x1, t, b] of tiers) {
      s += `<rect class="L" x="${x0}" y="${t}" width="${x1 - x0}" height="${b - t}"/><rect class="S" x="${x1 - 12}" y="${t}" width="12" height="${b - t}"/>`;
      for (let x = x0 + 5; x < x1 - 3; x += 9) s += `<rect class="B" x="${x}" y="${t + 1}" width="1.6" height="${r1((b - t) * (0.45 + ((x * 7) % 5) / 10))}"/>`;
      let c = "";
      for (let x = x0 + 3; x <= x1 - 3; x += 7) c += `<circle cx="${x}" cy="${t}" r="${3 + ((x * 3) % 3) * 0.6}"/>`;
      s += `<g class="A">${c}</g>`;
    }
    return {
      art: `${FAR.hills}${GROUND}<rect class="W" x="0" y="64" width="400" height="6"/>${s}
        <path class="S" d="M193 68L197 17H203L207 68Z"/><path class="Ln" d="M195 60H205M196 50H204M196.5 40H203.5M197 30H203"/>
        ${palm(52)}${palm(70, 68, 18, -1)}${palm(340)}${palm(358, 68, 21, -1)}`,
      glow: `<circle class="orb" cx="314" cy="40" r="8"/>`,
    };
  },
  alexandria: () => ({
    art: `${FAR.coast}<rect class="W" x="0" y="56" width="400" height="64"/>${waves(60, 70)}
      <path class="G" d="M140 70Q150 58 200 57Q252 58 262 70Z"/>
      <path class="L" d="M178 60L183 30H200V60Z"/><path class="S" d="M200 60V30H217L222 60Z"/>
      <path class="D" d="M190 52h4v5h-4zM190 40h4v5h-4zM206 52h4v5h-4zM206 40h4v5h-4z" opacity=".55"/>
      <rect class="L" x="179" y="27" width="42" height="3"/>
      <path class="L" d="M187 27L189 14H200V27Z"/><path class="S" d="M200 27V14H211L213 27Z"/>
      <rect class="L" x="187" y="12" width="26" height="2"/>
      <path class="L" d="M194 12V6H200V12Z"/><path class="S" d="M200 12V6H206V12Z"/>
      <path class="D" d="M288 62q16 6 34 0z"/><path class="L" d="M304 60V43L318 58Z"/><path class="S" d="M303 60V46L294 58Z"/>`,
    glow: `<circle class="fire-glow" cx="200" cy="4" r="9"/><circle class="fire" cx="200" cy="4" r="3.2"/><circle class="orb" cx="96" cy="44" r="7"/>`,
  }),
  ephesos: () => ({
    art: `${FAR.hills}${GROUND}${temple(110, 290, 10, { top: 28, ped: 4 })}
      ${cypress(62)}${cypress(74, 68, 24, 4)}${cypress(328, 68, 26, 4)}${cypress(342)}`,
    glow: `<circle class="orb" cx="356" cy="40" r="7"/>`,
  }),
  halikarnassos: () => {
    let roof = "";
    for (let i = 0; i < 6; i++) roof += `<rect class="${i % 2 ? "S" : "L"}" x="${152 + i * 6}" y="${24 - i * 2.6}" width="${96 - i * 12}" height="2.6"/>`;
    return {
      art: `${FAR.coast}<rect class="W" x="0" y="58" width="400" height="10"/>${GROUND}
        <path class="L" d="M150 68V44H236V68Z"/><path class="S" d="M236 68V44H250V68Z"/>
        <path class="Ln" d="M150 52H250M150 60H250"/>
        <rect class="D" x="152" y="31" width="96" height="13"/>${columns(152, 248, 9, 31, 44, 4.5)}
        <rect class="L" x="148" y="27" width="104" height="4"/>${roof}
        <path class="B" d="M187 9h26v2.5h-26zM189 9l2-6h3l-1 6zM196 9l2-6h3l-1 6zM203 9l2-6h3l-1 6zM209 9l1-5h4v5z"/>
        ${cypress(96)}${cypress(108, 68, 22, 4)}${cypress(292, 68, 24, 4)}${cypress(304)}`,
      glow: `<circle class="orb" cx="340" cy="40" r="7"/>`,
    };
  },
  olympia: () => ({
    art: `${FAR.hills}${GROUND}${temple(122, 278, 6, { top: 26, ped: 5 })}
      <rect class="D" x="183" y="26" width="34" height="35"/>
      <g class="B"><circle cx="200" cy="34" r="3.6"/><path d="M193.5 39h13l2.5 13h-18z"/><path d="M190 52h20v8h-20z"/><path d="M186 44h3v16h-3z" opacity=".7"/></g>
      <path class="B" d="M209.5 28.5h1.4v31h-1.4z"/>
      ${olive(58)}${olive(84)}${olive(326)}${olive(350)}`,
    glow: `<circle class="orb" cx="100" cy="42" r="7"/>`,
  }),
  rhodes: () => ({
    art: `${FAR.coast}<rect class="W" x="0" y="54" width="400" height="66"/>${waves(58, 70)}
      <path class="G" d="M156 70V50h28v20zM216 70V50h28v20z"/><path class="L" d="M156 50h28v-3h-28zM216 50h28v-3h-28z"/>
      <path class="L" d="M165 47L192 26L199 29L177 47Z"/><path class="S" d="M235 47L208 26L201 29L223 47Z"/>
      <path class="L" d="M190.5 29L193 12H200V29Z"/><path class="S" d="M200 29V12H207L209.5 29Z"/>
      <path class="L" d="M192 26.5h16v3h-16z"/>
      <path class="S" d="M206.5 14L217 3.5L220 5.5L209.5 17Z"/><path class="L" d="M193.5 15L187.5 27.5L191 28.5L196.5 17Z"/>
      <circle class="L" cx="200" cy="7.5" r="3.8"/>
      <path class="Lb" d="M200 2V0M196 3.5L194.5 1.5M204 3.5L205.5 1.5M195.5 7H193.5M204.5 7H206.5"/>
      <path class="D" d="M181 58q19 6 38 0z"/><path class="L" d="M199 56V41L212 55Z"/><path class="S" d="M198 56V44L190 55Z"/>`,
    glow: `<circle class="fire-glow" cx="219" cy="3" r="7"/><circle class="fire" cx="219" cy="3" r="2.6"/><circle class="orb" cx="330" cy="38" r="7"/>`,
  }),
};

function boardArt(wid, box = "0 0 400 120", fit = "xMidYMin slice") {
  const sc = SCENES[wid];
  if (!sc) return "";
  const { art, glow } = sc();
  return `<svg class="wb-art" viewBox="${box}" preserveAspectRatio="${fit}" aria-hidden="true">${art}</svg>
    <svg class="wb-glow" viewBox="${box}" preserveAspectRatio="${fit}" aria-hidden="true">${glow}</svg>`;
}

// One stage slot: numeral, cost, reward icons + words, built state.
export function stagePlate(st, i, { built = false, isNext = false, tuckedAge = null, attrs = "" } = {}) {
  const state = built ? "Built" : isNext ? "Building now" : "Not built";
  const wide = (st.effects || []).some((e) => (e.resources || []).length >= 3 || e.type === "science_choice");
  return noTitles(`<div class="stage${built ? " built" : ""}${isNext ? " next" : ""}${wide ? " wide-eff" : ""}" data-stage="${i}" ${attrs}
      aria-label="Stage ${ROMAN[i]}, ${esc(state)}: costs ${esc(st.cost)}; ${esc(st.label)}">
    ${built && tuckedAge ? renderBack(tuckedAge, { cls: "tucked" }) : ""}
    <div class="stage-plate">
      <span class="stage-n">${ROMAN[i]}</span>
      <span class="stage-cost">${costIcons(st.cost_data) || "<small>free</small>"}</span>
      <span class="stage-rew"><span class="stage-eff">${effectIcons(st.effects || [])}</span><span class="stage-label">${esc(st.label)}</span></span>
      ${built ? `<span class="stage-done">${icon("check")}</span>` : ""}
    </div>
  </div>`);
}

function militaryTokens(list) {
  return list.map((t) => `<span class="mtok ${t > 0 ? "win" : "loss"}" title="${t > 0 ? `Victory, +${t}` : "Defeat, −1"}">${t > 0 ? `+${t}` : "−1"}</span>`).join("");
}

function scienceTally(sci) {
  const parts = ["compass", "gear", "tablet"].filter((k) => sci[k]).map((k) =>
    `<span class="tally" title="${sci[k]} ${k}">${icon(k, "sci")}<b>${sci[k]}</b></span>`);
  if (sci.wild) parts.push(`<span class="tally" title="${sci.wild} wild science symbol${sci.wild > 1 ? "s" : ""} (any one, chosen at the end)"><span class="wildq">?</span><b>${sci.wild}</b></span>`);
  return parts.join("");
}

// One seat's wonder board: the scene, its stages along the bottom edge (cost,
// reward), and under each built stage the card that was tucked to build it,
// showing its back. DOM order is not depth: see .wcard in the .css.
export function renderWonder(seat, pl, view, ctx, { role = "me", seatIdx = 0, slim = false } = {}) {
  const wid = seat.wonder_id || seat.wonder.toLowerCase();
  const next = pl.next && pl.next.card_kind === "wonder" && (role === "me" || ui.showHands) ? pl.stages_built : -1;
  const stages = seat.stages.map((st, i) => {
    const built = i < pl.stages_built;
    const tucked = pl.wonder_cards?.[i];
    const age = pl.wonder_ages?.[i] ?? (tucked ? cardInfo(ctx, tucked).age : view.age);
    const state = built ? "Built" : i === next ? "Building now" : "Not built";
    return `<div class="ws${built ? " built" : ""}${i === next ? " next" : ""}" data-stage="${i}" data-tip-stage="${seatIdx},${i}" tabindex="0"
        aria-label="Stage ${ROMAN[i]}, ${state}: costs ${esc(st.cost)}; ${esc(st.label)}">
      ${built ? renderBack(age, { cls: "tucked" }) : ""}
      <div class="ws-plate"><span class="ws-cost">${built ? icon("check") : costIcons(st.cost_data) || "free"}</span>${stageReward(st.label, slim)}</div></div>`;
  }).join("");
  const res = RES_NAME[seat.resource] || seat.resource;
  return noTitles(`<div class="wcard w-${esc(wid)} side-${seat.side} n${seat.stages.length}">
    <div class="wc-board">${boardArt(wid, "0 0 350 120", "xMidYMin slice")}</div>
    <span class="wc-name">${esc(seat.wonder)}</span>
    <span class="wc-res" role="img" aria-label="Produces ${esc(res)}">${icon(seat.resource)}</span>
    <div class="wc-stages">${stages}</div></div>`);
}

// A stage's reward: points, coins and shields as their symbols, powers in a
// few words (the full text is in the tooltip).
const SHORT = [[" (yours only)", ""], ["Build from the discard, free", "Build from discard"],
  ["First card of each colour free", "First of each colour free"], [" card of each Age free", " card each Age free"],
  ["Any manufactured good", "Any grey good"]];
const SHORTER = [["First of each colour free", "Colour free"], ["Build from discard", "From discard"], ["Play your 7th card", "7th card"],
  ["Any raw material", "Any raw"], ["Any grey good", "Any grey"], ["Any science symbol", "Any science"]];
function stageReward(label, slim = false) {
  let words = "", signs = "";
  for (const part of String(label || "").split(" + ")) {
    const m = /^\+?(\d+) (VP|coins?|Shields?)$/i.exec(part.trim());
    if (!m) words += (words ? ", " : "") + SHORT.reduce((t, [x, y]) => t.replace(x, y), part);
    else if (m[2] === "VP") signs += laurel(Number(m[1]));
    else signs += /^c/i.test(m[2]) ? coin(Number(m[1])) : icon("shield").repeat(Number(m[1]));
  }
  if (slim && signs && words) return `<span class="ws-rew"><b class="ws-more">✦</b>${signs}</span>`;   // the tooltip has the words
  if (slim) words = SHORTER.reduce((t, [x, y]) => t.replace(x, y), words);
  return `<span class="ws-rew">${words ? `<span class="ws-words">${esc(words)}</span>` : ""}${signs}</span>`;
}

const signedMil = (n) => (n > 0 ? `+${n}` : n < 0 ? `−${-n}` : "0");

// The seat's numbers. The hand (backs and a count) is here too, unless it is
// shown elsewhere: fanned below (your own) or as open tabs.
function seatStats(p, view, ctx, { role, hand }) {
  const pl = view.players[p];
  const d = pl.coins_delta || 0;
  const mil = pl.military_points;
  const word = (one, many, n) => (role === "me" ? `<small>${n === 1 ? one : many}</small>` : "");
  return `<span class="sh-stats">
    <span class="st" title="Coins">${coin(pl.coins, "purse")}${word("coin", "coins", pl.coins)}${
      d ? `<i class="delta ${d > 0 ? "up" : "down"}">${d > 0 ? "+" : "−"}${Math.abs(d)}</i>` : ""}</span>
    <span class="st" title="Points if the game ended now">${laurel(pl.vp, "vp")}${word("point", "points", pl.vp)}</span>
    <span class="st" title="Shields">${icon("shield")}<b>${pl.shields}</b>${word("shield", "shields", pl.shields)}</span>
    <span class="st ph-milpts${mil < 0 ? " neg" : ""}" title="Points from battles so far">${signedMil(mil)}<small>war</small></span>
    ${scienceTally(pl.science)}${hand ? handStrip(p, pl, view, ctx) : ""}</span>`;
}

// A wonder side on its own (rules page): head and stage slots, no player state.
export function renderWonderSide(wid, sideName, side, { tipRef = "" } = {}) {
  const day = sideName === "day";
  const stages = side.stages.map((st, i) => stagePlate(st, i, {
    attrs: tipRef ? `data-tip-stage-ref="${esc(tipRef)},${i}" tabindex="0"` : "" })).join("");
  return `<div class="wboard ref w-${esc(wid)} side-${sideName} n${side.stages.length}">
    ${boardArt(wid)}
    <div class="wb-head">
      <span class="wb-name">${esc(side.name)}</span>
      <span class="wb-side">${icon(day ? "sun" : "moon")}${day ? "Day" : "Night"}</span>
      <span class="wb-res" title="Starting resource: produces 1 ${esc(side.resource)} every turn">${icon(side.resource)}${esc(RES_NAME[side.resource] || side.resource)}</span>
    </div>
    <div class="wb-stages">${stages}</div>
  </div>`;
}

export const chainToken = (sym, kind) => chainTok(sym, kind);

// ---------------------------------------------------------------- city
// Built cards as strips in colour order (brown, grey, blue, yellow, red,
// green, purple), filling columns top to bottom.
// Neighbours use two wide columns until they run out of rows, then three;
// your own city is wide and uses six.
const CITY_ORDER = ["brown", "grey", "blue", "yellow", "red", "green", "purple"];
// In a narrow panel (slim) three columns have room for the effects only: the
// name is in the tooltip.
const CITY_NONE = `<div class="cgrid empty"><span>No buildings yet</span></div>`;
function cityGrid(pl, ctx, maxH, role, { slim = false } = {}) {
  const ids = CITY_ORDER.flatMap((c) => pl.city[c] || []);
  if (!ids.length) return CITY_NONE;
  const cols = role === "me" ? 6 : ids.length > 8 || role === "far" ? 3 : 2;
  const rows = Math.max(role === "me" ? 3 : 4, Math.ceil(ids.length / cols));
  const most = !ui.spectator ? 34 : cols === 3 ? 38 : 46;    // no hand: room for bigger ones
  const h = Math.max(17, Math.min(most, Math.floor((maxH - (rows - 1) * 4) / rows)));
  return `<div class="cgrid c${cols}${h >= 28 ? " tall" : ""}${slim && cols === 3 ? " icons" : ""}" style="--rows:${rows};--cols:${cols};--ch:${h}px">${ids.map((id) => renderChip(id, ctx)).join("")}</div>`;
}

function badgeHtml(p, pl, view, ctx) {
  const n = view.players.length;
  const L = `P${((p + 1) % n) + 1}`;
  const R = `P${((p - 1 + n) % n) + 1}`;
  const lines = [];
  const payBits = (pay) => {
    const [l, r, b] = pay || [0, 0, 0];
    const bits = [];
    if (l) bits.push(`<span class="pay" title="paid ${l} to ${L} (left)">${coin(l, "small")}${icon("arrowL", "dir")}</span>`);
    if (r) bits.push(`<span class="pay" title="paid ${r} to ${R} (right)">${icon("arrowR", "dir")}${coin(r, "small")}</span>`);
    if (b) bits.push(`<span class="pay" title="paid ${b} to the bank">${coin(b, "small")}<small>bank</small></span>`);
    return bits.join("");
  };
  const name = (id) => `<b class="nm k-${cardInfo(ctx, id).color}">${esc(cardInfo(ctx, id).name)}</b>`;
  for (const m of pl.moves || []) {
    let t;
    if (m.kind === "leftover") t = m.card ? `Last card ${name(m.card)} discarded` : "Last card discarded";
    else if (m.dst === "wonder") t = `Wonder stage ${ROMAN[m.stage]} built ${payBits(m.pay)}`;
    else if (m.dst === "discard") t = m.card ? `Discarded ${name(m.card)}` : "Discarded a card";
    else if (m.via === "discard_pile") t = `Built ${name(m.card)} from the discard, free`;
    else if (m.via === "olympia") t = `Built ${name(m.card)} free (Olympia)`;
    else if (m.via === "chain") t = `Built ${name(m.card)} free by chain`;
    else t = `Built ${name(m.card)} ${payBits(m.pay)}`;
    if (m.seventh) t += ` <small>seventh card</small>`;
    lines.push(t);
  }
  if (pl.military_new?.length) {
    lines.push(`Military ${militaryTokens(pl.military_new)}`);
  }
  if (!lines.length && !pl.coins_delta) return "";
  const d = pl.coins_delta;
  return `<div class="badge-step" title="${esc(pl.events.join("\n"))}">
    ${lines.map((l) => `<div>${l}</div>`).join("")}
    ${d ? `<div class="gain ${d > 0 ? "up" : "down"}">${d > 0 ? "+" : "−"}${Math.abs(d)} coin${Math.abs(d) === 1 ? "" : "s"}</div>` : ""}
  </div>`;
}

function pendingTray(p, pl, view, ctx, role) {
  const kind = view.decision.kind;
  if (!pl.pending || kind === "done") return "";
  const reveal = role === "me" || ui.showHands;
  if (kind === "pick") return "";
  if (kind === "pay" && pl.held_card && role !== "me") {
    if (!reveal) return `<div class="tray"><span class="tray-h">Choosing how to pay</span></div>`;
    return `<div class="tray"><span class="tray-h">Pays for</span>
      ${renderCard(pl.held_card.card, ctx, { size: "mini", tag: KIND_TAG[pl.held_card.card_kind], cls: "held", attrs: "data-held" })}
      ${payChips(pl)}</div>`;
  }
  if (kind === "discard_build" && pl.discard_options) {
    return `<div class="tray wide"><span class="tray-h">Builds one from the discard, free</span>
      <div class="tray-cards">${pl.discard_options.map((id) => renderCard(id, ctx, {
        size: "mini", cls: pl.next && pl.next.card === id ? "chosen" : "dim", tag: pl.next && pl.next.card === id ? "Build free" : "",
        attrs: "data-option" })).join("")}</div></div>`;
  }
  if (kind === "seventh" && role !== "me") {
    return `<div class="tray"><span class="tray-h">Plays a seventh card (Babylon)</span></div>`;
  }
  return "";
}

function payChips(pl, interactive = false, names = null) {
  if (!pl.pay_options) return "";
  const [L, R] = names || ["the left neighbour", "the right neighbour"];
  return `<div class="paychips${interactive ? " live" : ""}" role="group" aria-label="Ways to pay">${pl.pay_options.map((o) => `
    <button class="paychip${o.chosen ? " chosen" : ""}" ${interactive ? "" : "disabled"} data-pay="${o.left},${o.right}"
      title="Pay ${o.left} to ${esc(L)}, ${o.right} to ${esc(R)}${o.bank ? `, ${o.bank} to the bank` : ""}">
      ${icon("arrowL", "dir")}${coin(o.left, "small")}<span class="sep"></span>${coin(o.right, "small")}${icon("arrowR", "dir")}${o.bank ? `<small>+${o.bank} bank</small>` : ""}
    </button>`).join("")}</div>`;
}

function handStrip(p, pl, view, ctx, { closed = false } = {}) {
  // an opponent's hand: tabs (show all hands) or backs with a count
  const k = pl.hand_count ?? pl.hand.length;
  if (!k) return `<div class="hstrip empty" data-hand="${p}"></div>`;
  const mark = pl.pending === "discard_build" ? null : (pl.held_card || pl.next);
  if (ui.showHands && ui.mode !== "play" && !closed) {
    let marked = false;
    return `<div class="hstrip open" data-hand="${p}">${pl.hand.map((id) => {
      const hit = mark && !marked && mark.card === id;
      if (hit) marked = true;
      return renderTab(id, ctx, { cls: hit ? "chosen" : "", tag: hit ? KIND_TAG[mark.card_kind] : "" });
    }).join("")}</div>`;
  }
  return `<div class="hstrip closed" data-hand="${p}" title="${k} card${k > 1 ? "s" : ""} in hand">
    <span class="backs">${Array.from({ length: k }, () => renderBack(view.age, { cls: "tiny" })).join("")}</span>
    <b>${k}</b></div>`;
}

// What a seat is busy with, when it isn't the usual pick.
function busyText(pl, kind) {
  if (!pl.pending) return "";
  return { pay: "Choosing how to pay", discard_build: "Picking a card from the discard pile", seventh: "Playing a seventh card" }[kind] || "";
}

const rankPill = (r) => `<span class="sh-rank">${["1st", "2nd", "3rd"][r - 1] || `${r}th`}</span>`;

// A seat that isn't a neighbour, as a small card: its numbers, stages built
// and buildings. tall: the buildings one by one, otherwise a count by colour.
function farSeat(p, view, ctx, { rank = null, tall = false } = {}) {
  const pl = view.players[p];
  const seat = ctx.seats[p];
  const special = view.decision.kind !== "pick" && view.decision.kind !== "done";
  const acting = special && view.decision.players.includes(p);
  const lay = layout();
  const mil = pl.military_points;
  const open = ui.peek === p;
  return `<section class="sw-seat role-far small${tall ? " tallcard" : ""}${acting ? " acting" : ""}${open ? " open" : ""}" data-seat="${p}" data-peek="${p}" tabindex="0"
      role="button" aria-expanded="${open}" aria-label="${esc(`${seat.label} ${seat.bot}, ${seat.wonder}: ${open ? "hide" : "show"} the city`)}">
    <header class="sh"><span class="seatpill">${esc(seat.label)}</span><b class="sh-name">${esc(seat.bot)}</b>${tall || rank ? "" : stagePips(pl, seat)}${
      rank ? rankPill(rank) : handStrip(p, pl, view, ctx, { closed: true })}</header>
    <span class="far-nums">
      <span class="st" title="Coins">${coin(pl.coins, "purse")}</span>
      <span class="st" title="Points if the game ended now">${laurel(pl.vp, "vp")}</span>
      <span class="st" title="Shields">${icon("shield")}<b>${pl.shields}</b></span>
      <span class="st ph-milpts${mil < 0 ? " neg" : ""}" title="Points from battles so far">${signedMil(mil)}<small>war</small></span></span>
    ${tall ? `<span class="far-wonder"><b>${esc(seat.wonder)}</b>${stagePips(pl, seat)}</span>${cityGrid(pl, ctx, lay.oppBody - 26, "far", { slim: true })}`
      : `<span class="far-cards">${colourTally(pl) || "<small>No buildings yet</small>"}</span>`}
  </section>`;
}

const stagePips = (pl, seat) => `<span class="ph-st ph-pips" title="${esc(seat.wonder)}: ${pl.stages_built} of ${seat.stages.length} stages built">${icon("stage")}${
  seat.stages.map((_, i) => `<i class="pip${i < pl.stages_built ? " on" : ""}"></i>`).join("")}</span>`;

const colourTally = (pl) => colourCounts(pl).map(([c, n]) =>
  `<span class="ph-cc k-${c}" title="${n} ${esc(COLOR_NAMES[c])} card${n > 1 ? "s" : ""}">${n}</span>`).join("");

// The whole city of a far seat, over your own.
function peekPopover(view, ctx, rank) {
  if (ui.peek == null || ui.phone) return "";
  return `<div class="pop sw-peek" role="dialog" aria-label="City of ${esc(ctx.seats[ui.peek].label)}">
    <button class="pop-x" data-peek="${ui.peek}" aria-label="Close">×</button>
    ${renderCity(ui.peek, view, ctx, { role: "peek", rank })}</div>`;
}

export function renderCity(p, view, ctx, { role = "me", rank = null } = {}) {
  const pl = view.players[p];
  const seat = ctx.seats[p];
  const kind = view.decision.kind;
  const special = kind !== "pick" && kind !== "done";
  const acting = special && view.decision.players.includes(p);
  const lay = layout();
  const mine = role === "me";
  const open = !mine && ui.showHands && ui.mode !== "play";
  const slim = view.players.length > 3 && (role === "left" || role === "right");   // numbers on a line of their own
  const busy = busyText(pl, kind);
  const did = busy ? `<span class="busy">${busy}</span>` : badgeHtml(p, pl, view, ctx);
  const below = ui.spectator && !mine && role !== "peek";     // no hand on screen: room for a line of its own
  const last = `<div class="sw-last">${did}</div>`;
  const rel = { left: "on your left", right: "on your right" }[role] || "";
  const stats = seatStats(p, view, ctx, { role, hand: !open && (!mine || ui.spectator) });
  const room = role === "peek" ? 190 : mine ? lay.meBody : lay.oppBody - (open ? 34 : 0);
  return `<section class="sw-seat role-${role}${slim ? " slim" : ""}${acting ? " acting" : ""}" data-seat="${p}">
    <header class="sh">
      <span class="seatpill">${esc(seat.label)}</span><b class="sh-name">${esc(seat.bot)}</b>
      ${rank ? rankPill(rank) : rel && (below || !did) ? `<span class="sh-rel">${rel}</span>` : ""}
      ${below ? "" : last}
      ${slim ? "" : stats}
    </header>
    ${slim ? stats : ""}
    ${open ? handStrip(p, pl, view, ctx) : ""}
    <div class="sw-body">
      ${renderWonder(seat, pl, view, ctx, { role, seatIdx: p, slim })}
      ${cityGrid(pl, ctx, room, role, { slim })}
    </div>
    ${below ? last : ""}
  </section>`;
}

// ---------------------------------------------------------------- hand & chooser
const PLAYS = { build: "Builds", build_free: "Builds", wonder: "Wonder stage", discard: "Discards" };
const USES = { build: "Build", build_free: "Build", wonder: "Wonder", discard: "Discard" };
const pct = (p) => (p > 0.99 && p < 1 ? ">99%" : p > 0 && p < 0.01 ? "<1%" : `${Math.round(p * 100)}%`);

// Under a hand card. Play: what building it takes. Replay: what the player
// does with it and, when the log has them, the bot's odds of playing it.
function cardStrip(id, pl, { live, hit, mark, row }) {
  if (live) {
    const e = (pl.legal || []).find((x) => x.card === id && x.kind === "build");
    const free = (pl.legal || []).find((x) => x.card === id && x.kind === "build_free");
    if (e) {
      const cost = e.pay[0] + e.pay[1] + e.pay[2];
      return cost ? `<span class="hs pay">${coin(cost, "small")}to build</span>` : `<span class="hs ok">Free to build</span>`;
    }
    if (free) return `<span class="hs ok">Free, first or last card</span>`;
    const why = pl.blocked?.[id]?.build;
    return `<span class="hs no">${esc(why ? why[0].toUpperCase() + why.slice(1) : "Can't build")}</span>`;
  }
  const uses = row ? row.moves.filter((m) => m.card === id) : [];
  const top = uses.length ? uses.reduce((a, b) => (b.p > a.p ? b : a)) : null;
  if (hit) {
    const own = uses.find((m) => m.chosen) || uses.find((m) => m.kind === mark.card_kind);
    return `<span class="hs chosen">${PLAYS[mark.card_kind] || "Plays"}${own ? ` <b>${pct(own.p)}</b>` : ""}</span>`;
  }
  if (!top) return `<span class="hs"></span>`;
  const best = row.review && row.moves.every((m) => m.p <= top.p);
  return `<span class="hs odds${best ? " best" : ""}" style="--p:${top.p.toFixed(3)}">${best ? "Bot: " : ""}${top.p < 0.01 ? "" : `${USES[top.kind] || ""} `}<b>${pct(top.p)}</b></span>`;
}

// The Halikarnassos pick: the discard pile's cards stand where the hand was.
const discardOptions = (pl, view) => (view.decision.kind === "discard_build" && pl.pending && !ui.spectator && pl.discard_options) || null;

export function renderHand(p, view, ctx, { interactive = false } = {}) {
  const pl = view.players[p];
  if (ui.spectator) return "";
  const options = ui.demo ? null : discardOptions(pl, view);
  const ids = options || pl.hand;
  const row = (ui.demo ? ui.demo.odds : ui.odds)?.find((r) => r.seat === p && r.moves.some((m) => m.card));
  const mark = !options && pl.pending === "discard_build" ? null : ui.demo && row && !ui.demo.reveal ? null
    : ui.sent ? { card: ui.sent.card, card_kind: ui.sent.kind } : (pl.held_card || pl.next);
  const live = interactive && !!pl.pending && view.decision.kind !== "pay";
  let marked = false;
  const cards = ids.map((id) => {
    const hit = !!mark && !marked && mark.card === id;
    if (hit) marked = true;
    const cant = live && pl.blocked?.[id]?.build ? " cant" : "";
    const card = renderCard(id, ctx, {
      size: "hand", interactive: live, tip: !live || ui.phone,
      cls: `${hit ? "chosen" : ""}${live && ui.selected === id ? " selected" : ""}${mark && !hit ? " dim" : ""}${cant}`,
      tag: ui.demo && hit && !row ? KIND_TAG[mark.card_kind] : "",
      odds: ui.demo && row && cardOdds(row, id),
      attrs: options ? "data-option" : "",
    });
    return ui.demo ? card : `<div class="hc">${card}${options && live ? `<span class="hs ok">Free to build</span>` : cardStrip(id, pl, { live, hit, mark, row })}</div>`;
  }).join("");
  // more discards than a hand has cards: smaller, so they stay in one row
  const lay = layout();
  const cw = ids.length > 7 ? `--cw:${Math.max(96, Math.floor((lay.handW - (ids.length - 1) * 8) / ids.length))}px` : "";
  return `<div class="hand" ${ui.phone ? "" : `style="${cw}"`} data-hand="${p}" aria-label="${options ? "Discard pile" : "Your hand"}">${cards || `<span class="hand-empty">No cards in hand</span>`}</div>`;
}

// Demo: the odds of the likeliest use of this card, named when it isn't
// building it.
function cardOdds(row, id) {
  const uses = row.moves.filter((m) => m.card === id);
  if (!uses.length) return null;
  const top = uses.reduce((a, b) => (b.p > a.p ? b : a));
  if (top.loss != null && ui.demo.show === "loss") return { loss: top.loss };
  return { p: top.p, use: { wonder: "for a wonder stage", discard: "to discard" }[top.kind] || "" };
}

function oddsTag({ p, use, loss }) {
  if (loss != null) return `<span class="c-odds ev${loss > 0 ? "" : " best"}"><b>${loss >= 0.0005 ? `−${loss.toFixed(3)}` : "0.000"}</b></span>`;
  const txt = p > 0.99 && p < 1 ? ">99%" : p > 0 && p < 0.01 ? "<1%" : `${Math.round(p * 100)}%`;
  return `<span class="c-odds${p < 0.01 ? " nil" : ""}" style="--p:${p.toFixed(3)}"><b>${esc(txt)}</b>${use && p >= 0.01 ? `<small>${use}</small>` : ""}</span>`;
}

function neighbourNames(p, view, ctx) {
  const n = view.players.length;
  const nm = (q) => `${ctx.seats[q].label} ${ctx.seats[q].bot}`;
  return [nm((p + 1) % n), nm((p - 1 + n) % n)];
}

function priceHtml(e, p, view, ctx) {
  const [l, r, b] = e.pay;
  const tot = l + r + b;
  if (!tot) return `<small>${esc(e.note || "free")}</small>`;
  const [L, R] = neighbourNames(p, view, ctx);
  const parts = [];
  if (l) parts.push(`${l} to ${L} (left)`);
  if (r) parts.push(`${r} to ${R} (right)`);
  if (b) parts.push(`${b} to the bank`);
  const many = e.options > 1;
  // one payee: say who; two or three: how much each gets
  if (parts.length === 1) return `<small title="${esc((many ? "Cheapest: " : "Pay ") + parts[0])}">${coin(tot, "small")}to ${l ? "your left" : r ? "your right" : "the bank"}${many ? ", or choose" : ""}</small>`;
  return `<small title="${esc((many ? "Cheapest: " : "Pay ") + parts.join(", "))}">${coin(tot, "small")}${
    l ? ` ${icon("arrowL", "dir")}${l}` : ""}${r ? ` ${r}${icon("arrowR", "dir")}` : ""}${b ? ` ${b} bank` : ""}${many ? ", or choose" : ""}</small>`;
}

const keyHint = (k) => (ui.phone ? "" : `<kbd>${k}</kbd>`);

function playChooser(p, view, ctx) {
  const pl = view.players[p];
  const kind = view.decision.kind;
  if (ui.sent) {
    const c = ui.sent.card && cardInfo(ctx, ui.sent.card).name;
    const doing = { build: "Building", build_free: "Building", wonder: "Building a wonder stage with", discard: "Discarding" }[ui.sent.kind];
    return `<div class="chooser idle" role="status"><span class="ch-h">${doing && c ? `${doing} <b>${esc(c)}</b>` : "Paying"}</span><span class="ch-note">The others are choosing.</span></div>`;
  }
  const acting = pl.pending && view.decision.players.includes(p) && !ui.locked && !ui.spectator;
  if (!acting) {
    // who still has to choose: the shell's status knows who already has
    const still = ui.waiting || view.decision.players;
    const others = still.filter((q) => ui.spectator || q !== p).map((q) => ctx.seats[q].bot || ctx.seats[q].label);
    return `<div class="chooser idle" role="status"><span class="ch-h">Waiting for ${others.length ? esc(others.join(" and ")) : "the others"}</span></div>`;
  }
  if (kind === "pay") {
    const held = pl.held_card;
    return `<div class="chooser live">
      <span class="ch-h">Pay for <b>${held ? esc(held.card_kind === "wonder" ? "the wonder stage" : cardInfo(ctx, held.card).name) : "your pick"}</b></span>
      <span class="ch-note">Coins to the neighbour on your left and on your right. Cheapest first.</span>
      ${payChips(pl, true, neighbourNames(p, view, ctx))}
    </div>`;
  }
  const legal = pl.legal || [];
  const pickId = ui.selected;
  const c = pickId ? cardInfo(ctx, pickId) : null;
  const searching = kind === "discard_build";
  if (!c) {
    return `<div class="chooser live">
      <span class="ch-h big">${searching ? "Build one of these for free" : kind === "seventh" ? "Play your seventh card too" : "Your turn"}</span>
      <span class="ch-note">${searching ? "These cards were discarded. Pick one." : "Pick a card to see what it does and what you can do with it."}</span>
      ${ui.phone || searching ? "" : `<span class="ch-keys"><span><kbd>1</kbd> to <kbd>7</kbd> pick a card</span><span><kbd>B</kbd> build</span><span><kbd>W</kbd> wonder stage</span><span><kbd>D</kbd> discard</span></span>`}</div>`;
  }
  const blocked = pl.blocked?.[pickId] || {};
  const btn = (k, label, key, fallbackWhy = "not possible") => {
    const e = legal.find((x) => x.card === pickId && x.kind === k);
    const why = e ? "" : (blocked[k] || fallbackWhy);
    const sub = !e ? `<small class="why">${esc(why)}</small>` : k === "discard" ? `<small>+3 coins</small>` : priceHtml(e, p, view, ctx);
    return `<button class="act act-${k}" data-act="${k}" ${e ? "" : "disabled"}><span>${label}${e && key ? keyHint(key) : ""}</span>${sub}</button>`;
  };
  const olympia = legal.some((x) => x.card === pickId && x.kind === "build_free");
  const n = pl.stages_built;
  const stages = ctx.seats[p].stages;
  const words = ui.phone ? `<span class="ch-note ch-label">${esc(c.label)}</span>`
    : `<div class="ch-text">${(c.text || []).map((t) => `<p>${esc(t)}</p>`).join("")}${chainLines(c)}</div>`;
  return `<div class="chooser live">
    <span class="ch-h">${kind === "seventh" ? "Seventh card: " : ""}<b>${esc(c.name)}</b><button class="ph-x" data-deselect aria-label="Put the card back">×</button></span>
    ${words}
    <div class="acts">
      ${btn("build", "Build", "B")}
      ${olympia ? btn("build_free", "Build free", "") : ""}
      ${searching ? "" : btn("wonder", n < stages.length ? `Wonder stage ${ROMAN[n]}` : "Wonder stage", "W") + btn("discard", "Discard", "D")}
    </div>
  </div>`;
}

// Replay: what is played shows on the hand itself, and ways to pay above it
// (on a phone, here).
export function renderChooser(p, view, ctx, { interactive = false } = {}) {
  const pl = view.players[p];
  const kind = view.decision.kind;
  if (kind === "done" || ui.demo) return "";
  if (ui.mode === "play") return playChooser(p, view, ctx);
  if (!ui.phone || kind !== "pay" || !pl.pending || !pl.pay_options) return "";
  return `<div class="chooser replay"><span class="ch-h">Ways to pay</span>${payChips(pl, interactive)}</div>`;
}

// ---------------------------------------------------------------- status bar
export function renderStatus(view, ctx) {
  const tight = view.players.length > 4;     // more names to choose from
  const done = view.decision.kind === "done";
  const n = view.discard_count ?? view.discard.length;
  const ages = view.discard_ages || view.discard.map((id) => cardInfo(ctx, id).age);
  const faces = view.discard.length;   // play: the faces are known only while searching the pile
  const k = Math.min(n, 3);
  const pile = Array.from({ length: k }, (_, i) =>
    `<span class="pile-card" style="--i:${i}">${renderBack(ages[n - k + i] || 1)}</span>`).join("");
  const segs = view.players.map((_, i) => `<button class="seg${i === ui.viewAs ? " on" : ""}" data-viewas="${i}"
     aria-pressed="${i === ui.viewAs}" title="${esc(ctx.seats[i].label)}">${esc(ctx.seats[i].bot || ctx.seats[i].label)}</button>`).join("");
  const seats = ui.mode !== "play" || ui.spectator
    ? `<span class="tb"><span class="tb-l">Seen from</span><span class="segs" role="group" aria-label="Seen from">${segs}</span></span>` : "";
  const hands = ui.mode !== "play"
    ? `<label class="tb-hands"><input type="checkbox" data-showhands ${ui.showHands ? "checked" : ""}> ${tight ? "All" : "Show all"} hands</label>` : "";
  return `<div class="sw-bar${tight ? " tight" : ""}">
    <span class="age-token age-${view.age}${done ? " over" : ""}">${done ? "✦" : ROMAN[view.age - 1]}</span>
    ${done ? `<b class="sb-age">Game over</b>` : `<b class="sb-age">Age ${ROMAN[view.age - 1]}</b>
    <span class="sb-turn">Turn ${view.turn} of 6<span class="pips" aria-hidden="true">${Array.from({ length: 6 }, (_, i) =>
      `<i class="${i + 1 < view.turn ? "past" : i + 1 === view.turn ? "now" : ""}"></i>`).join("")}</span></span>
    <span class="sb-pass agewrap">${view.pass === "left" ? icon("arrowL") : ""}${tight ? "Pass" : "Hands pass"} ${view.pass === "left" ? "left" : "right"}${view.pass === "left" ? "" : icon("arrowR")}</span>`}
    <span class="sb-right">${ui.demo ? "" : seats + hands}
      <button class="discard-pile${ui.discardOpen ? " open" : ""}" data-discard ${faces ? "" : "disabled"}>
        <span class="pile">${pile || `<span class="pile-empty"></span>`}</span><span><b>${n}</b> discarded</span></button></span>
  </div>`;
}

function discardPopover(view, ctx) {
  if (!ui.discardOpen || !view.discard.length) return "";
  const opts = new Set();
  for (const pl of view.players) for (const id of pl.discard_options || []) opts.add(id);
  return `<div class="pop" role="dialog" aria-label="Discard pile">
    <header><span>Discard pile · ${view.discard.length}</span><button class="pop-x" data-discard aria-label="Close">×</button></header>
    <div class="pop-cards" style="--cw:${CARD_SIZE.pop}px">${view.discard.map((id) =>
      renderCard(id, ctx, { size: "pop", cls: opts.size && !opts.has(id) ? "dim" : "" })).join("")}</div>
  </div>`;
}

// ---------------------------------------------------------------- table
function roles(n, me) {
  const left = (me + 1) % n;
  const right = (me - 1 + n) % n;
  const far = [];
  for (let k = 2; k < n - 1; k++) far.push((me + k) % n);
  return { me, left, right, far };
}

function ranks(view) {
  if (view.decision.kind !== "done") return {};
  const order = view.players.map((pl, i) => [pl.vp, pl.coins, i]).sort((a, b) => b[0] - a[0] || b[1] - a[1]);
  const out = {};
  order.forEach(([, , i], r) => { out[i] = r + 1; });
  return out;
}

export function renderTable(view, ctx, { interactive = false } = {}) {
  const n = view.players.length;
  if (ui.viewAs >= n) ui.viewAs = 0;
  const r = roles(n, ui.viewAs);
  const rk = ranks(view);
  const lay = layout();
  if (!r.far.includes(ui.peek)) ui.peek = null;
  const city = (p, role) => renderCity(p, view, ctx, { role, rank: rk[p] });
  // three or four far seats stand in two columns, in table order like an arc:
  // up the left side and down the right
  const far = r.far.length ? `<div class="sw-far f${r.far.length}">${r.far.map((p) =>
    farSeat(p, view, ctx, { rank: rk[p], tall: r.far.length < 3 })).join("")}</div>` : "";
  const hand = renderHand(r.me, view, ctx, { interactive });
  const chooser = renderChooser(r.me, view, ctx, { interactive });
  const odds = !ui.demo && ui.mode !== "play" && ui.odds?.find((x) => x.seat === r.me && x.moves.some((m) => m.card));
  const payer = ui.mode !== "play" && view.decision.kind === "pay" && view.players[r.me].pending ? view.players[r.me] : null;
  const cap = !lay.cap ? "" : `<div class="sw-cap">${payer?.pay_options ? `Ways to pay ${payChips(payer)}` : !odds ? "" : odds.review
    ? "Under each card: how often the bot plays it here"
    : `Under each card: how often ${esc(ctx.seats[r.me].bot)} plays it here`}</div>`;
  return `<div class="sw-grid${ui.spectator ? " roomy" : ""}" style="--opp:${lay.opp}px;--me:${lay.me}px;--cw:${lay.cw}px">
    ${renderStatus(view, ctx)}
    <div class="sw-opps${far ? ` many f${r.far.length}` : ""}">${city(r.left, "left")}${far}${n > 2 ? city(r.right, "right") : ""}</div>
    ${city(r.me, "me")}
    ${view.decision.kind === "done" ? scoreSheet(ctx) : lay.hasHand ? `<div class="sw-hand">${cap}${hand}${chooser}</div>` : ""}
    ${peekPopover(view, ctx, rk[ui.peek])}
    ${discardPopover(view, ctx)}
  </div>`;
}

// The final score, a line per player, winner first. final: the shell's score
// table {players, rows: [{label, values, total?}], placing}.
function scoreSheet(ctx) {
  const f = ui.final;
  if (!f?.rows?.length) return "";
  const order = f.placing?.length ? f.placing : f.players.map((_, i) => i);
  const rows = f.rows.filter((x) => x.label !== "Place");
  return `<div class="sw-score${order.length > 4 ? " many" : ""}"><table>
    <thead><tr><th></th>${rows.map((x) => `<th${x.total ? ' class="total"' : ""}>${esc(x.label)}</th>`).join("")}</tr></thead>
    <tbody>${order.map((p, k) => `<tr class="${k ? "" : "won"}"><th><span class="seatpill">${esc(ctx.seats[p].label)}</span> ${esc(ctx.seats[p].bot)}</th>${
      rows.map((x) => `<td${x.total ? ' class="total"' : ""}>${esc(x.values[p])}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}

// Shares the stage's height between the rows, in stage px. The hand gets as
// much as seven cards side by side can use; the seats take the rest.
const PANEL_W = 316;
const BOARD_H = 202;     // a seat with a wonder board tall enough to show its scene
function layout() {
  const pad = 12;
  const gap = 10;
  const play = ui.mode === "play";
  // when the game is over the score sheet takes the hand's place
  const hasHand = ui.view?.decision.kind === "done" ? !!ui.final : !ui.spectator;
  const cap = play || ui.demo ? 0 : 22;
  const under = ui.demo ? 0 : 28;           // the strip under a card
  const free = ui.h - 2 * pad - 36 - gap * (hasHand ? 3 : 2);
  const handW = ui.w - 2 * pad - (play ? PANEL_W + gap : 0);
  const cw = Math.floor(clamp(Math.min((handW - 12 - 6 * 8) / 7, (free - 2 * BOARD_H - cap - under) / 1.48), 96, 190));
  const rest = free - (hasHand ? Math.ceil(cw * 1.48) + under + cap + 4 : 0);
  const many = ui.view?.players.length > 3;     // the neighbours' numbers take a line more
  const opp = Math.round(rest * (ui.spectator ? 0.54 : many ? 0.53 : 0.5));
  const me = rest - opp;
  return { cw, opp, me, cap, hasHand, handW, oppBody: opp - (ui.spectator ? 84 : 54) - (many ? 36 : 0), meBody: me - 54 };
}

// ---------------------------------------------------------------- phone layout
// Below PHONE_W the zoomed 1280-wide stage would be unreadable, so the same
// components are stacked vertically instead (no zoom, real CSS pixels):
//   .ph-bar     age / turn / pass direction / discard pile, then the
//               perspective switch (replay, spectator) or "Playing as".
//   .ph-scroll  your neighbours as compact strips (tap a strip to expand that
//               seat's full city), your own city, then the seats further away.
//   .ph-dock    your hand as a horizontally scrolling row (the selected card
//               grows) under a bottom sheet holding the chooser: Build / Build
//               free / Wonder stage / Discard, payment splits, or the
//               Halikarnassos pick (its options take the hand row's place).
// A spectator (renderPlay with seat null) gets every seat as a strip,
// expanded by default, and no dock.
const isExpanded = (p) => ui.spectator !== ui.expandFlip.has(p);

function colourCounts(pl) {
  return CITY_ORDER.map((c) => [c, (pl.city[c] || []).length]).filter(([, k]) => k);
}

function phoneChips(pl, ctx) {
  const ids = CITY_ORDER.flatMap((c) => pl.city[c] || []);
  if (!ids.length) return `<div class="ph-chips empty">No buildings yet</div>`;
  return `<div class="ph-chips">${ids.map((id) => renderChip(id, ctx)).join("")}</div>`;
}

function phoneCityBody(p, view, ctx, role, rank) {
  const pl = view.players[p];
  const tray = role === "me" ? "" : pendingTray(p, pl, view, ctx, role);
  const seat = ctx.seats[p];
  const mine = role === "me" && !ui.spectator;
  const hand = mine ? "" : handStrip(p, pl, view, ctx);
  return `<div class="ph-body">
    ${hand ? `<div class="ph-hstrip">${hand}</div>` : ""}
    ${mine ? `<header class="sh"><span class="seatpill">${esc(seat.label)}</span><b class="sh-name">${esc(seat.bot)}</b>${
      rank ? `<span class="ph-rank">#${rank}</span>` : ""}${seatStats(p, view, ctx, { role: "me", hand: false })}</header>` : ""}
    ${renderWonder(seat, pl, view, ctx, { role, seatIdx: p })}
    ${phoneChips(pl, ctx)}
    ${badgeHtml(p, pl, view, ctx)}${tray}
  </div>`;
}

function phoneSeat(p, view, ctx, { role, rank }) {
  const pl = view.players[p];
  const seat = ctx.seats[p];
  const acting = view.decision.players.includes(p) && view.decision.kind !== "done";
  const waiting = view.decision.kind !== "pick" && view.decision.kind !== "done" && !acting;
  const cls = `ph-seat role-${role}${acting ? " acting" : ""}${waiting ? " waiting" : ""}`;
  if (role === "me" && !ui.spectator) {
    return `<section class="${cls} open" data-seat="${p}">${phoneCityBody(p, view, ctx, role, rank)}</section>`;
  }
  const open = isExpanded(p);
  const k = pl.hand_count ?? pl.hand.length;
  const side = role === "left" ? `<span class="ph-dir" title="Your left neighbour">${icon("arrowL")}</span>`
    : role === "right" ? `<span class="ph-dir" title="Your right neighbour">${icon("arrowR")}</span>` : "";
  const counts = colourTally(pl);
  const mil = pl.military_points;
  return `<section class="${cls}${open ? " open" : ""}" data-seat="${p}">
    <button class="ph-strip" data-expand="${p}" aria-expanded="${open}" aria-label="${esc(`${seat.label}, ${seat.wonder}: ${open ? "hide" : "show"} city`)}">
      <span class="ph-row">
        ${side}<span class="seatpill">${esc(seat.label)}<span class="bot">${esc(seat.bot)}</span></span>
        <span class="ph-wn">${esc(seat.wonder)}</span>
        ${rank ? `<span class="ph-rank">#${rank}</span>` : ""}
        <span class="ph-chev" aria-hidden="true">${icon("arrowD")}</span>
      </span>
      <span class="ph-row ph-stats">
        ${coin(pl.coins, "purse")}${laurel(pl.vp, "vp")}
        <span class="ph-st" title="Shields">${icon("shield")}<b>${pl.shields}</b></span>
        <span class="ph-st ph-milpts" title="Points from battles so far">${signedMil(mil)}<small>war</small></span>
        ${stagePips(pl, seat)}
        <span class="ph-st ph-hn" title="${k} card${k === 1 ? "" : "s"} in hand">${icon("card")}<b>${k}</b></span>
      </span>
      <span class="ph-row ph-ccs">${counts || `<small>No buildings yet</small>`}</span>
    </button>
    ${open ? phoneCityBody(p, view, ctx, role, rank) : badgeHtml(p, pl, view, ctx)}
  </section>`;
}

function phoneBar(view, ctx) {
  const done = view.decision.kind === "done";
  const n = view.discard_count ?? view.discard.length;
  const faces = view.discard.length;
  const segs = view.players.map((_, i) => `<button class="seg${i === ui.viewAs ? " on" : ""}" data-viewas="${i}"
     aria-pressed="${i === ui.viewAs}">${esc(ctx.seats[i].label)}</button>`).join("");
  let row2;
  if (ui.mode !== "play") {
    row2 = `<span class="tb-l">Seen from</span><span class="segs" role="group" aria-label="Seen from">${segs}</span>
      <label class="tb-hands"><input type="checkbox" data-showhands ${ui.showHands ? "checked" : ""}> All hands</label>`;
  } else if (ui.spectator) {
    const wait = view.decision.players.map((q) => ctx.seats[q].label);
    row2 = `<b class="tb-me">Watching</b>${!done && wait.length ? `<span class="tb-l">· waiting for ${esc(wait.join(", "))}</span>` : ""}`;
  } else {
    row2 = "";
  }
  return `<div class="ph-bar">
    <div class="ph-bar-row">
      <span class="ph-age age-${view.age}${done ? " over" : ""}">${done ? "✦" : ROMAN[view.age - 1]}</span>
      <span class="ph-turn">${done ? "<b>Final scores</b>" : `Age <b>${ROMAN[view.age - 1]}</b> · Turn <b>${view.turn}</b>/6`}</span>
      ${done ? "" : `<span class="ph-pass" title="${view.pass === "left" ? "Hands pass to the left this Age" : "Hands pass to the right this Age"}">${
        icon(view.pass === "left" ? "arrowL" : "arrowR")}pass</span>`}
      <button class="ph-disc${ui.discardOpen ? " open" : ""}" data-discard ${faces ? "" : "disabled"}
        aria-label="Discard pile: ${n} card${n === 1 ? "" : "s"}${faces ? "" : ", face down"}">
        ${renderBack(view.discard_ages?.[n - 1] || view.age, { cls: "mini" })}<b>${n}</b> discarded</button>
    </div>
    ${ui.demo || !row2 ? "" : `<div class="ph-bar-row second">${row2}</div>`}
  </div>`;
}

function phoneDock(view, ctx, interactive) {
  if (ui.spectator) return "";
  const p = ui.viewAs;
  const pl = view.players[p];
  const done = view.decision.kind === "done";
  if (done && !pl.hand.length) return "";
  const row = renderHand(p, view, ctx, { interactive });
  const chooser = done ? "" : renderChooser(p, view, ctx, { interactive });
  return `<div class="ph-dock">
    ${chooser ? `<div class="ph-sheet">${chooser}</div>` : ""}
    <div class="ph-handrow">${row}</div>
  </div>`;
}

export function renderPhone(view, ctx, { interactive = false } = {}) {
  const n = view.players.length;
  if (ui.viewAs >= n) ui.viewAs = 0;
  const r = roles(n, ui.viewAs);
  const rk = ranks(view);
  const seats = ui.spectator
    ? view.players.map((_, p) => phoneSeat(p, view, ctx, { role: "far", rank: rk[p] }))
    : [
      ...(n > 1 ? [phoneSeat(r.left, view, ctx, { role: "left", rank: rk[r.left] })] : []),
      ...(n > 2 ? [phoneSeat(r.right, view, ctx, { role: "right", rank: rk[r.right] })] : []),
      phoneSeat(r.me, view, ctx, { role: "me", rank: rk[r.me] }),
      ...(r.far.length ? [`<h3 class="ph-far">Further around the table</h3>`] : []),
      ...r.far.map((p) => phoneSeat(p, view, ctx, { role: "far", rank: rk[p] })),
    ];
  return `${phoneBar(view, ctx)}
    <div class="ph-scroll">${seats.join("")}</div>
    ${phoneDock(view, ctx, interactive)}
    ${discardPopover(view, ctx)}`;
}

// ---------------------------------------------------------------- mounting
export function ensureSprite() {
  if (!document.getElementById("sw-sprite")) {
    const d = document.createElement("div");
    d.id = "sw-sprite";
    d.innerHTML = SPRITE;
    document.body.appendChild(d);
  }
}

function mount(container) {
  if (ui.container === container && container.querySelector(":scope > .sw-viewport")) return;
  ui.container = container;
  container.innerHTML = `<div class="${ROOT} sw-viewport"><div class="sw-stage"><div class="sw-table"></div><div class="sw-fly"></div></div><div class="sw-ph"></div><div class="sw-phfly"></div></div>`;
  const vp = container.querySelector(".sw-viewport");
  vp.addEventListener("click", onClick);
  vp.addEventListener("change", onChange);
  vp.addEventListener("keydown", onKey);
  attachTips(vp, () => ui.ctx);
  if (ui.ro) ui.ro.disconnect();
  ui.ro = new ResizeObserver(() => fit(false));
  ui.ro.observe(container);
  fit(true);
}

function fit(initial = false) {
  const c = ui.container;
  if (!c) return;
  const stage = c.querySelector(".sw-stage");
  if (!stage) return;
  const w = c.clientWidth;
  const h = c.clientHeight;
  // phone layout below PHONE_W (a hidden container, width 0, keeps its mode)
  const low = !ui.demo && w > h && h < PHONE_H;
  const phone = w > 0 ? low || w < (ui.demo ? DEMO_PHONE_W : PHONE_W) : ui.phone;
  if (w > 0) c.querySelector(".sw-viewport").classList.toggle("low", low);
  if (phone !== ui.phone || initial) {
    const changed = phone !== ui.phone;
    ui.phone = phone;
    c.querySelector(".sw-viewport").classList.toggle("phone", phone);
    if (changed && !initial) rerender();
  }
  if (phone || !w || !h) return;
  // a short window first gives up spare height (down to MIN_H), then text size
  let z = Math.min(w / STAGE_W, Math.max(h / STAGE_H, Math.min(0.74, h / MIN_H)));
  // too small to read: keep a floor and let the viewport scroll
  // (a demo is a picture of the table: always all of it)
  if (!ui.demo) z = clamp(z, 0.62, 1.9);
  const sw = Math.max(1060, Math.floor(w / z));
  const sh = Math.max(ui.demo ? 0 : MIN_H, Math.floor(h / z));
  // scroll only when the floor makes the table larger than its container,
  // not for a fraction of a pixel
  c.querySelector(".sw-viewport").classList.toggle("scrolls", sw * z > w + 2 || sh * z > h + 2);
  const moved = sw !== ui.w || sh !== ui.h;
  Object.assign(ui, { zoom: z, w: sw, h: sh });
  stage.style.zoom = z;
  stage.style.width = `${sw}px`;
  stage.style.height = `${sh}px`;
  if (moved && !initial) rerender();
}

const reduceMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

function rerender() {
  if (!ui.container || !ui.view) return;
  draw(ui.view, ui.ctx, null);
}

// Who the table is drawn for: a forward step animates only from the same seat.
const perspective = () => `${ui.mode}|${ui.spectator}|${ui.viewAs}`;

// prev: the view on screen before `view` when this is a forward step to
// animate (null: snap). The DOM always holds the settled state of `view`;
// the choreography only lays ghosts over it and briefly hides / rewinds parts.
function draw(view, ctx, prev) {
  hideTip();
  finishMotion();
  const sources = prev && !reduceMotion() ? captureSources(view) : null;
  const at = document.activeElement?.closest?.("[data-action-card]")?.dataset.actionCard;
  if (ui.phone) drawPhone(view, ctx);
  else ui.container.querySelector(".sw-table").innerHTML = renderTable(view, ctx, { interactive: ui.mode === "play" && !ui.locked && !ui.sent });
  if (at) root().querySelector(`[data-action-card="${at}"]`)?.focus({ preventScroll: true });
  ui.drawnAs = perspective();
  if (!prev) return;
  if (sources) choreograph(prev, view, ctx, sources);
  else if (ageEnded(prev, view)) staticMilitary(prev, view, ctx);
}

// Re-rendering replaces the markup, so keep the scroll positions the reader
// left (the strips list and the hand row) and bring the selected card into view.
function drawPhone(view, ctx) {
  const ph = ui.container.querySelector(".sw-ph");
  const top = ph.querySelector(".ph-scroll")?.scrollTop || 0;
  const left = ph.querySelector(".ph-handrow")?.scrollLeft || 0;
  ph.innerHTML = renderPhone(view, ctx, { interactive: ui.mode === "play" && !ui.locked && !ui.sent && !ui.spectator });
  const sc = ph.querySelector(".ph-scroll");
  if (sc) sc.scrollTop = top;
  const row = ph.querySelector(".ph-handrow");
  if (row) {
    row.scrollLeft = left;
    const sel = ui.demo ? row.querySelector(".card.chosen") : ui.selected && row.querySelector(`.card.selected`);
    if (sel) {
      const a = sel.offsetLeft - 8;
      const b = sel.offsetLeft + sel.offsetWidth + 8 - row.clientWidth;
      if (row.scrollLeft > a) row.scrollLeft = a;
      else if (row.scrollLeft < b) row.scrollLeft = b;
    }
  }
}

// demo (optional): the table as a showcase, without its controls, seen from
// seat 0. `odds` is this view's annotation rows: each card in the hand shows
// how often the bot uses it, or with `show: "loss"` what it costs (each move's `loss`).
// `reveal` then marks the card it chose.
// odds (optional): the same rows for the replay viewer, shown under the hand.
// final (optional): the score table, shown once the game is over.
// seat (optional): sit at that player's place; without it the viewer stays put.
export function render(container, view, ctx, { demo = null, seat = null, odds = null, final = null } = {}) {
  ui.demo = demo;
  ui.final = final;
  ui.odds = odds;
  ui.sent = null;
  if (seat != null) ui.viewAs = seat;
  if (demo) { ui.viewAs = 0; ui.showHands = false; }
  motion.deferId++;
  ui.mode = "replay";
  ui.onAction = null;
  ui.locked = false;
  ui.waiting = null;
  ui.spectator = false;
  show(container, view, ctx);
}

// seat null (or undefined): a spectator. The view is the public one
// (play_view(env, None)): no hand, no choices. Every city is shown, from
// ui.viewAs's place (switchable), locked.
//
// A view that arrives while the end-of-age moment is on screen, or a repaint
// of the step being animated, waits until the motion is over (at most a few
// seconds; only the latest waits). A new step during an ordinary step's
// motion finishes that motion at once and animates the new one.
export function renderPlay(container, view, ctx, opts = {}) {
  const id = ++motion.deferId;
  const mounted = ui.container === container && !!container.querySelector(":scope > .sw-viewport");
  if (ui.mode === "play" && mounted && ui.ctx === ctx && busy()
      && (motion.holding || (ui.view && view.step === ui.view.step))) {
    // the shell may have moved on meanwhile (left the room, opened a form):
    // only draw if this table is still the one on screen
    motion.deferred = () => {
      if (id !== motion.deferId || ui.container !== container) return;
      if (!container.isConnected || !container.querySelector(":scope > .sw-viewport")) return;
      playNow(container, view, ctx, opts);
    };
    return;
  }
  playNow(container, view, ctx, opts);
}

function playNow(container, view, ctx, { seat = null, onAct, locked = false, waiting = null, final = null } = {}) {
  ui.demo = null;
  ui.final = final;
  ui.odds = null;
  ui.sent = null;
  const spectator = seat === null || seat === undefined;
  const pl = spectator ? null : view.players[seat];
  const sameDecision = ui.mode === "play" && ui.ctx === ctx && ui.view && ui.view.step === view.step
    && (spectator ? ui.spectator : !ui.spectator && ui.viewAs === seat);
  if (!sameDecision) { ui.selected = null; ui.discardOpen = false; }
  if (spectator !== ui.spectator || ui.mode !== "play") ui.expandFlip = new Set();
  ui.mode = "play";
  ui.spectator = spectator;
  if (!spectator) ui.viewAs = seat;
  else if (!(ui.viewAs >= 0 && ui.viewAs < view.players.length)) ui.viewAs = 0;
  ui.showHands = false;
  ui.locked = spectator || !!locked;
  ui.waiting = Array.isArray(waiting) ? waiting : null;
  ui.onAction = spectator ? null : (a) => {
    let e = null;
    if (a.kind === "pay") e = (pl.pay_options || []).find((o) => o.left === a.left && o.right === a.right);
    else e = (pl.legal || []).find((x) => x.kind === a.kind && x.card === a.card);
    if (!e || !onAct) return;
    // show the choice at once; the next view (or a refusal's redraw) clears it
    ui.sent = { kind: a.kind, card: a.card || null };
    rerender();
    onAct(e.index);
  };
  show(container, view, ctx);
}

function show(container, view, ctx) {
  ensureSprite();
  const newLog = ui.ctx !== ctx;
  if (ui.container !== container || !container.querySelector(":scope > .sw-viewport")) finishMotion();
  mount(container);
  const prev = ui.view;
  // replay: exactly one step on; play: the server may have resolved more
  // than one decision (bots), but the view's moves describe its last step
  const forward = !newLog && prev && ui.drawnAs === perspective()
    && (ui.mode === "play" ? view.step > prev.step : view.step === prev.step + 1);
  if (newLog) { ui.discardOpen = false; ui.peek = null; ui.selected = null; ui.expandFlip = new Set(); }
  ui.view = view;
  ui.ctx = ctx;
  draw(view, ctx, forward ? prev : null);
}

// ---------------------------------------------------------------- motion
// A forward step plays as a short sequence (about 1.3 s):
//   1. cards: every played card flies from its hand (or the held tray / the
//      discard pile) to where it lands: its city column, under its wonder
//      stage (face down) or the discard pile; the last card of an Age goes to
//      the discard. Built cards and stages glow once; free builds get a tag.
//   2. coins: trade payments fly from the payer's purse to the neighbour's
//      (or the bank, the age token), income (+3 for a discard, commercial
//      cards) from the bank to the purse; the purse numbers count along.
//   3. pass: within an Age every remaining hand slides, face down, to the
//      next seat in the Age's direction (the arrow by the age token lights
//      up); the hands reappear as their stack arrives.
// At the end of an Age: after 1 and 2, the military moment: a panel compares
// shields between every pair of neighbours, the winner highlighted, holds
// ~2.6 s (click / tap / Enter / Space / Escape skips), then the victory and
// defeat tokens fly to each seat's battle points, and the next Age's hands
// are dealt from the age token. whenIdle() lets the replay autoplay wait for
// this moment. Reduced motion: no flights; the military panel is shown as a
// static notice until dismissed (or ~6 s). Backward steps and jumps snap.
const T = { card: 560, stagger: 70, coins: 420, coinGap: 90, coinDur: 520, passDur: 560, hold: 2600, tokDur: 620, dealDur: 520 };

const motion = {
  gen: 0,           // bumped by finishMotion: stale timers do nothing
  timers: [],
  anims: [],
  cleanups: [],     // restore everything a choreography changed (idempotent)
  holding: false,   // the end-of-age moment is running
  idleResolve: null,
  idle: null,
  deferred: null,   // play: a render waiting for the motion to end
  deferId: 0,
};

const busy = () => motion.timers.length > 0 || motion.anims.length > 0;

// Resolves when the current step's must-see moment (the end-of-age military
// summary) is over, at once otherwise. The replay shell's autoplay waits on it.
export function whenIdle() {
  return motion.holding && motion.idle ? motion.idle : Promise.resolve();
}

function later(ms, fn) {
  const g = motion.gen;
  const id = setTimeout(() => {
    motion.timers = motion.timers.filter((t) => t !== id);
    if (g === motion.gen) fn();
  }, Math.max(0, ms));
  motion.timers.push(id);
}

const once = (fn) => { let done = false; return () => { if (!done) { done = true; fn(); } }; };
function onCleanup(fn) { const f = once(fn); motion.cleanups.push(f); return f; }

function startHold() {
  motion.holding = true;
  motion.idle = new Promise((r) => { motion.idleResolve = r; });
}

// Jump to the settled state: stop every timer and flight, undo every
// temporary change, empty the fly layers, release a waiting render.
function finishMotion(over = false) {
  if (!over && busy()) hush();
  motion.gen++;
  for (const t of motion.timers) clearTimeout(t);
  motion.timers = [];
  const anims = motion.anims;
  motion.anims = [];
  for (const a of anims) { try { a.cancel(); } catch { /* gone */ } }
  const cl = motion.cleanups;
  motion.cleanups = [];
  for (const f of cl) { try { f(); } catch (e) { console.error(e); } }
  if (ui.container) for (const l of ui.container.querySelectorAll(".sw-fly, .sw-phfly")) l.replaceChildren();
  motion.holding = false;
  if (motion.idleResolve) { motion.idleResolve(); motion.idleResolve = null; motion.idle = null; }
  const d = motion.deferred;
  motion.deferred = null;
  if (d) queueMicrotask(d);
}

const root = () => ui.container.querySelector(ui.phone ? ".sw-ph" : ".sw-table");
const layer = () => ui.container.querySelector(ui.phone ? ".sw-phfly" : ".sw-fly");
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const visible = (el) => !!el && (el.offsetWidth > 0 || el.offsetHeight > 0);
// phone: inside the scrolled seats list (a label for a seat scrolled out of
// view would only cover the dock)
function onScreen(el) {
  if (!ui.phone) return true;
  const sc = ui.container.querySelector(".ph-scroll");
  if (!el || !sc) return false;
  const r = el.getBoundingClientRect();
  const s = sc.getBoundingClientRect();
  return r.bottom > s.top && r.top < s.bottom;
}

// An element's box in fly-layer coordinates (desktop: unzoomed stage px;
// phone: px of the viewport, the centre kept on screen so nothing flies
// off to a scrolled-away seat). null when it is not laid out.
function rectIn(el) {
  if (!el) return null;
  const r = el.getBoundingClientRect();
  if (!r.width && !r.height) return null;
  if (ui.phone) {
    const v = ui.container.querySelector(".sw-viewport").getBoundingClientRect();
    const cx = clamp(r.left - v.left + r.width / 2, 12, v.width - 12);
    const cy = clamp(r.top - v.top + r.height / 2, 12, v.height - 12);
    return { x: cx - r.width / 2, y: cy - r.height / 2, w: r.width, h: r.height };
  }
  const s = ui.container.querySelector(".sw-stage").getBoundingClientRect();
  const z = ui.zoom || 1;
  return { x: (r.left - s.left) / z, y: (r.top - s.top) / z, w: r.width / z, h: r.height / z };
}

// One ghost flying from `from` to `to` (boxes from rectIn): sized w×h and
// centred on `to`; it starts scaled s0 over `from` and ends scaled s1.
// A ghost that starts later than ~1/4 s is only created then (it must not
// sit over its source while earlier phases play).
function flight(html, from, to, opts = {}) {
  const { delay = 0, dur = T.card } = opts;
  if (delay > 240) {
    later(delay, () => flight(html, from, to, { ...opts, delay: 0 }));
    return delay + dur;
  }
  return flightNow(html, from, to, opts);
}

function flightNow(html, from, to, { w, h, delay = 0, dur = T.card, cls = "", arc = -30, s0 = 1, s1 = 1, fade = false, onLand = null } = {}) {
  const lay = layer();
  if (!lay || !from || !to) { if (onLand) later(delay + dur, onLand); return delay + dur; }
  const cx = to.x + to.w / 2;
  const cy = to.y + to.h / 2;
  const g = document.createElement("div");
  g.className = `ghost ${cls}`;
  g.setAttribute("aria-hidden", "true");
  g.style.cssText = `left:${cx - w / 2}px;top:${cy - h / 2}px;width:${w}px;height:${h}px;--cw:${w}px`;
  g.innerHTML = html;
  lay.appendChild(g);
  const dx = from.x + from.w / 2 - cx;
  const dy = from.y + from.h / 2 - cy;
  const a = g.animate([
    { transform: `translate(${dx}px, ${dy}px) scale(${s0})`, opacity: 0.85 },
    { transform: `translate(${dx * 0.45}px, ${dy * 0.45 + arc}px) scale(${((s0 + s1) / 2) * 1.06})`, opacity: 1, offset: 0.55 },
    { transform: `translate(0, 0) scale(${s1})`, opacity: fade ? 0.15 : 1 },
  ], { duration: dur, delay, easing: "cubic-bezier(.3,.7,.25,1)", fill: "both" });
  motion.anims.push(a);
  const done = onCleanup(() => g.remove());
  const drop = () => { motion.anims = motion.anims.filter((x) => x !== a); done(); };
  a.onfinish = () => { drop(); if (onLand) onLand(); };
  a.oncancel = drop;
  return delay + dur;
}

// Hide an element until its reveal() (or the end of the motion).
function hideEl(el) {
  if (!el) return () => {};
  // several ghosts may land on one element (leftovers on the discard pile):
  // it shows again when the last of them arrives
  el.swHidden = (el.swHidden || 0) + 1;
  el.style.visibility = "hidden";
  const restore = onCleanup(() => {
    el.swHidden = Math.max(0, (el.swHidden || 0) - 1);
    if (!el.swHidden) el.style.visibility = "";
  });
  return () => {
    restore();
    if (!el.isConnected || el.swHidden) return;
    const a = el.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 200, easing: "ease-out" });
    motion.anims.push(a);
    a.onfinish = a.oncancel = () => { motion.anims = motion.anims.filter((x) => x !== a); };
  };
}

// Replay a one-shot CSS animation class (removed when the motion ends).
function flash(el, cls) {
  if (!el || !el.isConnected) return;
  el.classList.remove(cls);
  void el.offsetWidth;
  el.classList.add(cls);
  onCleanup(() => el.classList.remove(cls));
}

function floatTag(text, rect, at, cls = "") {
  const lay = layer();
  if (!lay || !rect) return;
  later(at, () => {
    const g = document.createElement("div");
    g.className = `ghost tagfly ${cls}`;
    g.setAttribute("aria-hidden", "true");
    g.textContent = text;
    g.style.cssText = `left:${rect.x + rect.w / 2}px;top:${rect.y - 4}px`;
    lay.appendChild(g);
    const a = g.animate([
      { transform: "translate(-50%, -30%)", opacity: 0 },
      { transform: "translate(-50%, -100%)", opacity: 1, offset: 0.2 },
      { transform: "translate(-50%, -100%)", opacity: 1, offset: 0.75 },
      { transform: "translate(-50%, -150%)", opacity: 0 },
    ], { duration: 1200, easing: "ease-out", fill: "both" });
    motion.anims.push(a);
    const done = onCleanup(() => g.remove());
    a.onfinish = a.oncancel = () => { motion.anims = motion.anims.filter((x) => x !== a); done(); };
  });
}

// The view's last step closed an Age (its military is in military_new). A
// jump of several steps (a view that waited behind the end-of-age moment, a
// reconnect) only counts if its last step is the one that closed the Age:
// otherwise the shields and tokens on screen belong to a later turn.
const ageEnded = (prev, view) => (view.age > prev.age
  || (view.decision.kind === "done" && prev.decision.kind !== "done"))
  && (view.step === prev.step + 1 || view.players.some((pl) => (pl.military_new || []).length > 0));
// the Age whose conflicts the view's last step resolved
const endedAge = (view) => (view.decision.kind === "done" ? view.age : view.age - 1);
const handCount = (pl) => pl.hand_count ?? pl.hand.length;
const seatEl = (p) => root().querySelector(`[data-seat="${p}"]`);
const handEl = (p) => root().querySelector(`[data-hand="${p}"]`) || root().querySelector(`[data-seat="${p}"] .ph-hn`);
const bankEl = () => root().querySelector(".age-token") || root().querySelector(".ph-age");
const purses = (p) => [...(seatEl(p)?.querySelectorAll(".purse") || [])];
const purseEl = (p) => purses(p).find(visible) || seatEl(p);
const stackHtml = (age, k) => `<div class="stack">${renderBack(age)}${renderBack(age)}${renderBack(age)}${k ? `<b>${k}</b>` : ""}</div>`;
const stackSize = () => (ui.phone ? { w: 28, h: 39 } : { w: 46, h: 64 });

function choreograph(prev, view, ctx, sources) {
  const ageEnd = ageEnded(prev, view);
  const newAge = view.age > prev.age && view.decision.kind !== "done";
  const passing = !ageEnd && view.age === prev.age && view.turn === prev.turn + 1;
  if (ageEnd) startHold();
  const hands = passing || newAge ? view.players.map((_, p) => hideEl(handEl(p))) : [];
  const cardsEnd = flyCards(sources, view, ctx);
  const coinsEnd = coinPhase(view, T.coins);
  let t = Math.max(cardsEnd, coinsEnd);
  if (passing) t = passPhase(view, Math.max(600, cardsEnd - 120, coinsEnd - 200), hands);
  if (ageEnd) t = militaryPhase(prev, view, ctx, t + 150);
  if (newAge) t = dealPhase(view, t + 60, hands);
  endSounds(view, t);
  later(t + 80, () => finishMotion(true));
}

// The last sound of a step: the end of the game, or in play that the next choice is yours.
function endSounds(view, t) {
  const mine = ui.mode === "play" && !ui.spectator;
  if (view.decision.kind === "done") cue(!mine || ranks(view)[ui.viewAs] === 1 ? "won" : "lost", t + 200);
  else if (mine && view.players[ui.viewAs].pending) cue("turn", t);
}

function captureSources(view) {
  const r = root();
  const out = [];
  view.players.forEach((pl, p) => {
    for (const m of pl.moves || []) {
      let el = null;
      if (m.src === "discard") {
        el = r.querySelector(`[data-option][data-card="${m.card}"]`) || r.querySelector(".discard-pile, .ph-disc");
      } else {
        const hand = r.querySelector(`[data-hand="${p}"]`);
        el = (m.card && hand?.querySelector(`[data-card="${m.card}"]`))
          || (m.card && r.querySelector(`[data-seat="${p}"] [data-held][data-card="${m.card}"]`))
          || hand?.querySelector(".back") || hand
          || r.querySelector(`[data-seat="${p}"] .ph-hn`) || r.querySelector(`[data-seat="${p}"]`);
      }
      const from = rectIn(el);
      if (from) out.push({ p, m, from });
    }
  });
  return out;
}

// Where a moved card lands. land: the ghost becomes that very element (it is
// hidden until then); otherwise (a phone counter) it shrinks into it.
function cardDest(p, m, ctx) {
  const r = root();
  const city = seatEl(p);
  if (m.dst === "city") {
    const all = city?.querySelectorAll(`.cgrid [data-card="${m.card}"], .ph-chips [data-card="${m.card}"]`);
    const el = all?.[all.length - 1];
    if (visible(el)) return { el, land: true };
    return { el: city?.querySelector(`.ph-cc.k-${cardInfo(ctx, m.card).color}`) || city, land: false };
  }
  if (m.dst === "wonder") {
    const st = city?.querySelector(`[data-stage="${m.stage}"]`);
    if (visible(st)) return { el: st.querySelector(".tucked") || st, land: true, stage: st };
    return { el: city?.querySelectorAll(".ph-pips .pip")[m.stage] || city, land: false };
  }
  const el = r.querySelector(".discard-pile .pile-card:last-child") || r.querySelector(".ph-disc .back") || r.querySelector(".discard-pile, .ph-disc");
  return { el, land: !!el?.matches(".pile-card, .back") };
}

const FREE_TAG = { chain: "Free: chain", olympia: "Free: Olympia", discard_pile: "Free from discard" };

function flyCards(sources, view, ctx) {
  let end = 0;
  sources.forEach(({ p, m, from }, i) => {
    const { el, land, stage } = cardDest(p, m, ctx);
    const to = rectIn(el);
    if (!to) return;
    const delay = i * T.stagger;
    const city = m.dst === "city";
    const html = city ? renderChip(m.card, ctx) : renderBack(m.age ?? cardInfo(ctx, m.card).age);
    let w = to.w;
    let h = to.h;
    let s1 = 1;
    if (!land) {
      [w, h] = city ? (ui.phone ? [100, 22] : [120, 25]) : (ui.phone ? [26, 36] : [46, 64]);
      s1 = 0.35;
    }
    const s0 = clamp(from.w / w, 0.2, 3);
    const restore = land ? hideEl(el) : null;
    cue(city ? "card" : m.dst === "wonder" ? "build" : "tuck", delay + (city ? 0 : T.card - 60));
    end = Math.max(end, flight(html, from, to, {
      w, h, delay, s0, s1, fade: !land, cls: city ? "chipfly" : "",
      onLand: () => {
        if (restore) restore();
        flash(stage || el, land && m.dst !== "discard" ? "sw-new" : "sw-bump");
      },
    }));
    const tag = m.dst === "wonder" ? `Wonder stage ${ROMAN[m.stage] || ""}` : FREE_TAG[m.via];
    if (tag && m.kind !== "leftover" && onScreen(stage || el)) floatTag(tag, rectIn(stage || el), delay + T.card - 80, m.dst === "wonder" ? "tf-stage" : "tf-free");
  });
  return end;
}

// Coins: payments payer → neighbour / bank, then income bank → seat. The
// purse numbers start at the old amount and count along with the flights.
function coinPhase(view, start) {
  const n = view.players.length;
  const L = (p) => (p + 1) % n;
  const R = (p) => (p - 1 + n) % n;
  const flows = [];
  const paid = Array(n).fill(0);
  const got = Array(n).fill(0);
  view.players.forEach((pl, p) => {
    for (const m of pl.moves || []) {
      const [l, r, b] = m.pay || [0, 0, 0];
      if (l) { flows.push([p, L(p), l]); paid[p] += l; got[L(p)] += l; }
      if (r) { flows.push([p, R(p), r]); paid[p] += r; got[R(p)] += r; }
      if (b) { flows.push([p, "bank", b]); paid[p] += b; }
    }
  });
  view.players.forEach((pl, p) => {
    const inc = (pl.coins_delta || 0) + paid[p] - got[p];
    if (inc > 0) flows.push(["bank", p, inc]);
    else if (inc < 0) flows.push([p, "bank", -inc]);
  });
  if (!flows.length) return start;
  const shown = view.players.map((pl) => pl.coins - (pl.coins_delta || 0));
  const setPurse = (p, v) => { for (const el of purses(p)) { const b = el.querySelector("b"); if (b) b.textContent = v; } };
  view.players.forEach((pl, p) => { if (flows.some(([a, b]) => a === p || b === p)) setPurse(p, shown[p]); });
  onCleanup(() => view.players.forEach((pl, p) => setPurse(p, pl.coins)));
  const size = ui.phone ? 24 : 28;
  let end = start;
  flows.forEach(([a, b, amt], i) => {
    const at = start + i * T.coinGap;
    const from = rectIn(a === "bank" ? bankEl() : purseEl(a));
    const to = rectIn(b === "bank" ? bankEl() : purseEl(b));
    cue("coin", at + T.coinDur - 40);
    if (a !== "bank") later(at, () => { shown[a] -= amt; setPurse(a, shown[a]); flash(purseEl(a), "sw-bump-down"); });
    end = Math.max(end, flight(`<span class="coin"><b>${amt}</b></span>`, from, to, {
      w: size, h: size, delay: at, dur: T.coinDur, arc: -40, cls: "coinfly",
      onLand: () => { if (b !== "bank") { shown[b] += amt; setPurse(b, shown[b]); flash(purseEl(b), "sw-bump-up"); } },
    }));
  });
  return end;
}

function passPhase(view, start, hands) {
  const n = view.players.length;
  const dir = view.pass === "left" ? 1 : -1;
  const arrow = root().querySelector(".agewrap") || root().querySelector(".ph-pass");
  if (arrow) {
    later(start - 80, () => { arrow.classList.add("passing"); });
    later(start + T.passDur + 300, () => arrow.classList.remove("passing"));
    onCleanup(() => arrow.classList.remove("passing"));
  }
  let end = start;
  cue("tuck", start + 60);
  const { w, h } = stackSize();
  view.players.forEach((_, p) => {
    const q = (p + dir + n) % n;      // q receives what is left of p's hand
    const k = handCount(view.players[q]);
    const reveal = hands[q] || (() => {});
    const from = rectIn(handEl(p));
    const to = rectIn(handEl(q));
    if (!k || !from || !to) { later(start, reveal); return; }
    end = Math.max(end, flight(stackHtml(view.age, k), from, to, {
      w, h, delay: start + p * 40, dur: T.passDur, arc: -26, cls: "stackfly", onLand: reveal,
    }));
  });
  return end;
}

function dealPhase(view, start, hands) {
  const bank = rectIn(bankEl());
  later(start, () => flash(bankEl(), "sw-new"));
  cue("round", start);
  cue("shuffle", start + 150);
  let end = start;
  const { w, h } = stackSize();
  view.players.forEach((pl, p) => {
    const reveal = hands[p] || (() => {});
    const to = rectIn(handEl(p));
    if (!bank || !to) { later(start, reveal); return; }
    end = Math.max(end, flight(stackHtml(view.age, handCount(pl)), bank, to, {
      w, h, delay: start + p * 60, dur: T.dealDur, arc: -20, s0: 0.6, cls: "stackfly", onLand: reveal,
    }));
  });
  return end;
}

// ---------------------------------------------------------------- military moment
// Neighbours (a, a+1) fight once per pair; each side compares shields.
function conflicts(prev, view) {
  const n = view.players.length;
  const win = [1, 3, 5][endedAge(view) - 1] ?? 1;
  const rows = [];
  for (let a = 0; a < n && n > 1; a++) {
    const b = (a + 1) % n;
    const sa = view.players[a].shields;
    const sb = view.players[b].shields;
    rows.push({ a, b, sa, sb, res: sa > sb ? "a" : sb > sa ? "b" : "tie" });
  }
  return { win, rows };
}

function militaryPanel(prev, view, ctx, { still = false } = {}) {
  const { win, rows } = conflicts(prev, view);
  const side = (p, sh, res, mirror) => {
    const s = ctx.seats[p];
    const tok = res === "tie" ? "" : `<span class="mtok ${res === "win" ? "win" : "loss"}" data-mil-p="${p}">${res === "win" ? `+${win}` : "−1"}</span>`;
    const parts = [
      `<span class="ml-who"><span class="seatpill">${esc(s.label)}</span><span class="ml-wn">${esc(s.wonder)}</span></span>`,
      `<span class="ml-sh">${icon("shield")}<b>${sh}</b></span>`,
      tok,
    ];
    return `<span class="ml-side ${res}${mirror ? " mirror" : ""}">${(mirror ? parts.reverse() : parts).join("")}</span>`;
  };
  const body = rows.map((r, i) => `<div class="ml-row" style="--i:${i}">
      ${side(r.a, r.sa, r.res === "tie" ? "tie" : r.res === "a" ? "win" : "lose", false)}
      <span class="ml-vs">${r.res === "tie" ? "draw" : "vs"}</span>
      ${side(r.b, r.sb, r.res === "tie" ? "tie" : r.res === "b" ? "win" : "lose", true)}
    </div>`).join("");
  const el = document.createElement("div");
  el.className = `sw-mil${still ? " still" : ""}`;
  el.setAttribute("role", "status");
  el.innerHTML = `<header><span class="ml-age">End of Age ${ROMAN[endedAge(view) - 1]}</span><b>Military conflicts</b>
      <span class="ml-key">More shields than a neighbour: <span class="mtok win">+${win}</span> · fewer: <span class="mtok loss">−1</span> · equal: nothing</span></header>
    <div class="ml-rows">${body || `<p class="ml-none">No neighbours to fight.</p>`}</div>
    <footer>${ui.phone ? "Tap" : "Click or press Enter"} to continue</footer>`;
  return el;
}

// Skip the moment on a click on the panel or Enter / Space / Escape.
function skippable(panel) {
  panel.addEventListener("click", (e) => { e.stopPropagation(); finishMotion(); });
  const onKey = (e) => {
    if (e.key !== "Enter" && e.key !== " " && e.key !== "Escape") return;
    e.preventDefault();
    e.stopPropagation();
    finishMotion();
  };
  document.addEventListener("keydown", onKey, true);
  onCleanup(() => document.removeEventListener("keydown", onKey, true));
}

const milTarget = (p) => seatEl(p)?.querySelector(".ph-milpts") || seatEl(p);

function militaryPhase(prev, view, ctx, start) {
  // the new tokens and point totals show as the tokens arrive
  const reveals = view.players.map((pl, p) => {
    const k = (pl.military_new || []).length;
    const fns = [];
    const pts = seatEl(p)?.querySelector(".ph-milpts");
    if (pts && k) {
      const html = pts.innerHTML;
      const old = pl.military_points - pl.military_new.reduce((x, y) => x + y, 0);
      pts.innerHTML = `${signedMil(old)}<small>war</small>`;
      const back = onCleanup(() => { pts.innerHTML = html; });
      fns.push(() => { back(); flash(pts, "sw-bump-up"); });
    }
    return () => fns.forEach((f) => f());
  });
  const panel = militaryPanel(prev, view, ctx);
  later(start, () => {
    layer()?.appendChild(panel);
    skippable(panel);
  });
  cue("attack", start);
  const tFly = start + T.hold;
  later(tFly, () => {
    const left = view.players.map(() => 0);
    const toks = [...panel.querySelectorAll("[data-mil-p]")];
    toks.forEach((t) => { left[Number(t.dataset.milP)] += 1; });
    toks.forEach((t, i) => {
      const p = Number(t.dataset.milP);
      const from = rectIn(t);
      t.style.visibility = "hidden";
      const to = rectIn(milTarget(p));
      const tw = from ? from.w : 24;
      const th = from ? from.h : 16;
      flight(t.outerHTML.replace(/ data-mil-p="\d+"/, ""), from, to, {
        w: tw, h: th, delay: i * 50, dur: T.tokDur, arc: -34, cls: "tokfly",
        onLand: () => { left[p] -= 1; if (!left[p]) reveals[p](); },
      });
    });
    view.players.forEach((_, p) => { if (!toks.some((t) => Number(t.dataset.milP) === p)) reveals[p](); });
    panel.classList.add("leaving");
  });
  const nTok = 2 * view.players.length;
  const end = tFly + T.tokDur + nTok * 50;
  later(end - 150, () => panel.remove());
  return end;
}

function staticMilitary(prev, view, ctx) {
  startHold();
  const panel = militaryPanel(prev, view, ctx, { still: true });
  layer()?.appendChild(panel);
  skippable(panel);
  later(6000, () => finishMotion(true));
}

// ---------------------------------------------------------------- events
function onClick(e) {
  const t = e.target;
  const vb = t.closest("[data-viewas]");
  if (vb) { ui.viewAs = Number(vb.dataset.viewas); ui.selected = null; rerender(); return; }
  if (t.closest("[data-discard]")) { ui.discardOpen = !ui.discardOpen; rerender(); return; }
  const pk = !t.closest(".sw-peek .sw-seat") && t.closest("[data-peek]");
  if (pk) { togglePeek(Number(pk.dataset.peek)); return; }
  const ex = t.closest("[data-expand]");
  if (ex) {
    const p = Number(ex.dataset.expand);
    if (ui.expandFlip.has(p)) ui.expandFlip.delete(p); else ui.expandFlip.add(p);
    rerender();
    return;
  }
  if (t.closest("[data-deselect]")) { ui.selected = null; rerender(); return; }
  if (ui.mode !== "play") return;   // replay: hand / chooser are inert
  const card = t.closest("[data-action-card]");
  if (card) { select(card.dataset.actionCard); return; }
  const act = t.closest("[data-act]");
  if (act && ui.selected && ui.onAction) { ui.onAction({ kind: act.dataset.act, card: ui.selected }); return; }
  const pay = t.closest("[data-pay]");
  if (pay && ui.onAction) {
    const [left, right] = pay.dataset.pay.split(",").map(Number);
    ui.onAction({ kind: "pay", left, right });
  }
}

function togglePeek(p) {
  ui.peek = ui.peek === p ? null : p;
  rerender();
  root().querySelector(`[data-peek="${p}"]`)?.focus({ preventScroll: true });
}

// Picking the selected card again puts it back.
function select(id) {
  ui.selected = ui.selected === id ? null : id;
  rerender();
}

// Play from the keyboard, wherever the focus is on the page.
document.addEventListener("keydown", (e) => {
  if (ui.mode !== "play" || ui.locked || ui.sent || motion.holding || e.ctrlKey || e.metaKey || e.altKey || e.repeat) return;
  const c = ui.container;
  if (!c?.isConnected || !c.querySelector(":scope > .sw-viewport") || c.querySelector(":scope > .play-over")) return;
  if (e.target.closest?.("input, select, textarea")) return;
  const pl = ui.view?.players[ui.viewAs];
  if (!pl?.pending || ui.view.decision.kind === "pay") return;
  const ids = discardOptions(pl, ui.view) || pl.hand;
  if (/^[1-9]$/.test(e.key) && ids[e.key - 1]) { ui.selected = ids[e.key - 1]; rerender(); return; }
  if (e.key === "Escape" && ui.selected) { select(ui.selected); return; }
  const kind = { b: "build", w: "wonder", d: "discard" }[e.key.toLowerCase()]
    || (e.key === "Enter" && !e.target.closest?.("button, a, summary, [role=button]") ? "build" : null);
  if (kind && ui.selected) ui.onAction?.({ kind, card: ui.selected });
});

function onChange(e) {
  if (e.target.matches("[data-showhands]")) { ui.showHands = e.target.checked; e.target.blur(); rerender(); }
}

function onKey(e) {
  if ((e.key === "Enter" || e.key === " ") && e.target.matches("[data-action-card], section[data-peek]")) {
    e.preventDefault();
    e.stopPropagation();
    e.target.click();
  }
  if (e.key === "Escape" && ui.peek != null) togglePeek(ui.peek);
  if (e.key === "Escape" && ui.discardOpen) { ui.discardOpen = false; rerender(); }
}
