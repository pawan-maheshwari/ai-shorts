/* =====================================================================
   AIShorts · Today's Cartoon — the drawing kit (used by tools/cartoon.mjs)
   ---------------------------------------------------------------------
   Draws an original one-panel newspaper gag cartoon as SVG, in code:
   hand-inked lines (two jittered passes, seeded so a day always redraws
   the same), cross-hatched shading, a soft colour wash, a lettered
   speech bubble, a masthead and a caption. Cast: Ada the analyst,
   Bolt the robot and the Boss. Five scenes: office, lab, boardroom,
   hearing, datacenter.
--------------------------------------------------------------------- */

/* ---------- seeded randomness ---------- */
let seed = 1;
const rnd = () => { seed |= 0; seed = (seed + 0x6D2B79F5) | 0; let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
  t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
const J = a => (rnd() - 0.5) * 2 * a;
const f1 = n => Math.round(n * 10) / 10;

export const INK = '#1d1a16';
const C = {
  wall: '#efe3c8', wall2: '#e3d3b2', floor: '#c9ab7c', wood: '#a7784c', woodDark: '#7d5534',
  skin: '#f2cfa6', skin2: '#e9b98c', hair: '#3a2519', cardigan: '#d79b3c', blouse: '#fbf6ea', trousers: '#4d5a66',
  robot: '#b9c9d8', robot2: '#8fa3b8', screen: '#20343a', glow: '#9ff0c4', boss: '#6f7f5c', red: '#a2282f',
  paper: '#fffdf6', glass: '#cfe6e4', night: '#2c3a4f', amber: '#e9b949', steel: '#5d6670', steel2: '#3e454d',
};

/* ---------- geometry → hand-inked paths ---------- */
function smooth(pts, closed) {
  const p = closed ? [pts[pts.length - 1], ...pts, pts[0], pts[1]] : [pts[0], ...pts, pts[pts.length - 1]];
  let d = `M${f1(p[1][0])} ${f1(p[1][1])}`;
  for (let i = 1; i < p.length - 2; i++) {
    const [p0, a, b, p3] = [p[i - 1], p[i], p[i + 1], p[i + 2]];
    d += ` C${f1(a[0] + (b[0] - p0[0]) / 6)} ${f1(a[1] + (b[1] - p0[1]) / 6)} ${f1(b[0] - (p3[0] - a[0]) / 6)} ${f1(b[1] - (p3[1] - a[1]) / 6)} ${f1(b[0])} ${f1(b[1])}`;
  }
  return closed ? d + 'Z' : d;
}
const poly = pts => 'M' + pts.map(p => `${f1(p[0])} ${f1(p[1])}`).join(' L') + 'Z';
const jit = (pts, a) => pts.map(([x, y]) => [x + J(a), y + J(a)]);

/* A shape: optional wash fill (slightly off-register, like a printed comic), then two ink passes. */
function ink(pts, o = {}) {
  const { closed = true, w = 2.6, fill = null, sharp = false, op = 1 } = o;
  const path = sharp ? (p => closed ? poly(p) : 'M' + p.map(q => `${f1(q[0])} ${f1(q[1])}`).join(' L')) : (p => smooth(p, closed));
  let s = '';
  if (fill) s += `<path d="${path(pts.map(([x, y]) => [x + 1.4, y + 1.1]))}" fill="${fill}"/>`;
  s += `<path d="${path(jit(pts, 0.7))}" fill="none" stroke="${INK}" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round"${op < 1 ? ` opacity="${op}"` : ''}/>`;
  if (w > 1.2) s += `<path d="${path(jit(pts, 1.3))}" fill="none" stroke="${INK}" stroke-width="${f1(w * 0.42)}" stroke-linecap="round" opacity=".55"/>`;
  return s;
}
const line = (x1, y1, x2, y2, w = 2.4, bow = 1.5) => {
  const mx = (x1 + x2) / 2, my = (y1 + y2) / 2, dx = x2 - x1, dy = y2 - y1, L = Math.hypot(dx, dy) || 1;
  const b = J(bow);
  return ink([[x1, y1], [mx - dy / L * b, my + dx / L * b], [x2, y2]], { closed: false, w });
};
const ell = (cx, cy, rx, ry, n = 16, rot = 0) => Array.from({ length: n }, (_, i) => {
  const t = i / n * Math.PI * 2, x = Math.cos(t) * rx, y = Math.sin(t) * ry, c = Math.cos(rot), s = Math.sin(rot);
  return [cx + x * c - y * s, cy + x * s + y * c];
});
const rect = (x, y, w, h) => [[x, y], [x + w, y], [x + w, y + h], [x, y + h]];
const rrect = (x, y, w, h, r) => [[x + r, y], [x + w - r, y], [x + w, y + r], [x + w, y + h - r], [x + w - r, y + h], [x + r, y + h], [x, y + h - r], [x, y + r]];

/* Cross-hatching clipped to a region (the region is a closed point list). */
let clipN = 0;
function hatch(pts, { angle = 40, gap = 6, w = 1, op = 0.55, cross = false, sharp = true } = {}) {
  const id = `h${++clipN}`;
  const xs = pts.map(p => p[0]), ys = pts.map(p => p[1]);
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2, R = Math.hypot(x1 - x0, y1 - y0) / 2 + 4;
  const lines = a => { let s = ''; const r = a * Math.PI / 180, c = Math.cos(r), sn = Math.sin(r);
    for (let t = -R; t <= R; t += gap + J(gap * 0.25)) {
      const ax = cx - sn * t - c * R, ay = cy + c * t - sn * R, bx = cx - sn * t + c * R, by = cy + c * t + sn * R;
      s += `M${f1(ax + J(1))} ${f1(ay + J(1))} L${f1(bx + J(1))} ${f1(by + J(1))} `;
    } return s; };
  const d = sharp ? poly(pts) : smooth(pts, true);
  return `<clipPath id="${id}"><path d="${d}"/></clipPath><path clip-path="url(#${id})" d="${lines(angle)}${cross ? lines(angle + 80) : ''}" stroke="${INK}" stroke-width="${w}" opacity="${op}" fill="none"/>`;
}

const g = (inner, x = 0, y = 0, s = 1, flip = false) => `<g transform="translate(${f1(x)} ${f1(y)}) scale(${flip ? -s : s} ${s})">${inner}</g>`;
const shadow = (cx, cy, rx) => hatch(ell(cx, cy, rx, rx * 0.16, 14), { angle: 15, gap: 4, op: 0.5, sharp: false });

/* ---------- the cast (drawn around the feet at 0,0, facing right) ---------- */
/* mood: deadpan | smug | worried | wide | talk ; pose: point | mug | hips | shrug */
function face(mood, talking, eyeY, scale = 1) {
  let s = '';
  const e = (x) => {
    if (mood === 'smug') return ink([[x - 6, eyeY + 1], [x, eyeY - 3], [x + 6, eyeY + 1]], { closed: false, w: 2.2 });
    if (mood === 'deadpan') return `<circle cx="${x + 1}" cy="${eyeY + 1.5}" r="2.6" fill="${INK}"/>` + ink([[x - 7, eyeY - 1], [x + 7, eyeY - 1]], { closed: false, w: 2.4 });
    const r = mood === 'wide' ? 3.4 : 2.6;
    return `<circle cx="${x + 1}" cy="${eyeY}" r="${r}" fill="${INK}"/><circle cx="${x + 2}" cy="${eyeY - 1}" r=".9" fill="#fff"/>`;
  };
  s += e(-8) + e(12);
  return s;
}

function ada({ mood = 'deadpan', talking = false, pose = 'hips' } = {}) {
  let s = shadow(0, 0, 46);
  // legs + shoes
  s += ink([[-22, -122], [-4, -122], [-6, -8], [-20, -8]], { fill: C.trousers, sharp: true });
  s += ink([[2, -122], [22, -122], [18, -8], [4, -8]], { fill: C.trousers, sharp: true });
  s += hatch([[2, -122], [22, -122], [18, -8], [4, -8]], { gap: 4.5, op: 0.45 });
  s += ink(ell(-16, -5, 15, 6, 12), { fill: INK, w: 1.6 }) + ink(ell(14, -5, 15, 6, 12), { fill: INK, w: 1.6 });
  // back arm (left side of body)
  const backArm = pose === 'shrug'
    ? [[-30, -196], [-46, -160], [-62, -150], [-58, -142], [-40, -150], [-24, -178]]
    : [[-30, -196], [-40, -150], [-36, -112], [-26, -114], [-26, -150], [-20, -180]];
  s += ink(backArm, { fill: C.cardigan });
  s += pose === 'shrug' ? ink(ell(-64, -146, 7, 6, 10), { fill: C.skin }) : ink(ell(-31, -108, 7, 7, 10), { fill: C.skin });
  // torso: cardigan over blouse
  const torso = [[-32, -200], [34, -200], [30, -150], [28, -116], [-28, -116], [-30, -150]];
  s += ink(torso, { fill: C.cardigan, sharp: true });
  s += ink([[-10, -200], [10, -200], [6, -130], [-6, -130]], { fill: C.blouse, w: 1.6, sharp: true });
  s += hatch([[14, -200], [34, -200], [28, -116], [12, -116]], { gap: 5, op: 0.45 });
  s += line(-10, -200, -4, -150, 1.4) + `<rect x="-6" y="-152" width="14" height="18" rx="2" fill="#fff"/>` + ink(rect(-6, -152, 14, 18), { w: 1.4, sharp: true });
  s += [-182, -168, -154].map(y => `<circle cx="-16" cy="${y}" r="1.8" fill="${INK}"/>`).join('');
  // front arm
  if (pose === 'point') {
    s += ink([[26, -196], [44, -214], [58, -246], [66, -244], [54, -206], [34, -180]], { fill: C.cardigan });
    s += ink(ell(62, -252, 7, 8, 10), { fill: C.skin }) + line(63, -258, 66, -276, 3);
  } else if (pose === 'mug') {
    s += ink([[26, -196], [38, -158], [30, -136], [20, -140], [26, -160], [18, -184]], { fill: C.cardigan });
    s += ink(rrect(14, -160, 22, 26, 3), { fill: '#fff', sharp: true, w: 2 }) + ink([[36, -154], [44, -150], [36, -142]], { closed: false, w: 2 });
    s += `<path d="M20 -166 q4 -8 0 -14 M28 -166 q4 -8 0 -14" stroke="${INK}" stroke-width="1.3" fill="none" opacity=".6"/>`;
  } else if (pose === 'shrug') {
    s += ink([[26, -196], [44, -162], [62, -150], [58, -142], [38, -150], [20, -178]], { fill: C.cardigan });
    s += ink(ell(64, -146, 7, 6, 10), { fill: C.skin });
  } else {
    s += ink([[26, -196], [40, -160], [28, -130], [20, -136], [28, -160], [18, -184]], { fill: C.cardigan });
  }
  // neck + head
  s += ink([[-7, -212], [7, -212], [8, -198], [-8, -198]], { fill: C.skin2, w: 1.8, sharp: true });
  s += ink(ell(2, -246, 30, 34, 18), { fill: C.skin });
  s += ink(ell(-27, -244, 6, 9, 10), { fill: C.skin, w: 1.8 });
  // hair: cap, fringe and a big bun
  s += ink([[-30, -250], [-28, -272], [-10, -284], [14, -284], [30, -270], [33, -252], [22, -262], [4, -266], [-14, -260]], { fill: C.hair });
  s += ink(ell(-6, -292, 16, 13, 14), { fill: C.hair }) + hatch(ell(-6, -292, 16, 13, 14), { gap: 3.5, op: 0.5, sharp: false });
  // glasses
  s += ink(ell(-6, -244, 10, 9, 12), { w: 2 }) + ink(ell(18, -244, 10, 9, 12), { w: 2 }) + line(4, -246, 8, -246, 1.8, 0);
  s += `<path d="M-11 -249 l4 -3 M13 -249 l4 -3" stroke="#fff" stroke-width="2"/>`;
  s += face(mood, talking, -243);
  // brows
  const by = mood === 'worried' ? [[-14, -258], [-1, -262]] : mood === 'smug' ? [[-14, -259], [-1, -257]] : [[-14, -258], [-1, -258]];
  s += ink(by, { closed: false, w: 2.4 }) + ink(mood === 'worried' ? [[11, -262], [24, -258]] : [[11, -258], [24, -258]], { closed: false, w: 2.4 });
  // nose, cheek wash, mouth
  s += ink([[7, -238], [11, -228], [6, -226]], { closed: false, w: 2 });
  s += `<ellipse cx="22" cy="-228" rx="6" ry="3.5" fill="#e79a86" opacity=".5"/>`;
  if (talking) s += ink([[-2, -219], [12, -219], [9, -211], [1, -211]], { fill: '#6a2626', w: 2 });
  else if (mood === 'smug') s += ink([[-2, -218], [6, -215], [14, -220]], { closed: false, w: 2.2 });
  else if (mood === 'worried') s += ink([[-1, -214], [6, -218], [13, -214]], { closed: false, w: 2.2 });
  else s += ink([[0, -217], [12, -218]], { closed: false, w: 2.2 });
  return s;
}

function bolt({ mood = 'smug', talking = false, pose = 'point' } = {}) {
  let s = shadow(0, 0, 58);
  // tank treads
  s += ink(rrect(-48, -34, 96, 32, 14), { fill: C.steel2 });
  for (let x = -36; x <= 36; x += 18) s += ink(ell(x, -18, 7, 7, 10), { fill: C.steel, w: 1.6 });
  s += hatch(rrect(-48, -34, 96, 32, 14), { gap: 4, op: 0.35, sharp: false });
  // neck strut + body
  s += ink([[-8, -46], [8, -46], [8, -32], [-8, -32]], { fill: C.robot2, w: 2, sharp: true });
  const body = [[-46, -150], [46, -150], [54, -100], [42, -48], [-42, -48], [-54, -100]];
  s += ink(body, { fill: C.robot });
  s += hatch([[18, -150], [46, -150], [54, -100], [42, -48], [18, -48]], { gap: 5, op: 0.4 });
  s += ink(rrect(-26, -132, 46, 40, 6), { fill: '#e7eef4', w: 2 });
  [[-16, C.red], [-2, C.amber], [12, '#4e9a62']].forEach(([x, c]) => { s += ink(ell(x, -118, 4.5, 4.5, 8), { fill: c, w: 1.4 }); });
  s += line(-18, -102, 14, -102, 1.6) + ink([[30, -78], [36, -70], [32, -62]], { closed: false, w: 1.6 });  // a dent
  [[-40, -142], [40, -142], [-36, -56], [36, -56]].forEach(([x, y]) => { s += `<circle cx="${x}" cy="${y}" r="2" fill="${INK}"/>`; });
  // arms: accordion tubes with claw hands
  const tube = (pts, hand) => { let t = ''; for (const [x, y] of pts) t += ink(ell(x, y, 8, 6, 10), { fill: C.robot2, w: 1.6 });
    const [hx, hy] = hand; t += ink([[hx - 8, hy], [hx - 10, hy - 12], [hx - 2, hy - 6]], { closed: false, w: 3 }) + ink([[hx + 8, hy], [hx + 10, hy - 12], [hx + 2, hy - 6]], { closed: false, w: 3 }); return t; };
  s += tube([[-54, -132], [-62, -118], [-66, -102], [-66, -86]], [-66, -72]);
  if (pose === 'point') s += tube([[54, -134], [66, -148], [76, -164], [82, -180]], [86, -196]);
  else if (pose === 'shrug') s += tube([[54, -132], [68, -138], [80, -148]], [90, -162]);
  else s += tube([[54, -132], [62, -118], [66, -102], [66, -86]], [66, -72]);
  // head: wide box with a screen face
  s += ink([[-6, -168], [6, -168], [6, -150], [-6, -150]], { fill: C.robot2, w: 2, sharp: true });
  s += ink(rrect(-52, -236, 104, 70, 14), { fill: C.robot });
  s += hatch([[24, -236], [52, -236], [52, -166], [24, -166]], { gap: 5, op: 0.35 });
  s += ink(rrect(-40, -226, 80, 50, 8), { fill: C.screen, w: 2.2 });
  s += ink(ell(-56, -202, 6, 12, 10), { fill: C.robot2, w: 1.8 }) + ink(ell(56, -202, 6, 12, 10), { fill: C.robot2, w: 1.8 });
  // screen face, in glowing pixels
  const eye = x => mood === 'smug' ? `<path d="M${x - 9} -200 l9 -8 l9 8" stroke="${C.glow}" stroke-width="4" fill="none" stroke-linecap="round"/>`
    : mood === 'worried' ? `<path d="M${x - 8} -206 l16 4" stroke="${C.glow}" stroke-width="3.5" stroke-linecap="round"/><circle cx="${x}" cy="-196" r="4" fill="${C.glow}"/>`
    : `<circle cx="${x}" cy="-202" r="${mood === 'wide' ? 8 : 6}" fill="none" stroke="${C.glow}" stroke-width="3.5"/><circle cx="${x}" cy="-202" r="2" fill="${C.glow}"/>`;
  s += eye(-17) + eye(17);
  s += talking ? `<path d="M-12 -188 h24 l-4 7 h-16z" fill="${C.glow}"/>` : mood === 'worried' ? `<path d="M-10 -184 q10 -6 20 0" stroke="${C.glow}" stroke-width="3" fill="none"/>` : `<path d="M-12 -187 q12 8 24 0" stroke="${C.glow}" stroke-width="3" fill="none" stroke-linecap="round"/>`;
  s += `<path d="M-34 -222 l10 0" stroke="#fff" stroke-width="2" opacity=".5"/>`;
  // antenna + spark lines
  s += line(0, -236, 2, -262, 2.4) + ink(ell(2, -268, 7, 7, 10), { fill: C.amber, w: 2 });
  if (talking) s += [[-16, -280, -24, -290], [20, -280, 28, -290], [2, -282, 2, -296]].map(([a, b, c, d]) => line(a, b, c, d, 1.8, 0.5)).join('');
  return s;
}

function boss({ mood = 'worried', talking = false } = {}) {
  /* seated: drawn from the desk line (0,0) upward */
  let s = '';
  s += ink([[-62, 0], [-58, -60], [-30, -86], [30, -86], [58, -60], [62, 0]], { fill: C.boss });
  s += hatch([[20, -86], [58, -60], [62, 0], [20, 0]], { gap: 5, op: 0.4 });
  s += ink([[-14, -86], [0, -60], [14, -86]], { fill: C.blouse, w: 1.8, sharp: true });
  s += ink([[-5, -78], [5, -78], [8, -40], [0, -30], [-8, -40]], { fill: C.red, w: 1.8, sharp: true });
  s += ink([[-8, -96], [8, -96], [10, -84], [-10, -84]], { fill: C.skin2, w: 1.8, sharp: true });
  s += ink(ell(0, -132, 40, 38, 18), { fill: C.skin });
  s += ink(ell(-40, -130, 7, 10, 10), { fill: C.skin, w: 1.8 }) + ink(ell(40, -130, 7, 10, 10), { fill: C.skin, w: 1.8 });
  s += ink([[-36, -140], [-40, -126], [-34, -116]], { closed: false, w: 3.4 }) + ink([[36, -140], [40, -126], [34, -116]], { closed: false, w: 3.4 });
  s += [-10, 0, 10].map(x => ink([[x - 14, -164], [x, -172], [x + 16, -166]], { closed: false, w: 1.6 })).join('');   // comb-over
  s += face(mood === 'worried' ? 'wide' : mood, talking, -136);
  s += ink(mood === 'worried' ? [[-16, -152], [-4, -148]] : [[-16, -150], [-4, -150]], { closed: false, w: 3 }) + ink(mood === 'worried' ? [[8, -148], [20, -152]] : [[8, -150], [20, -150]], { closed: false, w: 3 });
  s += ink([[0, -130], [6, -120], [0, -118]], { closed: false, w: 2 });
  s += ink([[-18, -110], [-6, -116], [2, -112], [10, -116], [22, -110], [10, -106], [2, -108], [-8, -106]], { fill: '#8b8173', w: 2 });
  s += talking ? ink(ell(2, -98, 8, 5, 10), { fill: '#6a2626', w: 2 }) : ink([[-6, -98], [10, -99]], { closed: false, w: 2.2 });
  if (mood === 'worried') s += `<path d="M44 -154 q-6 10 0 14 q6 -4 0 -14z" fill="#bfe3f2" stroke="${INK}" stroke-width="1.4"/>`;
  return s;
}

/* ---------- rooms ---------- */
const PX = 24, PY = 64, PW = 672, PH = 496, HZ = 420;   // panel box and the wall/floor line
function room({ wall = C.wall, floor = C.floor, boards = true } = {}) {
  let s = `<rect x="${PX}" y="${PY}" width="${PW}" height="${PH}" fill="${wall}"/>`;
  for (let x = PX + 28; x < PX + PW; x += 56) s += `<rect x="${x}" y="${PY}" width="18" height="${HZ - PY}" fill="${C.wall2}" opacity=".55"/>`;
  s += `<rect x="${PX}" y="${HZ}" width="${PW}" height="${PY + PH - HZ}" fill="${floor}"/>`;
  s += ink([[PX, HZ], [PX + PW, HZ]], { closed: false, w: 2.6 }) + ink([[PX, HZ - 14], [PX + PW, HZ - 14]], { closed: false, w: 1.4 });
  if (boards) { const vx = PX + PW / 2; for (let i = -6; i <= 6; i++) s += line(vx + i * 30, HZ, vx + i * 150, PY + PH, 1.1, 1); }
  s += hatch([[PX, HZ], [PX + PW, HZ], [PX + PW, PY + PH], [PX, PY + PH]], { angle: 8, gap: 9, op: 0.25 });
  return s;
}
/* ink-dark vignette: dense cross-hatching around the edges, lighter toward the middle (even-odd clip, no masks) */
function vignette() {
  const ring = (rx, ry, id) => { const cx = PX + PW / 2, cy = PY + PH * 0.55, hole = ell(cx, cy, rx, ry, 40).reverse();
    return `<clipPath id="${id}"><path d="M${PX} ${PY} H${PX + PW} V${PY + PH} H${PX} Z ${smooth(hole, true)}"/></clipPath>`; };
  const lines = (a, gap, w, op) => { let d = ''; const r = a * Math.PI / 180, c = Math.cos(r), sn = Math.sin(r), cx = PX + PW / 2, cy = PY + PH / 2, R = 460;
    for (let t = -R; t <= R; t += gap + J(gap * 0.3)) d += `M${f1(cx - sn * t - c * R)} ${f1(cy + c * t - sn * R)} L${f1(cx - sn * t + c * R + J(2))} ${f1(cy + c * t + sn * R + J(2))} `;
    return `<path d="${d}" stroke="${INK}" stroke-width="${w}" opacity="${op}" fill="none"/>`; };
  return ring(PW * 0.62, PH * 0.62, 'vg1') + ring(PW * 0.55, PH * 0.56, 'vg2') + ring(PW * 0.48, PH * 0.5, 'vg3') +
    `<g clip-path="url(#vg3)">${lines(38, 7, 1, 0.35)}</g><g clip-path="url(#vg2)">${lines(-48, 5, 1.1, 0.5)}</g><g clip-path="url(#vg1)">${lines(70, 3.2, 1.2, 0.75)}${lines(12, 4, 1, 0.6)}</g>`;
}
function windowCity(x, y, w, h, night = true) {
  let s = ink(rect(x - 8, y - 8, w + 16, h + 16), { fill: C.wood, sharp: true }) + ink(rect(x, y, w, h), { fill: night ? C.night : '#bcd9e6', sharp: true });
  let bx = x + 4;
  while (bx < x + w - 10) { const bw = 18 + rnd() * 24, bh = 30 + rnd() * (h * 0.6); s += `<rect x="${f1(bx)}" y="${f1(y + h - bh)}" width="${f1(Math.min(bw, x + w - bx - 2))}" height="${f1(bh)}" fill="${night ? '#1a2333' : '#8fa9b8'}"/>`;
    for (let k = 0; k < 5; k++) if (night && rnd() > 0.4) s += `<rect x="${f1(bx + 3 + rnd() * (bw - 8))}" y="${f1(y + h - bh + 6 + rnd() * (bh - 12))}" width="3" height="4" fill="${C.amber}"/>`;
    bx += bw + 3; }
  if (night) for (let k = 0; k < 6; k++) s += `<circle cx="${f1(x + 8 + rnd() * (w - 16))}" cy="${f1(y + 6 + rnd() * h * 0.3)}" r="1.2" fill="#fff"/>`;
  s += line(x + w / 2, y, x + w / 2, y + h, 2.4) + line(x, y + h / 2, x + w, y + h / 2, 2.4);
  return s;
}
function plant(x, y) {
  let s = ink([[x - 18, y - 34], [x + 18, y - 34], [x + 13, y], [x - 13, y]], { fill: '#b5643c', sharp: true }) + hatch([[x + 4, y - 34], [x + 18, y - 34], [x + 13, y], [x + 4, y]], { gap: 4 });
  for (const a of [-60, -30, -5, 20, 50]) { const r = a * Math.PI / 180, ex = x + Math.sin(r) * 46, ey = y - 34 - Math.cos(r) * 46 + 16;
    s += ink([[x, y - 34], [ex - 8, ey + 8], [ex, ey], [ex + 8, ey + 10], [x + 2, y - 34]], { fill: '#6f9a58', w: 1.8 }); }
  return s;
}
function sign(x, y, w, h, text, size = 18, tilt = 0, fill = '#fff') {
  return `<g transform="rotate(${tilt} ${x + w / 2} ${y + h / 2})">${ink(rect(x, y, w, h), { fill, sharp: true, w: 2 })}<text x="${x + w / 2}" y="${y + h / 2 + size * 0.35}" class="lt" font-size="${size}" text-anchor="middle" fill="${INK}">${text}</text></g>`;
}
function desk(x, y, w) {
  let s = ink(rect(x, y, w, 18), { fill: C.wood, sharp: true });
  s += ink([[x + 10, y + 18], [x + 64, y + 18], [x + 64, y + 118], [x + 10, y + 118]], { fill: C.woodDark, sharp: true });
  s += hatch([[x + 10, y + 18], [x + 64, y + 18], [x + 64, y + 118], [x + 10, y + 118]], { gap: 4.5, op: 0.5, cross: true });
  s += line(x + 22, y + 52, x + 52, y + 52, 2) + line(x + 22, y + 86, x + 52, y + 86, 2);
  s += ink([[x + w - 18, y + 18], [x + w - 8, y + 18], [x + w - 8, y + 118], [x + w - 18, y + 118]], { fill: C.woodDark, sharp: true });
  return s;
}
function laptop(x, y, glow = true) {
  let s = ink([[x, y], [x + 84, y], [x + 92, y + 8], [x - 8, y + 8]], { fill: C.steel, sharp: true, w: 2 });
  s += ink([[x + 6, y], [x + 14, y - 56], [x + 84, y - 56], [x + 78, y]], { fill: C.steel2, sharp: true, w: 2 });
  if (glow) s += `<path d="M${x + 4} ${y - 40} L${x - 70} ${y + 40} L${x + 10} ${y + 40}Z" fill="#dff7ff" opacity=".18"/>`;
  return s;
}
function bubbleTail(bx, by, tx, ty) {
  const mx = (bx + tx) / 2 + 14, my = (by + ty) / 2;
  return [[bx - 16, by - 4], [mx, my], [tx, ty], [mx + 8, my - 4], [bx + 16, by - 4]];
}

/* ---------- scenes: return {art, head:[x,y] for 'left' and 'right'} ---------- */
function sceneOffice(speaker) {
  let s = room() + windowCity(296, 206, 112, 120, true);
  s += sign(566, 214, 112, 64, 'DISRUPT', 24, -4, '#f6e7a6') + `<text x="622" y="270" class="lt" font-size="12" text-anchor="middle" fill="${INK}" transform="rotate(-4 622 246)">(RESPONSIBLY)</text>`;
  s += ink(rect(40, 262, 64, 158), { fill: '#9aa3a5', sharp: true }) + hatch(rect(40, 262, 64, 158), { gap: 5 }) + line(50, 314, 94, 314, 2) + line(50, 366, 94, 366, 2);
  s += vignette();
  s += g(boss({ mood: speaker === 'right' ? 'smug' : 'worried', talking: speaker === 'right' }), 486, 356);
  s += desk(350, 352, 270) + laptop(372, 352) + ink(rrect(560, 324, 26, 28, 4), { fill: '#fff', sharp: true, w: 2 }) + plant(612, 352);
  s += ink([[372, 354], [440, 354]], { closed: false, w: 1 });
  s += g(ada({ mood: speaker === 'left' ? 'deadpan' : 'smug', talking: speaker === 'left', pose: speaker === 'left' ? 'point' : 'mug' }), 210, 520, 0.9);
  return { art: s, head: { left: [217, 250], right: [486, 184] } };
}
function sceneLab(speaker) {
  let s = room({ wall: '#e6e8dc', floor: '#b9b39a' });
  s += ink(rect(440, 226, 226, 150), { fill: '#fbfbf6', sharp: true }) + line(440, 376, 666, 376, 3);
  s += `<text x="458" y="262" class="lt" font-size="21" fill="#2f5d8a">E = MC² + AI</text><text x="458" y="296" class="lt" font-size="19" fill="${C.red}">AGI BY FRIDAY?</text><text x="458" y="330" class="lt" font-size="16" fill="${INK}">STEP 2: ??? STEP 3: PROFIT</text>`;
  s += ink([[632, 284], [648, 300], [628, 312]], { closed: false, w: 2 });
  s += ink(ell(76, 300, 26, 26, 18), { fill: '#fff' }) + line(76, 300, 76, 284, 2.4) + line(76, 300, 88, 306, 2.4);
  s += vignette();
  s += ink(rect(400, 392, 250, 14), { fill: C.wood, sharp: true }) + line(414, 406, 414, 520, 3) + line(636, 406, 636, 520, 3);
  s += ink([[440, 392], [440, 352], [430, 340], [458, 340], [448, 352], [448, 392]], { fill: C.glass, w: 2 });
  s += [0, 1, 2].map(i => ink(ell(444 + J(4), 330 - i * 14, 4 + i, 4 + i, 8), { w: 1.4 })).join('');
  s += ink(ell(560, 374, 26, 18, 12), { fill: '#f0b9a0', w: 2 }) + `<path d="M548 362 q12 -14 24 0" stroke="${INK}" stroke-width="1.4" fill="none"/>`;
  s += g(ada({ mood: speaker === 'left' ? 'deadpan' : 'worried', talking: speaker === 'left', pose: speaker === 'left' ? 'point' : 'mug' }), 170, 522, 0.9);
  s += g(bolt({ mood: speaker === 'right' ? 'smug' : 'wide', talking: speaker === 'right', pose: speaker === 'right' ? 'point' : 'rest' }), 340, 524, 0.9, true);
  return { art: s, head: { left: [177, 252], right: [340, 308] } };
}
function sceneBoardroom(speaker) {
  let s = room({ wall: '#e9dcc2' }) + windowCity(430, 100, 220, 140, false);
  s += vignette();
  // easel with a chart whose line escapes the frame
  s += line(96, 520, 140, 300, 3) + line(184, 520, 140, 300, 3) + line(140, 300, 142, 520, 2.4);
  s += ink(rect(56, 214, 170, 120), { fill: '#fff', sharp: true });
  s += ink([[68, 318], [100, 306], [122, 312], [150, 282], [182, 262], [206, 230], [222, 190]], { closed: false, w: 4 }).replace(/stroke="#1d1a16"/, 'stroke="#2f7a46"');
  s += ink([[212, 192], [224, 182], [228, 198]], { closed: false, w: 3 }) + `<text x="70" y="238" class="lt" font-size="15" fill="${INK}">"AI" MENTIONS</text>`;
  // long table in perspective with chairs
  s += ink([[330, 400], [690, 384], [700, 430], [320, 452]], { fill: C.woodDark, sharp: true }) + hatch([[330, 400], [690, 384], [700, 430], [320, 452]], { gap: 5, op: 0.4 });
  s += ink([[328, 452], [700, 430], [700, 442], [328, 466]], { fill: C.wood, sharp: true });
  s += g(boss({ mood: speaker === 'right' ? 'smug' : 'worried', talking: speaker === 'right' }), 560, 404, 0.95);
  s += ink(rrect(440, 376, 40, 18, 3), { fill: '#fff', w: 1.6 }) + ink(rrect(610, 370, 22, 20, 3), { fill: '#fff', w: 1.6 });
  s += g(ada({ mood: speaker === 'left' ? 'smug' : 'worried', talking: speaker === 'left', pose: speaker === 'left' ? 'point' : 'shrug' }), 300, 526, 0.9);
  return { art: s, head: { left: [307, 256], right: [560, 241] } };
}
function sceneHearing(speaker) {
  let s = room({ wall: '#e8dfc9', floor: '#a88a64' });
  s += ink(ell(330, 300, 44, 44, 20), { fill: '#e7d6a6' }) + ink(ell(330, 300, 32, 32, 18), { w: 1.6 });
  s += `<path d="M330 278 l7 15 l16 1 l-12 10 l4 16 l-15 -9 l-15 9 l4 -16 l-12 -10 l16 -1z" fill="${C.amber}" stroke="${INK}" stroke-width="2"/>`;
  for (const x of [60, 610]) { s += line(x, 420, x, 226, 3) + ink([[x, 230], [x + 56, 238], [x + 52, 284], [x, 276]], { fill: x < 300 ? '#3f5f8a' : C.red, w: 2 }); }
  s += vignette();
  // lectern (left) and witness table (right) with a tall stack of papers
  s += g(ada({ mood: speaker === 'left' ? 'deadpan' : 'worried', talking: speaker === 'left', pose: speaker === 'left' ? 'point' : 'hips' }), 170, 526, 0.9);
  s += ink([[108, 526], [120, 400], [222, 400], [234, 526]], { fill: C.woodDark, sharp: true }) + hatch([[108, 526], [120, 400], [222, 400], [234, 526]], { gap: 5, op: 0.45 });
  s += line(216, 400, 236, 372, 2.2) + ink(ell(238, 366, 6, 9, 10), { fill: INK, w: 1.6 });
  s += g(bolt({ mood: speaker === 'right' ? 'smug' : 'worried', talking: speaker === 'right', pose: speaker === 'right' ? 'point' : 'rest' }), 500, 470, 0.85, true);
  s += ink(rect(390, 430, 290, 16), { fill: C.wood, sharp: true }) + ink([[400, 446], [670, 446], [670, 526], [400, 526]], { fill: C.woodDark, sharp: true }) + hatch([[400, 446], [670, 446], [670, 526], [400, 526]], { gap: 5, op: 0.45, cross: true });
  for (let i = 0; i < 9; i++) s += ink(rect(590 + J(3), 418 - i * 10, 64, 10), { fill: '#fff', sharp: true, w: 1.4 });
  s += `<text x="622" y="324" class="lt" font-size="13" text-anchor="middle" fill="${INK}">T&amp;Cs, VOL. 1</text>`;
  s += line(450, 430, 438, 396, 2) + ink(ell(436, 390, 5, 8, 10), { fill: INK, w: 1.4 });
  s += sign(408, 452, 120, 30, 'WITNESS', 16, 0, '#fff');
  return { art: s, head: { left: [177, 256], right: [500, 266] } };
}
function sceneDatacenter(speaker) {
  let s = room({ wall: '#d9dfe2', floor: '#8f979c', boards: false });
  const rack = (x, y, w, h) => { let r = ink(rect(x, y, w, h), { fill: C.steel2, sharp: true }) + hatch(rect(x, y, w, h), { gap: 4, op: 0.5 });
    for (let yy = y + 10; yy < y + h - 14; yy += 22) { r += ink(rect(x + 8, yy, w - 16, 14), { fill: C.steel, sharp: true, w: 1.3 });
      r += `<circle cx="${x + w - 18}" cy="${yy + 7}" r="2.6" fill="${rnd() > 0.5 ? '#7fe08f' : C.amber}"/><circle cx="${x + w - 28}" cy="${yy + 7}" r="2.2" fill="${rnd() > 0.7 ? C.red : '#7fe08f'}"/>`; }
    return r; };
  s += rack(40, 130, 110, 290) + rack(560, 130, 120, 290) + rack(170, 170, 80, 250);
  s += sign(548, 238, 142, 44, 'DO NOT UNPLUG', 17, 3, '#f6e7a6');
  s += vignette();
  for (let i = 0; i < 4; i++) s += ink([[60 + i * 40, 460], [200 + i * 30, 500 + J(10)], [330 + i * 20, 470], [470 + i * 25, 510 + J(10)], [600 + i * 10, 470]], { closed: false, w: 3 }).replace(/stroke="#1d1a16" stroke-width="3"/, `stroke="${['#2f5d8a', C.red, C.amber, '#4e9a62'][i]}" stroke-width="4"`);
  s += `<path d="M590 140 q8 -10 0 -20 q-8 -10 0 -20 M612 140 q8 -10 0 -20 q-8 -10 0 -20" stroke="${C.red}" stroke-width="2" fill="none" opacity=".7"/>`;
  s += g(ada({ mood: speaker === 'left' ? 'deadpan' : 'worried', talking: speaker === 'left', pose: speaker === 'left' ? 'point' : 'mug' }), 260, 526, 0.9);
  s += g(bolt({ mood: speaker === 'right' ? 'smug' : 'worried', talking: speaker === 'right', pose: speaker === 'right' ? 'point' : 'shrug' }), 450, 528, 0.9, true);
  return { art: s, head: { left: [267, 256], right: [450, 312] } };
}
const SCENE_FN = { office: sceneOffice, lab: sceneLab, boardroom: sceneBoardroom, hearing: sceneHearing, datacenter: sceneDatacenter };

const escX = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
function wrap(text, max) {
  const out = []; let cur = '';
  for (const w of String(text).split(/\s+/)) { if ((cur + ' ' + w).trim().length > max && cur) { out.push(cur); cur = w; } else cur = (cur + ' ' + w).trim(); }
  if (cur) out.push(cur); return out;
}

/* ---------- the whole cartoon ---------- */
export function drawCartoon({ scene, speaker, line: said, date, dateLabel, headline, alt, title, fontCSS = '', seedFrom = 'x' }) {
  seed = [...(seedFrom + date)].reduce((h, c) => (Math.imul(h ^ c.charCodeAt(0), 16777619)) | 0, 2166136261); clipN = 0;
  const { art, head } = SCENE_FN[scene](speaker);
  // speech bubble, lettered
  let size = 25, max = 32, lines = wrap(said.toUpperCase(), max);
  if (lines.length > 3) { size = 21.5; max = 38; lines = wrap(said.toUpperCase(), max); }
  const lh = size * 1.1, bw = Math.min(580, Math.max(...lines.map(l => l.length)) * size * 0.52 + 70), bh = lines.length * lh + 36;
  const [hx, hy] = head[speaker];
  const bx = Math.min(Math.max(hx - bw / 2 + (speaker === 'left' ? 90 : -90), PX + 16), PX + PW - 16 - bw), by = PY + 16;
  const bubble = (() => { const n = 22, cx = bx + bw / 2, cy = by + bh / 2, pts = [];
    for (let i = 0; i < n; i++) { const t = i / n * Math.PI * 2, c = Math.cos(t), s = Math.sin(t);
      const k = Math.pow(Math.abs(c), 0.32) * Math.sign(c), m = Math.pow(Math.abs(s), 0.32) * Math.sign(s); pts.push([cx + k * bw / 2, cy + m * bh / 2]); }
    return pts; })();
  const tailBase = [Math.min(Math.max(hx + (speaker === 'left' ? 40 : -40), bx + 40), bx + bw - 40), by + bh];
  const tail = bubbleTail(tailBase[0], tailBase[1], hx, Math.max(hy - 10, tailBase[1] + 24));
  const text = lines.map((l, i) => `<tspan x="${f1(bx + bw / 2)}" y="${f1(by + 22 + size * 0.75 + i * lh)}">${escX(l)}</tspan>`).join('');
  const capLines = wrap(`“${headline}”`, 74).slice(0, 2);
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 720 660" width="720" height="660" role="img" aria-labelledby="t d">
<title id="t">${escX(title)}</title>
<desc id="d">${escX(alt)}</desc>
<style>${fontCSS}.lt{font-family:'Patrick Hand SC','Patrick Hand','Comic Neue','Comic Sans MS','Chalkboard SE',cursive;}.mh{font-family:Georgia,'Times New Roman',serif;}</style>
<defs>
  <filter id="paper" x="0" y="0" width="100%" height="100%"><feTurbulence type="fractalNoise" baseFrequency=".9" numOctaves="2" seed="4" result="n"/><feColorMatrix in="n" type="matrix" values="0 0 0 0 .45  0 0 0 0 .38  0 0 0 0 .28  0 0 0 .09 0"/></filter>
  <filter id="wash" x="-2%" y="-2%" width="104%" height="104%"><feTurbulence type="fractalNoise" baseFrequency=".035" numOctaves="2" seed="${Math.abs(seed) % 90}" result="n"/><feDisplacementMap in="SourceGraphic" in2="n" scale="1.8"/></filter>
</defs>
<rect width="720" height="660" fill="${C.paper}"/>
<rect x="0" y="0" width="720" height="50" fill="${INK}"/>
<text x="24" y="33" class="mh" font-size="22" font-weight="700" textLength="196" lengthAdjust="spacingAndGlyphs" fill="#fffdf6">AISHORTS TOON</text>
<rect x="236" y="17" width="5" height="18" fill="${C.red}"/>
<text x="252" y="32" class="mh" font-size="13" font-style="italic" textLength="138" lengthAdjust="spacingAndGlyphs" fill="#e9dfc9">on today’s top story</text>
<text x="696" y="32" class="mh" font-size="13" letter-spacing="1.5" text-anchor="end" fill="#e9dfc9">${escX(dateLabel.toUpperCase())}</text>
<clipPath id="panel"><rect x="${PX}" y="${PY}" width="${PW}" height="${PH}"/></clipPath>
<g clip-path="url(#panel)" filter="url(#wash)">
${art}
${ink(tail, { fill: '#fff', w: 2.6 })}
${ink(bubble, { fill: '#fff', w: 2.8 })}
<path d="M${f1(tail[0][0] + 3)} ${f1(tail[0][1] - 1)} L${f1(tail[4][0] - 3)} ${f1(tail[4][1] - 1)}" stroke="#fff" stroke-width="6"/>
</g>
<text class="lt" font-size="${size}" fill="${INK}" text-anchor="middle" letter-spacing=".5">${text}</text>
${ink(rect(PX, PY, PW, PH), { sharp: true, w: 4 })}
<rect width="720" height="660" fill="#fff" fill-opacity="0" filter="url(#paper)" pointer-events="none"/>
${capLines.map((l, i) => `<text x="360" y="${590 + i * 22}" class="mh" font-size="17" font-style="italic" text-anchor="middle" fill="#3a352d">${escX(l)}</text>`).join('')}
<text x="24" y="646" class="mh" font-size="11" letter-spacing="1" fill="#6b6457">AN ORIGINAL AISHORTS CARTOON</text>
<text x="696" y="646" class="mh" font-size="11" letter-spacing="1" text-anchor="end" fill="#6b6457">AISHORTS.BIZ</text>
</svg>
`;
}
