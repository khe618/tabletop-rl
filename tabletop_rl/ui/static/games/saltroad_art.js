// Saltroad's pictures: one small scene per card, drawn here as SVG from a few shared shapes
// (people, camels, dunes, jars). They are numbered as in rust/saltroad_core/src/cards.rs.
// Every scene is 120 by 80; the ground is at about 66.

const INK = "#2a2350", SALT = "#fbf8ff", ROSE = "#e9a5b4", RED = "#c2263f", SAFFRON = "#f5a81c", BLUE = "#2f5fc4", TEAL = "#12807c", SKIN = "#7a4a34";

const at = (x, y, s, inner, turn = 0) => `<g transform="translate(${x} ${y})${turn ? ` rotate(${turn})` : ""} scale(${s})">${inner}</g>`;
const flip = (inner) => `<g transform="scale(-1 1)">${inner}</g>`;
const p = (d, fill, more = "") => `<path d="${d}" fill="${fill}" ${more}/>`;
const line = (d, color, width = 2, more = "") => `<path d="${d}" fill="none" stroke="${color}" stroke-width="${width}" stroke-linecap="round" stroke-linejoin="round" ${more}/>`;
const dot = (x, y, r, fill, more = "") => `<circle cx="${x}" cy="${y}" r="${r}" fill="${fill}" ${more}/>`;

const sky = (top, low) => `<rect width="120" height="80" fill="${low}"/><rect width="120" height="34" fill="${top}"/><path d="M0 30Q30 24 60 32T120 30V44H0Z" fill="${top}" opacity=".5"/>`;
const flat = (color = SALT, edge = "#d9d2ea") => p("M0 62H120V80H0Z", color) + line("M8 69 20 66 30 70 26 78M30 70 46 67 58 71 54 80M58 71 74 67 86 70 84 80M86 70 100 66 112 70", edge, 1.2);
const dunes = (a, b) => p("M0 58Q26 40 56 56T120 50V80H0Z", a) + p("M0 70Q40 56 74 68T120 64V80H0Z", b);

// A figure in a robe, standing on 0 0, 40 high. `arms`: anything to draw in front.
const person = (robe, wrap, arms = "") => p("M-10 0C-11-14-8-26 0-27S11-14 10 0Z", robe) + p("M-10 0C-10.500-7-10-12-8.500-17L-1 0Z", "#000", 'opacity=".13"')
  + dot(0, -31, 5.2, SKIN) + p("M-6.500-30C-7.500-39 7.500-39 6.500-31 3-34.500-3-34.500-4-29-4.500-26-7-24-9-23-7.500-26-6.500-27-6.500-30Z", wrap) + arms;
const arm = (d, robe) => line(d, robe, 4.6) ;
const staff = (x = 13) => line(`M${x} 0V-38`, "#6b4320", 2.2);

const beast = (color, body, extra = "") => line("M-15-10V0M-9-10V0M9-10V0M15-10V0", color, 3.2, 'stroke-linecap="butt"') + p(body, color) + extra;
const camel = (color = "#c98b3c", cloth = RED) => beast(color, "M-21-10C-23-22-15-24-10-24-7-35 3-35 6-24 12-24 15-21 17-20 21-22 20-31 22-37L32-37Q35-34 31-32L27-31C28-20 23-9 15-9H-16Z",
  p("M-8-28C-4-34 1-34 4-28L7-15H-11Z", cloth) + line("M-10-17H6", SAFFRON, 1.8)) + line("M-21-19Q-26-14-24-9", color, 1.8);
const mule = (color = "#7d7488") => beast(color, "M-20-10C-21-20-16-22-8-22H8C14-22 17-26 20-32L19-40 23-35 26-40 26-33 33-26Q34-22 30-22L25-24C22-14 19-9 14-9H-16Z",
  p("M-9-24H6V-12H-9Z", RED) + p("M-7-30Q-2-34 4-30L6-23H-9Z", SALT)) + line("M-20-19Q-25-13-22-8", color, 2);
const dog = (color = "#4b3a6e") => p("M-12 0C-13-12-7-20 1-24L2-33 6-28 9-33 11-26 19-22Q20-18 15-18L11-17C10-10 10-6 11 0H5L3-7-3-5V0Z", color) + line("M-11-3Q-19-3-20-11", color, 3) + line("M2-18 11-15", RED, 3) + dot(10.5, -24, 1, SALT);
const heap = (w, h) => p(`M${-w} 0Q${-w * .5} ${-h * .7} 0 ${-h}Q${w * .5} ${-h * .7} ${w} 0Z`, SALT) + p(`M${-w} 0Q${-w * .5} ${-h * .7} 0 ${-h}Q${-w * .15} ${-h * .4} ${-w * .1} 0Z`, "#d9d2ea");
const sack = (c = "#b98a52") => p("M-13 0C-18-10-12-20-5-23L-8-30Q0-26 8-30L5-23C12-20 18-10 13 0Z", c) + line("M-5.500-23H5.500", RED, 2.6) + p("M-13 0C-18-10-12-20-5-23-8-14-8-6-6 0Z", "#000", 'opacity=".13"');
const slab = (w = 34, c = SALT) => p(`M${-w / 2}-9H${w / 2}V0H${-w / 2}Z`, c) + p(`M${-w / 2}-9L${-w / 2 + 6}-14H${w / 2 + 6}L${w / 2}-9Z`, "#fff") + p(`M${w / 2}-9L${w / 2 + 6}-14V-5L${w / 2} 0Z`, ROSE);
const idol = (c = "#e0a21c", d = "#a86f05") => p("M-8 0H8L6-6H-6Z", d) + p("M-6-6C-9-16-6-20-4-21-9-25-7-34 0-34S9-25 4-21C6-20 9-16 6-6Z", c) + p("M0-34C7-34 9-25 4-21 6-20 9-16 6-6H0Z", d, 'opacity=".45"')
  + line("M-3.500-28H-1.500M1.500-28H3.500M-2-24H2", INK, 1.4) + line("M-6-13Q0-8 6-13", INK, 1.4) + dot(0, -31.500, 1.4, RED);
const colossus = (c = "#8f86ad", d = "#5f5686") => p("M-24 0-20-16C-24-22-22-50-14-56-8-62 8-62 14-56 22-50 24-22 20-16L24 0Z", c) + p("M0-60.500C12-60 24-50 22-28 22-22 22-18 20-16L24 0H0Z", d, 'opacity=".55"')
  + p("M-15-42H-3V-38H-15ZM3-42H15V-38H3Z", INK) + p("M-2-40H2L4-26H-4Z", d) + line("M-8-18H8", INK, 2.4) + p("M-17-52H17L14-57H-14Z", SAFFRON);
const jar = (c = BLUE) => p("M-7 0C-13-8-10-17-4-19V-24H4V-19C10-17 13-8 7 0Z", c) + line("M-9-10H9", SALT, 2) + p("M-6-26H6V-23H-6Z", INK);
const flag = (c, d = "M0-60H18L13-54 18-48H0Z") => line("M0 0V-61", "#6b4320", 2) + p(d, c);
const steps = [[0, 0], [9, 3], [18, -1], [27, 3], [36, 0]].map(([x, y]) => `<ellipse cx="${x}" cy="${y}" rx="2.600" ry="1.300" fill="${INK}" opacity=".45"/>`).join("");
const stars = `<g fill="${SALT}">${[[12, 10], [30, 20], [48, 8], [70, 16], [92, 8], [108, 22], [60, 26]].map(([x, y]) => `<circle cx="${x}" cy="${y}" r="1.100"/>`).join("")}</g>`;
const rays = (n, a, b) => line(Array.from({ length: n }, (_, i) => { const t = Math.PI * (i + .5) / n; return `M${(-a * Math.cos(t)).toFixed(1)} ${(-a * Math.sin(t)).toFixed(1)}L${(-b * Math.cos(t)).toFixed(1)} ${(-b * Math.sin(t)).toFixed(1)}`; }).join(""), SAFFRON, 3);

const SCENES = [
  // salt, sand and the mule
  () => sky("#8fc7d8", "#c9e6e6") + flat() + p("M34 66Q60 56 86 66L78 74H42Z", RED) + line("M40 72H80", SAFFRON, 1.6) + at(60, 66, 1, heap(17, 17)),
  () => sky("#e8b45e", "#f3d08c") + dot(92, 18, 9, "#fdf0c4") + p("M0 50Q34 22 66 48T120 38V80H0Z", "#d8963b") + p("M0 66Q46 42 78 62T120 56V80H0Z", "#b8742a") + line("M16 30Q32 24 48 30T78 28M34 18Q48 13 62 18", "#fdf0c4", 2),
  () => sky("#9fb6e8", "#d5def6") + flat() + at(58, 68, 1.25, mule()),
  () => sky("#8fc7d8", "#c9e6e6") + flat() + at(56, 70, 1.45, sack()) + at(84, 70, .8, heap(16, 12)),
  () => sky("#6fa9cf", "#bfe0ea") + flat() + at(54, 72, 1.35, slab()) + at(58, 59, 1.35, slab(30)) + at(56, 46, 1.35, slab(24)) + line("M50 27V71", RED, 2.4),
  // relics
  () => sky("#5b3d8f", "#8d62b5") + p("M22 72Q60 58 98 72V80H22Z", RED) + line("M34 24C36 62 84 62 86 24", SAFFRON, 2.4)
    + [[36, 36, BLUE], [42, 46, SAFFRON], [51, 51.5, TEAL], [69, 51.5, TEAL], [78, 46, SAFFRON], [84, 36, BLUE]].map(([x, y, c]) => dot(x, y, 4, c)).join("") + p("M60 46 69 55 60 68 51 55Z", SALT) + p("M60 46 69 55 60 68Z", ROSE),
  () => sky("#1c6f78", "#3ba39c") + p("M34 66H86V80H34Z", "#d9d2ea") + p("M34 66H86V70H34Z", SALT) + at(60, 67, 1.65, idol()),
  () => sky("#e2607a", "#f3a88f") + dot(96, 22, 10, "#fdf0c4") + p("M0 64H120V80H0Z", "#f8dcd3") + at(54, 72, 1.12, colossus()) + at(100, 74, .42, camel(INK, INK)) + at(18, 75, .36, person(INK, INK)),
  // company
  () => sky("#f7c04a", "#fbe08e") + at(60, 62, 1, dot(0, 0, 25, "#f06a3a") + rays(9, 31, 40)) + flat("#fff3dc", "#efcf9a") + at(60, 72, 1.15, person(RED, SALT, arm("M-7-20-17-36M7-20 17-36", RED) + dot(-17.5, -38, 2.4, SKIN) + dot(17.5, -38, 2.4, SKIN))),
  () => sky("#3b7fc2", "#a7d3ea") + dunes("#e9b257", "#d8963b") + line("M118 78Q84 74 92 64T72 54", SALT, 2.4, 'stroke-dasharray="4 5"') + at(42, 66, 1.12, person(TEAL, SAFFRON, staff(14) + arm("M6-19 14-22", TEAL) + arm("M-6-20-15-30", TEAL))),
  () => sky("#f0a35e", "#f8d3a0") + dunes("#d8963b", "#b8742a") + at(96, 64, .78, camel("#8f5a22", TEAL)) + at(58, 68, .92, camel("#a86a2a", BLUE)) + at(18, 74, 1.02, camel("#c98b3c", RED)),
  () => sky("#37a39a", "#a9ddd0") + flat() + at(48, 72, 1.2, person(BLUE, SALT, arm("M6-19 18-15", BLUE))) + at(76, 72, 1.15, jar()) + at(96, 73, .8, jar(TEAL)) + p("M22 26C22 20 26 17 28 12 30 17 34 20 34 26A6 6 0 0 1 22 26Z", BLUE),
  () => sky("#6a4a9e", "#b58fce") + flat() + at(60, 74, 1.2, person(SAFFRON, RED, arm("M-7-20-12-38M7-20 12-38", SAFFRON))) + at(60, 29, .8, idol(SALT, ROSE)) + at(20, 74, .8, idol()) + at(100, 74, .8, idol()),
  () => sky("#f3d08c", "#f9e6b8") + flat() + at(46, 72, 1.2, person(BLUE, RED, arm("M4-19 18-14", BLUE) + line("M8-34 30-2", "#6b4320", 2.4) + p("M26-6 34-4 38 3 26 4Z", SAFFRON))) + `<g fill="#d8963b">${dot(92, 66, 5, "#d8963b")}${dot(100, 60, 3.4, "#d8963b")}${dot(106, 67, 3, "#d8963b")}${dot(98, 71, 3, "#d8963b")}${dot(110, 56, 2, "#d8963b")}</g>`,
  () => sky("#30589c", "#e79a86") + p("M50 80V70H64V60H78V50H120V80Z", SALT) + p("M50 80V77H64V67H78V57H120V80Z", "#d9d2ea") + p("M88 50V32Q99 20 110 32V50Z", RED) + p("M94 50V38Q99 32 104 38V50Z", SAFFRON) + at(30, 74, 1.12, person(SALT, SAFFRON, staff(14) + arm("M6-19 14-22", SALT))),
  () => sky("#d9484a", "#f2a35c") + dunes("#a8402f", "#7e2b2b") + at(60, 68, 1.05, camel(INK, "#4b3f7a")) + at(57, 38, .72, person(RED, INK, arm("M6-20 17-26", RED) + p("M16-27C26-32 30-42 28-50 22-44 16-36 15-29Z", SALT))) + p("M4 66Q12 56 22 64T36 66V72H4Z", "#f2a35c", 'opacity=".7"'),
  () => sky("#2a2350", "#7a3d74") + dot(82, 26, 15, SAFFRON) + dot(88, 22, 14, "#2a2350") + p("M0 62H120V80H0Z", "#4a2c62") + p("M36 72 120 66V80Z", INK, 'opacity=".6"') + at(34, 73, 1.3, person("#5b3d8f", "#1b1638", arm("M7-20 17-28", "#5b3d8f") + dot(19, -29, 2.4, SKIN))),
  () => sky("#8fc7d8", "#d7efe9") + flat() + `<rect x="66" y="44" width="26" height="26" fill="#a86a2a"/><rect x="82" y="56" width="22" height="16" fill="#c98b3c"/>${line("M66 57H92M79 44V70M82 64H104", "#6b4320", 2)}` + at(40, 72, 1.2, person(TEAL, RED, arm("M6-19 17-24", TEAL) + p("M12-32H24V-18H12Z", SALT) + line("M14.500-28H21.500M14.500-25H21.500M14.500-22H19", INK, 1.2))) + at(79, 45, .55, sack()),
  () => sky("#f5a81c", "#fbd77e") + flat() + at(36, 73, 1.2, person(RED, BLUE, arm("M6-19 15-27", RED) + p("M12-30 34-40V-22L12-26Z", SALT) + dot(34, -31, 1, INK))) + at(88, 72, .72, person(TEAL, SALT)) + at(102, 74, .72, person(BLUE, SAFFRON)) + at(76, 75, .72, person("#5b3d8f", ROSE)),
  () => sky("#3b7fc2", "#a7d3ea") + p("M58 80V40L82 30 120 36V80Z", "#e9e2f5") + p("M58 80V40L74 46V80Z", ROSE) + line("M74 46 120 42M74 62H120M96 44V62M86 62V80M108 62V80", "#c4b8dc", 1.6) + flat() + at(34, 74, 1.2, person(SAFFRON, TEAL, arm("M4-20 14-32", SAFFRON) + line("M4-24 22-42", "#6b4320", 2.4) + line("M12-47Q24-46 29-34", INK, 3))),
  () => sky("#3a2a66", "#8a3f6a") + p("M0 62H120V80H0Z", "#5a2d5e") + at(34, 74, 1.2, person(TEAL, SALT, arm("M6-19 13-26", TEAL) + line("M6-29 36-37", INK, 2.6))) + dot(86, 28, 17, SAFFRON, 'opacity=".25"') + dot(86, 28, 11.5, SAFFRON) + dot(86, 28, 11.5, "none", `stroke="${SALT}" stroke-width="1.600"`) + line("M79 25Q81 19 87 19", SALT, 2.2) + `<g fill="#6cc9c0">${p("M88 74C82 66 86 60 88 58H94C96 60 100 66 94 74Z", "#6cc9c0")}${p("M104 74V64H112V74Z", ROSE)}</g>`,
  () => sky("#30589c", "#5f8fd0") + stars + dunes("#4b5fa8", "#37478c") + at(84, 64, 1, `<g opacity=".999">${steps}</g>`, 0) + at(62, 70, 1, steps, 0) + at(40, 72, 1.15, flip(person(RED, SALT, arm("M6-19 16-20", RED) + line("M17-21V-14", INK, 1.4)))) + at(20, 62, 1, dot(0, 0, 10, SAFFRON, 'opacity=".35"') + `<rect x="-3" y="-4" width="6" height="8" rx="1.500" fill="${SAFFRON}"/>`),
  () => sky("#12807c", "#6cc9c0") + flat() + at(62, 70, 1.3, camel("#fbf0dc", RED)) + at(58, 32, .74, person("#5b3d8f", SAFFRON, arm("M6-19 13-20", "#5b3d8f"))) + at(34, 72, .98, flag(RED)) + at(104, 74, .5, camel("#a86a2a", BLUE)),
  () => sky("#17143a", "#2f3a78") + stars + dot(98, 18, 9, SALT) + dot(94, 16, 8, "#17143a") + p("M0 62H120V80H0Z", "#4b4a86") + at(44, 74, 1.1, person(INK, RED, arm("M6-18 17-16", INK))) + at(74, 74, .95, sack("#6d5a86")) + at(94, 75, .75, sack("#8d62b5")),
  () => sky("#c2506e", "#eba28f") + flat("#fbe9e2", "#e8c4b8") + p("M18 70V40Q38 32 60 40 82 32 102 40V70Q82 62 60 70 38 62 18 70Z", RED) + p("M23 65V38Q41 32 60 40V65Q41 58 23 65Z", SALT) + p("M97 65V38Q79 32 60 40V65Q79 58 97 65Z", "#e9e2f5") + line("M30 44Q42 41 53 45M30 50Q42 47 53 51M30 56Q42 53 48 56M67 45Q78 41 90 44", INK, 1.6) + at(80, 56, .62, camel(INK, RED)) + p("M88 34C94 18 104 10 112 8 112 20 104 32 91 38Z", TEAL) + line("M86 42 104 18", INK, 1.6),
  () => sky("#2a2350", "#4b3f8a") + stars + p("M0 62H120V80H0Z", "#3a2f6a") + dot(86, 62, 24, SAFFRON, 'opacity=".18"') + at(46, 73, 1.45, dog("#b98a52")) + p("M86 72C74 66 80 56 84 52 84 58 88 56 87 44 98 54 100 66 88 72Z", "#f06a3a") + p("M87 72C81 68 84 62 87 58 92 63 94 69 89 72Z", SAFFRON) + line("M76 73 98 69M76 69 98 73", "#6b4320", 3),
];

export const picture = (kind) => `<svg class="sr-art" viewBox="0 0 120 80" preserveAspectRatio="xMidYMid slice" aria-hidden="true">${SCENES[kind]()}</svg>`;

export const ICON = {
  sun: (off) => `<svg class="sr-i${off ? " sr-off" : ""}" viewBox="-12 -12 24 24" aria-hidden="true"><path d="M0-11V-8M0 11V8M-11 0H-8M11 0H8M-7.800-7.800-5.700-5.700M7.800 7.800 5.700 5.700M-7.800 7.800-5.700 5.700M7.800-7.800 5.700-5.700" stroke="${INK}" stroke-width="2.200" stroke-linecap="round"/><circle r="5.500" fill="${SAFFRON}" stroke="${INK}" stroke-width="1.600"/></svg>`,
  salt: `<svg class="sr-i" viewBox="0 0 20 20" aria-hidden="true"><path d="M10 1.500 17.500 6V14L10 18.500 2.500 14V6Z" fill="#fff" stroke="${INK}" stroke-width="1.600" stroke-linejoin="round"/><path d="M10 10V18.500L2.500 14V6Z" fill="${ROSE}"/><path d="M2.500 6 10 10 17.500 6M10 10V18.500" fill="none" stroke="${INK}" stroke-width="1.200" stroke-linejoin="round"/></svg>`,
  star: `<svg class="sr-i" viewBox="0 0 20 20" aria-hidden="true"><path d="M10 1 12.600 7.200 19 7.700 14.200 12 15.600 18.500 10 15 4.400 18.500 5.800 12 1 7.700 7.400 7.200Z" fill="${RED}" stroke="${INK}" stroke-width="1.300" stroke-linejoin="round"/></svg>`,
};
