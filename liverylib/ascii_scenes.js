// Animations that are characters from the start: each scene writes a grid of (glyph, color,
// brightness) and ascii.js draws it with the same glyphs, glow and scanlines as a picture.
// No video, no image: a scene is a page of code and costs a few milliseconds per frame.
//
// A scene: new Scene(cols, rows, aspect) with grid and step(dt, t). aspect = a cell's width /
// height, so round things stay round. Colors are palette roles; OWN is what `color=picture` uses
// instead (the scene's natural colors).
"use strict";
(function (root) {

const ACCENT = 0, SECOND = 1, TEXT = 2, DIM = 3, FAINT = 4, HOT = 5, WARM = 6, COOL = 7;

class Grid {
  constructor(cols, rows) { this.cols = cols; this.rows = rows; this.buf = new Uint8Array(cols * rows * 4); }
  clear() { this.buf.fill(0); }
  put(x, y, ch, col, b) {
    x = Math.round(x); y = Math.round(y);
    if (x < 0 || y < 0 || x >= this.cols || y >= this.rows) return;
    const i = (y * this.cols + x) * 4, g = typeof ch === "number" ? ch : ch.charCodeAt(0) - 32;
    this.buf[i] = g; this.buf[i + 1] = b <= 0 ? 0 : b >= 1 ? 255 : b * 255; this.buf[i + 2] = col; this.buf[i + 3] = 0;
  }
  // a sprite: rows of text, spaces are holes ("_" in mask "." keeps a cell blank but opaque)
  text(x, y, s, col, b, solid = false) { for (let i = 0; i < s.length; i++) if (solid || s[i] !== " ") this.put(x + i, y, s[i], col, b); }
  empty(x, y) { x = Math.round(x); y = Math.round(y); return x >= 0 && y >= 0 && x < this.cols && y < this.rows && !this.buf[(y * this.cols + x) * 4]; }
}

const TAU = Math.PI * 2;
const fract = x => x - Math.floor(x);
const clamp = (x, a = 0, b = 1) => x < a ? a : x > b ? b : x;
const hash = (x, y = 0) => fract(Math.sin(x * 127.1 + y * 311.7) * 43758.5453);
const pick = (s, r) => s[Math.min(s.length - 1, Math.floor(r * s.length))];
// smooth 1D / 2D noise, 0..1
const ease = t => t * t * (3 - 2 * t);
const noise1 = (x, seed = 0) => { const i = Math.floor(x), f = ease(x - i); return hash(i, seed) * (1 - f) + hash(i + 1, seed) * f; };
const noise2 = (x, y) => { const j = Math.floor(y), f = ease(y - j); return noise1(x, j) * (1 - f) + noise1(x, j + 1) * f; };

// ─── tree: a Christmas tree turning in falling snow ─────────────────────────

class Tree {
  constructor(cols, rows, aspect) {
    this.g = this.grid = new Grid(cols, rows); this.a = aspect;
    this.ground = rows - Math.max(4, Math.round(rows * 0.11));
    this.top = Math.round(rows * 0.13);
    this.trunk = Math.max(2, Math.round(rows * 0.045));
    this.h = this.ground - this.trunk - this.top;             // rows of needles
    this.r = this.h * 0.47 / aspect;                          // half width at the bottom, in columns
    this.cx = Math.round(cols / 2);
    this.tiers = 5;
    this.pile = new Float32Array(cols);                       // snow on the ground, per column
    this.baubles = Array.from({length: 34}, (_, i) => ({u: i * 2.39996, h: 0.12 + 0.85 * Math.sqrt((i + 0.5) / 34), c: [SECOND, WARM, HOT, SECOND][i % 4]}));
    // the light chain: bulbs a few columns apart along two helices that cross
    this.bulbs = []; this.wire = [];
    for (const dir of [1, -1]) {
      const turns = 4.5, end = turns * TAU;
      for (let a = 1.2, i = dir > 0 ? 0 : 2; a < end; i++) {
        const h = Math.pow(a / end, 0.8) * 0.97, next = a + 4.6 / (this.radius(h) + 3);
        this.bulbs.push({u: a * dir, h, c: [HOT, SECOND, WARM, COOL][i % 4], i});
        for (let w = a; w < next; w += 0.9 / (this.radius(h) + 2)) this.wire.push({u: w * dir, h: Math.pow(w / end, 0.8) * 0.97});
        a = next;
      }
    }
    const n = Math.round(cols * rows / 95);
    this.flakes = Array.from({length: n}, (_, i) => this.flake({}, i / n, true));
    this.stars = Array.from({length: Math.round(cols * rows / 420)}, (_, i) => [hash(i, 1) * cols, hash(i, 2) * this.ground * 0.75, hash(i, 3)]);
    this.forest = Array.from({length: Math.round(cols / 7)}, (_, i) => ({x: hash(i, 4) * cols, h: 5 + hash(i, 5) * rows * 0.13, d: hash(i, 6)})).sort((p, q) => q.d - p.d);
    // presents left and right of the trunk
    this.gifts = [[-0.78, 11, 4, SECOND, WARM], [-0.45, 7, 3, ACCENT, HOT], [0.3, 9, 4, WARM, SECOND], [0.66, 13, 3, TEXT, SECOND]];
  }
  flake(f, depth, anywhere) {
    f.z = depth; f.x = Math.random() * this.g.cols; f.y = anywhere ? Math.random() * this.ground : -1 - Math.random() * 4;
    f.v = 2.2 + depth * 5; f.p = Math.random() * TAU; return f;
  }
  radius(h) {                                                 // 0 = the tip, 1 = the bottom branches
    const f = fract(Math.pow(h, 0.86) * this.tiers - 1e-6);
    return this.r * (0.05 + 0.95 * h) * (0.6 + 0.4 * f);
  }
  floor(x) { return this.ground + (noise1(x * 0.035, 9) - 0.5) * 3 + (noise1(x * 0.12, 8) - 0.5); }

  step(dt, t) {
    const g = this.g, {cols, rows} = g, rot = t * 0.35; g.clear();
    for (const [x, y, p] of this.stars) g.put(x, y, p > 0.9 ? "+" : p > 0.5 ? "." : "'", p > 0.8 ? TEXT : DIM, 0.35 + 0.4 * Math.sin(t * (0.5 + p) + p * 40));
    for (const p of this.forest) {
      const base = this.floor(p.x) - 1, b = 0.45 + 0.4 * (1 - p.d);
      for (let i = 0; i < p.h; i++) {
        const w = Math.round((i % 4 + 1 + i * 0.35) * 0.9), y = base - p.h + i;
        for (let x = -w; x <= w; x++) g.put(p.x + x, y, x === -w ? "/" : x === w ? "\\" : pick("^'\"^v", hash(x, i + p.x)), p.d > 0.5 ? FAINT : DIM, b * (Math.abs(x) === w ? 1 : 0.6));
      }
    }
    this.snow(dt, t, 0, 0.55);
    this.land(t);
    this.needles(t, rot);
    this.star(t);
    this.presents();
    this.snow(dt, t, 0.55, 1.01);
  }

  needles(t, rot) {
    const g = this.g, H = this.h;
    for (let i = 0; i < this.trunk + 1; i++) {                // the trunk
      const w = Math.max(2, Math.round(this.r * 0.075));
      for (let x = -w; x <= w; x++) g.put(this.cx + x, this.top + H + i, pick("|H|]I", hash(x, i)), WARM, 0.16 + 0.22 * (1 - Math.abs(x) / w));
    }
    for (let row = 0; row < H; row++) {
      const h = (row + 0.5) / H, f = fract(Math.pow(h, 0.86) * this.tiers), y = this.top + row;
      const rad = Math.max(0.6, this.radius(h) + (hash(row, 3) - 0.5) * 1.6), under = 0.35 + 0.65 * Math.min(1, f * 1.8);
      const k = Math.max(3, rad * 0.95);                      // needles per radian: the texture turns with the tree
      for (let x = -Math.round(rad); x <= Math.round(rad); x++) {
        const s = clamp(x / (rad + 0.5), -1, 1), th = Math.asin(s), u = th + rot, nz = Math.cos(th), n = hash(Math.floor(u * k), row);
        let ch = s < -0.45 ? pick("//,/'\"{", n) : s > 0.45 ? pick("\\\\.\\`\"}", n) : pick("^|v^Y*\"'^x", n);
        let col = ACCENT, b = (0.2 + 0.72 * nz) * under * (0.55 + 0.6 * n);
        if (f > 0.8 && hash(Math.floor(u * k * 0.7), Math.floor(h * 40)) > 0.66) { ch = pick("*\"~'", n); col = TEXT; b = 0.45 + 0.35 * nz; }
        g.put(this.cx + x, y, ch, col, b);
      }
    }
    const at = o => { const th = o.u - rot, row = Math.floor(o.h * H); return [this.cx + Math.sin(th) * this.radius((row + 0.5) / H) * 0.97, this.top + row, Math.cos(th)]; };
    for (const o of this.wire) { const [x, y, nz] = at(o); if (nz > 0.05) g.put(x, y, "~", DIM, 0.25 + 0.35 * nz); }
    for (const o of this.bulbs) {
      const [x, y, nz] = at(o); if (nz < 0.05) continue;
      const on = clamp(0.55 + 0.9 * Math.sin(t * (0.9 + hash(o.i, 7)) + o.i * 2.4)), b = (0.3 + 0.7 * on) * (0.4 + 0.6 * nz);
      g.put(x, y, on > 0.5 ? "@" : "o", o.c, b);
      if (on > 0.75 && nz > 0.3 && this.r > 18) { g.put(x - 1, y, "-", o.c, b * 0.55); g.put(x + 1, y, "-", o.c, b * 0.55); }
    }
    for (const o of this.baubles) {
      const th = ((o.u - rot) % TAU + TAU + Math.PI) % TAU - Math.PI, nz = Math.cos(th);
      if (nz < 0.12) continue;
      const row = Math.round(o.h * H), x = this.cx + Math.sin(th) * this.radius(row / H) * 0.93, y = this.top + row, b = 0.3 + 0.7 * nz;
      g.put(x, y, nz > 0.5 && this.r > 18 ? "O" : "o", o.c, b);
      if (nz > 0.4 && this.r > 18) { g.put(x - 1, y, "(", o.c, b * 0.75); g.put(x + 1, y, ")", o.c, b * 0.75); g.put(x, y - 1, "'", DIM, b); }
    }
  }

  star(t) {
    const g = this.g, y = this.top - 2, w = Math.cos(t * 0.9), p = 0.82 + 0.18 * Math.sin(t * 2.3), n = this.r > 18 ? 4 : 2;
    for (let i = n; i >= 1; i--) {
      const b = p * (1 - i / (n + 1.5)), dx = i * 1.7 * Math.abs(w) + 0.3;
      g.put(this.cx - dx, y, "-", WARM, b); g.put(this.cx + dx, y, "-", WARM, b);
      if (i <= n / 2 + 1) { g.put(this.cx, y - i, "|", WARM, b); g.put(this.cx, y + i, "|", WARM, b); }
      if (i <= n / 2) { const d = i * 1.5 * Math.abs(w) + 0.4; g.put(this.cx - d, y - i, "\\", WARM, b); g.put(this.cx + d, y - i, "/", WARM, b); g.put(this.cx - d, y + i, "/", WARM, b); g.put(this.cx + d, y + i, "\\", WARM, b); }
    }
    g.put(this.cx, y, "*", HOT, 1); g.put(this.cx - 1, y, "*", HOT, p); g.put(this.cx + 1, y, "*", HOT, p);
  }

  presents() {
    const g = this.g;
    for (const [at, w, h, box, tie] of this.gifts) {
      const x0 = Math.round(this.cx + at * this.r), y1 = Math.round(this.floor(x0 + w / 2) - this.pile[clamp(x0, 0, g.cols - 1)] * 0.3), m = w >> 1;
      g.text(x0 + m - 2, y1 - h - 1, "\\_/_/".slice(0, 5), tie, 0.8);
      for (let y = 0; y <= h; y++) for (let x = 0; x < w; x++) {
        const edge = y === 0 || y === h, side = x === 0 || x === w - 1, tied = x === m;
        g.put(x0 + x, y1 - h + y, tied ? "#" : side ? "|" : edge ? (y ? "_" : "=") : pick(".: ':", hash(x + x0, y)), tied ? tie : box, tied ? 0.8 : side || edge ? 0.65 : 0.28);
      }
    }
  }

  land(t) {
    const g = this.g;
    for (let x = 0; x < g.cols; x++) {
      const y0 = Math.round(this.floor(x) - this.pile[x]), lit = Math.exp(-Math.pow((x - this.cx) / (this.r * 1.5), 2));
      for (let y = y0; y < g.rows; y++) {
        const d = y - y0, n = hash(x, y + 50);
        if (!d) g.put(x, y, pick("_.-~_", noise1(x * 0.3, 5)), TEXT, 0.35 + 0.5 * lit);
        else g.put(x, y, n > 0.82 ? pick(".,'`", n * 5 % 1) : n > 0.5 ? "." : " ", lit > 0.35 && n > 0.93 ? [SECOND, WARM, COOL][Math.floor(n * 100) % 3] : TEXT, (0.1 + 0.4 * lit) * (n > 0.93 ? 0.8 + 0.4 * Math.sin(t * 2 + x) : 0.7) * Math.max(0.25, 1 - d * 0.1));
      }
    }
  }

  snow(dt, t, from, to) {
    const g = this.g, wind = Math.sin(t * 0.13) * 1.6 + 0.6;
    for (const f of this.flakes) {
      if (f.z < from || f.z >= to) continue;
      f.y += f.v * dt; f.x += (wind * (0.5 + f.z) + Math.sin(t * 1.3 + f.p) * 1.1) * dt;
      if (f.x < 0) f.x += g.cols; else if (f.x >= g.cols) f.x -= g.cols;
      const c = Math.floor(f.x);
      if (f.y >= this.floor(c) - this.pile[c]) {
        for (let k = -2; k <= 2; k++) { const j = c + k; if (j >= 0 && j < g.cols) this.pile[j] = Math.min(2.4, this.pile[j] + 0.012 * (3 - Math.abs(k))); }
        this.flake(f, f.z, false);
        continue;
      }
      g.put(f.x, f.y, f.z > 0.86 ? "*" : f.z > 0.6 ? "+" : f.z > 0.3 ? "." : "'", f.z > 0.6 ? TEXT : DIM, 0.3 + 0.6 * f.z);
    }
    if (to > 1) for (let x = 0; x < g.cols; x++) this.pile[x] *= 1 - dt * 0.004;  // it settles, so it never grows over the presents
  }
}
Tree.OWN = {accent: "#3fae6a", secondary: "#ff5d5d", text: "#dfe9f5", dim: "#5d7186", faint: "#2c3a48", warm: "#ffc857", cool: "#6ec1ff", bg: "#0a1018"};

// ─── rain: a city at night ──────────────────────────────────────────────────

class Rain {
  constructor(cols, rows, aspect) {
    this.g = this.grid = new Grid(cols, rows); this.base = new Grid(cols, rows); this.a = aspect;
    this.street = rows - Math.max(6, Math.round(rows * 0.17));
    this.windows = []; this.beacons = []; this.signs = []; this.lamps = [];
    this.bolt = null; this.nextBolt = 12 + Math.random() * 20; this.flash = 0;
    this.car = null; this.nextCar = 2;
    this.build();
    this.drops = Array.from({length: Math.round(cols * rows / 48)}, (_, i) => this.drop({z: hash(i, 77)}, true));
    this.splash = [];
  }
  drop(d, anywhere) {
    d.x = Math.random() * (this.g.cols + 30) - 5; d.y = anywhere ? Math.random() * this.g.rows : -3 - Math.random() * 10;
    d.v = 26 + d.z * 44; d.end = d.z < 0.5 ? this.street : this.street + 1 + Math.random() * (this.g.rows - this.street); return d;
  }

  build() {
    const {cols, rows} = this.g, S = this.street, B = this.base;
    let id = 0;
    for (let layer = 0; layer < 3; layer++) {
      const col = [FAINT, FAINT, DIM][layer], lum = [0.55, 0.95, 0.75][layer], maxH = S * [0.74, 0.6, 0.44][layer], minH = S * [0.4, 0.26, 0.14][layer];
      let x = -Math.floor(hash(layer, 1) * 8);
      while (x < cols) {
        id++;
        const w = Math.round((layer === 2 ? 16 : 9) + hash(id, 2) * (layer === 2 ? 20 : 13));
        const h = Math.round(minH + Math.pow(hash(id, 3), 1.4) * (maxH - minH)), top = S - h, style = Math.floor(hash(id, 4) * 4);
        // whatever the houses behind it had there is hidden now
        const hidden = (px, py) => px >= x - 1 && px < x + w && py >= top;
        this.windows = this.windows.filter(v => !hidden(v.x, v.y)); this.beacons = this.beacons.filter(([px, py]) => !hidden(px, py));
        for (let y = top; y < S; y++) for (let i = 0; i < w; i++) {
          const side = i === 0 || i === w - 1, roof = y === top;
          let ch = " ", b = 0;
          if (roof) { ch = style === 1 ? "=" : "_"; b = lum; }
          else if (side) { ch = "|"; b = lum; }
          else if (style === 3 && (y - top) % 6 === 0) { ch = "-"; b = lum * 0.5; }
          else if (layer === 2 && hash(x + i, y) > 0.93) { ch = pick(".:'", hash(i, y)); b = lum * 0.5; }
          B.put(x + i, y, ch, col, b);
        }
        if (hash(id, 5) > 0.45) {                              // something on the roof
          const at = x + 2 + Math.floor(hash(id, 6) * (w - 4));
          if (hash(id, 7) > 0.5) { const m = 3 + Math.floor(hash(id, 8) * 5); for (let k = 1; k <= m; k++) B.put(at, top - k, k === 2 ? "+" : "|", col, lum); this.beacons.push([at, top - m - 1, hash(id, 9) * 3]); }
          else { B.text(at - 2, top - 2, ".---.", col, lum); B.text(at - 2, top - 1, "|:::|", col, lum, true); }
        }
        // windows: pairs of characters on a grid, some lit, a few change now and then
        const gx = [3, 4, 3, 5][style], gy = layer === 2 ? 3 : 2, lit = [0.2, 0.3, 0.4][layer] * (0.5 + hash(id, 10));
        for (let y = top + 2; y < S - (layer === 2 ? 4 : 1); y += gy) for (let i = 2; i < w - 2; i += gx) {
          const r = hash(x + i * 3, y * 7 + id), on = r < lit, warm = hash(id, Math.floor(y / 6)) > 0.35;
          this.windows.push({x: x + i, y, s: layer === 0 ? "." : layer === 1 ? (style & 1 ? ":" : "o") : (style & 1 ? "[]" : "##"), on, next: hash(i, y + id) * 90, layer,
                             col: on && hash(i + id, y) > 0.9 ? COOL : warm ? WARM : TEXT, b: [0.35, 0.55, 0.85][layer] * (0.6 + 0.4 * hash(y, i)), dark: col});
        }
        if (layer === 2 && w > 20 && h > 14 && this.signs.length < 4 && hash(id, 11) > 0.35)
          this.signs.push({x: x + (hash(id, 12) > 0.5 ? w - 5 : 2), y: top + 3, s: ["HOTEL", "RAMEN", "OPEN", "24H", "ARCADE"][(this.signs.length + Math.floor(hash(id, 13) * 2)) % 5], col: this.signs.length & 1 ? ACCENT : SECOND, p: hash(id, 14)});
        x += w + (layer === 2 ? Math.floor(hash(id, 15) * 9) : Math.floor(hash(id, 15) * 4) - 1);
      }
    }
    for (let x = Math.round(cols * 0.06); x < cols; x += Math.round(48 + hash(x, 3) * 14)) this.lamps.push(x);
    for (let x = 0; x < cols; x++) B.put(x, S, x % 9 ? "_" : ".", DIM, 0.9);
  }

  step(dt, t) {
    const g = this.g, {cols, rows} = g, S = this.street;
    g.buf.set(this.base.buf);
    this.flash = Math.max(0, this.flash - dt * 3.5);
    if ((this.nextBolt -= dt) < 0) { this.strike(); this.nextBolt = 25 + Math.random() * 60; }
    const F = this.flash * (Math.sin(t * 60) > -0.3 ? 1 : 0.4);
    // clouds: noise that drifts, only where there is sky
    for (let y = 0; y < S * 0.34; y++) for (let x = 0; x < cols; x++) {
      if (!g.empty(x, y)) continue;
      const n = noise2(x * 0.045 + t * 0.12, y * 0.22 + 3) * 0.65 + noise2(x * 0.11 + t * 0.2, y * 0.5 + 9) * 0.35 - y / S * 1.1;
      if (n > 0.3) g.put(x, y, pick(".:-~=", (n - 0.3) * 2.2), F > 0.1 ? COOL : FAINT, 0.35 + n * 0.5 + F * 0.8);
    }
    if (this.bolt && F > 0.05) for (const [x, y, ch] of this.bolt) if (g.empty(x, y)) g.put(x, y, ch, HOT, 0.4 + F);
    if (F > 0.05) for (let i = 0; i < S * cols * 4; i += 4) if (g.buf[i + 2] >= DIM && g.buf[i + 1]) g.buf[i + 1] = Math.min(255, g.buf[i + 1] + F * 110);

    for (const w of this.windows) {
      if ((w.next -= dt) < 0) { w.next = 20 + Math.random() * 120; if (Math.random() < 0.5) w.on = !w.on; }
      if (w.on) g.text(w.x, w.y, w.s, w.col, w.b); else if (w.layer > 0) g.text(w.x, w.y, w.s, w.dark, w.layer === 2 ? 0.4 : 0.35);
    }
    for (const [x, y, p] of this.beacons) if (fract(t * 0.5 + p) < 0.35) g.put(x, y, "*", SECOND, 1);
    for (const s of this.signs) {
      const dead = fract(t * 0.07 + s.p) < 0.06 && Math.sin(t * 47) > 0, b = dead ? 0.2 : 0.95;
      g.text(s.x - 1, s.y - 1, ".---.", s.col, b * 0.55);
      [...s.s].forEach((ch, i) => { g.text(s.x - 1, s.y + i, "|   |", s.col, b * 0.55, true); g.put(s.x + 1, s.y + i, ch, s.col, b); });
      g.text(s.x - 1, s.y + s.s.length, "'---'", s.col, b * 0.55);
    }
    for (const x of this.lamps) {
      for (let k = 1; k <= 9; k++) g.put(x, S - k, "|", DIM, 1);
      g.text(x, S - 10, ",__", DIM, 1); g.text(x + 2, S - 9, "(@)", WARM, 1);
      for (let k = 1; k < 9; k++) for (let i = -k; i <= k; i++) if (hash(x + i, k + Math.floor(t * 8)) > 0.72 && g.empty(x + 3 + i, S - 9 + k)) g.put(x + 3 + i, S - 9 + k, pick(".:'", hash(i, k)), WARM, 0.5 * (1 - k / 10));
    }
    this.traffic(dt);
    this.mirror(t);
    this.fall(dt, t);
  }

  // the wet street: what shines above it, upside down, broken by ripples
  mirror(t) {
    const g = this.g, {cols, rows, buf} = g, S = this.street;
    for (let y = S + 1; y < rows; y++) {
      const k = y - S, fade = 0.75 * (1 - k / (rows - S + 3));
      for (let x = 0; x < cols; x++) {
        if (buf[(y * cols + x) * 4]) continue;
        const sx = clamp(Math.round(x + Math.sin(y * 1.7 + t * 2.2 + x * 0.05) * (0.4 + k * 0.12)), 0, cols - 1);
        let best = 0, col = 0;
        for (let d = 0; d < 3; d++) { const i = ((S - 1 - Math.round(k * 2.1) - d) * cols + sx) * 4; if (i >= 0 && buf[i + 2] !== DIM && buf[i + 2] !== FAINT && buf[i + 1] > best) { best = buf[i + 1]; col = buf[i + 2]; } }
        const n = hash(x, y * 3 + Math.floor(t * 5));
        if (best > 60) g.put(x, y, n > 0.75 ? "~" : n > 0.4 ? "|" : ":", col, best / 255 * fade);
        else if (hash(x, y) > 0.86) g.put(x, y, hash(y, x) > 0.5 ? "-" : "_", FAINT, 0.6);
      }
    }
  }

  traffic(dt) {
    const g = this.g, S = this.street;
    if (!this.car) { if ((this.nextCar -= dt) < 0) { const d = Math.random() < 0.5 ? 1 : -1; this.car = {d, x: d > 0 ? -18 : g.cols + 18, v: 26 + Math.random() * 22, c: [ACCENT, SECOND, TEXT][Math.floor(Math.random() * 3)]}; } return; }
    const c = this.car, x = Math.round(c.x += c.v * c.d * dt);
    const art = c.d > 0 ? ["   ______", " _/__|__\\___", "`-(o)----(o)-'"] : ["     ______", " ___//__|__\\_", "`-(o)----(o)-'"];
    art.forEach((s, i) => g.text(x, S - 2 + i, s, c.c, 0.85, false));
    const nose = c.d > 0 ? x + 13 : x, tail = c.d > 0 ? x : x + 13;
    g.put(nose, S - 1, c.d > 0 ? ">" : "<", HOT, 1); g.put(tail, S - 1, "=", SECOND, 1);
    for (let i = 1; i < 18; i++) g.put(nose + c.d * i, S - (i > 9 && i % 3 === 0 ? 0 : 1), i < 6 ? "=" : i < 12 ? "-" : ".", HOT, 0.8 * (1 - i / 18));
    if (x < -40 || x > g.cols + 40) { this.car = null; this.nextCar = 4 + Math.random() * 12; }
  }

  strike() {
    this.flash = 1; this.bolt = [];
    let x = this.g.cols * (0.15 + 0.7 * Math.random());
    for (let y = 3; y < this.street * 0.8; y++) {
      const d = Math.random() * 3 - 1.5; x += d;
      this.bolt.push([x, y, d < -0.5 ? "/" : d > 0.5 ? "\\" : "|"]);
      if (Math.random() < 0.12) { let bx = x, s = Math.sign(d) || 1; for (let k = 1; k < 7; k++) { bx += s * 1.6; this.bolt.push([bx, y + k, s > 0 ? "\\" : "/"]); } }
    }
  }

  fall(dt, t) {
    const g = this.g, S = this.street, slant = 0.32 + 0.1 * Math.sin(t * 0.2);
    for (const d of this.drops) {
      d.y += d.v * dt; d.x -= d.v * slant * dt * 0.6;
      if (d.y >= d.end) { if (Math.random() < 0.6) this.splash.push([d.x, d.end, 0]); this.drop(d, false); continue; }
      const len = d.z > 0.7 ? 3 : d.z > 0.35 ? 2 : 1, lit = d.z < 0.5 && !g.empty(d.x, d.y);
      if (lit) continue;                                       // the far rain falls behind the houses
      for (let k = 0; k < len; k++) g.put(d.x + k * slant, d.y - k, d.z > 0.35 ? (slant > 0.36 ? "/" : k ? "|" : "/") : "'", d.z > 0.6 ? ACCENT : DIM, (0.22 + 0.5 * d.z) * (1 - k * 0.25));
    }
    this.splash = this.splash.filter(s => (s[2] += dt * 7) < 3);
    for (const [x, y, a] of this.splash) { const f = Math.floor(a); if (!f) g.put(x, y, ".", TEXT, 0.7); else if (f === 1) { g.put(x - 1, y, "'", TEXT, 0.5); g.put(x + 1, y, "'", TEXT, 0.5); } else { g.put(x - 2, y, ".", DIM, 0.6); g.put(x + 2, y, ".", DIM, 0.6); } }
  }
}
Rain.OWN = {accent: "#7fb4e6", secondary: "#ff5d8f", text: "#e6e2d3", dim: "#5a6b86", faint: "#33415a", warm: "#ffcf7a", cool: "#9fd8ff", bg: "#0a0f1a"};

// ─── spin: a solid that turns and, every now and then, becomes another one ──

const RAMP = [..." .,:;~-=+*ox%X#&@"].map(c => c.charCodeAt(0) - 32);

// A solid is `count` points on its surface with their normals, worked out a few at a time: all of
// them at once would be a visible hitch. at(i) returns [point, normal].
class Solid {
  constructor(count, at) { this.count = count; this.at = at; this.p = new Float32Array(count * 3); this.n = new Float32Array(count * 3); this.done = 0; }
  build(n) {
    for (const end = Math.min(this.count, this.done + n); this.done < end; this.done++) { const [p, q] = this.at(this.done); this.p.set(p, this.done * 3); this.n.set(q, this.done * 3); }
    return this;
  }
}
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const unit = a => { const l = Math.hypot(a[0], a[1], a[2]) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };
// a tube around a closed curve: rings of nv points, so their frame is worked out once per ring
function tube(curve, r, nu, nv) {
  let ring = -1, c, n, w;
  return new Solid(nu * nv, i => {
    const k = Math.floor(i / nv);
    if (k !== ring) {
      ring = k; const u = k / nu * TAU; c = curve(u);
      const e = curve(u + 0.01), t = unit([e[0] - c[0], e[1] - c[1], e[2] - c[2]]), o = unit(c), d = o[0] * t[0] + o[1] * t[1] + o[2] * t[2];
      n = unit([o[0] - d * t[0], o[1] - d * t[1], o[2] - d * t[2]]); w = cross(t, n);
    }
    const v = (i % nv + 0.5) / nv * TAU, a = Math.cos(v), b = Math.sin(v), q = [a * n[0] + b * w[0], a * n[1] + b * w[1], a * n[2] + b * w[2]];
    return [[c[0] + r * q[0], c[1] + r * q[1], c[2] + r * q[2]], q];
  });
}
// a closed shape given by its distance from the middle in every direction
function globe(radius, count) {
  const at = d => { const k = radius(d); return [d[0] * k, d[1] * k, d[2] * k]; }, e = 1e-3;
  return new Solid(count, i => {                               // evenly spread directions, pole to pole
    const z = 1 - 2 * (i + 0.5) / count, r = Math.sqrt(1 - z * z), f = i * 2.399963229728653, d = [r * Math.cos(f), r * Math.sin(f), z];
    const s = unit(cross(d, Math.abs(z) < 0.9 ? [0, 0, 1] : [1, 0, 0])), w = cross(d, s), a = at(d);
    const b = at(unit([d[0] + e * s[0], d[1] + e * s[1], d[2] + e * s[2]])), c = at(unit([d[0] + e * w[0], d[1] + e * w[1], d[2] + e * w[2]]));
    return [a, unit(cross([b[0] - a[0], b[1] - a[1], b[2] - a[2]], [c[0] - a[0], c[1] - a[1], c[2] - a[2]]))];
  });
}
const knot = (p, q) => u => { const r = 0.62 + 0.27 * Math.cos(q * u); return [r * Math.cos(p * u), r * Math.sin(p * u), 0.33 * Math.sin(q * u)]; };
const SOLIDS = [
  (nu, nv) => tube(knot(2, 3), 0.15, nu, nv),
  (nu, nv) => globe(d => 0.6 / Math.pow(d[0] ** 12 + d[1] ** 12 + d[2] ** 12, 1 / 12), nu * nv),  // a cube with rounded edges
  (nu, nv) => tube(knot(3, 4), 0.1, nu, nv),
  (nu, nv) => globe(d => 0.76 + 0.1 * Math.sin(6 * Math.atan2(d[1], d[0])) * (1 - d[2] * d[2]) * Math.sin(5 * d[2] + 1), nu * nv),  // a sphere with waves
];

class Spin {
  constructor(cols, rows, aspect) {
    this.g = this.grid = new Grid(cols, rows); this.a = aspect;
    this.z = new Float32Array(cols * rows); this.scale = rows * 0.43;
    this.nu = Math.min(900, Math.round(rows * 8.6)); this.nv = Math.min(80, Math.round(rows * 0.8));  // about one point per cell
    this.solids = SOLIDS.map(make => make(this.nu, this.nv)); this.solids[0].build(Infinity);
    this.dust = Array.from({length: Math.round(cols * rows / 260)}, (_, i) => [hash(i, 1) * 2 - 1, hash(i, 2) * 2 - 1, hash(i, 3), i]);
    this.i = 0; this.mix = 0; this.hold = 14;
  }
  step(dt, t) {
    const g = this.g, {cols, rows, buf} = g, S = this.scale, cx = cols / 2, cy = rows / 2, zb = this.z; g.clear(); zb.fill(-9);
    for (const [x, y, d, i] of this.dust) {                    // slow dust behind it
      const a = t * 0.02 * (0.4 + d), px = x * Math.cos(a) - y * Math.sin(a), py = x * Math.sin(a) + y * Math.cos(a);
      g.put(cx + px * cols * 0.72, cy + py * cols * 0.72 * this.a, d > 0.9 ? "+" : d > 0.5 ? "." : "'", d > 0.7 ? DIM : FAINT, 0.4 + 0.4 * Math.sin(t * (0.4 + d) + i));
    }
    this.solids[(this.i + 1) % this.solids.length].build(Math.ceil(this.nu * this.nv / 200));  // ready long before its turn
    if ((this.hold -= dt) < 0) { this.mix += dt / 2.6; if (this.mix >= 1) { this.mix = 0; this.hold = 14; this.i = (this.i + 1) % this.solids.length; } }
    const A = this.solids[this.i], B = this.solids[(this.i + 1) % this.solids.length], m = ease(clamp(this.mix));
    // it turns on its own axis, which leans toward us and sways a little: every solid stays readable
    const spin = t * 0.45, lean = 0.75 + 0.3 * Math.sin(t * 0.21), sway = 0.45 * Math.sin(t * 0.13);
    const [cx1, sx1, cy1, sy1, cz1, sz1] = [Math.cos(lean), Math.sin(lean), Math.cos(sway), Math.sin(sway), Math.cos(spin), Math.sin(spin)];
    const r = [cy1 * cz1 + sy1 * sx1 * sz1, sy1 * sx1 * cz1 - cy1 * sz1, sy1 * cx1, cx1 * sz1, cx1 * cz1, -sx1, cy1 * sx1 * sz1 - sy1 * cz1, sy1 * sz1 + cy1 * sx1 * cz1, cy1 * cx1];
    const L = [-0.48, -0.62, 0.62], N = this.nu * this.nv, wob = Math.sin(m * Math.PI);
    for (let k = 0, i = 0; i < N; i++, k += 3) {
      let x = A.p[k], y = A.p[k + 1], z = A.p[k + 2], nx = A.n[k], ny = A.n[k + 1], nz = A.n[k + 2];
      if (m > 0) { const w = 1 + 0.35 * wob * Math.sin(i * 0.37); x = (x + (B.p[k] - x) * m) * w; y = (y + (B.p[k + 1] - y) * m) * w; z = (z + (B.p[k + 2] - z) * m) * w; nx += (B.n[k] - nx) * m; ny += (B.n[k + 1] - ny) * m; nz += (B.n[k + 2] - nz) * m; }
      const c = r[6] * nx + r[7] * ny + r[8] * nz;
      if (c <= 0) continue;                                    // the far side of the surface
      const X = r[0] * x + r[1] * y + r[2] * z, Y = r[3] * x + r[4] * y + r[5] * z, Z = r[6] * x + r[7] * y + r[8] * z, p = 2.9 / (2.9 - Z);
      const sx = Math.round(cx + X * S * p / this.a), sy = Math.round(cy + Y * S * p), j = sy * cols + sx;
      if (sx < 0 || sy < 0 || sx >= cols || sy >= rows || Z <= zb[j]) continue;
      const a = r[0] * nx + r[1] * ny + r[2] * nz, b = r[3] * nx + r[4] * ny + r[5] * nz;
      zb[j] = Z;
      const d = Math.max(0, a * L[0] + b * L[1] + c * L[2]), spec = Math.pow(d, 18), rim = Math.pow(1 - Math.min(1, c), 3) * 0.35, l = clamp(0.1 + 0.72 * d + spec * 0.5 + rim), q = j * 4;
      buf[q] = RAMP[Math.max(1, Math.min(RAMP.length - 1, Math.round(l * (RAMP.length - 1))))];
      buf[q + 1] = 255 * clamp(0.3 + 0.75 * l) * clamp(0.7 + Z * 0.6, 0.28, 1);
      buf[q + 2] = spec > 0.6 ? HOT : Math.sin(Math.floor(i / this.nv) / this.nu * TAU * 2 + t * 0.4) > 0 ? ACCENT : SECOND;
    }
    // a cell the points missed, or where the far side shows through: what is on both sides of it
    for (const [d, from, to] of [[1, 1, cols * rows - 1], [cols, cols, cols * (rows - 1)]]) for (let j = from; j < to; j++) {
      const a = zb[j - d], b = zb[j + d];
      if (a > -5 && b > -5 && Math.abs(a - b) < 0.22 && zb[j] < Math.min(a, b) - 0.12) { zb[j] = (a + b) / 2; const q = j * 4, s = (a > b ? j - d : j + d) * 4; buf[q] = buf[s]; buf[q + 1] = buf[s + 1]; buf[q + 2] = buf[s + 2]; }
    }
    // a dark seam where something passes in front: crossings read as over and under
    for (let y = 1; y < rows - 1; y++) for (let x = 2; x < cols - 2; x++) {
      const j = y * cols + x, z = zb[j]; if (z < -5) continue;
      const gap = Math.max(zb[j - 1], zb[j + 1], zb[j - 2], zb[j + 2], zb[j - cols], zb[j + cols]) - z;
      if (gap > 0.16) buf[j * 4 + 1] *= 0.3;
    }
  }
}
Spin.OWN = {accent: "#58d6c9", secondary: "#a78bfa", text: "#e6eef5", dim: "#51627a", faint: "#2a3648", warm: "#ffd479", cool: "#8ecbff", bg: "#0b0e16"};

root.LiveryScenes = {tree: Tree, rain: Rain, spin: Spin};
})(typeof window === "undefined" ? globalThis : window);
