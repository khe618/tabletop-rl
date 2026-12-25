// The drawings of Fairweather, cut like a lino print: flat inks with a dark key line. Icons fill a
// square of 32 around (0, 0), so they can go on the chart as well as in the text.

export const INK = "#17274a";
export const GOOD = ["#b57b4a", "#3f8f6b", "#7487a6", "#eaa81e", "#ee9fb0"];      // driftwood, kelp, slate, honey, pearls
export const SEAT = ["#dc3b2a", "#2450c8", "#ffffff"];

const k = `stroke="${INK}" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"`;
const GOODS = [
  // driftwood: two bleached logs
  `<g ${k}><path d="M-13 4L8-6q5-1 5 4L-8 9q-6 1-5-5z" fill="#d9ab78"/><ellipse cx="-10" cy="6" rx="3" ry="3.6" fill="#f4dcb8"/><path d="M-6-9L11 5q3 5-2 6L-10-5q-1-5 4-4z" fill="#c58d58"/><path d="M-2-3l7 5M1 6l4-2M3-7l-3-4" fill="none"/></g>`,
  // kelp: three fronds
  `<g ${k}><path d="M0 13C-3 6 4 1 0-6s2-7 1-8c6 4 5 9 3 12s2 9-4 15z" fill="#5fb88a"/><path d="M-3 13c-6-4-3-9-7-13s-1-7-2-9c6 2 7 7 6 10s5 6 3 12z" fill="#3f9b71"/><path d="M3 13c6-3 3-8 7-11s1-6 2-8c-6 2-7 6-6 8s-5 5-3 11z" fill="#3f9b71"/></g>`,
  // slate: a stack of split stone
  `<g ${k}><path d="M-13 6l5-4h19l3 4-5 5H-9z" fill="#5f7396"/><path d="M-11 0l5-4H9l4 4-5 5H-8z" fill="#8497b8"/><path d="M-8-6l5-5H8l3 5-5 5H-5z" fill="#b3c1d8"/></g>`,
  // honey: a jar
  `<g ${k}><path d="M-9-5h18q3 3 2 8 0 9-5 10H-6q-5-1-5-10-1-5 2-8z" fill="#f6bd3a"/><path d="M-8-10H8v5H-8z" fill="#fff3d0"/><path d="M-6 2l3-3 3 3 3-3 3 3M-3 7l3-3 3 3" fill="none"/></g>`,
  // pearls: a shell with one inside
  `<g ${k}><path d="M-13 3C-14-8-6-13 0-13S14-8 13 3Q0 8-13 3z" fill="#f6b8c4"/><path d="M-6 3L-7-9M0 4v-16M6 3L7-9" fill="none"/><path d="M-13 3Q0 8 13 3 11 13 0 13T-13 3z" fill="#fbe3e6"/><circle cy="4" r="4.5" fill="#fff"/></g>`,
];
const s = `stroke="${INK}" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round"`;
const SIGNS = [
  `<g ${s}><circle r="6" fill="#ffd23c"/><path d="M0-12v-1.500M0 12v1.500M12 0h1.500M-12 0h-1.500M8.5-8.500l1-1M-8.5-8.500l-1-1M8.5 8.500l1 1M-8.5 8.500l-1 1"/></g>`,
  `<g ${s}><path d="M-9 1a5 5 0 0 1 0-9 8 7 0 0 1 14-1 5 5 0 0 1 4 10z" fill="#9fc4ea"/><path d="M-6 6l-2 6M1 6l-2 6M8 6l-2 6"/></g>`,
  `<g ${s} fill="none"><path d="M-13-3H4q6 0 6-5t-5-4.500M-13 3h21q5 0 5 4.500T9 12M-13 9H-2"/></g>`,
  `<g ${s} fill="none"><path d="M-12-8q4-4 8 0t8 0 8 0M-12 0q4-4 8 0t8 0 8 0M-12 8q4-4 8 0t8 0 8 0"/></g>`,
  `<g ${s} fill="none"><path d="M0-13v26M-11-6.500l22 13M-11 6.500l22-13M-4-11l4 4 4-4M-4 11l4-4 4 4"/></g>`,
  `<path d="M3-14L-9 2h7l-4 12L9-4H1z" fill="#ffd23c" ${s}/>`,
];

export const goodArt = (g, scale = 1, x = 0, y = 0) => `<g transform="translate(${x} ${y}) scale(${scale})">${GOODS[g]}</g>`;
export const signArt = (i, scale = 1, x = 0, y = 0) => `<g transform="translate(${x} ${y}) scale(${scale})">${SIGNS[i]}</g>`;
export const goodIcon = (g, label = "") => `<svg class="fw-i" viewBox="-16 -16 32 32" ${label ? `role="img" aria-label="${label}"` : `aria-hidden="true"`}>${GOODS[g]}</svg>`;
export const signIcon = (i) => `<svg class="fw-i" viewBox="-16 -16 32 32" aria-hidden="true">${SIGNS[i]}</svg>`;

// Standing on (0, 0).
export const house = (p) => `<g ${k}><path d="M-9 0v-11h18V0z" fill="${SEAT[p]}"/><path d="M-12-10L0-21 12-10z" fill="${p === 2 ? "#dfe6f2" : SEAT[p]}"/><path d="M-3 0v-6h6v6z" fill="#fff6da"/></g>`;
export const lighthouse = (p) => `<g ${k}><path d="M-9 0l3-28H6L9 0z" fill="${SEAT[p]}"/><path d="M-7.9-10h15.800l-.9-8H-7z" fill="${p === 2 ? "#dfe6f2" : "#fff"}"/><path d="M-6-28v-9H6v9z" fill="#ffe14a"/><path d="M-9-28H9M-8-37L0-44l8 7z" fill="${SEAT[p]}"/></g>`;
export const boat = (p) => `<g ${k}><path d="M-14 0h28l-5 8H-9z" fill="${SEAT[p]}"/><path d="M-1-2v-16L-11-2zM2-2v-13L11-2z" fill="#fff"/></g>`;
export const seatIcon = (p, what) => `<svg class="fw-i" viewBox="${{ house: "-14 -23 28 25", light: "-16 -46 32 48", boat: "-16 -20 32 30" }[what]}" aria-hidden="true">${{ house, light: lighthouse, boat }[what](p)}</svg>`;

// Every island has its own coast: a circle with a few waves in it, always the same.
export function coast(i, r) {
  const wave = (t) => 1 + .08 * Math.sin(3 * t + i * 1.7) + .055 * Math.sin(5 * t + i * 2.9) + .04 * Math.sin(2 * t - i);
  const at = Array.from({ length: 28 }, (_, n) => { const t = (n / 28) * 2 * Math.PI, d = r * wave(t); return [d * Math.cos(t) * 1.06, d * Math.sin(t) * .960]; });
  const mid = (a, b) => `${((a[0] + b[0]) / 2).toFixed(1)} ${((a[1] + b[1]) / 2).toFixed(1)}`;
  return `M${mid(at[27], at[0])}${at.map((p, n) => `Q${p[0].toFixed(1)} ${p[1].toFixed(1)} ${mid(p, at[(n + 1) % 28])}`).join("")}Z`;
}
