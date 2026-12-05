"""The one WE project ("livery"): its page, current.json and the local media server."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from . import config
from .config import *  # noqa: F401,F403
from .ascii import ascii_for, ascii_js, ascii_tag
from .live import live_look, live_state, wait_live
from .screens import PAGE_KINDS


PAGE = """<!doctype html>
<meta charset="utf-8">
<title>livery</title>
<style>
html,body{margin:0;height:100%;background:#000;overflow:hidden}
.l{position:fixed;inset:0;width:100%;height:100%;object-fit:cover;background:center/cover no-repeat;opacity:0}
.l.on{opacity:1;filter:none;transform:none}
.l>canvas{width:100%;height:100%;display:block}
</style>
<script src="token.js"></script>
<script src="ascii.js"></script>
<script>
// The current pack's image or video from the livery listener (127.0.0.1:%PORT%), crossfaded —
// no Wallpaper Engine reload. token.js is written by the listener at start; without the
// token the server answers 403, so a web page in a browser can't read anything here.
const API = "http://127.0.0.1:%PORT%";
const SCREEN = "%SCREEN%";  // which screen this copy of the page sits on
const PAGE_V = "%PAGEV%";   // this page's version; the listener serves the current one
const T = "screen=" + encodeURIComponent(SCREEN) + "&t=" + encodeURIComponent(window.LIVERY_TOKEN || "");
let shown = null, loading = null, failed = null;
let seen = "";              // the version the listener last reported for this screen
const cache = new Map();    // version → Image, decoded ahead for every image pack of this screen
const mediaUrl = v => API + "/media?v=" + encodeURIComponent(v) + "&" + T;
function warm(list){
  // Decode every pack's picture once, in the background: a switch then only swaps layers
  // instead of fetching a big PNG from the listener and decoding it first. A pack in ASCII is
  // drawn ahead the same way, one after another.
  const keep = new Map((list || []).map(p => [p.version, p.ascii]));
  for (const m of [cache, stills]) for (const v of [...m.keys()]) if (!keep.has(v) && v !== shown) m.delete(v);
  for (const [v, look] of keep) {
    if (look && !asciiError && !moving(look)) {
      if (!stills.has(v) && !queued.has(v)) {
        queued.add(v);
        drawing = drawing.then(() => new Promise(r => setTimeout(r, 200))).then(() => still(v, look)).catch(asciiFailed).then(() => queued.delete(v));
      }
      continue;
    }
    if (cache.has(v)) continue;
    const img = new Image(); img.decoding = "async";
    if (look) img.crossOrigin = "anonymous";  // drawn in characters as it is shown: WebGL takes only pictures it may read
    img.src = mediaUrl(v);
    cache.set(v, img);
    img.decode().catch(() => cache.delete(v));
  }
}
// ── ASCII: ascii.js draws a picture or a video as characters, or an animation that is made of
// them. One WebGL context for the whole page, made when the first pack wants it.
const stills = new Map();   // version → canvas with a picture already drawn in characters
const queued = new Set();   // versions waiting to be drawn ahead
const live = new Set();     // layers that draw every frame
let drawing = Promise.resolve(), engine = null, asciiError = "", fpsLimit = 60, layers = 0;
const moving = look => LiveryAscii.EFFECTS[look.effect] > 0;  // a picture with an effect (fall) is drawn again and again
const clock = () => performance.now() / 1000 % 3600;           // an effect's time; an hour round, so floats stay exact
let paused = false, told = false, covered = false, watching = false;
function asciiFailed(e){
  if (e && e.picture) return;   // a file that can't be read is that file's problem
  if (!asciiError) { asciiError = String(e && e.message || e).slice(0, 150); log("ascii: " + asciiError + " - showing plain pictures"); }
}
function ascii(){
  const w = Math.max(1, Math.round(innerWidth * devicePixelRatio)), h = Math.max(1, Math.round(innerHeight * devicePixelRatio));
  if (!engine || engine.w !== w || engine.h !== h || engine.gl.isContextLost()) engine = new LiveryAscii.Ascii(w, h);
  return engine;
}
async function still(v, look){
  if (stills.has(v)) return stills.get(v);
  const img = new Image(); img.crossOrigin = "anonymous"; img.src = mediaUrl(v);  // WebGL takes only pictures it may read
  try { await img.decode(); } catch (e) { throw {picture: true}; }
  const A = ascii(), c = document.createElement("canvas"), t0 = performance.now();
  A.load(img, img.naturalWidth, img.naturalHeight); A.render(look);
  const bmp = A.bitmap();
  c.width = A.w; c.height = A.h; c.getContext("2d", {alpha: false}).drawImage(bmp, 0, 0); bmp.close();
  stills.set(v, c);
  log("ascii: " + v.split(":")[0] + " drawn in " + Math.round(performance.now() - t0) + " ms");
  return c;
}
// A layer that draws itself: frame(dt) renders into the engine, false = nothing new. The first
// frame at once (a switch under a maximized window must not leave the old wallpaper for later),
// then at most `fps` a second, and none while the wallpaper is paused or the layer is gone.
function run(el, fps, frame){
  const c = document.createElement("canvas"), A = ascii(); c.width = A.w; c.height = A.h; el.appendChild(c);
  const ctx = c.getContext("bitmaprenderer", {alpha: false}), draw = dt => { if (frame(dt) !== false) ctx.transferFromImageBitmap(ascii().bitmap()); };
  let last = 0;
  draw(1 / fps);
  el._tick = now => {
    el._raf = 0;
    if (paused || el._gone) return;
    el._raf = requestAnimationFrame(el._tick);
    if (now - last < 1000 / Math.min(fps, fpsLimit) - 3) return;
    const dt = last ? Math.min(0.1, (now - last) / 1000) : 1 / fps; last = now;
    try { draw(dt); }
    catch (e) { asciiFailed(e); el._gone = true; }
  };
  live.add(el); el._raf = requestAnimationFrame(el._tick);
  watch();
}
// Paused while a window covers the monitor. The engine says so, but not to a page that was loaded
// under one (Wallpaper Engine reports changes only), so the listener is asked as well.
function setPaused(p){ told = !!p; pause(); }
async function watch(){
  if (watching) return;
  watching = true;
  while (live.size) {
    try {  // answered when it changes, or after ~25 s
      const r = await fetch(API + "/covered?" + T + "&was=" + (covered ? 1 : 0), {cache: "no-store"});
      if (!r.ok) { covered = false; break; }
      covered = (await r.text()) === "1";
    } catch (e) { covered = false; await new Promise(res => setTimeout(res, 5000)); }
    pause();
  }
  watching = covered = false; pause();
}
function pause(){
  if (paused === (told || covered)) return;
  paused = told || covered;
  for (const el of live) {
    if (el._video) paused ? el._video.pause() : el._video.play().catch(() => {});
    if (!paused && !el._raf) el._raf = requestAnimationFrame(el._tick);
  }
}
window.wallpaperPropertyListener = {   // Wallpaper Engine
  setPaused, applyGeneralProperties(p){ if (p && p.fps > 0) fpsLimit = p.fps; }
};
window.livelyWallpaperPlaybackChanged = d => { try { setPaused(JSON.parse(d).IsPaused); } catch (e) {} };  // Lively
function log(msg){ fetch(API + "/log?msg=" + encodeURIComponent(msg) + "&" + T).catch(() => {}); }
function onForbidden(){  // listener restarted → new token → reload (at most once per 10 s)
  let last;
  try { last = +sessionStorage.getItem("ri-reload") || 0; } catch (e) { return; }
  if (Date.now() - last > 10000) { try { sessionStorage.setItem("ri-reload", String(Date.now())); } catch (e) {} location.reload(); }
}
function newPage(v){  // once per version: when the file on disk is still the old one, reloading again can't help
  try {
    if (sessionStorage.getItem("ri-page") === v) return false;
    sessionStorage.setItem("ri-page", v);
  } catch (e) { return false; }
  location.reload(); return true;
}
// Transition styles: the new layer starts blurred / zoomed / shifted and settles while it fades in.
const START = {blur: ["blur(28px)", ""], zoom: ["", "scale(1.08)"], slide: ["", "translateX(6%)"]};
function prep(el, t){
  const ms = t.style === "none" ? 0 : t.ms;
  el.style.transition = `opacity ${ms}ms ease, filter ${ms}ms ease, transform ${ms}ms cubic-bezier(.2,.7,.2,1)`;
  const [f, tr] = START[t.style] || ["", ""];
  el.style.filter = f; el.style.transform = tr;
  el.dataset.ms = ms;
}
function reveal(el, version){
  if (loading !== version) { drop(el); return; }  // a newer pack was asked for meanwhile
  el.getBoundingClientRect();                      // commit the start state before transitioning
  el.classList.add("on"); el.style.filter = ""; el.style.transform = "";
  shown = version; loading = null;
  fetch(API + "/shown?v=" + encodeURIComponent(version) + "&" + T).catch(() => {});  // lifts livery's glass
  const ms = +el.dataset.ms || 0;
  for (const old of [...document.querySelectorAll(".l")]) if (old !== el) setTimeout(() => drop(old), ms + 100);
}
function drop(el){
  el._gone = true; live.delete(el);
  if (el._release) el._release();
  if (el._video) { el._video.pause(); el._video.removeAttribute("src"); el._video.load(); }
  if (el.tagName === "VIDEO") { el.pause(); el.removeAttribute("src"); el.load(); }  // frees the decoder
  el.remove();
}
async function poll(){
  try {
    // Long poll: the listener answers as soon as this screen's version changes (or after ~25 s)
    const r = await fetch(API + "/state?" + T + "&wait=" + encodeURIComponent(seen) + "&pv=" + PAGE_V, {cache: "no-store"});
    if (r.status === 403) { onForbidden(); return; }
    const s = await r.json();
    seen = s.version || "";
    warm(s.preload);
    // livery rewrote this page (an update): WE/Lively keep the old one in memory — reload once
    if (s.page && s.page !== PAGE_V && newPage(s.page)) return;
    // "live": WE plays the scene itself and livery-live draws it (live.py); this page is on its way out
    if (!(s.media || s.kind === "anim") || s.kind === "live" || s.version === shown || s.version === loading || s.version === failed) return;
    loading = s.version;
    now = s;
    show(s);
  } catch (e) { /* listener not running — keep what is shown */ }
}
let now = null;             // what the listener last told this screen to show
function show(s){
    const url = mediaUrl(s.version), v = s.version;
    const t = s.transition || {style: "fade", ms: 350};
    const plain = why => { asciiFailed(why); if (loading === v) { if (s.kind === "anim") { failed = v; loading = null; } else show({...s, ascii: null}); } };
    if (s.ascii && asciiError) return plain(asciiError);
    if (s.kind === "anim") {
      const el = document.createElement("div"); el.className = "l"; prep(el, t);
      try {
        const A = ascii(), Scene = LiveryScenes[s.ascii.anim], f = A.fit("classic", s.ascii.size), scene = new Scene(f.cols, f.rows, f.aspect);
        let time = 0, first = true;
        run(el, 24, dt => {
          time += dt; scene.step(dt, time); ascii().scene(scene.grid, Scene.OWN, s.ascii);
          if (first) { first = false; setTimeout(() => reveal(el, v)); }
        });
        document.body.appendChild(el);
      } catch (e) { plain(e); }
    } else if (s.ascii && s.kind === "video") {
      const el = document.createElement("div"), vid = el._video = document.createElement("video");
      el.className = "l"; prep(el, t);
      vid.crossOrigin = "anonymous"; vid.muted = true; vid.loop = true; vid.playsInline = true;
      vid.onerror = () => { if (el._gone) return; log("video error " + (vid.error && vid.error.code) + " for " + v); failed = v; if (loading === v) loading = null; drop(el); };
      vid.addEventListener("loadeddata", () => {
        if (paused) vid.pause();
        let at = -1, looked = -9;
        try {
          run(el, 30, () => {
            if (vid.readyState < 2 || vid.currentTime === at) return false;
            at = vid.currentTime;
            const A = ascii(), again = Math.abs(at - looked) > 2; if (again) looked = at;
            A.load(vid, vid.videoWidth, vid.videoHeight, again, el); A.render(s.ascii, true, clock());
            if (el.dataset.first !== "0") { el.dataset.first = "0"; setTimeout(() => reveal(el, v)); }
          });
        } catch (e) { drop(el); plain(e); }
      }, {once: true});
      document.body.appendChild(el);
      vid.src = url; vid.play().catch(() => {});
    } else if (s.ascii && moving(s.ascii)) {
      // a picture with an effect: its characters prepared once, then a frame at the effect's rate
      let img = cache.get(v);
      if (!img || img.crossOrigin !== "anonymous") { img = new Image(); img.crossOrigin = "anonymous"; img.src = url; }
      img.decode().then(() => {
        if (loading !== v) return;
        const el = document.createElement("div"); el.className = "l"; prep(el, t);
        el._img = img;
        try {
          const A = ascii(), key = "fx" + ++layers;
          A.load(img, img.naturalWidth, img.naturalHeight);
          const h = A.prepare(s.ascii, key);
          el._release = () => A.release(key);
          let first = true;
          run(el, LiveryAscii.EFFECTS[s.ascii.effect], () => {
            if (ascii() !== A) return false;  // another resolution: this layer is on its way out
            A.frame(h, clock());
            if (first) { first = false; setTimeout(() => reveal(el, v)); }
          });
          document.body.appendChild(el);
        } catch (e) { drop(el); plain(e); }
      }, () => { log("image error for " + v); failed = v; if (loading === v) loading = null; });
    } else if (s.ascii) {
      still(v, s.ascii).then(c => {
        const el = document.createElement("div"); el.className = "l"; prep(el, t);
        el.appendChild(c); document.body.appendChild(el); reveal(el, v);
      }).catch(e => {
        if (!e.picture) return plain(e);
        log("image error for " + v); failed = v; if (loading === v) loading = null;
      });
    } else if (s.kind === "web") {
      // A web wallpaper (its own folder, served by the listener under /web/SCREEN/VERSION/)
      // in an iframe — it keeps running like in WE, and switching needs no reload.
      const el = document.createElement("iframe");
      el.className = "l"; el.style.border = "0"; el.setAttribute("scrolling", "no"); prep(el, t);
      el.addEventListener("load", () => setTimeout(() => reveal(el, v), 150), {once: true});
      document.body.appendChild(el);
      // In WE the page is a file:// page, and WE's browser refuses an http:// frame inside it
      // (a "sad frame") — so there the frame gets the wallpaper's own file:// URL. Lively's
      // page lives on an https host, which may not open file:// — it gets the listener's copy.
      el.src = (location.protocol === "file:" && s.file_url) ? s.file_url
        : API + "/web/" + encodeURIComponent(SCREEN) + "/" + encodeURIComponent(v) + "/" + encodeURIComponent(s.entry || "index.html");
      log("web frame (" + location.protocol + ") → " + el.src.slice(0, 120));
      el.addEventListener("load", () => log("web frame loaded"), {once: true});
      el.addEventListener("error", () => log("web frame error"), {once: true});
    } else if (s.kind === "video") {
      const el = document.createElement("video");
      el.className = "l"; el.muted = true; el.loop = true; el.playsInline = true; el.autoplay = true; prep(el, t);
      el.addEventListener("playing", () => reveal(el, v), {once: true});
      el.onerror = () => { log("video error " + (el.error && el.error.code) + " for " + v); failed = v; if (loading === v) loading = null; drop(el); };
      document.body.appendChild(el);
      el.src = url;
    } else {
      let img = cache.get(v);  // usually decoded long ago by warm()
      if (!img) { img = new Image(); img.src = url; }
      // decoded before it's shown: the crossfade starts at once instead of stalling on a big PNG
      img.decode().then(() => {
        const el = document.createElement("div");
        el.className = "l"; el.style.backgroundImage = `url("${url}")`; prep(el, t);
        el._img = img;  // keeps the decoded picture alive while it's on screen
        document.body.appendChild(el); reveal(el, v);
      }, () => { log("image error for " + v); failed = v; if (loading === v) loading = null; });
    }
}
let sized = 0;
addEventListener("resize", () => {  // another resolution: the characters are drawn for exact pixels
  clearTimeout(sized);
  sized = setTimeout(() => {
    if (!engine || engine.w === Math.round(innerWidth * devicePixelRatio) && engine.h === Math.round(innerHeight * devicePixelRatio)) return;
    stills.clear();
    if (now && now.ascii) { loading = now.version; show({...now, transition: {style: "none", ms: 0}}); }
  }, 400);
});
async function loop(){
  for (;;) {
    const before = seen, t0 = Date.now();
    await poll();
    // nothing new and an instant answer: an older listener without long polling, or none at all
    if (seen === before && Date.now() - t0 < 200) await new Promise(res => setTimeout(res, 250));
  }
}
log("page up (push), h264=" + (document.createElement("video").canPlayType('video/mp4; codecs="avc1.640033"') || "no")
    + " vp9=" + (document.createElement("video").canPlayType('video/webm; codecs="vp9"') || "no"));
loop();
</script>
"""

def migrate_legacy_project(projects: Path, packs_file: Path | None) -> str:
    """rice / rice-image → livery: move the folder once and repoint pack paths in packs.json.
    Returns the old name that was moved, or "" when there was nothing to do."""
    new = projects / PROJECT
    if new.exists():
        return ""
    for name in LEGACY_PROJECTS:
        old = projects / name
        if not old.is_dir():
            continue
        old.rename(new)
        if packs_file and packs_file.exists():
            data = json.loads(packs_file.read_text(encoding="utf-8"))
            for p in data.get("packs", {}).values():
                for k in ("image", "video"):
                    if p.get(k):
                        p[k] = p[k].replace(f"/{name}/", f"/{PROJECT}/")
            save_json(packs_file, data)
        return name
    return ""

PAGES_STATE = STATE / "pages.json"  # every folder holding a copy of the page (each needs token.js)

SHOWN = STATE / "shown.json"  # per screen, the version its page last put on screen

_token: list[str] = []  # the listener's token for this run, once known

def page_version() -> str:
    import hashlib
    return hashlib.sha1(f"{PAGE}|{ascii_js()}|{LIVERY_PORT}".encode("utf-8")).hexdigest()[:12]

def page_html(screen: str = "main") -> str:
    return (PAGE.replace("%PORT%", str(LIVERY_PORT)).replace("%SCREEN%", screen)
            .replace("%PAGEV%", page_version()))

RELOAD = STATE / "reload.json"  # pages rewritten (a new port, say) that WE must reload once


def mark_rewritten(page: Path) -> None:
    try:
        todo = json.loads(RELOAD.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        todo = []
    key = os.path.normcase(str(page))
    if key not in todo:
        STATE.mkdir(parents=True, exist_ok=True)
        save_json(RELOAD, todo + [key])


def take_rewritten(page: str) -> bool:
    """True once for a page that changed since WE last loaded it (any livery process)."""
    try:
        todo = json.loads(RELOAD.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    key = os.path.normcase(page)
    if key not in todo:
        return False
    save_json(RELOAD, [t for t in todo if t != key])
    return True

def _write_in_place(path: Path, text: str) -> bool:
    with open(path, "a+", encoding="utf-8", newline="\n") as f:
        f.seek(0)
        if f.read() == text:
            return False
        f.seek(0)
        f.truncate()
        f.write(text)
    return True

def current_token(known: list[str]) -> str | None:
    """This run's token: known in the listener; a command-line run reads it from a copy of
    the page the listener already wrote."""
    if _token:
        return _token[0]
    import re
    for folder in known:
        try:
            m = re.search(r'LIVERY_TOKEN = "([^"]+)"', (Path(folder) / "token.js").read_text(encoding="utf-8"))
        except OSError:
            continue
        if m:
            return m.group(1)
    return None

def install_page(folder: Path, screen: str = "main") -> Path:
    """A copy of the page for one screen (a WE project, a Lively library folder…), with the
    current token next to it. Remembered, so a new token reaches every copy."""
    folder.mkdir(parents=True, exist_ok=True)
    page = folder / "index.html"
    _write_in_place(folder / "ascii.js", ascii_js())  # first: the page names its version, so it has to be there
    if _write_in_place(page, page_html(screen)):
        mark_rewritten(page)
    try:
        known = json.loads(PAGES_STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        known = []
    if tok := current_token(known):
        _write_in_place(folder / "token.js", f'window.LIVERY_TOKEN = "{tok}";\n')
    if str(folder) not in known:
        STATE.mkdir(parents=True, exist_ok=True)
        save_json(PAGES_STATE, known + [str(folder)])
    return page

def ensure_project(projects: Path | None = None, screen: str = "main") -> Path:
    """The WE project that shows a screen's images and videos: "livery" for the main screen,
    "livery-NAME" for the others."""
    real = projects is None
    projects = projects or we_projects()
    if moved := migrate_legacy_project(projects, PACKS if real else None):
        print(f"  moved WE project {moved} → {PROJECT}")
    title = PROJECT if screen == "main" else f"{PROJECT}-{screen}"
    dest = projects / title
    for sub in ("images", "videos"):
        (dest / sub).mkdir(parents=True, exist_ok=True)
    page = install_page(dest, screen) if real else dest / "index.html"
    if not real:  # selftest: no state, no token registry
        _write_in_place(dest / "ascii.js", ascii_js())
        _write_in_place(page, page_html(screen))
    pj = dest / "project.json"
    meta = json.loads(pj.read_text(encoding="utf-8")) if pj.exists() else {}
    want = {**meta, "file": "index.html", "title": title, "type": "web"}
    if meta != want:
        pj.write_text(json.dumps(want, indent=2) + "\n", encoding="utf-8")
    return page

def media_root() -> Path:
    """Where `livery image` keeps its copies: the WE project when Wallpaper Engine is the engine
    (its page reads them from there), else LIVERY_HOME/media."""
    try:
        data = load_packs()
    except (OSError, ValueError):
        data = {}
    if engine_of(data) == "we" and we_exe().exists():
        return ensure_project().parent
    root = HOME / "media"
    for sub in ("images", "videos"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    return root

def web_copy(src: Path, screen: str) -> Path:
    """WE's browser loads an iframe only from inside the page's own project folder (a frame
    pointing into the Workshop folder silently never loads) — so a web wallpaper shown in WE
    gets a copy of its folder in that screen's livery project, refreshed when it changes."""
    import hashlib
    import shutil
    proj = we_projects() / (PROJECT if screen == "main" else f"{PROJECT}-{screen}")
    dst = proj / "web" / hashlib.sha1(os.path.normcase(str(src.parent)).encode()).hexdigest()[:10]
    stamp = dst / ".livery-source"
    mark = f"{src.parent}|{int(src.stat().st_mtime)}"
    if not stamp.exists() or stamp.read_text(encoding="utf-8") != mark:
        shutil.copytree(src.parent, dst, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("preview.*", "*.pkg", "*.mp4", "*.webm"))
        stamp.write_text(mark, encoding="utf-8")
    return dst / src.name

def write_current(name: str, pack: dict) -> None:
    """current.json: the pack, and per screen what its page should show. A screen the pack
    doesn't mention keeps what it had (its page sees no new version)."""
    from .screens import pack_screens, shown
    STATE.mkdir(parents=True, exist_ok=True)
    try:
        data = load_packs()
    except (OSError, ValueError):
        data = {}
    try:
        prev = json.loads(config.CURRENT.read_text(encoding="utf-8")).get("screens") or {}
    except (OSError, ValueError):
        prev = {}
    screens = dict(prev)
    for sname, entry in pack_screens(pack, data).items():
        s = shown(entry)
        if live := live_look(pack, data, entry, own=is_own(pack, sname)):  # a WE scene in characters: live.py
            screens[sname] = {"media": entry["wallpaper"], "kind": "live", "version": f"{name}:live{ascii_tag(live)}",
                              "ascii": live}
            continue
        if s and s[0] in PAGE_KINDS:
            media = s[1]
            look = ascii_for(pack, *s, own=is_own(pack, sname))
            if s[0] == "anim":
                screens[sname] = {"media": None, "kind": "anim", "version": f"{name}:{media}{ascii_tag(look)}", "ascii": look}
                continue
            if s[0] == "web" and (pack.get("engine") or engine_of(data)) == "we" and os.path.isfile(media):
                try:
                    media = web_copy(Path(media), sname).as_posix()
                except OSError as e:
                    print(f"  {sname}: copying the web wallpaper into the WE project failed ({e})")
            version = (f"{name}:{os.stat(media).st_mtime_ns}" if os.path.exists(media) else name) + ascii_tag(look)
            screens[sname] = {"media": media, "kind": "web" if s[0] == "web" else media_kind(media),
                              "version": version, **({"ascii": look} if look else {})}
        else:
            screens.pop(sname, None)  # that screen shows a WE project or a page now
    main = screens.get("main") or {}
    save_json(config.CURRENT, {"pack": name, "media": main.get("media"), "kind": main.get("kind"),
                               "version": main.get("version", name), "transition": transition_of(pack, data),
                               "screens": screens})

def is_own(pack: dict, screen: str) -> bool:
    """Did the pack itself put something on this screen (not the monitor's default)?"""
    return screen == "main" or screen in (pack.get("screens") or {})


def screen_image(name: str, pack: dict, data: dict, screen: str) -> tuple[str, str, dict | None] | None:
    """(file, version, ASCII settings or None) of the picture a pack shows on a screen, when it is
    an image — the same version string write_current gives it, so the page can decode it (or draw
    it in characters) ahead under that name."""
    from .screens import pack_screens, shown
    entry = pack_screens(pack, data).get(screen)
    s = shown(entry) if entry else None
    if not s or s[0] != "image" or not os.path.isfile(s[1]) or media_kind(s[1]) != "image":
        return None
    look = ascii_for(pack, *s, own=is_own(pack, screen))
    return s[1], f"{name}:{os.stat(s[1]).st_mtime_ns}{ascii_tag(look)}", look


def preload_list(screen: str) -> list[dict]:
    """Every pack's image for this screen, for the page to decode before it is asked for."""
    try:
        data = load_packs()
    except (OSError, ValueError):
        return []
    out = []
    for name, pack in (data.get("packs") or {}).items():
        try:
            if r := screen_image(name, pack, data, screen):
                out.append({"version": r[1], **({"ascii": r[2]} if r[2] else {})})
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return out


def image_for_version(version: str, screen: str) -> str | None:
    """The file behind a version from preload_list — never a path from the URL."""
    name = version.rpartition(":")[0]
    try:
        data = load_packs()
        pack = (data.get("packs") or {}).get(name)
        r = screen_image(name, pack, data, screen) if pack else None
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return r[0] if r and r[1] == version else None


WAIT_LIMIT = 25.0  # seconds a long-polled /state is held when nothing changes


def wait_change(screen: str, seen: str, pv: str = "", limit: float | None = None) -> None:
    """Hold a /state request until this screen's version is no longer `seen`. Any process
    that switches rewrites current.json, so its mtime is watched (15 ms) and the file re-read
    only when it changed. A page of another version returns at once (it has to reload)."""
    import time
    if pv and pv != page_version():
        return
    end = time.monotonic() + (WAIT_LIMIT if limit is None else limit)
    last = None
    while time.monotonic() < end:
        try:
            m = config.CURRENT.stat().st_mtime_ns
        except OSError:
            m = None
        if m != last:
            try:
                c = json.loads(config.CURRENT.read_text(encoding="utf-8")) if m is not None else {}
                last = m
            except (OSError, ValueError):
                c = None  # half written: look again next tick
            if c is not None:
                per = (c.get("screens") or {}).get(screen)
                if per is None and screen == "main":
                    per = {"version": c.get("version")}
                if (per or {}).get("version") != seen:
                    return
        time.sleep(0.015)


def wait_covered(screen: str, was: bool, limit: float | None = None) -> bool:
    """Is the wallpaper on this screen hidden by windows? Held while the answer stays `was`: the
    page asks only while it animates something. 0.2 ms a look, 10 a second when hidden (so it
    moves again at once), 2 otherwise."""
    import time
    import winwall
    from .screens import displays, rect_of, screen_map
    try:
        n = screen_map(load_packs(), displays()).get(screen, {}).get("n")
        rect = rect_of(n) if n is not None else None
    except (OSError, ValueError):
        rect = None
    end = time.monotonic() + (WAIT_LIMIT if limit is None else limit)
    while rect is not None:
        now = winwall.covered(rect, (0.02, 0.35, 0.65, 0.98))
        if now != was or time.monotonic() > end:
            return now
        time.sleep(0.1 if was else 0.5)
    return False


def request_ok(path_qs: str, host: str | None, token: str) -> bool:
    """Token in ?t= and a loopback Host header (blocks DNS rebinding)."""
    import hmac
    from urllib.parse import parse_qs, urlsplit
    if (host or "").split(":")[0] not in ("127.0.0.1", "localhost"):
        return False
    sent = parse_qs(urlsplit(path_qs).query).get("t", [""])[0]
    return hmac.compare_digest(sent.encode(), token.encode())

def write_token(folder: Path) -> str:
    """A random token per start, written next to the page as token.js (in-place write)."""
    import secrets
    token = secrets.token_urlsafe(24)
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / "token.js", "a+", encoding="utf-8") as f:
        f.seek(0)
        f.truncate()
        f.write(f'window.LIVERY_TOKEN = "{token}";\n')
    return token

def start_token() -> str:
    """A new token for this run, written next to every known copy of the page."""
    import secrets
    token = secrets.token_urlsafe(24)
    _token[:] = [token]
    try:
        known = json.loads(PAGES_STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        known = []
    for folder in known:
        if Path(folder).is_dir():
            try:
                _write_in_place(Path(folder) / "token.js", f'window.LIVERY_TOKEN = "{token}";\n')
            except OSError:
                pass
    return token

def byte_range(header: str | None, size: int) -> tuple[int, int] | None:
    """"bytes=A-B" / "bytes=A-" / "bytes=-N" → (first, last) inclusive; None = whole file.
    Video elements seek and loop with Range requests."""
    if not header or not header.startswith("bytes=") or "," in header or size == 0:
        return None
    a, _, b = header[6:].strip().partition("-")
    try:
        if a == "":
            n = int(b)
            return (max(size - n, 0), size - 1) if n > 0 else None
        first = int(a)
        last = min(int(b), size - 1) if b else size - 1
    except ValueError:
        return None
    return (first, last) if first <= last and first < size else None

def serve_media(port: int = LIVERY_PORT, token: str | None = None):
    """Server for the livery page: /state (which pack) and /media (its image or video, with
    Range support). 127.0.0.1 only, read-only, only the current pack's file — no paths from
    the URL — and only for someone who knows the token from token.js (the wallpaper, not a
    browser). /log lets the page report codec support and playback errors."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from urllib.parse import parse_qs, urlsplit
    import mimetypes
    # Windows' registry can map .js to text/plain, which a browser refuses to run as a script
    for ext, mt in ((".js", "text/javascript"), (".mjs", "text/javascript"), (".css", "text/css"),
                    (".html", "text/html"), (".json", "application/json"), (".svg", "image/svg+xml"),
                    (".wasm", "application/wasm"), (".webm", "video/webm"), (".mp4", "video/mp4")):
        mimetypes.add_type(mt, ext)
    if token is None:
        token = start_token()  # every known copy of the page gets it
        try:
            data = load_packs()
            if engine_of(data) == "we" and we_exe().exists():
                ensure_project()  # the main screen's WE project, token included
        except (OSError, ValueError):
            pass

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _head(self, code, ctype: str, length: int, extra: dict | None = None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Access-Control-Allow-Origin", "*")  # the WE page's origin is "null"
            extra = dict(extra or {})
            self.send_header("Cache-Control", extra.pop("Cache-Control", "no-store"))
            self.send_header("Content-Length", str(length))
            for k, v in extra.items():
                self.send_header(k, v)
            self.end_headers()

        def _send(self, code, body: bytes, ctype: str):
            self._head(code, ctype, len(body))
            self.wfile.write(body)

        def _file(self, path: str, cache: bool = False):
            size = os.path.getsize(path)
            ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
            rng = byte_range(self.headers.get("Range"), size)
            first, last = rng or (0, size - 1)
            extra = {"Accept-Ranges": "bytes"}
            if cache:  # the URL names the file's version: a new file gets a new URL
                extra["Cache-Control"] = "private, max-age=31536000, immutable"
            if rng:
                extra["Content-Range"] = f"bytes {first}-{last}/{size}"
            self._head(206 if rng else 200, ctype, last - first + 1, extra)
            try:
                with open(path, "rb") as f:
                    f.seek(first)
                    left = last - first + 1
                    while left > 0:
                        chunk = f.read(min(left, 1 << 20))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        left -= len(chunk)
            except OSError:
                pass  # the video element dropped the request (seek/loop) — normal

        def do_OPTIONS(self):  # Chromium asks before a page fetches from 127.0.0.1
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Private-Network", "true")
            self.send_header("Access-Control-Allow-Methods", "GET")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def _web(self, path: str) -> None:
            """/web/SCREEN/VERSION/file — a file of the web wallpaper that screen shows now, and
            only from inside its folder. No token: the wallpaper's own relative URLs (scripts,
            images) can't carry one. What leaks is a Workshop wallpaper's public files."""
            from urllib.parse import unquote
            parts = path[len("/web/"):].split("/", 2)
            if len(parts) < 3:
                self._send(404, b"", "text/plain")
                return
            screen, version, rel = unquote(parts[0]), unquote(parts[1]), unquote(parts[2])
            try:
                per = (json.loads(config.CURRENT.read_text(encoding="utf-8")).get("screens") or {}).get(screen) or {}
            except (OSError, ValueError):
                per = {}
            if per.get("kind") != "web" or per.get("version") != version or not per.get("media"):
                self._send(404, b"", "text/plain")
                return
            root = Path(per["media"]).parent.resolve()
            target = (root / (rel or Path(per["media"]).name)).resolve()
            if not target.is_relative_to(root) or not target.is_file():
                self._send(404, b"", "text/plain")
                return
            self._file(str(target))

        def do_GET(self):
            path = self.path.split("?")[0]
            if path == "/ping":  # "is this port a livery listener?" — setup and the board ask
                self._send(200, b"livery", "text/plain")
                return
            if path.startswith("/web/") and (self.headers.get("Host") or "").split(":")[0] in ("127.0.0.1", "localhost"):
                self._web(path)
                return
            if path == "/palette" and (self.headers.get("Host") or "").split(":")[0] in ("127.0.0.1", "localhost"):
                # colors only — nothing secret — so app themes (Spotify) can poll without a token
                from .apps import palette_payload
                try:
                    cur = json.loads(config.CURRENT.read_text(encoding="utf-8")).get("pack")
                    body = json.dumps(palette_payload(load_packs()["packs"][cur])).encode()
                except (OSError, ValueError, KeyError):
                    self._send(404, b"", "text/plain")
                    return
                self._head(200, "application/json", len(body), {"Access-Control-Allow-Private-Network": "true"})
                self.wfile.write(body)
                return
            if not request_ok(self.path, self.headers.get("Host"), token):
                self._send(403, b"", "text/plain")
                return
            q = parse_qs(urlsplit(self.path).query)
            screen = q.get("screen", ["main"])[0]
            if path == "/live":  # the page livery-live shows over a WE scene (live.py)
                import re
                if not re.fullmatch(r"[\w-]{1,40}", screen):
                    self._send(400, b"", "text/plain")
                    return
                html = (Path(__file__).parent / "live.html").read_text(encoding="utf-8")
                body = html.replace("%SCREEN%", json.dumps(screen)[1:-1]).replace("%TOKEN%", token)
                self._send(200, body.encode(), "text/html; charset=utf-8")
                return
            if path == "/ascii.js":
                self._send(200, ascii_js().encode(), "text/javascript; charset=utf-8")
                return
            if path == "/live-state":  # live.html: is the scene on, may its characters show
                if q.get("wait", [""])[0]:
                    wait_live(screen, q["wait"][0])
                self._send(200, json.dumps(live_state(screen)).encode(), "application/json")
                return
            if path == "/state" and q.get("wait", [""])[0]:
                wait_change(screen, q["wait"][0], q.get("pv", [""])[0])
            try:
                cur = json.loads(config.CURRENT.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                cur = {}
            per = (cur.get("screens") or {}).get(screen)
            if per is None and screen == "main":  # state written by an older livery
                per = {"media": cur.get("media") or cur.get("image"), "kind": cur.get("kind"),
                       "version": cur.get("version")}
            per = per or {}
            media = per.get("media")
            if path == "/state":
                body = {"pack": cur.get("pack"), "screen": screen, "page": page_version(),
                        "media": media, "kind": per.get("kind"),
                        "version": per.get("version"), "transition": cur.get("transition"), "ascii": per.get("ascii"),
                        "entry": os.path.basename(media) if media and per.get("kind") == "web" else None,
                        "file_url": Path(media).resolve().as_uri() if media and per.get("kind") == "web" else None,
                        "preload": preload_list(screen)}
                self._send(200, json.dumps(body).encode(), "application/json")
            elif path in ("/media", "/image") and (target := (
                    media if media and q.get("v", [""])[0] in ("", per.get("version"))
                    else image_for_version(q.get("v", [""])[0], screen))) and os.path.isfile(target):
                self._file(target, cache="v=" in self.path)
            elif path == "/covered":  # does a window hide this screen's wallpaper? (animations pause)
                self._send(200, b"1" if wait_covered(screen, q.get("was", ["0"])[0] == "1") else b"0", "text/plain")
            elif path == "/shown":  # the page has this screen's new picture up — see switch.show_we
                v = parse_qs(urlsplit(self.path).query).get("v", [""])[0][:200]
                try:
                    done = json.loads(SHOWN.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    done = {}
                done[screen] = v
                save_json(SHOWN, done)
                self._send(204, b"", "text/plain")
                try:  # how long from the switch (current.json written) to the picture on screen
                    import time
                    ms = (time.time() - config.CURRENT.stat().st_mtime) * 1000
                    print(f"  page {screen}: shown {v.split(':')[0]} ({per.get('kind')}) after {ms:.0f} ms")
                except OSError:
                    pass
            elif path == "/log":
                msg = parse_qs(urlsplit(self.path).query).get("msg", [""])[0][:200]
                print("  page:", msg)
                self._send(204, b"", "text/plain")
            else:
                self._send(404, b"", "text/plain")

    class Exclusive(ThreadingHTTPServer):
        # http.server sets SO_REUSEADDR, and on Windows that lets a second listener bind the
        # same port beside a running one; exclusive use makes the second one fail instead
        allow_reuse_address = False

        def handle_error(self, request, client_address):
            # A page that goes away mid-answer (WE reloading it, a long poll cut off) is normal,
            # not worth a traceback in listen.log.
            if isinstance(sys.exc_info()[1], (ConnectionAbortedError, ConnectionResetError, BrokenPipeError)):
                return
            super().handle_error(request, client_address)

        def server_bind(self):
            import socket
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            super().server_bind()

    return Exclusive(("127.0.0.1", port), H)
