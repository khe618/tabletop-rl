// Terraforming Mars's pictures, all drawn here as SVG: one scene per card and corporation, numbered as
// in rust/terraforming_mars_core/src/cards.rs, the ground and the tiles of the map, and small signs.
// None of them is taken from the published game. A card's scene is 120 by 70, with the ground at about 54.

const INK = "#231c2b", RED = "#d0452c", RUST = "#b4512c", DARK = "#7a3322", SAND = "#e0925a", DUSK = "#f0c79a", NIGHT = "#171b33", STEEL = "#8b97a6", PALE = "#dfe5ea", GOLD = "#ecb53f", GLASS = "#bfe6ee", SEA = "#2b7cab", FOAM = "#8fcbe4", LEAF = "#93c14a", MOSS = "#5f8f33", PINE = "#2f5f3a", WHITE = "#fff", PLUM = "#6b4a86", TEAL = "#1d9a97";

const at = (x, y, s, inner, turn = 0) => `<g transform="translate(${x} ${y})${turn ? ` rotate(${turn})` : ""} scale(${s})">${inner}</g>`;
const p = (d, fill, more = "") => `<path d="${d}" fill="${fill}" ${more}/>`;
const line = (d, color, width = 2, more = "") => `<path d="${d}" fill="none" stroke="${color}" stroke-width="${width}" stroke-linecap="round" stroke-linejoin="round" ${more}/>`;
const dot = (x, y, r, fill, more = "") => `<circle cx="${x}" cy="${y}" r="${r}" fill="${fill}" ${more}/>`;
const oval = (x, y, rx, ry, fill, turn = 0, more = "") => `<ellipse cx="${x}" cy="${y}" rx="${rx}" ry="${ry}" fill="${fill}"${turn ? ` transform="rotate(${turn} ${x} ${y})"` : ""} ${more}/>`;
const box = (x, y, w, h, fill, more = "") => `<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="${fill}" ${more}/>`;
const each = (list, f) => list.map(f).join("");
const upTo = (n, f) => Array.from({ length: n }, (_, i) => f(i)).join("");
const ring = (x, y, r, color, width = 2, more = "") => dot(x, y, r, "none", `stroke="${color}" stroke-width="${width}" ${more}`);

// ------------------------------------------------------------------ places
const sky = (c = DUSK, low = "#e8a673") => box(0, 0, 120, 70, c) + p("M0 40Q22 26 40 36T78 32 120 38V70H0Z", low);
const mars = (y = 54, c = RUST) => p(`M0 ${y}Q30 ${y - 4} 62 ${y}T120 ${y - 2}V70H0Z`, c) + oval(26, y + 9, 9, 2.4, DARK, 0, 'opacity=".45"') + oval(92, y + 7, 6, 1.7, DARK, 0, 'opacity=".45"');
const day = (y) => sky() + mars(y);
const green = (y = 54, c = LEAF) => sky("#c5e2ee", "#e3cfae") + p(`M0 ${y}Q30 ${y - 5} 62 ${y}T120 ${y - 2}V70H0Z`, c);
const space = (seed = 1) => box(0, 0, 120, 70, NIGHT) + upTo(22, (i) => dot((i * 47 + seed * 13) % 120, (i * 29 + seed * 7) % 70, i % 5 ? .6 : 1.1, "#e8ecff"));
const sea = (y = 44) => p(`M0 ${y}H120V70H0Z`, SEA) + line(`M8 ${y + 7}H28M46 ${y + 12}H72M86 ${y + 6}H108M20 ${y + 18}H40`, FOAM, 1.6);
const shore = () => sky("#cbe3ea", "#d99a6c") + sea();
const deep = () => box(0, 0, 120, 70, "#14506f") + p("M0 0H120V12Q90 18 60 12T0 13Z", SEA) + p("M20 12 6 70H30L36 12ZM78 13 74 70H96L90 13Z", WHITE, 'opacity=".08"');
const room = (c = "#3b3550", floor = "#241f33") => box(0, 0, 120, 70, c) + box(0, 56, 120, 14, floor);
const soil = (y = 24) => box(0, 0, 120, y, DUSK) + box(0, y, 120, 70 - y, RUST) + p(`M0 ${y + 16}Q40 ${y + 10} 70 ${y + 18}T120 ${y + 14}V70H0Z`, DARK) + each([[14, 40], [52, 34], [96, 38], [84, 60], [30, 62]], ([x, y1]) => oval(x, y1, 3.4, 2, SAND));
const hill = (x, y, w, h, c = DARK) => p(`M${x - w} ${y}Q${x - w * .45} ${y - h * .3} ${x - w * .22} ${y - h}H${x + w * .22}Q${x + w * .45} ${y - h * .3} ${x + w} ${y}Z`, c);
const sun = (x, y, r = 8) => dot(x, y, r, "#fff3cf") + ring(x, y, r + 3, "#fff3cf", 1.2, 'opacity=".5"');
const cloud = (x, y, s, c = WHITE) => at(x, y, s, p("M-18 0C-24-9-12-15-8-10-5-20 9-19 10-10 18-14 24-3 17 0Z", c));
const rain = (y0 = 26, n = 12, c = "#e4f2f8") => line(upTo(n, (i) => `M${8 + (i * 37) % 106} ${y0 + (i * 23) % 22}l-2 7`), c, 1.6);

// ------------------------------------------------------------------ in space
const ball = (x, y, r, c, shade = "#0006") => dot(x, y, r, c) + p(`M${x} ${y - r}A${r} ${r} 0 0 1 ${x} ${y + r}A${r * 1.35} ${r * 1.35} 0 0 0 ${x} ${y - r}Z`, shade);
const planet = (x, y, r) => dot(x, y, r, RUST) + oval(x - r * .3, y - r * .25, r * .42, r * .16, SAND, -12) + oval(x + r * .22, y + r * .32, r * .5, r * .17, DARK, 8) + oval(x, y - r * .93, r * .28, r * .08, WHITE) + p(`M${x} ${y - r}A${r} ${r} 0 0 1 ${x} ${y + r}A${r * 1.35} ${r * 1.35} 0 0 0 ${x} ${y - r}Z`, "#0006");
const earth = (x, y, r) => dot(x, y, r, "#2f7fc0") + p(`M${x - r * .6} ${y - r * .4}Q${x} ${y - r * .9} ${x + r * .3} ${y - r * .3}T${x - r * .1} ${y + r * .3}ZM${x + r * .1} ${y + r * .4}l${r * .5} ${-r * .2} ${-r * .1} ${r * .5}Z`, LEAF) + p(`M${x} ${y - r}A${r} ${r} 0 0 1 ${x} ${y + r}A${r * 1.35} ${r * 1.35} 0 0 0 ${x} ${y - r}Z`, "#0005");
const jove = (x, y, r) => `<clipPath id="tmj${x}${y}${r}"><circle cx="${x}" cy="${y}" r="${r}"/></clipPath><g clip-path="url(#tmj${x}${y}${r})">${box(x - r, y - r, 2 * r, 2 * r, "#e8c79c")}${each([-.62, -.2, .24, .62], (k, i) => box(x - r, y + r * k, 2 * r, r * .2, ["#c98a5b", "#b56f45", "#d9a878", "#b9805a"][i]))}${oval(x + r * .3, y + r * .34, r * .2, r * .11, RED)}</g>`;
const rock = (x, y, s, c = "#9c8577", turn = 0) => at(x, y, s, p("M-12-4-6-12 5-11 12-3 9 8-1 12-11 7Z", c) + p("M5-11 12-3 9 8-1 12 3 2Z", "#0003") + dot(-4, -3, 2.4, "#0003") + dot(-2, 5, 1.6, "#0003"), turn);
const ice = (x, y, s) => rock(x, y, s, "#cfe8f3", 20);
const tail = (x, y, dx, dy, c = "#ffc56a", w = 9) => p(`M${x - dy * w / 60} ${y + dx * w / 60}L${x + dx} ${y + dy} ${x + dy * w / 60} ${y - dx * w / 60}Z`, c, 'opacity=".75"');
const ship = (x, y, s, c = PALE, turn = 0) => at(x, y, s, p("M-3 9 0 19 3 9Z", GOLD) + p("M-7 9Q-8-6 0-17 8-6 7 9Z", c) + p("M0-17Q8-6 7 9H2Q3-6 0-17Z", "#0002") + p("M-7 1-12 10H-6ZM7 1 12 10H6Z", RED) + dot(0, -3, 2.6, NIGHT), turn);
const sat = (x, y, s, turn = 0) => at(x, y, s, box(-17, -4, 11, 8, SEA) + box(6, -4, 11, 8, SEA) + line("M-13.500-4V4M-9.500-4V4M9.500-4V4M13.500-4V4", FOAM, .8) + box(-6, -5, 12, 10, PALE) + line("M0-5V-9", PALE, 1.5) + p("M-5-14A5 5 0 0 0 5-14Z", GOLD), turn);
const sheet = (x, y, w, h, turn = 0, c = "#e8eef8") => at(x, y, 1, box(-w / 2, -h / 2, w, h, c) + line(`M${-w / 6} ${-h / 2}V${h / 2}M${w / 6} ${-h / 2}V${h / 2}M${-w / 2} 0H${w / 2}`, STEEL, .8), turn);
const crate = (x, y, s, c = GOLD) => at(x, y, s, box(-7, -12, 14, 12, c) + line("M-7-6H7M0-12V0", "#0004", 1.4));

// ------------------------------------------------------------------ on the ground; 0 0 is where they stand
const suit = (x, y, s, c = WHITE, more = "") => at(x, y, s, box(3, -18, 4, 9, STEEL) + p("M-5 0V-9H5V0H1V-5H-1V0Z", c) + box(-5, -18, 10, 10, c) + dot(0, -22, 5.4, c) + oval(-1, -22, 3.8, 3.2, INK) + line("M-3-23.500H-1", FOAM, 1.2) + more);
const face = (x, y, s, coat, hair, skin = "#c98d65") => at(x, y, s, p("M-9 0Q-9-12 0-12T9 0Z", coat) + dot(0, -17, 5.4, skin) + p("M-5.800-17Q-6-24 0-24T5.800-17Q0-21-5.800-17Z", hair));
const dome = (x, y, r, inner = "", c = GLASS) => p(`M${x - r} ${y}A${r} ${r} 0 0 1 ${x + r} ${y}Z`, c, 'opacity=".55"') + inner + line(`M${x - r} ${y}A${r} ${r} 0 0 1 ${x + r} ${y}M${x} ${y - r}Q${x - r * .7} ${y - r * .6} ${x - r * .6} ${y}M${x} ${y - r}Q${x + r * .7} ${y - r * .6} ${x + r * .6} ${y}`, WHITE, 1.3) + box(x - r - 2, y - 1, 2 * r + 4, 3, STEEL);
const tower = (x, y, w, h, c = PALE, lit = GOLD) => box(x, y - h, w, h, c) + box(x + w * .6, y - h, w * .4, h, "#0002") + upTo(Math.floor(h / 6), (i) => box(x + 2, y - h + 3 + i * 6, w - 4, 2.2, lit));
const town = (x, y, s, c = PALE) => at(x, y, s, tower(-15, 0, 9, 18, c) + tower(-5, 0, 10, 29, c) + tower(6, 0, 9, 14, c));
const hall = (x, y, w, h, c = STEEL) => box(x, y - h, w, h, c) + box(x, y - h, w, 3, INK) + upTo(Math.floor(w / 9), (i) => box(x + 3 + i * 9, y - h + 7, 5, 4, GOLD));
const stack = (x, y, h, c = STEEL, smoke = "#efe3da") => p(`M${x - 4} ${y}L${x - 2.5} ${y - h}H${x + 2.5}L${x + 4} ${y}Z`, c) + box(x - 3, y - h, 6, 3, RED) + (smoke ? dot(x + 3, y - h - 5, 4, smoke) + dot(x + 9, y - h - 10, 6, smoke) : "");
const tank = (x, y, w, h, c = PALE) => `<rect x="${x}" y="${y - h}" width="${w}" height="${h}" rx="${Math.min(w, h) / 2.6}" fill="${c}"/>` + line(`M${x + 2} ${y - h / 2}H${x + w - 2}`, "#0003", 1.4);
const rover = (x, y, s, c = PALE) => at(x, y, s, box(-14, -13, 24, 8, c) + p("M-4-13V-20H7L10-13Z", GLASS) + line("M-12-13V-22M-15-22H-9", STEEL, 1.6) + each([-11, -2, 7], (q) => dot(q, -3.4, 3.4, INK) + dot(q, -3.4, 1.2, STEEL)));
const digger = (x, y, s) => at(x, y, s, box(-12, -15, 16, 10, GOLD) + box(-9, -22, 8, 8, GLASS) + line("M4-12 14-24 22-12", GOLD, 3.4) + p("M18-13H26L24-5H17Z", STEEL) + `<rect x="-14" y="-6" width="21" height="6" rx="3" fill="${INK}"/>`);
const panel = (x, y, s) => at(x, y, s, line("M0 0V-9", STEEL, 2) + p("M-11-6-5-18H12L6-6Z", "#24498a") + line("M-8-12H9M-1-6 5-18", FOAM, 1));
const mill = (x, y, s, turn = 10) => at(x, y, s, p("M-1.800 0-.8-32H.8L1.800 0Z", WHITE) + each([0, 120, 240], (a) => p("M-1.400-32Q-2.600-42 0-52 1.600-42 1.400-32Z", WHITE, `transform="rotate(${a + turn} 0 -32)" stroke="${STEEL}" stroke-width=".5"`)) + dot(0, -32, 1.8, STEEL));
const pylon = (x, y, s) => at(x, y, s, line("M-9 0-3-44H3L9 0M-14-34H14M-11-25H11M-8 0 6-20M8 0-6-20", INK, 1.8) + dot(-14, -32, 1.6, RED) + dot(14, -32, 1.6, RED));
const bolt = (x, y, s, c = "#ffd84a") => at(x, y, s, p("M3-14-9 3H-1L-4 14 9-3H1Z", c, `stroke="${INK}" stroke-width="1"`));
const flame = (x, y, s) => at(x, y, s, p("M0 0C-12 0-11-12-5-18-4-13-2-13-2-16-2-22 0-26 4-29 3-22 11-17 10-8 9-2 5 0 0 0Z", "#e2582b") + p("M0 0C-6 0-5-7 0-12 5-7 6 0 0 0Z", "#ffd23f"));
const gem = (x, y, s, c) => at(x, y, s, p("M-7 0-9-8-3-14 5-13 9-6 6 0Z", c) + p("M-3-14 0-6 9-6 5-13ZM0-6 6 0H-7Z", "#0002"));
const ingot = (x, y, s, c = STEEL) => at(x, y, s, p("M-10 0-7-7H7L10 0Z", c) + p("M-7-7-4-10H10L7-7Z", "#fff6") + p("M7-7 10-10 13-3 10 0Z", "#0003"));
const coin = (x, y, r = 6) => dot(x, y, r, GOLD, 'stroke="#8d5a0a" stroke-width="1.200"') + ring(x, y, r * .58, "#8d5a0a", 1);
const pile = (x, y, n = 4) => upTo(n, (i) => oval(x, y - i * 3.4, 8, 3, GOLD, 0, 'stroke="#8d5a0a" stroke-width="1"'));
const drill = (x, y, s) => at(x, y, s, line("M-12 0-4-36 4-36 12 0M-9-12H9M-7-23H7M-10-6 6-23M10-6-6-23", INK, 1.8) + line("M0-36V16", STEEL, 2.6) + p("M-4 14H4L0 24Z", PALE));

// ------------------------------------------------------------------ living things
const tree = (c = MOSS, lit = LEAF) => p("M-3 0-2-16H2L3 0Z", "#6b4a2f") + dot(-8, -20, 9, c) + dot(8, -20, 9, c) + dot(0, -29, 11, c) + dot(-3, -31, 6, lit);
const blade = (x, y, h, lean, c = MOSS) => p(`M${x - 1.6} ${y}Q${x} ${y - h * .6} ${x + lean} ${y - h} ${x + 2.4} ${y - h * .5} ${x + 1.6} ${y}Z`, c);
const tuft = (x, y, s = 1, c = LEAF) => at(x, y, s, blade(-3, 0, 9, -4, c) + blade(0, 0, 12, 1, c) + blade(3, 0, 9, 5, c));
const sprout = (x, y, s, c = LEAF) => at(x, y, s, line("M0 0V-10", PINE, 2) + p("M0-9C-9-8-11-15-10-18-3-19 1-14 0-9ZM0-10C0-17 5-19 10-19 11-13 7-9 0-10Z", c));
const fern = (x, y, s, c = MOSS) => at(x, y, s, line("M0 0Q1-14 0-30", PINE, 1.6) + each([5, 11, 17, 23], (h) => p(`M0-${h}Q-9-${h + 1}-12-${h + 8}-3-${h + 6} 0-${h}ZM0-${h}Q9-${h + 1} 12-${h + 8} 3-${h + 6} 0-${h}Z`, c)));
const crust = (x, y, s, c) => at(x, y, s, p("M-14 0Q-17-7-9-7-8-13-1-9 5-14 8-7 16-8 14 0Z", c) + each([[-7, -3], [0, -5], [7, -3]], ([a, b]) => ring(a, b, 1.7, "#0004", .9)));
const cell = (x, y, s, c, turn = 0) => at(x, y, s, `<rect x="-9" y="-5" width="18" height="10" rx="5" fill="${c}"/>` + line("M9 0Q13-4 16 0T22 0M-6-5-8-9M0-5V-9M6-5 8-9M-6 5-8 9M0 5V9M6 5 8 9", c, 1.2) + dot(-3, 0, 2, "#0004") + dot(4, 1, 1.2, "#0004"), turn);
const lens = (inner, c = "#e9f2e4") => box(0, 0, 120, 70, "#2a2738") + dot(60, 35, 32, c) + inner + ring(60, 35, 32, STEEL, 3);
const fish = (x, y, s, c = GOLD) => at(x, y, s, p("M-12 0Q0-11 13 0 0 11-12 0Z", c) + p("M-10 0-19-7V7Z", c) + p("M-2-7Q3-13 7-5Z", "#0002") + dot(7, -2, 1.6, INK) + line("M2-5Q-1 0 2 5", "#0003", 1.2));
const bird = (x, y, s, c = WHITE) => at(x, y, s, p("M-15-2Q-8-12 0-2 8-12 15-2 6-6 2 2L0 6-2 2Q-6-6-15-2Z", c));
const beast = (x, y, s, c, more = "") => at(x, y, s, p("M-13-8Q-14-17-5-17H7Q10-22 15-21L18-16 12-12 10-8V0H7V-7H-7V0H-10L-11-7Z", c) + dot(14, -18, 1, INK) + more);
const horns = line("M12-21Q10-28 5-26", "#e8dcc4", 2), ears = p("M10-20 9-30 12-21ZM13-21 14-31 16-21Z", "#caa98a");
const ant = (x, y, s, c = INK) => at(x, y, s, oval(-9, -5, 6.5, 4.6, c) + oval(0, -5, 3.6, 3, c) + dot(7, -6, 3.8, c) + line("M-3-4-7 2M0-4V3M3-4 7 2M8-9 11-14M10-8 15-11", c, 1.4));
const worm = (x, y, s, c = "#d58a86") => at(x, y, s, line("M-14 0Q-9-10-3-2T8-3 15-8", c, 5) + line("M-10-5-8-3M-2 0 0-2M6-5 7-2", "#0003", 1));

// ------------------------------------------------------------------ in a room
const flask = (x, y, s, c = LEAF) => at(x, y, s, p("M-3-22H3V-13L10 0H-10L-3-13Z", "#e6f4f8", 'opacity=".9"') + p("M-5.500-8H5.500L10 0H-10Z", c) + dot(-1, -4, 1.3, "#fff9") + dot(3, -3, 1, "#fff9") + line("M-4-22H4", PALE, 2));
const paper = (x, y, s, mark = "", turn = 0) => at(x, y, s, box(-11, -15, 22, 30, WHITE) + line("M-7-10H7M-7-5H7M-7 0H4", STEEL, 1.4) + mark, turn);
const screen = (x, y, w, h, inner = "", c = "#15324a") => `<rect x="${x - 2}" y="${y - 2}" width="${w + 4}" height="${h + 4}" rx="2.500" fill="${STEEL}"/>` + box(x, y, w, h, c) + inner;
const chart = (x, y, s, c = GOLD) => at(x, y, s, line("M-14 0-6-6 0-3 14-16", c, 2.6) + p("M8-17H16V-9Z", c));
const lamp = (x, y, s) => at(x, y, s, dot(0, -14, 9, "#ffe27a") + p("M-4-7H4V-1H-4Z", STEEL) + line("M-3-13 0-9 3-13", RED, 1.4) + line("M0-28V-25M-13-20-11-18M13-20 11-18M-16-11H-13M16-11H13", "#ffe27a", 1.8));
const atom = (x, y, s, c = FOAM) => at(x, y, s, each([0, 60, 120], (a) => oval(0, 0, 15, 5.5, "none", a, `stroke="${c}" stroke-width="1.600"`)) + dot(0, 0, 3.4, RED));
const helix = (x, y, s) => at(x, y, s, line("M-6-22Q8-14 0-6T-6 10 6 24", RED, 2.6) + line("M6-22Q-8-14 0-6T6 10-6 24", SEA, 2.6) + line("M-4-18H4M-3-11H3M-4 2H4M-5 9H5M-3 17H3", PALE, 1.3));
const shake = (x, y, s) => at(x, y, s, p("M-22-5-8-6 2 2-3 7-10 4-22 6Z", "#c98d65") + p("M22-5 8-6-2 2 3 7 10 4 22 6Z", "#8a5a3a") + box(-28, -7, 8, 14, SEA) + box(20, -7, 8, 14, PLUM));
const arrow = (x, y, s, c, turn = 0) => at(x, y, s, p("M-3 10V-2H-8L0-12 8-2H3V10Z", c), turn);
const shield = (x, y, s, c, inner = "") => at(x, y, s, p("M0-14 12-10V1Q11 11 0 16-11 11-12 1V-10Z", c, `stroke="${WHITE}" stroke-width="1.600"`) + inner);
const drop = (x, y, s, c = SEA) => at(x, y, s, p("M0-12Q9-1 7 4A7 7 0 0 1-7 4Q-9-1 0-12Z", c) + line("M-3 3Q-3 6 0 7", FOAM, 1.4));
const desk = box(0, 56, 120, 14, "#6d5140") + box(0, 55, 120, 2, "#8d6b54");
const SCENES = [
  // 1 to 25
  () => sky("#bcd6ea", "#8fae7a") + p("M0 52H120V70H0Z", "#c9b68c") + hall(8, 54, 34, 20, PALE) + line("M60 54V26H104V54M60 40H104M75 26V54M90 26V54", INK, 2) + suit(68, 62, .8, "#e07a3a") + suit(86, 62, .8, "#e07a3a") + suit(104, 62, .8, "#e07a3a"),
  () => space(2) + jove(100, 14, 24) + rock(34, 36, 1.7) + rock(68, 52, .9, "#b59a80") + rock(74, 24, .6) + line("M34 16V4M28 16H40", GOLD, 2) + ship(12, 56, .7, GOLD, 60),
  () => soil(26) + drill(60, 26, .72) + line("M66 27Q74 42 68 60", RED, 3) + flame(60, 68, .75) + tank(82, 26, 24, 11) + line("M84 20H66", STEEL, 2.4),
  () => sky("#8aa9c4", "#b98468") + mars(58) + cloud(38, 28, 1.3, PALE) + cloud(86, 24, 1.1, "#c4d2de") + rain(32, 14) + at(64, 14, 1, p("M-12 0H10L15-3 10-6H-6L-10-10H-13Z", WHITE) + line("M-3-3 4 4", STEEL, 2.4)) + upTo(5, (i) => dot(48 - i * 7, 14 + i % 2 * 2, 1.4, GOLD)),
  () => day(50) + suit(34, 64, 1.5) + line("M44 42 56 52", STEEL, 3) + dot(66, 52, 14, "#e9f2e4") + cell(63, 52, .8, TEAL, 20) + ring(66, 52, 14, INK, 3) + line("M76 62 86 70", INK, 5),
  () => room() + desk + paper(30, 38, 1, line("M-6 7H-1", RED, 2)) + lamp(64, 46, 1.4) + paper(96, 40, .9, ring(2, 7, 4, SEA, 1.4), 8) + line("M8 14H34M84 12H112", GOLD, 2),
  () => day(50) + line("M0 58H120", INK, 2) + upTo(12, (i) => box(3 + i * 10, 59, 5, 3, DARK)) + `<path d="M18 57V42Q18 36 26 36H84Q100 38 106 57Z" fill="${PALE}"/>` + p("M86 39Q98 42 102 51H86Z", GLASS) + box(28, 42, 10, 8, SEA) + box(43, 42, 10, 8, SEA) + box(58, 42, 10, 8, SEA) + line("M20 54H104", RED, 2.4),
  () => day(56) + dome(60, 60, 44, tower(36, 60, 11, 24) + tower(50, 60, 18, 38, WHITE) + tower(72, 60, 12, 28) + line("M59 22V10", STEEL, 1.6) + p("M59 10H71L68 14 71 18H59Z", RED)),
  () => sky("#e9a874", "#c9683f") + tail(70, 40, -56, -44) + rock(74, 42, 1.3, "#6e4b41") + mars(62) + line("M96 60 104 50M88 62 88 50M106 64 116 58", GOLD, 2),
  () => space(3) + tail(74, 40, -64, -30, "#bfe3f6", 12) + tail(74, 40, -70, -16, "#8fcbe4", 8) + ice(78, 42, 1.1) + planet(116, 66, 26),
  () => space(4) + planet(20, 66, 36) + tail(72, 28, 48, -30, "#ff9a4a", 22) + rock(66, 32, 2.1, "#7d6357"),
  () => space(5) + jove(18, 12, 26) + dot(58, 40, 13, "#dfe9ee") + line("M48 36 68 42M52 48 62 30M60 52 66 34", "#b98a6a", 1.2) + ship(94, 40, 1.1, FOAM, 80) + drop(94, 18, .7, FOAM),
  () => space(6) + planet(60, 116, 62) + line("M60 56V0", PALE, 2.4) + `<rect x="51" y="26" width="18" height="13" rx="4" fill="${GOLD}"/>` + box(54, 30, 12, 4, NIGHT) + p("M48 58 54 50H66L72 58Z", STEEL) + line("M54 50V8M66 50V8", STEEL, .8),
  () => day(56) + dome(34, 58, 22, flask(34, 58, .9, SEA)) + hall(64, 58, 44, 24, PALE) + ring(86, 24, 9, STEEL, 2.6) + line("M86 34V30M92 18 98 10", STEEL, 2.4),
  () => space(7) + planet(60, 40, 18) + ring(60, 40, 23, GOLD, 3) + line("M37 40Q16 14 60 6 104 14 83 40M37 40Q16 66 60 74 104 66 83 40", "#9fb6ff", 1.4, 'stroke-dasharray="4 3"'),
  () => day(50) + oval(60, 58, 54, 11, DARK) + dome(60, 58, 40, oval(60, 57, 38, 5, LEAF) + town(48, 57, .85) + at(80, 57, .6, tree())),
  () => box(0, 0, 120, 70, "#46243a") + p("M0 0H34L28 30 40 70H0ZM120 0H88L94 34 82 70H120Z", RUST) + p("M34 0 28 30 40 70H48L38 30 42 0ZM88 0 94 34 82 70H76L84 34 80 0Z", DARK) + tower(50, 66, 9, 30) + tower(61, 66, 12, 44, WHITE) + tower(30, 52, 8, 16) + tower(86, 56, 8, 18) + line("M38 38H88", GOLD, 1.6),
  () => space(8) + dot(28, 32, 24, "#e3a94a") + ring(28, 32, 24, "#f3cf8a", 1.4) + line("M8 26H46M10 36H48M16 46H42", "#c98d36", 2.4) + tank(66, 44, 40, 16, PALE) + p("M106 32 114 28V48L106 44Z", RED) + line("M62 36Q54 30 50 34", STEEL, 2),
  () => space(9) + earth(16, 14, 17) + each([[56, 30], [76, 42]], ([x, y]) => `<g transform="rotate(-14 ${x} ${y})">${tank(x - 14, y + 8, 30, 14, WHITE)}</g>`) + ship(102, 34, 1, PALE, 76) + bolt(58, 58, .5, FOAM),
  () => day(56) + hill(100, 56, 34, 26) + box(36, 38, 40, 18, WHITE) + dome(56, 38, 14) + line("M84 56V26", STEEL, 2.4) + p("M76 26A10 10 0 0 1 92 18Z", PALE) + suit(22, 63, .85),
  () => space(10) + rock(46, 42, 2.6, "#8a7b73") + dome(46, 24, 15, town(46, 24, .42)) + sheet(92, 24, 26, 9, -18, SEA) + line("M60 26 82 25", STEEL, 2),
  () => day(56) + p("M20 50Q44 40 60 48T104 46L112 56H12Z", "#3a3336") + at(56, 20, 1, p("M-20 0H16L24-4 16-8H-12Z", STEEL) + p("M-4 0 6 9 9 0Z", INK)) + upTo(11, (i) => dot(36 + (i * 19) % 44, 28 + (i * 7) % 18, 1.4, "#3a3336")) + sun(102, 14, 7),
  () => sky("#cfe4ef", "#dfe9ee") + sea(42) + p("M0 42 14 36 34 40 48 34 66 42ZM80 42 96 35 120 40V42Z", WHITE) + each([14, 34, 56, 78, 100], (x, i) => at(x, 72, .9, line("M0 0Q-5-10 1-18T0-30", [MOSS, LEAF][i % 2], 4))),
  () => sky("#d8c8a0", "#9fae62") + p("M0 54H120V70H0Z", MOSS) + beast(44, 60, 1.6, "#8a5a3a", p("M10-20 8-26 13-21ZM14-21 16-27 17-20Z", "#8a5a3a") + p("M-13-10Q-22-14-24-6-18-9-11-6Z", "#8a5a3a")) + beast(100, 60, .7, "#d9c3a0", ears) + tuft(14, 64, 1.2),
  () => space(11) + planet(60, 104, 50) + ring(60, 28, 17, PALE, 4) + line("M43 28H77M60 11V45", STEEL, 2.4) + dot(60, 28, 5, GOLD) + sheet(20, 28, 22, 10, 0, SEA) + sheet(100, 28, 22, 10, 0, SEA) + line("M31 28H42M78 28H89", STEEL, 2),
  // 26 to 50
  () => green(54, MOSS) + p("M0 14H28L34 54H0ZM120 10H94L86 54H120Z", RUST) + p("M28 14 34 54H42L36 14ZM94 10 86 54H78L87 10Z", DARK) + at(56, 60, .9, tree()) + at(76, 58, .7, tree(PINE, MOSS)) + bird(62, 16, .7) + tuft(40, 65, 1.1),
  () => space(12) + at(58, 38, 1.5, p("M-26-4H8L26 0 8 4H-26Z", PALE) + dot(-10, 0, 8, STEEL) + ring(-10, 0, 11, GOLD, 2) + p("M-26-6V6L-32 9V-9Z", RED), -14) + tail(14, 50, -14, 6, "#9fd8ff", 20) + dot(108, 10, 2.4, "#fff3cf"),
  () => space(13) + planet(12, 60, 26) + each([[46, 46], [68, 30], [92, 16]], ([x, y]) => at(x, y, 1, p("M-12 4 12 0-12-4-7 0Z", PALE) + p("M-10-4-3-10 0-2ZM-10 4-3 10 0 2Z", RED), -34)),
  () => day(58) + p("M22 58Q22 18 60 14T98 58Z", "#c9785a") + line("M34 30Q60 18 86 30M26 44Q60 32 94 44M60 14V58M42 21Q36 40 38 58M78 21Q84 40 82 58", DARK, 1.4) + box(54, 46, 12, 12, INK) + each([[44, 38], [76, 38], [60, 28]], ([x, y]) => dot(x, y, 2.6, GOLD)),
  () => space(14) + dot(16, 58, 20, "#cdd0d6") + dot(10, 52, 3, "#a9adb6") + dot(22, 60, 4, "#a9adb6") + p("M26 40H38L34 48H28Z", GOLD) + p("M36 40 104 6 108 16Z", "#ffe27a", 'opacity=".75"') + planet(108, 10, 12),
  () => space(15) + p("M0 60Q60 34 120 54V70H0Z", "#d9875a") + p("M24 40Q60 26 104 34 68 20 24 40Z", "#ff9a4a") + ship(62, 30, 1.2, PALE, 72) + line("M20 48Q56 28 108 40", "#ffd9a0", 1.4),
  () => soil(18) + `<rect x="12" y="26" width="96" height="34" rx="12" fill="${INK}"/>` + tower(24, 60, 11, 22) + tower(39, 60, 14, 28, WHITE) + tower(58, 60, 10, 18) + tower(72, 60, 13, 26) + tower(89, 60, 8, 16) + box(56, 8, 10, 18, STEEL) + p("M52 10 61 2 70 10Z", RED),
  () => soil(20) + cell(36, 44, 1.2, LEAF, -10) + cell(78, 36, 1, LEAF, 24) + cell(70, 58, 1.1, MOSS, -16) + each([[30, 30], [58, 28], [96, 48], [50, 54]], ([x, y]) => ring(x, y, 2.6, FOAM, 1.2)),
  () => lens(cell(48, 28, 1.1, "#c97a2c", -18) + cell(74, 44, 1, "#b4602a", 14) + cell(52, 52, .8, "#c97a2c", 40) + dot(76, 24, 3, "#d9b48a") + dot(40, 42, 2, "#d9b48a"), "#f3e3cc"),
  () => soil(20) + line("M0 40Q30 30 52 42T120 36", "#c97a4c", 9) + ant(30, 38, 1) + ant(62, 45, 1) + ant(94, 41, 1) + dot(70, 32, 2.6, LEAF),
  () => day(54) + each([[34, 1], [64, 1.3], [94, .9]], ([x, s]) => p(`M${x - 5} 60H${x + 5}L${x + 3} 48H${x - 3}Z`, STEEL) + cloud(x + 4, 42, s * .9, "#e9d9f0") + cloud(x + 8, 24, s * 1.1, "#d9c4e6")),
  () => space(16) + tail(48, 28, -48, -28, "#b9a6f0", 18) + rock(56, 32, 1.7, "#a99ac9") + planet(112, 70, 30) + each([[74, 30], [82, 40], [68, 48]], ([x, y]) => dot(x, y, 2, "#d9ccff")),
  () => room("#4b4a63", "#2c2a3d") + rover(66, 60, 1.7, WHITE) + line("M12 10H40L46 28M106 8 90 20 94 32", GOLD, 3.4) + dot(46, 29, 2.4, RED) + upTo(4, (i) => dot(50 + i * 4, 30 + i * 2 % 5, .9, "#ffe27a")),
  () => space(17) + planet(26, 74, 46) + tail(66, 32, 52, -34, "#ffb25a", 16) + rock(64, 34, 1.6, "#8f7f77") + line("M40 48 46 42M34 40 40 36", GOLD, 2.4),
  () => space(18) + rock(50, 40, 2.5, "#8f7a6c") + at(66, 20, .8, box(-7, -10, 14, 10, GOLD) + line("M-7 0-11 6M7 0 11 6M0 0V10", PALE, 2)) + gem(44, 46, .7, FOAM) + gem(56, 54, .6, FOAM) + ship(102, 44, .8, STEEL, 70),
  () => day(56) + hall(12, 58, 60, 24, PALE) + stack(20, 34, 14, STEEL, WHITE) + at(94, 58, 1, tank(-12, 0, 24, 30, LEAF) + p("M-6-14Q0-22 6-14 0-8-6-14Z", WHITE)) + line("M72 50H82", STEEL, 3),
  () => lens(each([[44, 26, 0], [66, 22, 40], [78, 42, 80], [54, 46, -30], [40, 44, 60], [66, 56, 10]], ([x, y, r]) => `<g transform="rotate(${r} ${x} ${y})"><rect x="${x - 9}" y="${y - 3}" width="18" height="6" rx="3" fill="${TEAL}"/>${dot(x - 3, y, 1.1, "#fff8")}</g>`)),
  () => day(56) + tank(20, 58, 14, 34) + tank(38, 58, 14, 28) + hall(58, 58, 42, 20) + line("M27 24V16H79V38M45 30V16", STEEL, 2.6) + gem(108, 62, .8, WHITE) + gem(12, 64, .6, WHITE),
  () => day(52) + p("M10 52 28 22 46 30 60 14 86 34 112 52Z", DARK) + p("M28 22 46 30 40 52H18ZM60 14 86 34 74 52 62 40Z", RUST) + line("M8 62H112M14 56V66M38 56V66M62 56V66M86 56V66M108 56V66", PALE, 2) + box(48, 48, 22, 9, WHITE) + dot(54, 52.5, 1.6, LEAF),
  () => day(56) + each([34, 70], (x) => p(`M${x - 15} 58Q${x - 8} 40 ${x - 9} 22H${x + 9}Q${x + 8} 40 ${x + 15} 58Z`, PALE) + cloud(x + 2, 17, .7)) + hall(88, 58, 24, 18) + at(98, 26, .6, dot(0, 0, 13, "#ffd84a") + dot(0, 0, 3, INK) + each([0, 120, 240], (a) => p("M-4-5A6 6 0 0 1 4-5L7-10A12 12 0 0 0-7-10Z", INK, `transform="rotate(${a})"`))),
  () => box(0, 0, 120, 70, "#4b3550") + cloud(34, 20, 1.6, "#7d6580") + cloud(82, 17, 1.7, "#8d7590") + line("M66 20 56 36H66L58 52", "#ffe27a", 3) + mars(60, DARK) + line("M58 60V48M50 60 58 52 66 60", PALE, 2),
  () => shore() + p("M0 52Q14 44 28 52T56 50 84 54 120 48V70H0Z", MOSS, 'opacity=".85"') + each([12, 30, 52, 74, 96], (x) => dot(x, 56, 3.4, LEAF) + dot(x + 8, 62, 2.4, LEAF)),
  () => sky("#d6dbe6", "#c79a80") + mars(56) + rock(38, 50, 2, "#8a6f66") + rock(82, 54, 1.4, "#8a6f66") + crust(36, 38, 1.1, LEAF) + crust(80, 46, .8, "#b9cf6a") + upTo(9, (i) => dot((i * 31) % 120, (i * 17) % 40, 1.2, WHITE)),
  () => lens(at(60, 38, 1.7, p("M-15 2Q-14-9-3-9T14-3Q17 2 11 4H-12Q-16 5-15 2Z", "#b9a58a") + line("M-7-8Q-9-2-7 4M0-9Q-2-2 0 4M7-7Q5-1 7 4", "#8f7b62", 1) + line("M-9 4-10 9M-3 4V9M4 4V9M10 3 12 8", "#b9a58a", 3) + dot(12, -2, 1, INK))),
  () => box(0, 0, 120, 70, "#3a1f3a") + at(60, 35, 1.5, upTo(10, (i) => `<g transform="rotate(${i * 36})">${line("M0-11V-17", RED, 1.8)}${dot(0, -18, 2, "#ff8a6a")}</g>`) + dot(0, 0, 12, RED) + dot(-4, -3, 3, "#a82f22") + dot(4, 4, 2.4, "#a82f22")) + at(18, 20, .7, dot(0, 0, 9, "#a83a5a")) + at(104, 54, .8, dot(0, 0, 9, "#a83a5a")),
  // 51 to 75
  () => space(19) + dot(96, 12, 20, "#9fd6dd") + p("M0 58 24 40 40 48 62 32 84 50 120 42V70H0Z", "#c7ccd8") + p("M24 40 40 48 30 60ZM62 32 84 50 66 58Z", "#9aa1b3") + dome(56, 62, 15, p("M44 62Q56 50 68 62Z", LEAF)) + p("M88 62 94 52 100 62Z", RED),
  () => deep() + fish(38, 30, 1.2) + fish(76, 46, 1.4, "#e07a5a") + fish(88, 20, .8, FOAM) + upTo(4, (i) => ring(56 + i * 3, 22 - i * 5, 1.6, WHITE, .9)),
  () => sky("#cbe3ea", "#d99a6c") + p("M0 14H26L38 44H0ZM120 18H98L84 44H120Z", RUST) + sea(42) + p("M50 46H78L74 52H54Z", WHITE) + line("M64 46V24", STEEL, 1.6) + p("M64 24 78 43H64Z", GOLD) + rain(6, 6),
  () => green(56) + beast(38, 62, 1.1, "#c7a07a", ears) + beast(80, 63, .9, "#e6d3b8", ears) + tuft(58, 66, 1.4, MOSS) + tuft(104, 66, 1.2, MOSS) + at(14, 60, .7, tree()),
  () => deep() + each([14, 34, 56, 80, 102], (x, i) => at(x, 72, 1, line("M0 0Q-8-14 1-28T0-56", MOSS, 3) + each([12, 24, 36, 46], (h) => oval(i % 2 ? 6 : -6, -h, 6, 2.2, LEAF, i % 2 ? -24 : 24)))) + fish(68, 26, .6),
  () => soil(26) + `<path d="M44 26V44H84V60" fill="none" stroke="${INK}" stroke-width="13"/>` + p("M30 26 44 8 58 26Z", STEEL) + line("M44 8V44", PALE, 1.4) + at(84, 60, 1, p("M-7-9H7L5 0H-5Z", STEEL) + dot(-2, -11, 3, "#c98d5a") + dot(3, -11, 3, "#a8683a")) + gem(16, 56, .7, STEEL) + gem(108, 44, .7, STEEL),
  () => space(20) + p("M0 56Q60 44 120 56V70H0Z", "#a8a29a") + line("M30 52V14H90V52M30 30H90", GOLD, 2.6) + ship(60, 40, 1.5, WHITE) + dot(24, 60, 4, "#8a847c") + dot(98, 62, 5, "#8a847c"),
  () => space(21) + rock(22, 44, 1.6, "#7f9a72") + p("M36 38 98 20V34Z", "#b6ff9a", 'opacity=".8"') + ring(36, 40, 8, GOLD, 2.6) + planet(106, 26, 18) + atom(22, 14, .55, LEAF),
  () => sky("#bfe2e6", "#93bf8a") + sea(46) + each([[36, 1.1], [82, .9]], ([x, s]) => at(x, 56, s, line("M0-18Q-12-10-16 6M0-18Q-5-8-6 8M0-18Q5-8 7 8M0-18Q12-10 17 5", "#6b4a2f", 2.6) + dot(-10, -24, 10, MOSS) + dot(9, -25, 11, MOSS) + dot(0, -33, 11, LEAF))),
  () => green(56) + at(24, 62, 1.1, tree()) + at(58, 64, 1.4, tree(PINE, MOSS)) + at(94, 62, 1.1, tree()) + tuft(76, 66),
  () => day(58) + p("M0 58V20L20 14 44 22 60 12 80 22 104 12 120 18V58Z", DARK) + line("M8 24V56M24 20V56M40 26V56M54 20V56M72 24V56M88 22V56M106 20V56", RUST, 3) + drill(30, 58, .42) + drill(62, 58, .5) + shake(94, 62, .45),
  () => soil(16) + p("M16 46Q36 26 58 38T108 36 100 58 60 56 16 46Z", STEEL) + each([[34, 44], [54, 46], [74, 48], [92, 46]], ([x, y]) => gem(x, y + 4, .7, PALE)) + line("M60 4 66 26", INK, 2.6) + p("M54 6Q62-2 72 6", "none", `stroke="${PALE}" stroke-width="3"`),
  () => day(50) + rover(36, 62, 1.2) + digger(84, 62, 1.1) + hill(60, 50, 40, 18) + p("M58 32H70L67 36 70 40H58Z", RED) + line("M58 46V32", INK, 1.6),
  () => day(38) + p("M0 38H120V70H0Z", SAND) + p("M16 44H104L94 52H26Z", RUST) + p("M26 52H94L84 60H36Z", DARK) + p("M36 60H84L76 68H44Z", INK) + digger(30, 48, .7) + rover(88, 46, .6, GOLD) + gem(62, 66, .5, PALE),
  () => day(58) + line("M88 60V8H30M88 8 100 18M30 8V24", GOLD, 3) + box(20, 24, 20, 6, STEEL) + upTo(3, (i) => box(18 + i * 18, 46, 16, 12, PALE) + (i < 2 ? box(27 + i * 18, 34, 16, 12, STEEL) : "")) + suit(76, 64, .75, "#e07a3a"),
  () => day(48) + p("M20 46 60 38 104 48 62 64Z", SAND, `stroke="${WHITE}" stroke-width="1.600" stroke-dasharray="4 3"`) + line("M60 54V22", INK, 2) + p("M60 22H80L75 28 80 34H60Z", RED) + suit(34, 60, .85),
  () => room("#6d5140", "#46322a") + paper(44, 36, 1.4, ring(4, 7, 5, RED, 1.8), -6) + gem(86, 58, 1.2, STEEL) + gem(102, 60, .8, FOAM) + line("M62 58 74 30", GOLD, 2.6),
  () => space(22) + earth(28, 34, 24) + shake(82, 40, .9) + pile(82, 66, 2) + chart(90, 24, .8),
  () => day(58) + p("M12 60 96 26 100 32 20 64Z", STEEL) + line("M28 54V62M48 46V62M68 38V62M88 30V62", INK, 2) + crate(76, 34, .8) + line("M92 22 108 12M98 28 114 20", "#ffe27a", 2.4) + bolt(20, 40, .7),
  () => space(23) + earth(60, 96, 60) + line("M60 40 104 10", PALE, 4) + box(54, 36, 12, 6, STEEL) + crate(108, 14, .7) + crate(24, 32, .6) + line("M34 24 54 36", STEEL, 1.4),
  () => room("#28374f", "#1a2436") + ingot(40, 58, 1.7, "#b9c6d6") + ingot(80, 58, 1.7, "#d9a84a") + ingot(60, 42, 1.7, "#9fb3e0") + at(60, 16, .7, atom(0, 0, 1)),
  () => sky("#bfe0f2", "#dfe9c6") + bird(38, 22, 1.4) + bird(80, 34, 1.7, "#f4d9a8") + bird(96, 14, .8) + bird(18, 40, .8) + p("M0 60Q30 54 62 60T120 57V70H0Z", LEAF),
  () => green(58, MOSS) + p("M20 60V34H100V60Z", PALE) + p("M14 34 60 12 106 34Z", RED) + each([28, 42, 74, 88], (x) => box(x, 38, 5, 22, WHITE)) + p("M52 60V46A8 8 0 0 1 68 46V60Z", INK) + ring(60, 25, 4.4, WHITE, 1.6),
  () => box(0, 0, 120, 70, "#2b4a3a") + helix(36, 35, 1.1) + at(82, 36, 1.4, p("M0-15 12-8V7L0 14-12 7V-8Z", TEAL) + p("M0-15V0L12 7V-8Z", "#0002") + line("M-6 12-10 20M6 12 10 20M0 14V21", FOAM, 1.8)) + sprout(60, 66, .8),
  () => space(24) + tail(80, 42, 40, 22, "#bfe3f6", 14) + ice(72, 38, 1.4) + line("M56 32 28 20M58 44 28 22", PALE, 1.2) + ship(20, 18, .9, GOLD, -62),
  // 76 to 100
  () => space(25) + planet(24, 60, 30) + sheet(74, 24, 26, 18, 18) + sheet(98, 44, 20, 14, 18) + p("M66 32 34 40 40 50 84 32Z", "#fff3a8", 'opacity=".5"') + sun(112, 8, 6),
  () => space(26) + sun(4, 34, 26) + each([[52, 14], [58, 34], [52, 54]], ([x, y]) => line(`M${x - 14} ${y}Q${x - 6} ${y - 5} ${x + 2} ${y}T${x + 18} ${y}`, "#ffd27a", 2)) + p("M84 6Q106 34 84 62Q92 34 84 6Z", PALE) + line("M84 6 108 34 84 62", STEEL, 1.4) + bolt(108, 34, .8),
  () => space(27) + ice(48, 34, 2) + ice(88, 48, .9) + ice(92, 18, .6) + planet(4, 66, 22),
  () => room("#1f2645", "#141a33") + `<rect x="28" y="12" width="64" height="44" rx="6" fill="${STEEL}"/>` + dot(60, 34, 17, NIGHT) + atom(60, 34, 1, "#c7a8ff") + bolt(14, 34, .9) + bolt(106, 34, .9) + line("M22 34H28M92 34H98", GOLD, 2.4),
  () => space(28) + ice(56, 36, 2.9) + planet(114, 62, 20) + ship(16, 14, .5, GOLD, 60),
  () => space(29) + jove(98, 16, 22) + p("M0 54Q30 46 60 52T120 48V70H0Z", "#b9ab98") + dome(42, 58, 24, town(42, 58, .75)) + dot(86, 60, 5, "#9a8c7a") + dot(108, 62, 3, "#9a8c7a"),
  () => space(30) + jove(20, 14, 20) + p("M0 50 30 44 60 50 92 42 120 48V70H0Z", "#6f6a72") + hall(40, 60, 46, 18, STEEL) + upTo(6, (i) => box(42 + i * 8, 44, 1.6, 16, INK)) + tower(92, 60, 10, 30, STEEL, RED) + suit(24, 64, .7, "#e07a3a"),
  () => space(31) + sun(10, 10, 7) + at(68, 32, 1, p("M-26-14 22-24 30 12-18 24Z", "#e8eef8") + line("M-10-17-2 20M6-21 14 16M-22 5 27-6", STEEL, 1) + line("M-18 24-30 32", STEEL, 2)) + p("M18 12 44 22 50 48Z", "#fff3a8", 'opacity=".35"') + planet(110, 68, 16),
  () => space(32) + dot(102, 20, 13, "#4a7fd0") + oval(98, 16, 4, 1.6, WHITE, 0, 'opacity=".7"') + sat(46, 40, 1.5, -24) + line("M62 32 82 26", "#9fb6ff", 1.4, 'stroke-dasharray="3 3"'),
  () => day(60) + tower(12, 62, 16, 38, PALE) + tower(34, 62, 20, 50, WHITE) + tower(60, 62, 16, 32, PALE) + tower(82, 62, 24, 44, WHITE) + at(94, 16, .8, coin(0, 0, 8)) + box(60, 24, 16, 8, RED) + line("M68 32V30", INK),
  () => room() + desk + at(60, 56, 1.4, box(-10, -22, 20, 17, PALE) + `<rect x="-7" y="-36" width="14" height="12" rx="4" fill="${PALE}"/>` + dot(-3, -30, 1.8, SEA) + dot(3, -30, 1.8, SEA) + line("M-10-19-20-12-16-4M10-19 21-24 20-32", STEEL, 3.4) + box(-6, -5, 4, 5, STEEL) + box(2, -5, 4, 5, STEEL)) + crate(24, 56, .9) + bolt(98, 28, .7),
  () => green(48, MOSS) + upTo(15, (i) => tuft(6 + i * 8, 58 + (i * 7) % 12, .9 + (i % 3) * .3)),
  () => green(48, "#7f9a4a") + upTo(9, (i) => at(8 + i * 13, 62 + (i * 5) % 8, 1, line("M0 0Q-2-10-4-18M0 0Q1-12 3-20", PINE, 1.4) + each([[-4, -18], [-3, -13], [3, -20], [2, -14]], ([x, y]) => dot(x, y, 2.6, "#b06ac0")))),
  () => day(58) + tank(16, 60, 20, 34, WHITE) + tank(42, 60, 20, 34, WHITE) + drop(26, 42, .7) + drop(52, 42, .7, TEAL) + hall(70, 60, 38, 26) + bolt(90, 24, .8) + line("M62 50H70", STEEL, 3),
  () => room("#2c3e58", "#1b2840") + desk + flask(26, 54, 1.2, TEAL) + flask(50, 54, .9, RED) + at(84, 54, 1.2, line("M-8 0H10M0 0Q10-8 4-18M-6-26 4-10", PALE, 3) + box(-10, -30, 8, 7, STEEL, 'transform="rotate(-30 -6 -26)"')) + atom(100, 14, .6),
  () => box(0, 0, 120, 70, "#24324a") + helix(60, 34, 1.3) + line("M84 22 72 32M36 48 48 38", GOLD, 3) + dot(72, 32, 3, GOLD) + dot(48, 38, 3, GOLD) + ring(60, 35, 30, "#4a6a8a", 1.4),
  () => space(33) + jove(18, 30, 26) + p("M34 58Q74 40 120 52V70H28Z", "#e3cf6a") + hill(66, 54, 12, 14, "#b98a2c") + dot(66, 34, 6, "#f3a24a") + dot(72, 26, 8, "#e9864a") + digger(98, 60, .8) + dot(48, 62, 3.4, "#b98a2c"),
  () => green(54, "#a9b85a") + each([[24, 60, 1.1], [58, 64, 1.5], [94, 60, 1.2]], ([x, y, s]) => at(x, y, s, dot(-8, -7, 8, MOSS) + dot(8, -7, 8, MOSS) + dot(0, -12, 10, PINE) + dot(-3, -13, 4, MOSS) + dot(6, -8, 1.6, RED) + dot(-9, -8, 1.6, RED) + dot(1, -17, 1.6, RED))),
  () => room("#1f2645", "#141a33") + ring(60, 34, 24, STEEL, 7) + ring(60, 34, 24, "#9fb6ff", 1.6, 'stroke-dasharray="6 5"') + dot(60, 34, 9, "#fff3a8") + dot(60, 34, 5, WHITE) + line("M20 34H36M84 34H100", GOLD, 3),
  () => space(34) + `<rect x="10" y="16" width="100" height="44" rx="5" fill="#33405e"/>` + ring(44, 38, 15, STEEL, 5) + dot(44, 38, 4, "#c7a8ff") + line("M59 38H100", FOAM, 2.4) + each([[84, 28], [92, 34], [90, 46], [80, 50]], ([x, y]) => line(`M72 38L${x} ${y}`, GOLD, 1.4)),
  () => day(58) + p("M10 60V36L30 22 50 36V60ZM52 60V36L72 22 92 36V60Z", "#d8f0ea") + line("M10 60V36L30 22 50 36V60M52 60V36L72 22 92 36V60M30 22V60M72 22V60M10 46H50M52 46H92", WHITE, 1.6) + each([18, 28, 40, 60, 70, 82], (x) => sprout(x, 60, .8)) + suit(105, 64, .8),
  () => sky("#e3b86a", "#a84f2a") + mars(58, DARK) + p("M48 58Q56 44 52 34H70Q66 44 74 58Z", "#e9c9a0") + p("M34 34Q30 18 46 16 52 4 66 8 82 6 82 20 94 26 84 35 60 40 34 34Z", "#f0d9b8") + oval(61, 34, 18, 4, "#d99a5a") + at(16, 56, .7, line("M0 14V0", STEEL, 2) + p("M0-12 11 7H-11Z", GOLD) + line("M0-5V1", INK, 2)),
  () => sky("#bfe6f0", "#f0d3a8") + sea(48) + p("M0 60Q30 50 64 58T120 60V70H0Z", "#f3deb0") + at(26, 62, 1, line("M0 0Q4-16 0-32", "#8a6238", 3) + each([-60, -20, 20, 60, 100, -100], (a) => p("M0 0Q8-9 18-3 8-4 0 0Z", MOSS, `transform="translate(0 -32) rotate(${a - 90})"`))) + p("M60 44Q78 28 96 44Z", RED) + line("M78 38V62", WHITE, 2) + tower(100, 58, 14, 34),
  () => space(35) + ring(60, 34, 22, GOLD, 4) + line("M38 34H22M82 34H98", PALE, 3) + box(10, 28, 12, 12, STEEL) + box(98, 28, 12, 12, STEEL) + ship(60, 38, 1, PALE, 0) + coin(60, 8, 5),
  () => day(58) + hall(12, 60, 40, 24) + stack(24, 36, 16) + stack(40, 36, 20) + tank(62, 60, 14, 22, RED) + tank(80, 60, 14, 22, RED) + bolt(104, 44, .9),
  // 101 to 125
  () => room("#3a2226", "#241418") + p("M22 56V26L30 16H56L64 26V56Z", STEEL) + p("M32 56V38Q43 26 54 38V56Z", "#ff9a3a") + p("M38 56V46Q43 38 48 46V56Z", "#ffe27a") + p("M64 50H112V56H64Z", "#ff9a3a") + ingot(92, 48, 1, STEEL) + upTo(5, (i) => dot(66 + i * 9, 22 + (i * 11) % 18, 1.2, "#ffe27a")),
  () => day(58) + pylon(20, 60, .9) + pylon(60, 60, 1.05) + pylon(100, 60, .9) + line("M7 30Q24 42 46 25M33 30Q50 36 74 25M74 25Q92 38 113 30", INK, 1),
  () => room("#3a2226", "#241418") + p("M42 8H78L72 30H48Z", STEEL) + p("M54 30H64L62 58H56Z", "#ff9a3a") + p("M30 58H90L84 66H36Z", INK) + p("M34 58H86L82 62H38Z", "#ffe27a") + line("M60 0V8M30 12 42 14M90 12 78 14", PALE, 2.4) + suit(106, 64, .9, GOLD),
  () => day(58) + p("M10 28 62 14 66 20 14 34Z", STEEL) + line("M20 34V60M50 26V60", INK, 2) + each([22, 36, 50], (x, i) => dot(x, 25 - i * 4, 4, DARK)) + p("M62 20H100L92 40H70Z", PALE) + box(74, 40, 14, 12, STEEL) + ingot(80, 62, .9, "#b9c6d6") + dot(104, 54, 5, WHITE) + dot(110, 46, 4, WHITE),
  () => sky("#bcd6ea", "#9fb6c4") + tower(40, 62, 40, 50, WHITE, SEA) + box(0, 60, 120, 10, "#7f8a93") + earth(60, 16, 8) + each([12, 24, 90, 102], (x) => line(`M${x} 60V30`, STEEL, 1.6) + p(`M${x} 30H${x + 11}L${x + 9} 34 ${x + 11} 38H${x}Z`, [RED, GOLD, TEAL, PLUM][(x / 6) % 4 | 0])),
  () => room("#28374f", "#1a2436") + desk + paper(38, 38, 1.2, line("M-6 9Q-3 5 0 9T6 8", SEA, 1.4)) + shake(86, 36, .8) + at(60, 58, .8, line("M-10 0 12-12", INK, 3)),
  () => room("#4a3d36", "#2f2622") + each([10, 28, 46, 64, 82, 100], (x, i) => box(x, 12, 14, 44, [STEEL, "#a88a6a"][i % 2]) + upTo(4, (j) => box(x + 2, 15 + j * 10, 10, 7, "#efe3cc") + line(`M${x + 5} ${19 + j * 10}h4`, INK, 1))) + ring(56, 36, 10, GOLD, 3) + line("M63 44 72 54", GOLD, 4),
  () => green(56) + town(28, 60, 1) + town(62, 60, 1.3, WHITE) + tower(86, 60, 14, 26) + at(108, 62, .7, tree()) + at(8, 62, .6, tree()) + bird(94, 16, .7) + sun(106, 12, 5),
  () => room("#2f2a4a", "#1d1933") + desk + screen(34, 14, 52, 32, face(60, 46, 1.2, RED, INK) + box(34, 40, 52, 6, RED)) + line("M12 56V30L22 24", STEEL, 2.4) + dot(24, 23, 4, INK) + at(102, 56, 1, box(-8, -18, 16, 10, INK) + p("M-8-16-15-20V-8L-8-10Z", STEEL) + line("M0-8-5 0M0-8 5 0", STEEL, 2)),
  () => box(0, 0, 120, 70, "#24384a") + line("M60 35 22 16M60 35 98 14M60 35 104 52M60 35 18 54M60 35 60 62", GOLD, 2) + each([[22, 16, SEA], [98, 14, PLUM], [104, 52, TEAL], [18, 54, RED]], ([x, y, c]) => dot(x, y, 10, "#e8eef8") + face(x, y + 9, .62, c, INK)) + dot(60, 35, 14, "#e8eef8") + face(60, 48, .9, GOLD, "#6b4a2f"),
  () => room("#54402f", "#38291d") + face(34, 60, 1.6, SEA, INK) + face(88, 60, 1.6, PLUM, "#9a6a3a", "#8a5a3a") + paper(61, 36, .7, "", -10) + line("M46 46 56 42M74 46 66 42", "#c98d65", 4),
  () => room("#3b2f45", "#251d2d") + desk + at(60, 52, 1.3, p("M-20-8 0-18 20-8V6H-20Z", WHITE) + p("M-20-8 0 2 20-8V6H-20Z", PALE) + box(-8, -20, 16, 12, LEAF) + ring(0, -14, 3, PINE, 1.2)) + p("M80 0Q88 20 112 30L120 24V0Z", INK, 'opacity=".6"') + pile(24, 54, 3),
  () => day(50) + sun(100, 12, 8) + panel(20, 60, 1) + panel(48, 60, 1) + panel(76, 60, 1) + panel(34, 70, 1.1) + panel(66, 70, 1.1) + panel(100, 68, 1.1),
  () => day(58) + at(60, 62, 2, p("M-11 0Q-10-9 0-9T11 0Z", SEA) + dot(0, -17, 7.4, "#c98d65") + p("M-7.500-19Q-7-26 0-26T7.500-19Z", INK) + p("M-5-17H5L4-10H-4Z", PALE) + ring(0, -13, 1.8, STEEL, 1) + line("M-5-15-7.500-18M5-15 7.500-18", PALE, 1)) + cloud(16, 20, .8, "#e0946a") + cloud(104, 26, .9, "#e0946a"),
  () => room("#1f3a3a", "#142727") + p("M30 48Q60 6 92 34 66 60 30 48Z", LEAF) + line("M30 48Q60 42 88 34M46 45 50 30M58 42 66 24M52 45 62 52M66 40 78 46", PINE, 1.6) + sun(14, 14, 5) + each([[22, 26], [28, 34]], ([x, y]) => line(`M${x} ${y}l12 5`, "#fff3a8", 1.6)) + each([[98, 24], [104, 34], [100, 44]], ([x, y]) => ring(x, y, 3, FOAM, 1.4)),
  () => sky("#cfe4ef", "#d3905f") + mars(46) + oval(60, 56, 46, 10, SEA) + line("M28 54H48M62 59H88", FOAM, 1.6) + p("M10 48 18 30H30L26 48Z", STEEL) + p("M30 34Q42 38 42 52", "none", `stroke="${FOAM}" stroke-width="5"`) + suit(102, 60, .8),
  () => soil(28) + `<path d="M34 28V58H86V28" fill="none" stroke="${STEEL}" stroke-width="5"/>` + flame(60, 70, .8) + hall(24, 28, 72, 16) + cloud(98, 9, .7) + stack(90, 14, 6, STEEL, ""),
  () => green(38, "#c9a24a") + upTo(6, (i) => p(`M${60 + (i - 2.5) * 7} 38H${60 + (i - 2.5) * 7 + 4}L${60 + (i - 2.5) * 30 + 14} 70H${60 + (i - 2.5) * 30}Z`, MOSS)) + at(84, 48, 1.1, box(-12, -12, 18, 8, RED) + box(-2, -20, 9, 9, GLASS) + dot(-7, -3, 5, INK) + dot(5, -4, 3.6, INK)) + sun(18, 12, 6),
  () => day(56) + dome(60, 58, 30, town(60, 58, .8)) + upTo(12, (i) => line(`M${4 + (i * 23) % 40} ${10 + i * 4}h${8 + i % 3 * 4}`, "#c98d65", 2)) + at(96, 58, 1, box(-8, -16, 16, 16, STEEL) + ring(0, -8, 4.5, INK, 1.8)),
  () => day(62) + upTo(9, (i) => tower(4 + i * 13, 64, 11, 20 + (i * 17) % 34, [PALE, WHITE, "#c9d2dc"][i % 3])) + line("M0 30Q60 44 120 24", GOLD, 2),
  () => box(0, 0, 120, 70, "#2b1f2c") + mars(56, DARK) + stack(84, 58, 30, STEEL, "") + hall(66, 58, 40, 14) + flame(74, 46, .8) + flame(96, 48, .7) + p("M18 58V44Q18 34 28 34T38 44V58Z", INK) + dot(28, 29, 6, INK) + line("M25 28H31", RED, 1.6) + line("M38 46 48 40", INK, 3.4) + dot(50, 38, 3.4, RED),
  () => green(44, PINE) + p("M0 50Q14 38 30 48T60 44 92 50 120 42V70H0Z", MOSS) + p("M0 60Q20 48 40 58T84 56 120 58V70H0Z", LEAF) + upTo(10, (i) => dot(6 + i * 12, 60 + (i * 3) % 7, 1.5, "#dff0a0")) + rock(92, 46, .9, "#8a8078"),
  () => day(58) + p("M8 60V38L22 28V38L36 28V38L50 28V60Z", STEEL) + box(50, 32, 40, 28, PALE) + upTo(4, (i) => box(54 + i * 9, 38, 5, 6, GOLD)) + stack(100, 60, 38) + ring(30, 50, 6, INK, 2.4) + ring(30, 50, 2, INK, 1.6),
  () => day(56) + p("M0 0H120V70H0Z", INK, 'opacity=".25"') + rover(38, 62, 1.1, "#5a4a55") + rover(84, 60, 1.3, INK) + at(60, 26, .8, p("M-10-6Q0-14 10-6 9 6 0 10-9 6-10-6Z", INK) + p("M-7-2-1 0-4 3ZM7-2 1 0 4 3Z", RED)) + crate(100, 34, .6),
  () => box(0, 0, 120, 70, "#10201c") + upTo(14, (i) => line(`M${4 + i * 8.6} ${4 + (i * 13) % 20}V${40 + (i * 7) % 26}`, "#2f7a5a", 1.6, 'stroke-dasharray="3 4"')) + desk + screen(38, 16, 44, 30, p("M50 38Q50 24 60 24T70 38Z", INK) + line("M56 31H58M62 31H64", LEAF, 2)) + box(44, 58, 32, 5, STEEL),
  // 126 to 150
  () => day(60) + hall(10, 62, 98, 18) + each([22, 44, 66, 88], (x, i) => stack(x, 44, 20 + i % 2 * 6, STEEL, "#d9b8a0")) + box(48, 50, 22, 12, INK),
  () => soil(20) + p("M10 48Q34 36 62 42T112 44Q104 62 60 62T10 48Z", SEA) + line("M28 50H46M58 55H84", FOAM, 1.6) + line("M60 20V44", STEEL, 3) + p("M50 20 60 4 70 20Z", STEEL) + p("M48 20H72", "none", `stroke="${INK}" stroke-width="2"`),
  () => green(52, MOSS) + at(18, 58, .9, tree()) + at(102, 60, 1, tree(PINE, MOSS)) + beast(56, 60, 1, "#c08a5a", horns) + bird(76, 18, .9) + oval(82, 64, 16, 3.4, SEA) + tuft(34, 66, 1.2),
  () => sky("#e9b98c", "#d38a5e") + mars(60) + each([[42, 24, 1.3], [92, 36, .8]], ([x, y, s]) => at(x, y, s, oval(0, 0, 25, 9.5, PALE) + p("M-24-2Q0-8 24-2 0 3-24-2Z", RED) + p("M20-3 30-9V9L20 3Z", STEEL) + box(-7, 9, 13, 5, INK))),
  () => soil(18) + worm(34, 40, 1.4) + worm(82, 52, 1.6, "#c97a78") + worm(92, 30, .9) + blade(20, 18, 10, 2) + blade(56, 18, 12, -3) + blade(100, 18, 9, 2),
  () => soil(30) + p("M10 32H110", "none", `stroke="${PINE}" stroke-width="3"`) + at(36, 30, 1.2, p("M-3 0V-10H3V0Z", WHITE) + p("M-10-9Q0-22 10-9Z", RED) + dot(-3, -13, 1.4, WHITE) + dot(4, -12, 1.2, WHITE)) + at(80, 30, .9, p("M-3 0V-10H3V0Z", WHITE) + p("M-9-9Q0-20 9-9Z", GOLD)) + line("M36 32 30 44 36 54M36 40 46 48M80 32 84 46 76 58M82 42 94 50", "#f0dcc0", 1.4) + cell(58, 54, .7, LEAF),
  () => room("#1f2645", "#141a33") + oval(60, 36, 40, 22, STEEL) + oval(60, 34, 30, 14, NIGHT) + oval(60, 34, 23, 8.5, "none", 0, 'stroke="#ff9af0" stroke-width="5"') + oval(60, 34, 23, 8.5, "none", 0, 'stroke="#fff" stroke-width="1.600"') + line("M20 24 28 28M100 24 92 28M20 50 28 46M100 50 92 46", GOLD, 3),
  () => soil(22) + sprout(38, 24, 1.3) + sprout(82, 24, 1.1) + line("M38 24V44M38 32 28 42M38 34 50 46M82 24V42M82 30 72 42M82 32 94 44", "#e9d3b0", 2) + line("M50 46Q60 36 72 42M28 42Q14 48 10 62M50 46Q54 58 48 66M94 44Q108 50 110 62M72 42Q66 56 74 66", "#b9e0d0", 1.4) + each([[50, 46], [28, 42], [72, 42], [94, 44]], ([x, y]) => dot(x, y, 2.4, "#b9e0d0")),
  () => sky("#b9d3e4", "#dfe9f2") + p("M0 46 24 38 50 46 78 36 120 46V70H0Z", WHITE) + each([[34, 60, 1.4], [76, 58, 1.7], [100, 64, 1]], ([x, y, s]) => at(x, y, s, p("M-1.600 0V-7H1.600V0Z", PALE) + p("M-6-6Q0-15 6-6Z", "#7f9ad0"))) + upTo(12, (i) => dot((i * 31) % 120, (i * 17) % 52, 1.3, WHITE)),
  () => green(50, MOSS) + at(20, 58, 1, tree()) + at(98, 56, 1, tree(PINE, MOSS)) + oval(56, 62, 26, 5, SEA) + beast(52, 54, .8, "#d9b48a", horns) + bird(66, 14, .9) + bird(82, 22, .6) + fern(82, 66, .7) + fish(58, 62, .4),
  () => sky("#cbe3ea", "#d99a6c") + p("M0 10H18L30 70H0ZM120 10H102L90 70H120Z", RUST) + p("M20 22H100L92 66H28Z", PALE) + line("M24 34H96M26 46H94M28 56H92", STEEL, 1.4) + box(28, 14, 64, 8, SEA) + each([44, 60, 76], (x) => p(`M${x - 3} 40H${x + 3}L${x + 5} 68H${x - 5}Z`, FOAM)),
  () => room("#2b2430", "#1b1620") + oval(60, 62, 46, 10, "#6d5140") + each([[24, SEA], [48, INK], [72, PLUM], [96, RED]], ([x, c]) => face(x, 56, 1.2, c, INK)) + coin(60, 60, 5) + p("M40 0H80L92 12H28Z", GOLD, 'opacity=".5"'),
  () => day(24) + p("M0 26H120V70H0Z", SAND) + p("M10 34H110L100 44H20Z", RUST) + p("M20 44H100L88 54H32Z", DARK) + p("M32 54H88L78 64H42Z", INK) + at(76, 40, 1.1, box(-12, -14, 18, 9, GOLD) + ring(16, -10, 7, STEEL, 3) + line("M6-10H16", GOLD, 3) + box(-13, -5, 20, 5, INK)) + rover(34, 50, .6, GOLD),
  () => shore() + each([28, 62, 96], (x, i) => at(x, 50 + i % 2 * 6, 1, p("M-14 0H14L10 7H-10Z", GOLD) + box(-4, -12, 8, 12, PALE) + line("M0-12V-18", STEEL, 1.6) + dot(0, -19, 2, RED))) + bolt(100, 14, .8) + line("M42 56 54 58M76 56 84 54", INK, 1.6),
  () => sky("#5a3040", "#7a3a34") + hill(60, 56, 52, 38, "#4b2a2c") + p("M50 18H70L76 34 90 58H72L62 38 56 58H34L46 34Z", "#ff8a3a") + p("M55 18H65L63 34 58 26Z", "#ffe27a") + dot(54, 10, 5, "#a88a90") + dot(64, 6, 7, "#a88a90") + mars(60, "#4b2a2c"),
  () => day(58) + hall(16, 60, 56, 26, PALE) + stack(88, 60, 42, WHITE) + stack(104, 60, 34, WHITE) + bolt(44, 24, 1.1),
  () => soil(18) + p("M50 0H70V62L60 70 50 62Z", "#ff9a3a") + p("M55 0H65V62L60 68 55 62Z", "#ffe27a") + box(38, 10, 44, 10, STEEL) + line("M20 18 38 12M100 18 82 12", STEEL, 3) + line("M50 32H36M70 42H86M50 52H34", "#ff9a3a", 1.8),
  () => space(36) + planet(114, 60, 26) + each([[22, 18, .8], [44, 32, 1], [30, 50, .7], [70, 20, .8], [74, 46, .9]], ([x, y, s]) => ship(x, y, s, [PALE, GOLD, GLASS][x % 3], 80)),
  () => soil(22) + p("M20 70V44A18 18 0 0 1 56 44V70Z", INK) + line("M20 70V44A18 18 0 0 1 56 44V70", GOLD, 3) + gem(78, 44, 1, "#b9c6d6") + gem(96, 60, .8, "#b9c6d6") + gem(72, 64, .7, "#b9c6d6") + p("M26 62H46L43 70H29Z", STEEL) + dot(33, 61, 3, "#b9c6d6") + dot(40, 61, 3, "#b9c6d6"),
  () => soil(24) + p("M0 40 46 34 54 70H0Z", "#c97a4c") + p("M120 36 62 40 70 70H120Z", "#a8563a") + p("M46 34 62 40 70 70H54Z", INK) + bolt(58, 50, .9) + hall(70, 24, 34, 14) + line("M80 24V38", STEEL, 3) + arrow(26, 54, .7, WHITE, 90) + arrow(94, 54, .7, WHITE, -90),
  () => day(52) + rock(26, 54, 1.4, "#8a7b73") + rock(88, 56, 1.8, "#8a7b73") + each([[26, 44, 1], [60, 62, 1.6], [88, 42, 1.4]], ([x, y, s]) => crust(x, y, s, MOSS)) + each([[52, 50], [58, 48], [66, 50], [84, 30], [92, 31]], ([x, y]) => line(`M${x} ${y}v-6`, LEAF, 1.4) + dot(x, y - 7, 1.6, GOLD)),
  () => green(52) + beast(30, 60, 1.1, "#b9804f", horns) + beast(66, 62, 1.4, "#c99a6a", horns) + beast(100, 58, .8, "#b9804f", horns) + tuft(48, 66) + tuft(90, 67),
  () => green(56) + at(36, 34, 1.3, p("M0 0Q-18-20-20-4-18 6 0 2ZM0 0Q18-20 20-4 18 6 0 2Z", GOLD) + oval(0, 2, 2.4, 9, INK) + line("M-1-6-5-13M1-6 5-13", INK, 1)) + at(86, 48, 1.2, dot(0, 0, 9, RED) + p("M-9 0A9 9 0 0 1 9 0Z", RED) + line("M0-9V9", INK, 1.4) + dot(-4, -2, 1.8, INK) + dot(4, 2, 1.8, INK) + dot(0, -9, 4, INK) + line("M-8 5-13 9M8 5 13 9M-9 0H-14M9 0H14", INK, 1.4)) + tuft(60, 66, 1.4, MOSS),
  () => room("#3d2f4a", "#271d31") + desk + paper(66, 36, 1.3, at(1, 7, .4, lamp(0, 6, 1)), 6) + face(26, 58, 1.6, INK, STEEL) + at(100, 52, .9, p("M0-13 4-4 13-3 6 3 8 12 0 7-8 12-6 3-13-3-4-4Z", GOLD)),
  () => room("#1f2645", "#141a33") + p("M34 60H86L80 52H40Z", STEEL) + each([0, 1, 2], (i) => oval(60, 50 - i * 5, 20 - i * 4, 3, "none", 0, 'stroke="#c7a8ff" stroke-width="1.600"')) + rock(60, 24, 1.1, "#9c8577") + arrow(24, 32, .9, "#c7a8ff") + arrow(96, 32, .9, "#c7a8ff"),
  // 151 to 175
  () => room("#28374f", "#1a2436") + desk + pile(40, 54, 7) + pile(60, 54, 5) + pile(80, 54, 3) + paper(102, 40, .8, "", 8) + arrow(16, 36, 1, LEAF),
  () => day(58) + p("M24 60V34L60 14 96 34V60Z", GOLD) + p("M32 60V38L60 22 88 38V60Z", "#f3d9a8") + box(50, 40, 20, 20, WHITE) + flame(60, 60, .5) + line("M14 26Q10 34 14 42T14 58M106 26Q110 34 106 42T106 58", FOAM, 2),
  () => day(56) + rock(94, 54, 1.2) + at(36, 60, 1.4, tree(PINE, MOSS)) + suit(66, 64, 1.2) + at(92, 34, .9, ring(0, 0, 10, WHITE, 2.4) + each([0, 60, 120, 180, 240, 300], (a) => box(-2, -14, 4, 5, WHITE, `transform="rotate(${a})"`))),
  () => room("#3a3f55", "#262a3c") + desk + suit(40, 60, 1.5, "#e07a3a", line("M8-9 14-22", STEEL, 2.4)) + ring(86, 32, 14, STEEL, 4) + line("M86 32V22M86 32 93 36", RED, 2.4) + line("M100 32H120M86 46V56", STEEL, 4),
  () => lens(cell(46, 32, 1.5, TEAL, 12) + helix(76, 36, .55) + cell(60, 54, .8, LEAF, -10) + line("M92 10 70 26", PALE, 2.6)),
  () => box(0, 0, 120, 70, "#24384a") + each([[36, 28, 15, 8], [70, 44, 12, 7], [88, 20, 9, 6]], ([x, y, r, n]) => upTo(n, (i) => box(x - 2.6, y - r - 4, 5.2, 8, PALE, `transform="rotate(${360 / n * i} ${x} ${y})"`)) + dot(x, y, r, PALE) + dot(x, y, r * .42, "#24384a")) + line("M10 60H40", GOLD, 2.4),
  () => soil(18) + each([[24, 36, -14], [50, 48, 10], [80, 34, 26], [98, 56, -8], [34, 60, 0]], ([x, y, a]) => cell(x, y, .9, "#d0587a", a)) + each([[62, 28], [70, 58], [12, 52], [106, 40]], ([x, y]) => ring(x, y, 2.4, WHITE, 1.2) + ring(x + 5, y, 2.4, WHITE, 1.2)),
  () => room("#33405e", "#222c44") + desk + `<rect x="24" y="12" width="28" height="42" rx="10" fill="${GLASS}"/>` + `<rect x="68" y="12" width="28" height="42" rx="10" fill="${GLASS}"/>` + p("M24 32H52V44Q52 54 42 54H34Q24 54 24 44Z", LEAF) + p("M68 26H96V44Q96 54 86 54H78Q68 54 68 44Z", "#d58a5a") + cell(38, 42, .6, PINE) + cell(82, 40, .6, DARK, 20) + bolt(60, 24, .6),
  () => day(50) + rock(60, 52, 3, "#8f817a") + each([[40, 46, 1, "#cfd38a"], [62, 36, 1.2, LEAF], [80, 50, 1.1, "#e0a04a"], [58, 58, .8, "#cfd38a"]], ([x, y, s, c]) => crust(x, y, s, c)),
  () => room("#28374f", "#1a2436") + pylon(26, 58, .9) + shake(78, 40, .9) + bolt(78, 16, .8) + pile(104, 64, 2),
  () => space(37) + dot(12, 14, 16, "#dfe9ee") + line("M2 10 24 20M8 26 16 2", "#b98a6a", 1) + ice(48, 34, .8) + ship(68, 28, .9, PALE, 100) + ice(76, 52, .7) + ship(96, 46, .8, PALE, 100) + planet(118, 70, 18),
  () => space(38) + earth(12, 58, 18) + ship(46, 30, .9, PALE, 80) + tank(62, 28, 22, 12, RED) + tank(88, 26, 22, 12, RED) + cloud(76, 52, 1.1, "#d9a88a") + cloud(98, 48, .8, "#e9c4a8"),
  () => space(39) + earth(106, 12, 16) + `<g transform="rotate(12 56 36)">${tank(24, 44, 52, 20, "#cfe0ff")}</g>` + ship(94, 48, .9, GOLD, 100) + cell(38, 58, .6, LEAF) + fish(66, 60, .5),
  () => day(58) + each([[16, .6], [40, .75], [68, .6], [92, .75]], ([x, s], i) => at(x + 6, 60, s, hall(-12, 0, 28, 16, [PALE, STEEL][i % 2]) + stack(-4, -14, 12, STEEL, WHITE))),
  () => day(60) + planet(60, 96, 52) + each([[-1, "#9fb6ff"], [1, "#9fb6ff"]], ([d, c]) => line(`M60 40Q${60 + d * 20} 6 ${60 + d * 44} 30T${60 + d * 50} 66M60 40Q${60 + d * 12} 14 ${60 + d * 28} 26T${60 + d * 34} 54`, c, 1.8)) + tower(54, 48, 12, 22, STEEL, GOLD),
  () => space(40) + planet(24, 64, 34) + at(66, 30, 1.6, p("M-16 4Q-8-8 12-6L18 0 12 5H-14Z", WHITE) + p("M-12 0-20-10H-14L-4-3Z", RED) + dot(9, -2, 2, NIGHT) + box(-22, 0, 7, 4, GOLD), -16) + at(104, 52, .7, p("M-16 4Q-8-8 12-6L18 0 12 5H-14Z", PALE), 160),
  () => space(41) + planet(98, 54, 22) + `<g transform="rotate(-10 44 28)">${tank(18, 36, 24, 14, GOLD) + tank(46, 36, 24, 14, GOLD)}</g>` + flame(24, 64, .5) + flame(40, 66, .6) + arrow(58, 58, .7, RED),
  () => sky("#cfe4ef", "#e0b088") + mars(58) + mill(26, 62, 1, 0) + mill(62, 64, 1.15, 40) + mill(98, 62, .9, 80) + cloud(80, 12, .7),
  () => sky("#cfdfe8", "#dfe6e0") + p("M0 34 20 24 42 34 70 22 100 34 120 26V44H0Z", WHITE) + p("M0 42H120V70H0Z", "#8a9a4a") + upTo(7, (i) => line(`M${4 + i * 18} 70 ${34 + i * 9} 44`, PINE, 2)) + upTo(8, (i) => tuft(10 + i * 14, 64, .7, "#d0d86a")),
  () => space(42) + planet(60, 104, 56) + tail(66, 42, 58, -26, "#ff9a4a", 24) + rock(62, 42, 1.5, "#a99ac9") + p("M10 54Q40 40 60 46", "none", 'stroke="#ffd9a0" stroke-width="2"'),
  () => day(58) + tower(20, 60, 10, 14) + tower(34, 60, 14, 22, WHITE) + tower(52, 60, 12, 16) + p("M6 60A36 36 0 0 1 78 60Z", "#9fb6ff", 'opacity=".28"') + line("M6 60A36 36 0 0 1 78 60", "#9fb6ff", 2.4) + tower(94, 60, 10, 28, STEEL) + ring(99, 26, 6, GOLD, 2.4) + line("M90 26Q84 26 78 34", GOLD, 1.6, 'stroke-dasharray="2 3"'),
  () => room("#5a4663", "#3b2d43") + at(38, 60, 1.6, p("M-11 0Q-13-17 0-17T11 0Z", "#caa06a") + dot(0, -20, 7.6, "#caa06a") + p("M-7-22-13-14-8-13ZM7-22 13-14 8-13Z", "#7a5232") + dot(-2.6, -21, 1.1, INK) + dot(2.6, -21, 1.1, INK) + oval(0, -17, 2, 1.4, INK)) + at(84, 60, 1.5, p("M-9 0Q-11-15 0-15T9 0Z", STEEL) + dot(0, -18, 6.6, STEEL) + p("M-6-21-6-29-1-24ZM6-21 6-29 1-24Z", STEEL) + dot(-2.4, -19, 1, INK) + dot(2.4, -19, 1, INK) + line("M9-2Q18-4 15-13", STEEL, 3)),
  () => green(56) + beast(62, 62, 1, "#c08a5a", horns) + at(28, 62, .9, tree()) + p("M8 60A52 48 0 0 1 112 60Z", GLASS, 'opacity=".35"') + line("M8 60A52 48 0 0 1 112 60", WHITE, 2) + shield(94, 50, .8, TEAL),
  () => p("", "") + sky("#cfe4ef", "#d99a6c") + p("M0 8 26 20 44 58H0ZM120 8 94 20 76 58H120Z", RUST) + p("M26 20 44 58H34L18 24ZM94 20 76 58H86L102 24Z", DARK) + p("M0 58H120V70H0Z", LEAF) + line("M28 22Q60 34 92 22", GLASS, 4) + at(52, 62, .7, tree()) + at(68, 62, .8, tree(PINE, MOSS)),
  () => space(43) + planet(60, 118, 66) + sat(28, 26, 1.1, -14) + sat(88, 20, 1.2, 18) + sat(60, 42, .7, 4),
  // 176 to 200
  () => box(0, 0, 120, 70, "#d38a5e") + p("M0 0H22L34 70H0ZM120 0H98L88 70H120Z", DARK) + upTo(4, (i) => p(`M${26 + i * 2} ${18 + i * 13}H${95 - i * 2}V${27 + i * 13}H${27 + i * 2}Z`, i % 2 ? MOSS : LEAF)) + cloud(62, 10, 1.2, "#f3e4d6") + suit(60, 66, .5),
  () => day(56) + tank(48, 60, 24, 38, GLASS) + p("M48 40H72V52Q72 60 64 60H56Q48 60 48 52Z", SEA) + line("M56 36V52M64 36V52", INK, 2) + tank(12, 60, 20, 26, WHITE) + tank(88, 60, 20, 26, WHITE) + line("M54 24V12H22V34M66 24V12H98V34", STEEL, 2.4) + bolt(60, 12, .6),
  () => day(54) + p("M16 60 60 20 104 60Z", GLASS, 'opacity=".7"') + line("M16 60 60 20 104 60M38 40 60 60 82 40", WHITE, 1.8) + flame(60, 62, .9) + line("M34 26Q30 32 34 38M86 26Q90 32 86 38", RED, 2) + box(50, 60, 20, 5, INK),
  () => room("#6d5140", "#46322a") + p("M12 14H50L42 32H20Z", STEEL) + p("M27 32H35L40 54H22Z", "#4a3020") + p("M8 60Q30 44 54 60Z", "#4a3020") + each([70, 88, 106], (x) => p(`M${x - 8} 46H${x + 8}L${x + 6} 58H${x - 6}Z`, RED) + sprout(x, 46, .9)),
  () => day(58) + tank(12, 60, 16, 38, WHITE) + tank(34, 60, 16, 38, WHITE) + tank(56, 60, 16, 28, WHITE) + hall(78, 60, 32, 18) + ship(94, 32, .8, PALE) + line("M20 22V14H64V32", STEEL, 2.4) + drop(20, 42, .5, GOLD) + drop(42, 42, .5, GOLD),
  () => sky("#ffd9a0", "#f0a86a") + sun(20, 14, 9) + p("M0 40 20 26 48 32 74 22 104 34 120 30V54H0Z", WHITE) + p("M20 26 26 48 48 32ZM74 22 78 48 104 34Z", "#c4dff0") + sea(52) + drop(36, 50, .4, FOAM) + drop(66, 48, .4, FOAM) + drop(94, 50, .4, FOAM),
  () => day(58) + p("M14 60V34H30V26H44V16H76V26H90V34H106V60Z", "#5b6473") + p("M60 16H76V26H90V34H106V60H60Z", "#0002") + box(52, 44, 16, 16, INK) + each([20, 34, 82, 96], (x) => box(x, 40, 4, 10, GOLD)) + line("M60 16V4", INK, 1.6) + p("M60 4H76L72 8 76 12H60Z", RED) + line("M0 62H14M106 62H120", INK, 3),
  () => day(58) + hall(56, 60, 48, 22, STEEL) + stack(92, 40, 18, STEEL) + p("M64 60V46H80V60Z", "#ff9a3a") + p("M8 62Q26 38 48 62Z", MOSS) + tuft(18, 58, .9) + tuft(30, 54, 1) + at(28, 34, .7, tree()) + bolt(74, 24, .8),
  () => green(54) + at(38, 60, 1.5, p("M-15-7Q-16-19-6-19H8Q15-18 14-6L12 0H8V-6H-8V0H-12V-6Z", WHITE) + p("M-4-19Q2-10 8-19ZM-14-12Q-8-10-10-6H-14Z", "#5a4438") + dot(16, -18, 5, WHITE) + oval(19, -16, 3, 2.4, "#e6b0a4") + dot(16, -20, .9, INK)) + at(90, 62, .9, dot(-6, -11, 6, WHITE) + dot(3, -13, 7, WHITE) + dot(8, -9, 5, WHITE) + dot(15, -13, 4, INK) + line("M-4-4V0M7-4V0", INK, 2)) + line("M0 60H18M66 58H120", "#8a6238", 2) + line("M8 54V64M112 52V64", "#8a6238", 2),
  () => day(58) + p("M24 60V34H96V60Z", WHITE) + p("M18 34 60 14 102 34Z", PALE) + each([30, 42, 74, 86], (x) => box(x, 36, 5, 24, PALE)) + box(52, 42, 16, 18, INK) + atom(60, 26, .5, SEA) + each([10, 110], (x) => line(`M${x} 60V24`, STEEL, 1.8) + p(`M${x} 24h${x < 60 ? 10 : -10}v7h${x < 60 ? -10 : 10}Z`, x < 60 ? SEA : GOLD)),
  () => day(56) + suit(38, 64, 1.6, "#f0d24a") + suit(82, 64, 1.6, "#f0d24a") + at(60, 20, .8, dot(0, 0, 12, "#f0d24a") + dot(0, 0, 2.6, INK) + each([0, 120, 240], (a) => p("M-4-5A6 6 0 0 1 4-5L7-9.500A12 12 0 0 0-7-9.500Z", INK, `transform="rotate(${a})"`))),
  () => soil(26) + p("M0 54Q30 48 60 54T120 52V70H0Z", SEA) + at(36, 26, 1, line("M-14 0 4-20 20-8", STEEL, 3) + p("M16-10H26L22 0H17Z", INK) + box(-20, -6, 14, 6, RED)) + line("M56 26V56", STEEL, 3) + p("M74 26Q90 14 106 26Z", SEA) + line("M56 22H78", STEEL, 3) + upTo(3, (i) => arrow(66, 34 + i * 9, .35, FOAM)),
  () => sky("#8aa9c4", "#a87a68") + rain(4, 12) + town(34, 54, 1.1) + tower(68, 54, 14, 30, WHITE) + p("M0 46Q14 38 28 46T56 46 84 46 120 42V70H0Z", SEA) + line("M8 56Q18 50 28 56T48 56M66 60Q76 54 86 60T108 58", FOAM, 2) + p("M92 36 108 30 112 42 96 48Z", RED),
  () => day(58) + p("M30 60V36L48 22 66 36V60Z", WHITE) + p("M26 37 48 18 70 37Z", LEAF) + box(42, 44, 12, 16, GOLD) + bolt(90, 40, 1.3) + p("M72 58Q110 66 112 28", "none", `stroke="${LEAF}" stroke-width="3"`) + p("M106 30 112 18 118 30Z", LEAF),
  () => day(54) + p("M36 60Q60 44 84 60Z", "#6d3222") + each([[44, 40], [60, 34], [76, 40]], ([x, y]) => line(`M${x} ${y + 14}Q${x - 6} ${y + 6} ${x} ${y}T${x} ${y - 14}`, "#ff9a3a", 2.4)) + p("M20 24Q60 4 100 24 60 14 20 24Z", GLASS) + rock(18, 58, .8) + rock(102, 60, .7),
  () => soil(18) + p("M0 34H120V50H0Z", "#dcecf4") + upTo(8, (i) => p(`M${4 + i * 15} 34l6 8 5-8Z`, FOAM)) + line("M28 18V46M92 18V46", STEEL, 3) + box(20, 8, 16, 10, RED) + box(84, 8, 16, 10, RED) + drop(28, 58, .7) + drop(60, 60, .7) + drop(92, 58, .7),
  () => room("#3d2f4a", "#271d31") + p("M36 60V44H56V60ZM56 60V34H76V60ZM76 60V48H96V60Z", STEEL) + lamp(66, 34, .9) + flask(46, 44, .7, RED) + at(86, 48, .6, atom(0, -14, 1, GOLD)) + upTo(9, (i) => box((i * 41) % 116, (i * 13) % 26, 3, 3, [RED, GOLD, LEAF][i % 3])),
  () => green(46, "#a9743f") + upTo(4, (r) => upTo(6 + r, (i) => tuft(6 + i * (20 - r * 2) + r * 3, 50 + r * 6, .7 + r * .15, r % 2 ? MOSS : LEAF))) + hall(84, 46, 26, 14, RED),
  () => day(58) + pylon(22, 60, .8) + hall(44, 60, 36, 18) + pylon(102, 60, .8) + line("M34 32 56 42M70 42 90 32", INK, 1.4) + coin(62, 26, 8) + bolt(62, 10, .5),
  () => day(50) + upTo(4, (i) => suit(20 + i * 24, 62 - i % 2 * 3, 1, "#c9784a", line("M-3-6-14-24", "#6b4a2f", 2.4) + line("M-21-21Q-15-28-7-27", INK, 3))) + p("M0 0H120V10H0Z", INK, 'opacity=".25"'),
  () => space(44) + earth(12, 58, 13) + dot(40, 60, 5, "#cdd0d6") + at(78, 32, 1.2, p("M-18-10H8V10H-18Z", PALE) + p("M8-12H14V12H8Z", GOLD) + dot(14, 0, 4, FOAM) + box(-10, -20, 8, 10, SEA) + box(-10, 10, 8, 10, SEA), -28),
  () => space(45) + jove(104, 58, 22) + dot(46, 34, 24, "#b9ab98") + p("M26 24Q40 10 58 16 60 28 44 32T26 24Z", LEAF) + p("M40 46Q56 36 68 42 62 56 48 56Z", SEA) + ring(46, 34, 27, FOAM, 2, 'opacity=".7"'),
  () => space(46) + earth(10, 10, 15) + planet(112, 62, 22) + each([[40, 26], [64, 38], [86, 50]], ([x, y], i) => at(x, y, .9 - i * .1, p("M-13-6H8L14 0 8 6H-13Z", WHITE) + upTo(4, (j) => dot(-9 + j * 5, 0, 1.6, SEA)) + p("M-13-6-18-11V11L-13 6Z", RED), 26)),
  () => day(56) + hall(40, 58, 48, 22, "#5b6473") + line("M4 62H116M4 52H116", INK, 1.6) + upTo(8, (i) => line(`M${6 + i * 15.4} 48V66`, INK, 2)) + at(24, 32, .8, p("M0-13 14 12H-14Z", GOLD, `stroke="${INK}" stroke-width="2"`) + line("M0-4V4M0 8V8.500", INK, 2.6)) + tower(94, 54, 8, 26, STEEL),
  () => day(58) + tower(10, 60, 14, 26) + tower(28, 60, 18, 36, WHITE) + p("M50 60H120V64H50Z", STEEL) + each([[62, SEA], [78, RED], [94, TEAL], [110, PLUM]], ([x, c], i) => suit(x, 60, i % 2 ? .75 : .95, c, box(-12, -8, 6, 8, "#6b4a2f"))),
  // 201 to 220
  () => day(56) + pylon(34, 60, 1) + line("M48 26H120", INK, 1.4) + p("M66 26Q70 46 86 48", "none", `stroke="${RED}" stroke-width="2.600"`) + box(84, 42, 18, 16, INK) + bolt(93, 50, .5) + dot(66, 26, 3, RED),
  () => soil(24) + dot(60, 52, 15, "#ff9a3a") + dot(60, 52, 9, "#ffe27a") + each([0, 45, 90, 135, 180, 225, 270, 315], (a) => line("M0-18V-24", "#ffcf7a", 2.6, `transform="translate(60 52) rotate(${a})"`)) + line("M60 24V34", INK, 2) + p("M40 24Q60 10 80 24Z", DARK),
  () => space(47) + sun(10, 12, 9) + p("M42 6Q92 10 100 56 58 48 42 6Z", "#fff3cf", 'opacity=".9"') + line("M42 6 78 32 100 56M52 24Q70 22 82 14M72 42Q86 40 96 34", "#c9a24a", 1) + planet(26, 70, 22) + p("M60 28 26 48 40 56 78 36Z", "#fff3a8", 'opacity=".4"'),
  () => space(48) + ship(60, 34, 1.7, WHITE) + p("M52 58 60 76 68 58Z", "#9fd8ff") + ring(24, 22, 9, GOLD, 1.6) + atom(24, 22, .4) + line("M98 14V34M92 20 98 14 104 20", LEAF, 2.4),
  () => day(58) + p("M10 60V36H64V60Z", "#5b6473") + tank(72, 60, 16, 30, "#f0d24a") + tank(92, 60, 16, 30, "#f0d24a") + stack(24, 36, 16, STEEL, "#b9e08a") + at(48, 48, .6, dot(0, 0, 11, "#f0d24a") + dot(0, 0, 2.4, INK) + each([0, 120, 240], (a) => p("M-4-5A6 6 0 0 1 4-5L7-9.500A12 12 0 0 0-7-9.500Z", INK, `transform="rotate(${a})"`))),
  () => room("#23405a", "#172b3e") + box(8, 8, 104, 48, "#2f5a80") + line("M20 48V26L40 16 60 26V48ZM40 16V48M20 36H60", WHITE, 1.6) + ring(86, 32, 14, WHITE, 1.4) + line("M72 32H100M86 18V46", WHITE, 1) + line("M66 60 96 44", GOLD, 3),
  () => room("#e3ebee", "#b9c6cc") + box(18, 34, 58, 8, WHITE) + face(32, 34, .01, WHITE, INK) + box(18, 42, 4, 16, STEEL) + box(72, 42, 4, 16, STEEL) + dot(30, 29, 5, "#c98d65") + p("M36 34Q38 26 70 28V34Z", TEAL) + screen(86, 12, 26, 18, line("M88 22H94L97 15 101 27 104 22H110", LEAF, 1.6)) + p("M56 6H62V12H68V18H62V24H56V18H50V12H56Z", RED),
  () => room("#141a33", "#0d1124") + ring(60, 34, 22, "#5fd0ff", 1.6) + dot(60, 34, 12, "#1f4f8a") + dot(60, 34, 5, "#bff0ff") + each([0, 45, 90, 135, 180, 225, 270, 315], (a) => line("M0-22V-28L6-34", "#5fd0ff", 1.6, `transform="translate(60 34) rotate(${a})"`)) + each([4, 100], (x) => box(x, 10, 16, 46, "#2b3560") + upTo(6, (i) => line(`M${x + 3} ${15 + i * 7}h10`, i % 3 ? "#5fd0ff" : GOLD, 1.4))),
  () => room("#5a3a1e", "#3b2512") + pile(34, 58, 6) + pile(54, 58, 9) + pile(74, 58, 12) + pile(94, 58, 8) + chart(28, 28, .9, WHITE),
  () => green(50) + p("M42 46Q60 4 92 22 74 52 42 46Z", MOSS) + line("M34 58Q52 40 86 24M56 40 58 26M66 34 72 20M58 42 72 42", WHITE, 1.8) + tuft(16, 64, 1.2) + tuft(104, 64, 1.2),
  () => box(0, 0, 120, 70, "#3b1d1a") + dot(60, 34, 17, "#ffb03a") + dot(60, 34, 11, "#ffe27a") + upTo(12, (i) => p("M-4-20 0-31 4-20Z", i % 2 ? "#ff8a3a" : "#ffb03a", `transform="translate(60 34) rotate(${i * 30})"`)),
  () => soil(18) + p("M34 60 44 20 50 22 42 62Z", "#6b4a2f") + p("M24 22Q46 8 68 26 46 18 24 22Z", STEEL) + p("M86 60 76 20 70 22 78 62Z", "#6b4a2f") + p("M96 22Q74 8 52 26 74 18 96 22Z", STEEL) + ingot(60, 62, 1.1, STEEL),
  () => room("#2a2030", "#1a131f") + p("M80 30 0 4V60Z", "#fff3cf", 'opacity=".25"') + at(86, 46, 1.2, box(-14, -16, 24, 16, STEEL) + ring(-7, -24, 7, GOLD, 3) + ring(8, -23, 6, GOLD, 3) + p("M-14-12-22-15V-1L-14-4Z", INK) + line("M-6 0-12 14M2 0 8 14", STEEL, 2.4)) + planet(22, 32, 14),
  () => room("#1f3a4a", "#142731") + lamp(60, 48, 1.7) + ring(28, 26, 9, STEEL, 3) + ring(94, 28, 11, STEEL, 3) + each([0, 60, 120, 180, 240, 300], (a) => box(-1.6, -14, 3.2, 5, STEEL, `transform="translate(28 26) rotate(${a})"`) + box(-1.6, -16.500, 3.2, 5, STEEL, `transform="translate(94 28) rotate(${a})"`)),
  () => space(49) + ship(52, 34, 1.6, "#b9c6d6", 40) + dot(96, 20, 10, "#b99a86") + dot(93, 17, 2, "#8f7463") + gem(20, 60, .9, "#b9c6d6") + gem(38, 64, .7, "#b9c6d6"),
  () => day(56) + hill(28, 56, 26, 28) + hill(92, 56, 24, 22) + dome(60, 62, 22, town(60, 62, .9, WHITE)) + line("M60 40V24", INK, 1.6) + p("M60 24H78L74 29 78 34H60Z", RED),
  () => box(0, 0, 120, 70, "#24324a") + cloud(60, 10, 2, "#4a5a78") + bolt(60, 40, 2.1) + pylon(18, 62, .8) + pylon(102, 62, .8),
  () => sky("#bcd6ea", "#a9c4d8") + planet(60, 34, 19) + p("M36 56Q18 34 34 12 26 36 42 54ZM84 56Q102 34 86 12 94 36 78 54Z", LEAF) + p("M44 58Q60 68 76 58 60 64 44 58Z", LEAF),
  () => room("#263f33", "#182a21") + earth(60, 32, 20) + each([[20, 24, 5], [38, 40, 4], [82, 40, 4], [100, 24, 5]], ([x, h, n]) => pile(x, 62, n)) + line("M28 34H36M84 34H92", GOLD, 2.4),
  () => space(50) + dot(58, 36, 17, "#e3c48a") + line("M43 30H73M42 38H74M45 46H71", "#c9a05f", 2.4) + `<g transform="rotate(-16 58 36)">${p("M26 36A32 8 0 0 0 90 36 32 8 0 0 0 86 32.500L74 34A18 4 0 0 1 42 34L30 32.500A32 8 0 0 0 26 36Z", GOLD)}</g>` + ship(104, 14, .6, PALE, 60),
];

export const picture = (k) => `<svg class="tm-art" viewBox="0 0 120 70" preserveAspectRatio="xMidYMid slice" aria-hidden="true">${SCENES[k]()}</svg>`;

// ------------------------------------------------------------------ the map
// A hexagon is 100 across, point up, around 0 0. bonus: steel, titanium, plants, cards.
const HEX = "M0-57.700 50-28.900V28.900L0 57.700-50 28.900V-28.900Z";
const inside = "M0-54.500 47.200-27.300V27.300L0 54.500-47.200 27.300V-27.300Z";
const plate = (c) => p(HEX, INK) + p(inside, c);

export function ground(cell) {
  const { bonus, reserved, volcano, noctis } = cell;
  const marks = ["steel", "titanium", "plants", "card"].flatMap((what, i) => Array(bonus[i]).fill(what));
  const signs = each(marks, (what, i) => at((i - (marks.length - 1) / 2) * 34, noctis ? 16 : 0, 1.55, BARE[what]));
  const land = reserved ? plate("#5f3f4c") + line("M-30-26Q-16-36-2-26T26-26M-26 30Q-12 20 2 30T30 30", "#a88496", 3)
    : volcano ? plate("#a94a2a") + p("M-34 38Q-18 24-11-4-6-20-13-30H13Q6-20 11-4 18 24 34 38Z", "#c9683f") + oval(0, -30, 13, 4.500, INK)
      : plate("#c4673d") + oval(-24, -28, 8, 4, "#a9522d") + oval(22, 32, 10, 4.500, "#a9522d") + dot(28, -20, 3, "#a9522d");
  return land + (noctis ? `<text y="-14" font-size="19" font-weight="800" text-anchor="middle" fill="#fff">Noctis</text>` : "") + signs;
}

const post = (owner) => (owner ? `<circle cx="27" cy="24" r="13" fill="${owner}" stroke="#fff" stroke-width="4"/>` : "");     // some tiles are nobody's
export function tile(kind, owner) {
  if (kind === 0) return plate(SEA) + line("M-32-16Q-20-25-8-16T16-16M-14 6Q-2-3 10 6T34 6M-28 28Q-16 19-4 28T20 28", FOAM, 4);
  if (kind === 1) return plate(LEAF) + at(-20, 26, 1.2, tree(PINE, MOSS)) + at(14, 4, 1, tree()) + tuft(2, 38, 1.4, MOSS) + post(owner);
  if (kind === 3) return plate("#e8e2d2") + p("M0-32 8-10 31-10 13 4 20 27 0 13-20 27-13 4-31-10-8-10Z", GOLD, `stroke="${INK}" stroke-width="3" stroke-linejoin="round"`) + post(owner);
  return plate("#d9dfe6") + at(-6, 32, 1.75, tower(-15, 0, 9, 18, "#8b97a6") + tower(-5, 0, 10, 31, "#6d7a8c") + tower(6, 0, 9, 14, "#8b97a6")) + post(owner);
}
// the marker of a player who reserved a spot
export const claimed = (owner) => `<circle r="20" fill="none" stroke="${INK}" stroke-width="12"/><circle r="20" fill="none" stroke="${owner}" stroke-width="7" stroke-dasharray="9 5"/>`;

// ------------------------------------------------------------------ small signs
const svg = (inner, name = "") => `<svg class="tm-i" viewBox="-10 -10 20 20" ${name ? `role="img" aria-label="${name}"` : 'aria-hidden="true"'}>${inner}</svg>`;
const EDGE = `stroke="${INK}" stroke-width="1.600" stroke-linejoin="round"`;
const BARE = {
  money: dot(0, 0, 8.4, GOLD, EDGE) + dot(0, 0, 5.2, "none", 'stroke="#8d5a0a" stroke-width="1.300"') + line("M0-2.500V2.500", "#8d5a0a", 1.8),
  steel: p("M-9 6-6-2H6L9 6Z", "#a5754c", EDGE) + p("M-6-2-3-6H9L6-2Z", "#cfa07a", EDGE) + p("M6-2 9-6 9.500 5 9 6Z", "#7d5433"),
  titanium: p("M-8 3-5-6 3-8 8-2 7 6-2 8Z", "#b9c6d6", EDGE) + p("M-5-6 0 0 8-2 7 6-2 8Z", "#8494a8") + line("M-5-6 0 0 8-2M0 0-2 8", INK, 1.1),
  plants: line("M0 9V-1", PINE, 2.4) + p("M0 1C-9 2-10-6-9-8-2-9 1-4 0 1ZM0-1C0-8 5-9 9-9 10-3 6 1 0-1Z", LEAF, EDGE),
  energy: p("M2-9.500-7 2H-1L-3 9.500 7-2H1Z", "#c08ae0", EDGE),
  heat: p("M0 9C-8 9-8 1-4-3-3-1-2-1-2-3-2-6 0-8 2-9.500 2-5 8-2 7 4 6 8 3 9 0 9Z", "#e2582b", EDGE) + p("M0 8C-3 8-3 4 0 1 3 4 3 8 0 8Z", "#ffd23f"),
  card: `<rect x="-6" y="-8" width="12" height="16" rx="2" fill="#fff" ${EDGE}/>` + line("M-3-3H3M-3 1H3", STEEL, 1.4),
};
export const GOOD = [["money", "M€"], "steel", "titanium", "plants", "energy", "heat"].map((k) => (Array.isArray(k) ? svg(BARE[k[0]], k[1]) : svg(BARE[k], k)));
const disc = (c, inner, name) => svg(dot(0, 0, 9.4, c, 'stroke="#fff" stroke-width=".8"') + inner, name);
export const TAG = [
  disc("#8a5a34", p("M-6 5.500V-1L0-6 6-1V5.500H1.800V1H-1.800V5.500Z", WHITE), "Building"),
  disc("#26253d", p("M0-7Q4-3 3 3H-3Q-4-3 0-7ZM-3 1-6 6-2 4ZM3 1 6 6 2 4Z", WHITE), "Space"),
  disc("#8a4fb0", p("M1.500-7-5 1.500H-.5L-2 7 5-1.500H.5Z", WHITE), "Power"),
  disc("#51606f", ring(0, 0, 2, WHITE, 1.8) + oval(0, 0, 7, 2.8, "none", 45, 'stroke="#fff" stroke-width="1.200"') + oval(0, 0, 7, 2.8, "none", -45, 'stroke="#fff" stroke-width="1.200"'), "Science"),
  disc("#a86a2c", line("M-6-2.500H6M-7 1H7M-5.500 4.500H5.500", WHITE, 1.8), "Jovian"),
  disc("#2468a0", p("M-6-2Q-3-6 1-4T3 1-2 5Q-3 0-6-2ZM3-6 6-3 5-1Z", WHITE), "Earth"),
  disc("#4c7d28", p("M-5 5C-6-4 0-6 6-6 6 1 3 6-3 4L-5 6.500Z", WHITE) + line("M-4 5 2-2", "#4c7d28", 1.3), "Plant"),
  disc("#4a8a5c", `<rect x="-6" y="-2.600" width="12" height="5.200" rx="2.600" fill="#fff"/>` + line("M-3-3V-6M1-3 2-6M-2 3-3 6M3 3V6", WHITE, 1.3), "Microbe"),
  disc("#3f7a4e", dot(0, 2.4, 3.3, WHITE) + dot(-4.6, -1.2, 1.7, WHITE) + dot(-1.8, -4.4, 1.7, WHITE) + dot(1.8, -4.4, 1.7, WHITE) + dot(4.6, -1.2, 1.7, WHITE), "Animal"),
  disc("#6d7684", p("M-6 5.500V-2H-2.500V-6H2.500V0H6V5.500Z", WHITE), "City"),
];
export const EVENT = disc(RED, p("M-6-3H1V-6L7 0 1 6V3H-6Z", WHITE), "Event");
export const SIGN = {
  card: svg(BARE.card, "cards"),
  star: svg(p("M0-9 2.700-3 9-2.500 4.200 1.800 5.600 8.500 0 5-5.600 8.500-4.200 1.800-9-2.500-2.700-3Z", GOLD, `stroke="${INK}" stroke-width="1.300" stroke-linejoin="round"`), "points"),
  flag: svg(dot(0, 0, 8.4, RUST, EDGE) + oval(-2, -2.500, 4, 1.6, SAND, -12) + oval(2, 3, 4, 1.5, DARK, 8), "terraform rating"),
};
