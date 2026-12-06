// livery's ASCII renderer: a picture or a video frame as a dense grid of characters, in its own
// colors or the pack's. WebGL2, one context for the whole page; every frame leaves it as an ImageBitmap, so a
// still costs nothing once it is drawn and two layers can crossfade without two contexts.
//
// How a frame is made (all on the GPU except the first look at the picture):
//   matte    the picture at a few samples per character, a flat backdrop cut out
//   ink      how much light each sample should give: levels, local contrast, thin lines kept
//   match    per character: the glyph whose own shape is nearest those samples. That is what
//            puts / \ | _ along contours and keeps faces readable; brightness alone can't
//   draw     the glyphs from an atlas drawn at the exact pixel size, so they are sharp
//   finish   glow, scanlines, background
"use strict";
(function (root) {

// MS Gothic and Yu Gothic: the half-width katakana, which the monospace fonts don't have
const FONT = '"Cascadia Mono","Cascadia Code",Consolas,"Lucida Console","MS Gothic","Yu Gothic",monospace';
const range = (a, b) => Array.from({length: b - a + 1}, (_, i) => String.fromCharCode(a + i)).join("");

// Character sets. grid = samples per character (columns, rows) the glyphs are compared on;
// shade = how much of the tone the characters' own brightness carries at least; draw = glyphs
// livery draws itself, so they fill the cell whatever the font does.
const CHARSETS = {
  classic: {chars: range(32, 126), grid: [3, 4], shade: 0},
  lines: {chars: " .'`,-_~:;|/\\()<>[]{}!+=xvX#", grid: [3, 4], shade: 0.35},
  blocks: {chars: " ░▒▓█▀▄▌▐▖▗▘▝▙▛▜▟▚▞", grid: [2, 4], shade: 0.15, draw: "block"},
  braille: {chars: Array.from({length: 256}, (_, i) => String.fromCharCode(0x2800 + i)).join(""), grid: [2, 4], shade: 0.3, draw: "braille"},
  binary: {chars: "01", grid: [1, 1], shade: 1},
  kana: {chars: " " + range(0xFF66, 0xFF9D) + "0123456789:.=*+-<>|", grid: [3, 4], shade: 0.2},
};

// What moves on a picture that would otherwise stand still: frames a second it is drawn at (none:
// a picture is drawn once). fall = streams of characters running down the screen.
const EFFECTS = {none: 0, fall: 24};
const FX_ID = {none: 0, fall: 1};

// What a pack can set is in ascii.py; the rest was tuned on drawn and photographed wallpapers.
const DEFAULTS = {chars: "classic", size: 10, color: "picture", ground: 0.4, contrast: 1, glow: 0, scanlines: 0, backdrop: "auto",
                  effect: "none", speed: 1};
const TUNE = {
  local: 0.6,    // contrast against the wider surroundings
  lines: 0.6,    // contrast against the next samples: thin drawn lines survive
  fill: 0.42,    // the picture's own colors: no area so empty that its color has nothing to show on
  vivid: 1.12,   // ... and their saturation, which the dark between the characters takes away
  lift: 0.14,    // the least light of a subject cut out of its backdrop, so dark hair doesn't vanish
  shade: 0.5,    // how far a character's own brightness follows the tone (0 = only its density does)
  shape: 1.4,    // exaggerates the light's shape inside a cell before matching
  weight: 3,     // the cell's overall light against its shape
  vary: 0.5,     // chance between glyphs that fit about equally well: no walls of one letter (one
                 // color only; in the picture's own colors one letter makes an even weave)
  reach: 0.76,   // full light asks for this share of the densest glyph, so it has several to pick from
  joined: 0.5,   // price of - _ = | in an even area, where they would join into stripes
  keep: 0.12,    // video: how much better another glyph must be to replace the one shown
  burn: 0.12,    // the brightest characters go a little toward white
};

// ─── shaders ────────────────────────────────────────────────────────────────

const VERT = `#version 300 es
out vec2 v;
void main(){ v = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2); gl_Position = vec4(v * 2.0 - 1.0, 0, 1); }`;

const LAB = `
vec3 gamma(vec3 c){ return mix(c * 12.92, 1.055 * pow(max(c, 1e-6), vec3(1.0 / 2.4)) - 0.055, step(0.0031308, c)); }
vec3 lin(vec3 c){ return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c)); }
vec3 oklab(vec3 c){
  c = lin(c);
  vec3 l = pow(max(vec3(dot(c, vec3(.4122214708, .5363325363, .0514459929)),
                        dot(c, vec3(.2119034982, .6806995451, .1073969566)),
                        dot(c, vec3(.0883024619, .2817188376, .6299787005))), 0.0), vec3(1.0 / 3.0));
  return vec3(dot(l, vec3(.2104542553, .7936177850, -.0040720468)),
              dot(l, vec3(1.9779984951, -2.4285922050, .4505937099)),
              dot(l, vec3(.0259040371, .4072626305, -.4328576362)));
}`;

const HEAD = `#version 300 es
precision highp float; precision highp sampler2D; in vec2 v; out vec4 o;`;

// matte: premultiplied color + how much of the sample is the subject (not the flat backdrop)
const F_MATTE = HEAD + LAB + `
uniform sampler2D src, mask; uniform vec4 fit; uniform vec2 size; uniform vec4 drop; uniform float lod;
void main(){
  vec4 sum = vec4(0); vec2 px = 1.0 / size;
  for (int y = 0; y < 3; y++) for (int x = 0; x < 3; x++) {
    vec2 uv = (v + (vec2(x, y) - 1.0) / 3.0 * px) * fit.xy + fit.zw;
    vec4 c = textureLod(src, uv, lod); float a = 1.0;
    c.rgb *= c.a;                // a see-through picture sits on black, like the plain wallpaper
    if (drop.w > 0.0) {
      float d = distance(oklab(c.rgb), drop.xyz);
      a = mix(smoothstep(drop.w, drop.w * 3.0, d), 1.0, 1.0 - texture(mask, uv).r);
    }
    sum += vec4(c.rgb * a, a);
  }
  o = sum / 9.0;
}`;

// ink: 0..1 light per sample
const F_INK = HEAD + LAB + `
uniform sampler2D matte; uniform vec2 size; uniform vec3 level; uniform float local, lines, lift, big, peak;
// lightness; with peak > 0 partly the strongest channel: a full red or pink can't get any brighter,
// so in the picture's own colors it needs a dense character as much as white does
float L(vec2 uv, float lod){
  vec4 c = textureLod(matte, uv, lod); vec3 p = c.rgb / max(c.a, 1e-3);
  return mix(oklab(p).x, max(p.r, max(p.g, p.b)), peak);
}
void main(){
  vec2 px = 1.0 / size; vec4 c = textureLod(matte, v, 0.0);
  float l = L(v, 0.0);
  // around it: one ring of samples (thin lines) and a wide mean (local contrast)
  float ring = (L(v + vec2(px.x, 0) * 1.5, 0.0) + L(v - vec2(px.x, 0) * 1.5, 0.0)
              + L(v + vec2(0, px.y) * 1.5, 0.0) + L(v - vec2(0, px.y) * 1.5, 0.0)) / 4.0;
  vec2 b = px * exp2(big) * 0.5;
  float wide = (L(v + b, big) + L(v - b, big) + L(v + vec2(b.x, -b.y), big) + L(v + vec2(-b.x, b.y), big)) / 4.0;
  float t = l + (l - ring) * lines * 2.0 + (l - wide) * local;
  t = clamp((t - level.x) / max(level.y - level.x, 0.05), 0.0, 1.0);
  t = pow(t, level.z);
  o = vec4((lift + (1.0 - lift) * t) * c.a);
}`;

// match: glyph index, brightness, and the effect's light on the cell (0.5 = none)
const F_MATCH = HEAD + `
uniform sampler2D ink, shapes, prev, room, lanes; uniform ivec2 grid; uniform int count, mode, fx; uniform vec4 fit;
uniform float contrast, keep, weight, vary, reach, joined, time, epoch;
float hash(vec2 p){ return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }
// fall: streams running down the screen. In about every second column where the picture is empty,
// fewer the more of the column it fills; and they pass behind what is there (room: 1 = empty).
// A column's time is cut in slots, one stream starting in each at most, and every slot draws its
// own speed, length and start: a column never runs the same stream twice, so nothing is seen to
// loop. A stream takes less than a slot, so only the one of the slot before can still be running.
// A slot is a whole part of the hour time counts within (epoch = the hours before it): the hour
// going round is a slot like any other. The light on this cell (0..1), brightest at the head.
float fall(ivec2 cell, ivec2 size){
  if (fx != 1) return 0.0;
  vec2 c = vec2(cell), sz = vec2(size), uv = (c + 0.5) / sz * fit.xy + fit.zw;  // the cell on the picture
  float lane = hash(vec2(c.x, 7.0));
  if (lane < 1.0 - 0.55 * texture(lanes, vec2(uv.x, 0.5)).r) return 0.0;
  float base = 9.0 + 14.0 * hash(vec2(c.x, 3.0));                      // the column's own pace, rows a second
  float most = (sz.y + 30.0) / (0.75 * base);                          // the slowest, longest stream's way down
  float n = max(1.0, floor(3600.0 / (most * (1.15 + 0.6 * lane)))), slot = 3600.0 / n;
  float now = floor(time / slot), light = 0.0;
  for (float k = now - 1.0; k <= now; k++) {
    float g = mod(k + epoch * n, 8192.0);                              // the slot, counted over the hours
    if (hash(vec2(c.x + 0.5, g)) < 0.12) continue;                      // now and then a slot without one
    float speed = base * (0.75 + 0.5 * hash(vec2(c.x, g + 0.25))), len = 8.0 + 22.0 * hash(vec2(c.x, g + 0.5));
    float d = (time - k * slot - hash(vec2(c.x, g + 0.75)) * slot) * speed - c.y;  // rows above the head (row 0 is the top)
    if (d >= 0.0 && d < len) light = max(light, pow(1.0 - d / len, 1.6));
  }
  return light * texture(room, uv).r;
}
void main(){
  ivec2 cell = ivec2(gl_FragCoord.xy), n = grid; float s[12]; float hi = 0.0, sum = 0.0; int k = n.x * n.y;
  float lit = fall(cell, textureSize(prev, 0));
  for (int i = 0; i < k; i++) {  // a stream lights up what it runs over
    s[i] = texelFetch(ink, cell * n + ivec2(i % n.x, i / n.x), 0).r; s[i] = min(1.0, s[i] * (1.0 + 0.9 * lit) + 0.25 * lit);
    hi = max(hi, s[i]); sum += s[i];
  }
  float mean = sum / float(k); int best = 0;
  if (mode == 1) {             // braille: every dot decides for itself, against an ordered threshold
    const float T[8] = float[8](0.14, 0.64, 0.80, 0.30, 0.48, 0.22, 0.56, 0.72);
    const int B[8] = int[8](0, 3, 1, 4, 2, 5, 6, 7);
    for (int i = 0; i < 8; i++) if (s[i] > mix(0.5, T[(i + (cell.x & 1) * 3 + (cell.y & 1) * 5) & 7], 0.55)) best |= 1 << B[i];
    if (mean < 0.04) best = 0;
  } else if (mode == 2) {      // characters of equal weight: which one is chance, the light says the rest
    best = int(hash(vec2(cell)) * float(count)) % count;
  } else {
    float lo = 1e9, old = 1e9; int was = int(texelFetch(prev, cell, 0).r * 255.0 + 0.5);
    for (int i = 0; i < k; i++) s[i] = hi > 0.0 ? pow(s[i] / hi, contrast) * hi * reach : 0.0;
    float m = 0.0, lo2 = 1.0; for (int i = 0; i < k; i++) { m += s[i]; lo2 = min(lo2, s[i]); }
    m /= float(k); float even = 1.0 - smoothstep(0.1, 0.4, hi * reach - lo2);
    for (int g = 0; g < count; g++) {
      float d = 0.0, w = 0.0;
      for (int i = 0; i < k; i++) { float t = texelFetch(shapes, ivec2(i, g), 0).r, e = s[i] - t; d += e * e; w += t; }
      // the shape, the overall light (or a dark area would be all spaces), and a little chance, so a
      // flat area takes turns between characters that fit it equally well
      float e = m - w / float(k); d += e * e * float(k) * weight + hash(vec2(cell) + float(g) * 7.13) * vary * m;
      // - _ = | join up with their neighbors: fine along a contour, stripes in an even area
      d += texelFetch(shapes, ivec2(k, g), 0).r * even * joined;
      if (g == was) old = d;
      if (d < lo) { lo = d; best = g; }
    }
    // video: a glyph stays until another is clearly better (not one a stream left behind)
    if (keep > 0.0 && old < lo + keep && texelFetch(prev, cell, 0).a < 0.51) best = was;
  }
  // a stream is made of characters that keep changing
  if (lit > 0.02) best = 1 + int(hash(vec2(cell) + floor(time * 18.0)) * float(count - 1)) % (count - 1);
  o = vec4(float(best) / 255.0, mean, hi, lit * 0.5 + 0.5);
}`;

const F_DRAW = HEAD + LAB + `
uniform sampler2D cells, atlas, matte, shapes; uniform ivec2 cell; uniform int cols; uniform float shade, lod, height, burn, ground, vivid; uniform int mode;
uniform vec3 accent, secondary, text, pal[8];
float hue(vec2 a, vec2 b){ return dot(normalize(a + 1e-5), normalize(b + 1e-5)); }
void main(){
  ivec2 p = ivec2(gl_FragCoord.x, height - gl_FragCoord.y), c = p / cell, q = p % cell;
  ivec2 size = textureSize(cells, 0);
  if (c.x >= size.x || c.y >= size.y) { o = vec4(0); return; }
  vec4 m = texelFetch(cells, c, 0); int g = int(m.r * 255.0 + 0.5);
  float lit = max(m.a * 2.0 - 1.0, 0.0);   // a stream of the fall effect: its characters go toward white
  if (mode == 2) {               // the picture's own colors, balanced so a cell gives the light of the picture there
    vec4 s = textureLod(matte, (vec2(c) + 0.5) / vec2(size), lod);
    float a = texelFetch(atlas, ivec2(g % cols, g / cols) * cell + q, 0).r, cov = max(texelFetch(shapes, ivec2(textureSize(shapes, 0).x - 1, g), 0).r, 0.04);
    vec3 col = lin(s.rgb / max(s.a, 1e-3)); float l = dot(col, vec3(0.2126, 0.7152, 0.0722));
    col = max(mix(vec3(l), col, vivid), 0.0);
    // the ground is a dim version of the color; the character takes up what is missing, as far as
    // the screen goes, and the rest goes back into the ground (bright areas would come out grey)
    float low = ground * ground, top = max(col.r, max(col.g, col.b)), up = min((1.0 - (1.0 - cov) * low) / cov, 1.0 / max(top, 1e-3));
    float back = clamp((1.0 - cov * up) / max(1.0 - cov, 1e-3), low, max(low, low * 1.9));
    vec3 shown = mix(col * mix(back, up, a), vec3(a) * max(top, 0.6) * 1.2, lit * 0.55);
    o = vec4(gamma(min(shown, 1.0)) * s.a, s.a); return;
  }
  float a = texelFetch(atlas, ivec2(g % cols, g / cols) * cell + q, 0).r;
  if (mode == 3) { o = vec4(min(pal[int(m.b * 255.0 + 0.5) & 7] * m.g * a * 1.12, 1.0), a); return; }  // a scene says it all itself
  float tone = max(m.g, m.b * 0.6), b = mix(1.0, smoothstep(0.0, 0.9, tone), shade);
  vec3 col = accent;
  if (mode > 0) {
    vec4 s = textureLod(matte, (vec2(c) + 0.5) / vec2(size), lod); vec3 rgb = s.rgb / max(s.a, 1e-3);
    vec3 l = oklab(rgb), la = oklab(accent), ls = oklab(secondary); float ch = length(l.yz);
    col = ch < 0.035 ? text : hue(l.yz, la.yz) >= hue(l.yz, ls.yz) ? accent : secondary;  // the nearest hue; greys take the text color
  }
  col = mix(col, vec3(1), burn * smoothstep(0.8, 1.0, tone));  // the brightest characters burn a little
  b = mix(b, 1.35, lit); col = mix(col, vec3(1), 0.4 * lit);
  o = vec4(min(col * b * a * 1.12, 1.0), a);
}`;

const F_BLUR = HEAD + `
uniform sampler2D src; uniform vec2 step;
void main(){
  o = texture(src, v) * 0.1964825501511404;
  o += (texture(src, v + step * 1.411764705882353) + texture(src, v - step * 1.411764705882353)) * 0.2969069646728344;
  o += (texture(src, v + step * 3.2941176470588234) + texture(src, v - step * 3.2941176470588234)) * 0.09447039785044732;
  o += (texture(src, v + step * 5.176470588235294) + texture(src, v - step * 5.176470588235294)) * 0.010381362401148057;
}`;

const F_FINISH = HEAD + `
uniform sampler2D sharp, near, far; uniform vec3 bg; uniform float glow, scan, solid; uniform float height;
void main(){
  vec4 t = texture(sharp, v); vec3 c = t.rgb, n = texture(near, v).rgb, f = texture(far, v).rgb;
  // light spills over the dark around a shape; inside a dense area it would only grey the gaps
  float full = max(f.r, max(f.g, f.b));
  vec3 g = (n * 0.55 + f * 1.1) * glow * (1.0 - 0.75 * smoothstep(0.1, 0.45, full));
  float y = height - gl_FragCoord.y;
  float s = 1.0 - scan * (0.5 + 0.5 * cos(y * 6.2831853 / 3.0));
  c = bg * (1.0 - solid * t.a) + (c + g * (1.0 - 0.5 * c)) * s;
  o = vec4(c, 1);
}`;

// ─── GL plumbing ────────────────────────────────────────────────────────────

function program(gl, frag) {
  const p = gl.createProgram();
  for (const [type, text] of [[gl.VERTEX_SHADER, VERT], [gl.FRAGMENT_SHADER, frag]]) {
    const s = gl.createShader(type); gl.shaderSource(s, text); gl.compileShader(s); gl.attachShader(p, s);
  }
  gl.linkProgram(p);
  return {p, u: null};
}
function ready(gl, prog) {  // uniform locations on first use: asking earlier would wait for the compiler
  if (prog.u) return prog.u;
  if (!gl.getProgramParameter(prog.p, gl.LINK_STATUS)) {
    const logs = gl.getAttachedShaders(prog.p).map(s => gl.getShaderInfoLog(s)).join("\n");
    throw new Error("shader: " + (logs || gl.getProgramInfoLog(prog.p)));
  }
  prog.u = {};
  for (let i = 0, n = gl.getProgramParameter(prog.p, gl.ACTIVE_UNIFORMS); i < n; i++) {
    const a = gl.getActiveUniform(prog.p, i); prog.u[a.name.replace("[0]", "")] = {loc: gl.getUniformLocation(prog.p, a.name), type: a.type};
  }
  return prog.u;
}

const rgb = hex => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255);

class Ascii {
  constructor(width, height) {
    this.canvas = new OffscreenCanvas(width, height);
    const gl = this.gl = this.canvas.getContext("webgl2", {alpha: false, antialias: false, depth: false,
                                                           preserveDrawingBuffer: false, powerPreference: "low-power"});
    if (!gl) throw new Error("no WebGL2");
    this.w = width; this.h = height; this.tex = {}; this.atlases = new Map(); this.flips = {};
    this.prog = Object.fromEntries(Object.entries({matte: F_MATTE, ink: F_INK, match: F_MATCH, draw: F_DRAW,
                                                   blur: F_BLUR, finish: F_FINISH}).map(([k, f]) => [k, program(gl, f)]));
    gl.bindVertexArray(gl.createVertexArray());
    gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
    this.fb = gl.createFramebuffer();
    this.source = null;
  }

  // A texture by name, (re)made when its size changes. fmt: rgba | r; opts: mip, nearest
  target(name, w, h, opts = {}) {
    const gl = this.gl, key = [w, h, JSON.stringify(opts)].join();
    let t = this.tex[name];
    if (t && t.key === key) return t;
    if (t) gl.deleteTexture(t.id);
    t = this.tex[name] = {id: gl.createTexture(), w, h, key, mip: !!opts.mip};
    gl.bindTexture(gl.TEXTURE_2D, t.id);
    gl.texStorage2D(gl.TEXTURE_2D, opts.mip ? Math.floor(Math.log2(Math.max(w, h))) + 1 : 1, opts.r ? gl.R8 : gl.RGBA8, w, h);
    const near = opts.nearest;
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, opts.mip ? gl.LINEAR_MIPMAP_LINEAR : near ? gl.NEAREST : gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, near ? gl.NEAREST : gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    return t;
  }

  run(name, to, uniforms) {
    const gl = this.gl, u = ready(gl, this.prog[name]);
    gl.useProgram(this.prog[name].p);
    gl.bindFramebuffer(gl.FRAMEBUFFER, to ? this.fb : null);
    if (to) gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, to.id, 0);
    gl.viewport(0, 0, to ? to.w : this.w, to ? to.h : this.h);
    let unit = 0;
    for (const [k, val] of Object.entries(uniforms)) {
      const it = u[k]; if (!it) continue;
      switch (it.type) {
        case gl.SAMPLER_2D: gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(gl.TEXTURE_2D, val.id); gl.uniform1i(it.loc, unit++); break;
        case gl.INT: gl.uniform1i(it.loc, val); break;
        case gl.FLOAT: gl.uniform1f(it.loc, val); break;
        case gl.INT_VEC2: gl.uniform2iv(it.loc, val); break;
        case gl.FLOAT_VEC2: gl.uniform2fv(it.loc, val); break;
        case gl.FLOAT_VEC3: gl.uniform3fv(it.loc, val); break;
        case gl.FLOAT_VEC4: gl.uniform4fv(it.loc, val); break;
      }
    }
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    if (to && to.mip) { gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, to.id); gl.generateMipmap(gl.TEXTURE_2D); }
  }

  // ── glyphs ──

  atlas(name, size) {
    const key = name + ":" + size;
    if (this.atlases.has(key)) return this.atlases.get(key);
    const gl = this.gl, set = CHARSETS[name], chars = [...set.chars];
    const ch = Math.round(size), cw = Math.max(3, Math.round(size * (set.draw ? 0.5 : 0.58)));
    const cols = 16, rows = Math.ceil(chars.length / cols);
    const cv = new OffscreenCanvas(cols * cw, rows * ch), c = cv.getContext("2d", {willReadFrequently: true});
    c.fillStyle = "#000"; c.fillRect(0, 0, cv.width, cv.height); c.fillStyle = "#fff";
    const probe = 100; c.font = `${probe}px ${FONT}`;
    const m = c.measureText("M"), px = cw / m.width * probe;   // the font size whose advance is the cell
    c.font = `700 ${px}px ${FONT}`; c.textBaseline = "alphabetic"; c.textAlign = "center";
    const hg = c.measureText("|gjQ");
    const mid = (hg.actualBoundingBoxAscent - hg.actualBoundingBoxDescent) / 2;
    chars.forEach((g, i) => {
      const x = (i % cols) * cw, y = Math.floor(i / cols) * ch;
      c.save(); c.beginPath(); c.rect(x, y, cw, ch); c.clip();
      if (set.draw === "block") blockGlyph(c, g, x, y, cw, ch);
      else if (set.draw === "braille") brailleGlyph(c, i, x, y, cw, ch);
      else c.fillText(g, x + cw / 2, Math.round(y + ch / 2 + mid));
      c.restore();
    });
    const data = c.getImageData(0, 0, cv.width, cv.height).data, one = new Uint8Array(cv.width * cv.height);
    for (let i = 0; i < one.length; i++) one[i] = data[i * 4];
    const tex = this.target("atlas:" + key, cv.width, cv.height, {r: true, nearest: true});
    gl.bindTexture(gl.TEXTURE_2D, tex.id);
    gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, cv.width, cv.height, gl.RED, gl.UNSIGNED_BYTE, one);

    // each glyph's light on the compare grid. Fonts never fill a cell: scaled so the fullest
    // sample of any glyph counts as full light
    const [gx, gy] = set.grid, k = gx * gy, v = new Float32Array(chars.length * k), join = new Float32Array(chars.length);
    chars.forEach((_, i) => {
      const x0 = (i % cols) * cw, y0 = Math.floor(i / cols) * ch, n = new Float32Array(k);
      for (let y = 0; y < ch; y++) for (let x = 0; x < cw; x++) {
        const s = Math.min(gy - 1, Math.floor((y + 0.5) / ch * gy)) * gx + Math.min(gx - 1, Math.floor((x + 0.5) / cw * gx));
        v[i * k + s] += one[(y0 + y) * cv.width + x0 + x] / 255; n[s]++;
      }
      for (let s = 0; s < k; s++) v[i * k + s] /= Math.max(1, n[s]);
      const at = (x, y) => one[(y0 + y) * cv.width + x0 + x] / 255;
      let lr = 0, tb = 0;  // a stroke that reaches both sides of the cell at the same height / column
      for (let y = 0; y < ch; y++) lr = Math.max(lr, Math.min(Math.max(at(0, y), at(1, y)), Math.max(at(cw - 1, y), at(cw - 2, y))));
      for (let x = 0; x < cw; x++) tb = Math.max(tb, Math.min(at(x, 0), at(x, ch - 1)));
      join[i] = set.draw ? 0 : Math.max(lr, tb);
    });
    let top = 0;
    if (!set.draw) {
      const means = chars.map((_, i) => v.subarray(i * k, i * k + k).reduce((a, b) => a + b, 0) / k).sort((a, b) => b - a);
      top = means[0] * 1.15;                                   // the densest character = full light
    }
    const bytes = new Uint8Array(chars.length * (k + 2));      // a row per glyph: its samples, join, how much of the cell it covers
    chars.forEach((_, i) => {
      const mass = v.subarray(i * k, i * k + k).reduce((a, b) => a + b, 0) / k / (top || 1);
      for (let s = 0; s < k; s++) bytes[i * (k + 2) + s] = Math.round(255 * Math.min(1, top ? v[i * k + s] / top : v[i * k + s]));
      bytes[i * (k + 2) + k] = Math.round(255 * join[i] * Math.max(0, 1 - mass * 1.6));  // a dense letter is no stripe
      bytes[i * (k + 2) + k + 1] = Math.round(255 * mass * (top || 1));
    });
    const shapes = this.target("shapes:" + key, k + 2, chars.length, {r: true, nearest: true});
    gl.bindTexture(gl.TEXTURE_2D, shapes.id);
    gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, k + 2, chars.length, gl.RED, gl.UNSIGNED_BYTE, bytes);
    const a = {tex, shapes, cw, ch, cols, count: chars.length, grid: set.grid, set};
    this.atlases.set(key, a);
    return a;
  }

  // ── the picture ──

  // Upload a picture, or a video's current frame (owner = its layer, which keeps the levels and
  // backdrop measured on its frames). look = measure now: for a video every few seconds.
  load(img, w, h, look = true, owner = null) {
    const gl = this.gl;
    const t = this.target("src", w, h, {mip: true});
    gl.bindTexture(gl.TEXTURE_2D, t.id);
    gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, gl.RGBA, gl.UNSIGNED_BYTE, img);
    gl.generateMipmap(gl.TEXTURE_2D);
    const other = !owner || owner !== this.owner;   // somebody else drew in between
    if (!owner) this.look = survey(img, w, h, 480);
    else {
      const was = owner._look;
      if (look || !was) {
        const s = survey(img, w, h, 160), mix = (a, b) => a.map((x, i) => x + (b[i] - x) * 0.3);
        s.mask.data.fill(255);                       // the subject moves: the backdrop goes by its color alone
        owner._look = was ? {...was, all: mix(was.all, s.all), subject: mix(was.subject, s.subject), room: blend(was.room, s.room)} : s;
      }
      this.look = owner._look;
    }
    this.owner = owner;
    if (other) {
      const m = this.look.mask, mt = this.target("mask", m.w, m.h, {r: true});
      gl.bindTexture(gl.TEXTURE_2D, mt.id);
      gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, m.w, m.h, gl.RED, gl.UNSIGNED_BYTE, m.data);
    }
    this.fresh = other;
  }

  // The loaded picture in characters; time = where its effect is, in seconds
  render(opts, video = false, time = 0) {
    this.frame(this.prepare(opts, video ? "video" : "still", video), time);
  }

  // Everything that depends only on the picture, kept under key: a layer with an effect draws its
  // frames from it without loading the picture again, and other pictures can be drawn in between.
  prepare(opts, key = "still", video = false) {
    const o = {...DEFAULTS, ...opts}, A = this.atlas(o.chars, o.size), src = this.tex.src, L = this.look;
    const cols = Math.ceil(this.w / A.cw), rows = Math.ceil(this.h / A.ch), [gx, gy] = A.grid;
    const full = o.color === "picture";
    const drop = L.flat && (o.backdrop === "drop" || o.backdrop === "auto" && !full);
    // "cover": the picture fills the screen, centered, like the plain wallpaper
    const gw = cols * A.cw, gh = rows * A.ch, s = Math.max(this.w / src.w, this.h / src.h);
    const fit = [gw / s / src.w, gh / s / src.h, 0.5 - this.w / s / src.w / 2, 0.5 - this.h / s / src.h / 2];
    const sw = cols * gx, sh = rows * gy;
    const matte = this.target("matte:" + key, sw, sh, {mip: true}), ink = this.target("ink:" + key, sw, sh, {r: true, nearest: true});
    this.run("matte", matte, {src, mask: this.tex.mask, fit, size: [sw, sh], drop: drop ? [...L.lab, 0.05] : [0, 0, 0, 0],
                              lod: Math.max(0, Math.log2(fit[0] * src.w / sw / 3))});
    const lv = full ? [0, 1, 1] : drop ? L.subject : L.all, c = Math.max(0.1, o.contrast), mid = (lv[0] + lv[1]) / 2, half = (lv[1] - lv[0]) / 2 / c;
    this.run("ink", ink, {matte, size: [sw, sh], level: [mid - half, mid + half, lv[2]], local: full ? 0 : TUNE.local, peak: full ? 0.65 : 0, lines: gx > 1 ? TUNE.lines : 0,
                          lift: full ? TUNE.fill : drop ? TUNE.lift : 0, big: Math.log2(gx * 8)});
    const h = {key, o, A, cols, rows, matte, ink, full, fit, lod: Math.log2(Math.max(gx, gy)), keep: video && !this.fresh};
    if (FX_ID[o.effect]) {  // where the effect has room, per key: other pictures are drawn in between
      const R = L.room, gl = this.gl;
      h.room = this.target("room:" + key, R.w, R.h, {r: true}); h.lanes = this.target("lanes:" + key, R.w, 1, {r: true});
      if (h.room.data !== R.data) {
        gl.bindTexture(gl.TEXTURE_2D, h.room.id); gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, R.w, R.h, gl.RED, gl.UNSIGNED_BYTE, R.data);
        gl.bindTexture(gl.TEXTURE_2D, h.lanes.id); gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, R.w, 1, gl.RED, gl.UNSIGNED_BYTE, R.lanes);
        h.room.data = R.data;
      }
    }
    this.fresh = false;
    return h;
  }

  // One frame of a prepared picture, its effect at `time` seconds (counted on from any start, not
  // wrapped: the shader gets the time within the hour and the hours apart, so floats stay exact)
  frame(h, time = 0) {
    const {key, o, A, cols, rows, matte, ink, full} = h, t = time * o.speed;
    // this frame's grid of cells and the last one, per key (a video keeps a glyph that still fits)
    const flip = this.flips[key] = this.flips[key] ? 0 : 1;
    const cells = this.target(`cells:${key}:${flip}`, cols, rows, {nearest: true}), prev = this.target(`cells:${key}:${1 - flip}`, cols, rows, {nearest: true});
    this.run("match", cells, {ink, shapes: A.shapes, prev, grid: A.grid, count: A.count, contrast: TUNE.shape, weight: TUNE.weight, vary: full ? 0 : TUNE.vary, reach: TUNE.reach, joined: TUNE.joined,
                              fx: FX_ID[o.effect] || 0, time: t % 3600, epoch: Math.floor(t / 3600), fit: h.fit, room: h.room || A.shapes, lanes: h.lanes || A.shapes, mode: o.chars === "braille" ? 1 : o.chars === "binary" ? 2 : 0, keep: h.keep ? TUNE.keep : 0});
    this.paint(o, A, cells, matte, h.lod);
  }

  release(key) {  // a layer that is gone gives its textures back
    delete this.flips[key];
    for (const n of [`matte:${key}`, `ink:${key}`, `cells:${key}:0`, `cells:${key}:1`, `room:${key}`, `lanes:${key}`])
      if (this.tex[n]) { this.gl.deleteTexture(this.tex[n].id); delete this.tex[n]; }
  }

  // the character grid → pixels, with glow
  paint(o, A, cells, matte, lod, pal) {
    const full = this.target("full", this.w, this.h), q = 4;
    const small = [Math.ceil(this.w / q), Math.ceil(this.h / q)], tiny = [Math.ceil(this.w / q / 3), Math.ceil(this.h / q / 3)];
    const n0 = this.target("n0", ...small), n1 = this.target("n1", ...small), f0 = this.target("f0", ...tiny), f1 = this.target("f1", ...tiny);
    const col = o.colors;
    this.run("draw", full, {cells, atlas: A.tex, matte, shapes: A.shapes, ground: o.ground, vivid: TUNE.vivid, cell: [A.cw, A.ch], cols: A.cols, height: this.h, lod,
                            burn: TUNE.burn, shade: Math.max(TUNE.shade, A.set.shade), mode: pal ? 3 : {accent: 0, palette: 1, picture: 2}[o.color] || 0, pal: pal ? pal.flat() : new Array(24).fill(0),
                            accent: rgb(col.accent), secondary: rgb(col.secondary), text: rgb(col.text)});
    if (o.glow > 0) {
      this.run("blur", n0, {src: full, step: [1 / this.w * 1.5, 0]});
      this.run("blur", n1, {src: n0, step: [0, 1 / small[1]]});
      this.run("blur", n0, {src: n1, step: [1 / small[0], 0]});
      this.run("blur", f0, {src: n0, step: [1.2 / small[0], 0]});
      this.run("blur", f1, {src: f0, step: [0, 1.5 / tiny[1]]});
      this.run("blur", f0, {src: f1, step: [1.5 / tiny[0], 0]});
    }
    this.run("finish", null, {sharp: full, near: n0, far: f0, bg: rgb(col.bg).map(x => x * 0.5), glow: o.glow, scan: o.scanlines, solid: !pal && o.color === "picture" ? 1 : 0, height: this.h});
  }

  // an animation's character grid (ascii_scenes.js): one color (accent), the palette, or its own
  scene(grid, own, opts) {
    const o = {...DEFAULTS, ...opts}, gl = this.gl, A = this.atlas("classic", o.size), c = o.colors;
    const t = this.target("grid", grid.cols, grid.rows, {nearest: true});
    gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, t.id);
    gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, grid.cols, grid.rows, gl.RGBA, gl.UNSIGNED_BYTE, grid.buf);
    const mix = (a, b, k) => a.map((x, i) => x + (b[i] - x) * k), white = [1, 1, 1];
    const from = p => { const acc = rgb(p.accent), sec = rgb(p.secondary), txt = rgb(p.text); return [acc, sec, txt, rgb(p.dim), rgb(p.faint), mix(txt, white, 0.75), p.warm ? rgb(p.warm) : mix(txt, sec, 0.35), p.cool ? rgb(p.cool) : mix(txt, acc, 0.5)]; };
    const acc = rgb(c.accent), one = k => acc.map(x => x * k);
    const pal = o.color === "picture" ? from(own) : o.color === "palette" ? from(c) : [acc, mix(acc, white, 0.25), mix(acc, white, 0.15), one(0.55), one(0.32), mix(acc, white, 0.6), mix(acc, white, 0.2), mix(acc, white, 0.1)];
    this.paint(o, A, t, t, 0, pal);
  }

  // how many characters fit, and the shape of one
  fit(chars, size) { const A = this.atlas(chars, size); return {cols: Math.ceil(this.w / A.cw), rows: Math.ceil(this.h / A.ch), aspect: A.cw / A.ch}; }

  bitmap() { return this.canvas.transferToImageBitmap(); }
}

// ─── a first look at the picture (CPU, on a small copy) ─────────────────────

function oklab(r, g, b) {
  const f = x => (x /= 255) <= 0.04045 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4);
  r = f(r); g = f(g); b = f(b);
  const l = Math.cbrt(.4122214708 * r + .5363325363 * g + .0514459929 * b), m = Math.cbrt(.2119034982 * r + .6806995451 * g + .1073969566 * b),
        s = Math.cbrt(.0883024619 * r + .2817188376 * g + .6299787005 * b);
  return [.2104542553 * l + .793617785 * m - .0040720468 * s, 1.9779984951 * l - 2.428592205 * m + .4505937099 * s, .0259040371 * l + .4072626305 * m - .4328576362 * s];
}

// Levels (dark and light end, midtone) and a flat backdrop: one color along most of the border.
// Its mask grows in from the border, so the same color inside the subject stays.
function survey(img, iw, ih, w) {
  const h = Math.max(1, Math.round(w * ih / iw)), cv = new OffscreenCanvas(w, h), c = cv.getContext("2d", {willReadFrequently: true});
  c.drawImage(img, 0, 0, w, h);
  const d = c.getImageData(0, 0, w, h).data, n = w * h, lab = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) { const p = oklab(d[i * 4], d[i * 4 + 1], d[i * 4 + 2]); lab[i * 3] = p[0]; lab[i * 3 + 1] = p[1]; lab[i * 3 + 2] = p[2]; }
  const border = []; for (let x = 0; x < w; x++) border.push(x, (h - 1) * w + x);
  for (let y = 0; y < h; y++) border.push(y * w, y * w + w - 1);
  const bins = new Map();
  for (const i of border) { const k = (d[i * 4] >> 4) << 8 | (d[i * 4 + 1] >> 4) << 4 | d[i * 4 + 2] >> 4; const b = bins.get(k) || [0, 0, 0, 0]; b[0]++; for (let j = 0; j < 3; j++) b[j + 1] += lab[i * 3 + j]; bins.set(k, b); }
  const top = [...bins.values()].sort((a, b) => b[0] - a[0])[0], base = [1, 2, 3].map(j => top[j] / top[0]);
  const near = (i, r) => Math.hypot(lab[i * 3] - base[0], lab[i * 3 + 1] - base[1], lab[i * 3 + 2] - base[2]) < r;
  const flat = border.filter(i => near(i, 0.05)).length / border.length > 0.4;
  const data = new Uint8Array(n);
  if (flat) {
    const stack = border.filter(i => near(i, 0.06));
    for (const i of stack) data[i] = 255;
    while (stack.length) {
      const i = stack.pop(), x = i % w;
      for (const j of [x > 0 ? i - 1 : -1, x < w - 1 ? i + 1 : -1, i - w, i + w])
        if (j >= 0 && j < n && !data[j] && near(j, 0.06)) { data[j] = 255; stack.push(j); }
    }
  }
  const levels = pick => {
    const hist = new Uint32Array(256); let count = 0;
    for (let i = 0; i < n; i++) if (pick(i)) { hist[Math.min(255, Math.max(0, Math.round(lab[i * 3] * 255)))]++; count++; }
    if (count < 50) return [0, 1, 1];
    const at = q => { let left = q * count, i = 0; while (i < 255 && (left -= hist[i]) > 0) i++; return i / 255; }, lo = at(0.01), hi = Math.max(at(0.99), lo + 0.1);
    // the middle of the picture lands near the middle of the range, within reason
    const med = Math.min(0.95, Math.max(0.05, (at(0.5) - lo) / (hi - lo)));
    return [lo, hi, Math.min(1.5, Math.max(0.75, Math.log(0.5) / Math.log(med)))];
  };
  return {flat, lab: base, mask: {w, h, data}, all: levels(() => true), subject: flat ? levels(i => !data[i]) : [0, 1, 1],
          room: roomOf(lab, w, h, flat ? data : null)};
}

// Where an effect has room: 1 where the picture is empty (a flat backdrop, sky, a bare wall), 0 on
// what is in it and a little around it; lanes = the same for each column as a whole. A flat
// backdrop's mask says where the subject is; else the amount of detail around each point does.
function roomOf(lab, w, h, backdrop) {
  const n = w * h, busy = new Float32Array(n);
  if (backdrop) for (let i = 0; i < n; i++) busy[i] = backdrop[i] ? 0 : 1;
  else for (let y = 1; y < h - 1; y++) for (let x = 1; x < w - 1; x++) {
    const i = y * w + x;
    busy[i] = Math.abs(lab[(i + 1) * 3] - lab[(i - 1) * 3]) + Math.abs(lab[(i + w) * 3] - lab[(i - w) * 3]);
  }
  const r = Math.max(2, Math.round(w * ROOM.reach)), d = blur(blur(busy, w, h, r), w, h, r);
  let lo = ROOM.near[0], hi = ROOM.near[1];
  if (!backdrop) {  // detail: sky stays sky, and in a picture full of it the calmest part counts as room
    const sorted = Float32Array.from(d).sort();
    lo = Math.max(ROOM.detail[0], sorted[Math.floor(n * ROOM.calm)]); hi = Math.max(lo * 2.5, ROOM.detail[1]);
  }
  const data = new Uint8Array(n), lanes = new Uint8Array(w);
  for (let i = 0; i < n; i++) { const t = Math.min(1, Math.max(0, (d[i] - lo) / (hi - lo))); data[i] = Math.round(255 * (1 - t * t * (3 - 2 * t))); }
  for (let x = 0; x < w; x++) { let s = 0; for (let y = 0; y < h; y++) s += data[y * w + x]; lanes[x] = Math.round(s / h); }
  return {w, h, data, lanes};
}
const ROOM = {
  reach: 0.025,       // how far around a thing it counts as there, a share of the width (blurred twice)
  near: [0.004, 0.2], // flat backdrop: the share of subject within reach that starts / ends the room
  detail: [0.012, 0.05], // else: the detail (OKLab lightness steps) that starts / ends it
  calm: 0.3,          // ... and the calmest 30% of a busy picture is room anyway
};

function blur(a, w, h, r) {  // a box of 2r+1, across then down
  const t = new Float32Array(a.length), o = new Float32Array(a.length), k = 1 / (2 * r + 1);
  for (let y = 0; y < h; y++) {
    let s = 0;
    for (let x = -r; x <= r; x++) s += a[y * w + Math.min(w - 1, Math.max(0, x))];
    for (let x = 0; x < w; x++) {
      t[y * w + x] = s * k;
      s += a[y * w + Math.min(w - 1, x + r + 1)] - a[y * w + Math.max(0, x - r)];
    }
  }
  for (let x = 0; x < w; x++) {
    let s = 0;
    for (let y = -r; y <= r; y++) s += t[Math.min(h - 1, Math.max(0, y)) * w + x];
    for (let y = 0; y < h; y++) {
      o[y * w + x] = s * k;
      s += t[Math.min(h - 1, y + r + 1) * w + x] - t[Math.max(0, y - r) * w + x];
    }
  }
  return o;
}

function blend(a, b) {  // two rooms of the same video, half way
  if (!a || a.w !== b.w || a.h !== b.h) return b;
  const mid = (x, y) => x.map((v, i) => (v + y[i] + 1) >> 1);
  return {w: b.w, h: b.h, data: mid(a.data, b.data), lanes: mid(a.lanes, b.lanes)};
}

// ─── glyphs livery draws itself ─────────────────────────────────────────────

function blockGlyph(c, g, x, y, w, h) {
  const hw = Math.round(w / 2), hh = Math.round(h / 2), q = {ul: [0, 0, hw, hh], ur: [hw, 0, w - hw, hh], ll: [0, hh, hw, h - hh], lr: [hw, hh, w - hw, h - hh]};
  const parts = {"█": "ul ur ll lr", "▀": "ul ur", "▄": "ll lr", "▌": "ul ll", "▐": "ur lr", "▖": "ll", "▗": "lr", "▘": "ul", "▝": "ur",
                 "▙": "ul ll lr", "▛": "ul ur ll", "▜": "ul ur lr", "▟": "ur ll lr", "▚": "ul lr", "▞": "ur ll"}[g];
  if (parts) for (const p of parts.split(" ")) { const r = q[p]; c.fillRect(x + r[0], y + r[1], r[2], r[3]); }
  const dens = {"░": 0.25, "▒": 0.5, "▓": 0.75}[g];
  if (dens) { c.globalAlpha = dens; c.fillRect(x, y, w, h); c.globalAlpha = 1; }
}
function brailleGlyph(c, i, x, y, w, h) {
  const r = Math.min(w / 2, h / 4) * 0.42;
  [[0, 0], [0, 1], [0, 2], [1, 0], [1, 1], [1, 2], [0, 3], [1, 3]].forEach(([dx, dy], b) => {
    if (i >> b & 1) { c.beginPath(); c.arc(x + (dx + 0.5) * w / 2, y + (dy + 0.5) * h / 4, r, 0, 7); c.fill(); }
  });
}

root.LiveryAscii = {Ascii, CHARSETS, DEFAULTS, EFFECTS};
})(typeof window === "undefined" ? globalThis : window);
