// The drawings of the island game, cut like a lino print: flat inks with a dark key line. Icons fill a
// square of 32 around (0, 0), so they can go on the map as well as in the text.

export const INK = "#17274a";
export const LAND = ["#d9805a", "#4f9a6c", "#a9d175", "#f2c14b", "#9aa8c2", "#eadfc4"];      // as the resources, then the desert
export const SEAT = ["#dc3b2a", "#2450c8", "#ffffff", "#2a2a33"];
const ROOF = ["#b92a1b", "#183a99", "#d5dfef", "#0e0e14"];

const k = `stroke="${INK}" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"`;
// five of the same, spread out from the tie of the sheaf, the middle one in front
const fan = (d) => [-48, 48, -24, 24, 0].map((a) => `<g transform="translate(0 4) rotate(${a})">${d}</g>`).join("");
const THINGS = [
  // brick: one, with the holes in its top
  `<g ${k}><path d="M-14.500 0L-6-9H14.500L8 0z" fill="#f0946e"/><path d="M8 0L14.500-9V0L8 9z" fill="#a8452a"/><path d="M-14.500 0H8V9H-14.500z" fill="#d4633c"/><path d="M-6-4.500h1M-.500-4.500h1M5-4.500h1" fill="none" stroke-width="2.800"/></g>`,
  // lumber: a log with its rings
  `<g ${k}><path d="M-8-8L8-11q6 2 5 9L-4 9z" fill="#9c6237"/><ellipse cx="-6" cy="1" rx="6.500" ry="9" fill="#ecc793"/><ellipse cx="-6" cy="1" rx="2.800" ry="4.500" fill="none"/><path d="M3-6l7-1.500M4-1l6-1" fill="none"/></g>`,
  // wool: a sheep
  `<g ${k}><path d="M-7 6V13M3 6V13" fill="none" stroke-width="3.200"/><path d="M-10 8.500A5 5 0 0 1-12.500 0 5 5 0 0 1-8-7 5.500 5.500 0 0 1 1-8 5.500 5.500 0 0 1 8-2 5.500 5.500 0 0 1 5 8.500 5 4 0 0 1-2.500 9 5 4 0 0 1-10 8.500z" fill="#fffaf0"/><path d="M3-7.500Q4-12 8.500-11.500 12-11 14.500-5 14.500-1.500 11-1.500 4-1 3-7.500z" fill="#e2b48c"/><path d="M4.500-8.500Q0-8-1-4.500 3-3 6-6z" fill="#e2b48c"/><path d="M9.300-7.200h0" fill="none" stroke-width="2.400"/></g>`,
  // grain: a sheaf of wheat, tied in the middle
  `<g ${k}><path d="M-3 4L-7.500 14H7.500L3 4z" fill="#e0a02c"/>${fan(`<path d="M0 0V-7" fill="none" stroke-width="5"/>`)}${fan(`<path d="M0-19Q3-17 2.200-14.500 4.600-13.500 2.900-10.500 5-9 2.500-6L0-4.500-2.500-6Q-5-9-2.900-10.500-4.600-13.500-2.200-14.500-3-17 0-19z" fill="#f4b52c"/>`)}${fan(`<path d="M0 0V-7" fill="none" stroke="#e0a02c" stroke-width="2.600"/>`)}<path d="M-3.500 4h7" fill="none" stroke-width="5.400"/><path d="M-3.300 4h6.600" fill="none" stroke="#d4633c" stroke-width="2.400"/></g>`,
  // ore: a cut lump
  `<g ${k}><path d="M-12 6L-9-6 0-12 10-7 13 5 5 11H-7z" fill="#7b8db0"/><path d="M-9-6L0-3 10-7M0-3L-2 11M0-3L13 5" fill="none"/><path d="M-9-6L0-12 10-7 0-3z" fill="#c3cfe3"/></g>`,
];

const tree = (x, y, s = 1) => `<path transform="translate(${x} ${y}) scale(${s})" d="M0-20L9-4H4L11 8H2V13H-2V8H-11L-4-4H-9z" fill="#2c7550"/>`;
const sheep = (x, y) => `<g transform="translate(${x} ${y})"><path d="M-6 5v6M5 5v6" fill="none"/><path d="M-9 4a5 5 0 0 1 0-9 6 5 0 0 1 9-3 6 5 0 0 1 9 4 5 5 0 0 1-2 8z" fill="#fffaf0"/><path d="M8-6l7 1-2 6-5-1z" fill="${INK}"/></g>`;
const SCENES = [
  // hills: a kiln among them
  `<path d="M-40 14Q-24-14-8 10 10-22 40 14z" fill="#c4623f"/><path d="M-9 12v-22L-4-26H6l5 16v22z" fill="#f0b08e"/><path d="M-4 12V2q5-6 9 0v10z" fill="${INK}"/><path d="M2-30q-6-6 1-10" fill="none"/>`,
  tree(-24, 2, 1.1) + tree(24, 0, 1.15) + tree(0, -6, 1.35),
  sheep(-17, -10) + sheep(14, 2) + `<path d="M-34 10l2-7 2 7M28-16l2-7 2 7" fill="none"/>`,
  // fields: rows of stubble and two sheaves
  `<path d="M-38 12Q0 0 38 12M-34 4Q0-8 34 4" fill="none"/>` + [-17, 15].map((x) => `<g transform="translate(${x} -10)"><path d="M-10 16L-3 2-9-14Q0-20 9-14L3 2 10 16z" fill="#ffe08a"/><path d="M-4 2H4M-3-13v11M3-13v11" fill="none"/></g>`).join(""),
  `<path d="M-40 14L-18-22-8-8 8-34 40 14z" fill="#6f81a5"/><path d="M8-34L-2-17l6 4 5-6 6 6 5-4z" fill="#fff"/><path d="M-18-22l-7 12 6-2 5 4 6-0z" fill="#fff"/>`,
  // desert: dunes under a sun
  `<circle cx="14" cy="-18" r="9" fill="#ffd23c"/><path d="M-40 14Q-20-12 0 6 20-10 40 14z" fill="#d9c79c"/><path d="M-26 10q8-8 16-2M8 9q8-6 16 0" fill="none"/>`,
];

export const scene = (t) => `<g ${k}>${SCENES[t]}</g>`;
export const thing = (r, scale = 1, x = 0, y = 0) => `<g transform="translate(${x} ${y}) scale(${scale})">${THINGS[r]}</g>`;
export const icon = (r, label = "") => `<svg class="ct-i" viewBox="-16 -16 32 32" ${label ? `role="img" aria-label="${label}"` : `aria-hidden="true"`}>${THINGS[r]}</svg>`;

// Standing on (0, 0), with a light rim so that they show on any land.
const rim = `stroke="#fff" stroke-width="6" stroke-linejoin="round"`;
const HOUSE = "M-10 0v-11L0-21l10 10V0z";
const TOWN = "M-16 0v-15h10v-13L0-36l6 8v10l10 6V0z";
export const house = (p) => `<path d="${HOUSE}" ${rim}/><g ${k}><path d="${HOUSE}" fill="${SEAT[p]}"/><path d="M-13-10L0-22 13-10" fill="none" stroke="${ROOF[p]}" stroke-width="3.500"/><path d="M-13-11.500L0-24 13-11.500" fill="none"/><path d="M-3 0v-7h6v7z" fill="#fff6da"/></g>`;
export const town = (p) => `<path d="${TOWN}" ${rim}/><g ${k}><path d="${TOWN}" fill="${SEAT[p]}"/><path d="M-6-28L0-36l6 8zM6-18l10 6H6z" fill="${ROOF[p]}"/><path d="M-3-20h6v5h-6zM-12-10h5v5h-5zM7-8h5v8H7z" fill="#fff6da"/></g>`;
export const robber = () => `<g ${k}><path d="M-13 14Q-14-4-6-7-9-20 0-21 9-20 6-7 14-4 13 14z" ${rim}/><path d="M-13 14Q-14-4-6-7-9-20 0-21 9-20 6-7 14-4 13 14z" fill="#4a3d63"/><path d="M-6-13q6-4 12 0v4q-6 3-12 0z" fill="#fff6da"/><circle cx="-2.500" cy="-11.500" r="1"/><circle cx="2.500" cy="-11.500" r="1"/></g>`;
// a road along the path `d`
export const strip = (p, d, k = 1) => [[INK, 16], ["#fff", 12], [SEAT[p], p === 2 ? 12 : 8]].map(([c, w]) => `<path d="${d}" fill="none" stroke="${c}" stroke-width="${w * k}" stroke-linecap="round"/>`).join("");
export const seatIcon = (p, what) => `<svg class="ct-i" viewBox="${{ house: "-15 -26 30 28", town: "-19 -39 38 41", road: "-16 -10 32 20" }[what]}" aria-hidden="true">${{
  house, town, road: (q) => `<path d="M-12 4L12-4" stroke="${INK}" stroke-width="10" stroke-linecap="round"/><path d="M-12 4L12-4" stroke="${SEAT[q]}" stroke-width="6" stroke-linecap="round"/>` }[what](p)}</svg>`;

const DOTS = [[], [[0, 0]], [[-6, -6], [6, 6]], [[-6, -6], [0, 0], [6, 6]], [[-6, -6], [6, -6], [-6, 6], [6, 6]], [[-6, -6], [6, -6], [0, 0], [-6, 6], [6, 6]], [[-6, -7], [6, -7], [-6, 0], [6, 0], [-6, 7], [6, 7]]];
export const die = (n) => `<svg class="ct-die" viewBox="-14 -14 28 28" role="img" aria-label="${n}"><rect x="-12.500" y="-12.500" width="25" height="25" rx="5" fill="#fff" ${k}/>${DOTS[n].map(([x, y]) => `<circle cx="${x}" cy="${y}" r="2.600" fill="${INK}"/>`).join("")}</svg>`;
export const cardIcon = () => `<svg class="ct-i" viewBox="-16 -16 32 32" role="img" aria-label="development cards"><rect x="-9" y="-13" width="18" height="26" rx="3" fill="#8a6fc4" stroke="${INK}" stroke-width="1.800"/><path d="M0-7l2 5 5 .500-4 3 1.500 5L0 3.500-4.500 6.500-3 1.500l-4-3 5-.500z" fill="#fff"/></svg>`;
