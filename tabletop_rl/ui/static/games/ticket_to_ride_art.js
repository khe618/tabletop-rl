// Ticket to Ride: the pictures on the cards, all our own drawings. Every colour of train
// card has a car of its own, side on and on its rails (96 x 60), and the locomotive has
// all the colours. They are drawn with the colours the card's class sets in
// ticket_to_ride.css: --c the card, --b the car, --d its lines, --w what shines, --h hills.

const wheel = (x, r = 4) => `<circle class="tc-d" cx="${x}" cy="${50 - r}" r="${r}"/><circle class="tc-w" cx="${x}" cy="${50 - r}" r="${(r * 0.4).toFixed(1)}"/>`;
const truck = (x) => `<path class="tc-d" d="M${x - 8} 41h16l-2 4H${x - 6}z"/>${wheel(x - 5)}${wheel(x + 5)}`;
const under = `<path class="tc-d" d="M5 39h86v3H5zM1 40h5v1.500H1zM90 40h5v1.500h-5z"/>${truck(20)}${truck(76)}`;
const lines = (xs, y, h) => `<path class="tc-l" d="${xs.map((x) => `M${x} ${y}v${h}`).join("")}"/>`;
const steps = (from, to, by) => Array.from({ length: Math.floor((to - from) / by) + 1 }, (_, i) => from + i * by);

const CARS = [
  // red: a boxcar with its sliding door
  `<path class="tc-b tc-e" d="M8 17h80v22H8z"/><path class="tc-d" d="M6 14h84v3.500H6z"/>${lines(steps(14, 32, 6), 18, 21)}${lines(steps(64, 82, 6), 18, 21)}
   <path class="tc-w tc-e" d="M38 18h20v21H38z"/><path class="tc-l" d="M38 18l20 21M58 18 38 39"/><path class="tc-d" d="M35 17h26v2H35z"/>${under}`,
  // orange: a tank car
  `<path class="tc-b tc-e" d="M14 17h68q7 0 7 10.500T82 38H14q-7 0-7-10.500T14 17z"/><path class="tc-w" d="M14 20h68q2.500 0 3.500 3H10.500q1-3 3.500-3z" opacity=".75"/>
   <path class="tc-b tc-e" d="M41 17v-5h14v5z"/><path class="tc-d" d="M39 10h18v2.500H39z"/>${lines([24, 40, 56, 72], 17, 21)}<path class="tc-l" d="M8 29h80"/>${under}`,
  // yellow: a flat car with logs
  `<path class="tc-d" d="M6 35h84v5H6z"/>${[[30, 0], [23, 5], [16, 10]].map(([y, inset]) => `<rect class="tc-b tc-e" x="${10 + inset}" y="${y - 1}" width="${76 - 2 * inset}" height="7" rx="3.500"/><circle class="tc-w tc-e" cx="${13.5 + inset}" cy="${y + 2.500}" r="3.500"/><path class="tc-l" d="M${24 + inset} ${y + 2}h${18 - inset}M${54} ${y + 3}h${20 - inset}"/>`).join("")}
   <path class="tc-d" d="M29 14h2.500v22H29zM65 14h2.500v22H65z"/>${under}`,
  // green: a caboose with its lookout
  `<path class="tc-b tc-e" d="M16 20h64v19H16z"/><path class="tc-b tc-e" d="M37 9h24v9H37z"/><path class="tc-d" d="M34 6.500h30V10H34zM9 17h78v3.500H9z"/>
   <path class="tc-w tc-e" d="M40 11.500h8v5h-8zM50 11.500h8v5h-8zM24 25h10v8H24zM43 25h10v8H43zM62 25h10v8H62z"/><path class="tc-l" d="M11 20v19M85 20v19M7 30h9M80 30h9M7 39V30M89 39V30"/>${under}`,
  // blue: a passenger coach
  `<path class="tc-b tc-e" d="M6 19h84v20H6z"/><path class="tc-d" d="M10 13h76l5 6.500H5z"/>${steps(16, 72, 9.333).map((x) => `<rect class="tc-w tc-e" x="${x.toFixed(1)}" y="22.500" width="6.500" height="8.500" rx="1.500"/>`).join("")}
   <path class="tc-l" d="M6 34h84M12 19v20M84 19v20"/>${under}`,
  // pink: a stock car with open slats
  `<path class="tc-d" d="M8 17h80v22H8z"/>${steps(18, 36, 4.5).map((y) => `<path class="tc-b" d="M8 ${y}h80v2.800H8z"/>`).join("")}<path class="tc-b tc-e" d="M7 17h4v22H7zM29 17h4v22h-4zM63 17h4v22h-4zM85 17h4v22h-4zM40 17h16v22H40z"/>
   <path class="tc-l" d="M11 38 29 18M67 18l18 20"/><path class="tc-w tc-e" d="M43 21h10v7H43z"/><path class="tc-d" d="M6 13.500q42-4 84 0V17H6z"/>${under}`,
  // white: a mail car with round-topped doors
  `<path class="tc-b tc-e" d="M6 18h84v21H6z"/><path class="tc-d" d="M6 18q3-6 10-6h64q7 0 10 6z"/><path class="tc-w tc-e" d="M20 39V26q0-4 6-4t6 4v13zM64 39V26q0-4 6-4t6 4v13z"/>
   <path class="tc-l" d="M6 34.500h14M32 34.500h32M76 34.500h14M20 30h12M64 30h12"/><path class="tc-w tc-e" d="M39 22.500h18v8.500H39z"/><path class="tc-l" d="m39 22.500 9 5 9-5"/>${under}`,
  // black: a hopper heaped with coal
  `<path class="tc-d" d="M12 19q5-7 12-5 5-6 12-2 6-5 13-1 7-4 12 1 7-3 11 2 8-1 12 5z"/><path class="tc-b tc-e" d="M7 18h82l-4 14-10 8H61l-6-6H41l-6 6H21l-10-8z"/>${lines(steps(20, 76, 8), 19, 13)}
   <path class="tc-w" d="M7 18h82v2.500H7z"/>${under}`,
  // locomotive: a steam engine and its smoke
  `<path class="tc-smoke" d="M80 13q-9 1-11-4-8 3-13-2-9 4-15-2-10 3-17-3h64q8 5-8 11z"/>
   <path class="tc-b tc-e" d="M37 20h44q5 0 5 7.500T81 35H37z"/><path class="tc-b tc-e" d="M12 14h26v25H12z"/><path class="tc-d" d="M8 10.500h34V14H8z"/><path class="tc-w tc-e" d="M17 18h7v8h-7zM27 18h7v8h-7z"/>
   <path class="tc-b tc-e" d="M73 20v-6h-2.500v-3H82v3h-2.500v6zM50 20q0-5 4.500-5t4.500 5z"/><path class="tc-w" d="M43 20h2.500v15H43zM63 20h2.500v15H63zM84 21h3v5h-3z"/>
   <path class="tc-d" d="M8 35h78v5H8zM84 38h4l7 11H84z"/>${wheel(20, 7)}${wheel(37, 7)}${wheel(54, 7)}${wheel(71, 4)}${wheel(81, 4)}<path class="tc-w" d="M19 42h36v2H19z"/>`,
];
const RAINBOW = [0, 1, 2, 3, 4, 5].map((c, i) => `<path style="fill:var(--c${c})" d="M${i * 16 + 6} 0h17l-12 60h-17z"/>`).join("")
  + `<path style="fill:var(--c0)" d="M0 0h7L0 35z"/><path style="fill:var(--c5)" d="M96 0v60H79L91 0z"/>`;

export const trainArt = (c) => `<svg class="ttr-art" viewBox="0 0 96 60" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
  ${c === 8 ? RAINBOW : `<circle class="tc-sun" cx="70" cy="22" r="20"/><path class="tc-h" d="M0 36q14-13 28-5 12-12 30-1 16-9 38 3v27H0z"/>`}
  <path class="tc-g" d="M0 47h96v13H0z"/><path class="tc-d" d="${steps(2, 92, 9).map((x) => `M${x} 51h5v3h-5z`).join("")}M0 50h96v1.500H0z"/>${CARS[c]}</svg>`;

// The backs of the two piles: a wheel for the train cards, a ticket for the destinations.
export const backArt = (kind) => `<svg class="ttr-art" viewBox="0 0 96 60" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
  <rect class="tk-frame" x="5" y="5" width="86" height="50" rx="4"/>${kind === "deck"
    ? `<g class="tk-line"><circle cx="48" cy="30" r="17"/><circle cx="48" cy="30" r="21"/>${steps(0, 157.5, 22.5).map((a) => `<path d="M31 30h34" transform="rotate(${a} 48 30)"/>`).join("")}</g>`
    : `<path class="tk-line" d="M14 13h68v11a6 6 0 0 0 0 12v11H14V36a6 6 0 0 0 0-12zM66 15v30" stroke-dasharray="none"/>`}</svg>`;
