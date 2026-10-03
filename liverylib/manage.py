"""Adding, editing and listing packs; hotkey slots."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from . import config
from .config import *  # noqa: F401,F403
from .page import *  # noqa: F401,F403
from .switch import *  # noqa: F401,F403
from .bake import BakeError, to_webm


def workshop_file(item: str) -> str:
    """Workshop id (or a wallpaper folder) → the file WE opens (the "file" in project.json)."""
    folder = Path(item) if Path(item).is_dir() else (
        workshop_dir() / item)
    pj = folder / "project.json"
    if not pj.exists():
        sys.exit(f"no wallpaper {item} ({pj} missing) — subscribe to it in WE first")
    meta = json.loads(pj.read_text(encoding="utf-8"))
    target = folder / meta.get("file", "")
    if meta.get("type", "").lower() == "scene" or target.suffix == ".json":
        pkg = folder / "scene.pkg"  # WE opens scenes through scene.pkg when there is one
        target = pkg if pkg.exists() else target
    if not target.is_file():
        sys.exit(f"no wallpaper file found in {folder}")
    return target.as_posix()

def preview_theme(folder: Path) -> dict | None:
    preview = next((p for p in sorted(folder.glob("preview.*"))
                    if p.suffix.lower() in (".gif", ".jpg", ".jpeg", ".png")), None)
    if not preview:
        return None
    import palette
    print(f"palette computed from {preview.name} — fix any color with `livery color` if needed")
    return palette.derive(palette.load_pixels(str(preview)))["theme"]

def video_frame(video: Path, out: Path, at: float = 1.0) -> Path:
    """One frame of a video as PNG (ffmpeg) — for the palette."""
    out.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", str(at), "-i", str(video),
                        "-frames:v", "1", str(out)], capture_output=True, text=True, timeout=60)
    if r.returncode != 0 or not out.exists():
        raise RuntimeError(f"ffmpeg could not read a frame of {video}: {r.stderr.strip()[-200:]}")
    return out

def add(name: str, key: str | None, item: str | None = None) -> None:
    """New pack from a WE wallpaper: a Workshop id, or without one, whatever is on the main
    monitor right now. A video wallpaper becomes a "video" pack (played by the livery page —
    no WE reloads); a scene stays a WE pack until it is baked (livery bake). Palette from the
    wallpaper's preview (palette.py)."""
    data = load_packs()
    if name in data["packs"]:
        sys.exit(f"pack {name!r} already exists")
    wall = workshop_file(item) if item else we_current(we_exe().parent / "config.json").get(data["monitor"])
    if not wall:
        sys.exit(f"WE has no wallpaper on {data['monitor']}")
    theme = preview_theme(Path(wall).parent)
    if theme is None:
        theme_file = termwall_dir() / "theme.json"
        theme = (json.loads(theme_file.read_text(encoding="utf-8")) if theme_file.exists()
                 else next(iter(data["packs"].values()))["theme"])
        print("no preview image — palette copied from the current one")
    kind = ("video" if media_kind(wall) == "video" else
            "web" if Path(wall).suffix.lower() in (".html", ".htm") else "wallpaper")
    if kind == "video":  # the page can't play Workshop H.264 — keep a VP9 copy in the project
        try:
            wall = to_webm(Path(wall), media_root() / "videos" / f"{name}.webm").as_posix()
        except BakeError as e:
            sys.exit(str(e))
    data["packs"][name] = {"key": None, kind: wall, "theme": {k: theme[k] for k in THEME_KEYS}}
    assign_key(data, name, key)
    save_json(PACKS, validate(data))
    print(f"added {name} ({data['packs'][name]['key'] or 'stash'}, {kind}): {wall}")
    if kind == "wallpaper":
        print(f"a WE scene reloads WE when you switch to or from it (it plays live, full quality); "
              f"`livery bake {name}` records it into a loop instead — instant, but a scene rarely repeats exactly")
    elif kind == "web":
        print("a web wallpaper runs inside livery's page — switching needs no reload "
              "(its WE settings panel doesn't apply there)")

def add_media(name: str, src: Path, key: str | None) -> None:
    """Pack from a plain image or video file, copied into the livery project (images/ or
    videos/; images larger than the monitor are scaled down). Palette from the picture (a
    frame, for a video)."""
    import shutil
    import palette
    data = load_packs()
    if name in data["packs"]:
        sys.exit(f"pack {name!r} already exists")
    ext = src.suffix.lower()
    if not src.is_file() or ext not in IMAGE_EXTS + VIDEO_EXTS:
        sys.exit(f"not an image or a video: {src}")
    root = media_root()
    if ext in VIDEO_EXTS:
        try:
            dest = to_webm(src, root / "videos" / f"{name}.webm")  # the page plays VP9, not H.264
        except BakeError as e:
            sys.exit(str(e))
        pixels_from = video_frame(dest, STATE / "frame.png")
        entry = {"video": dest.as_posix()}
    else:
        dest = root / "images" / (name + ext)
        if not fit_image(src, dest.with_suffix(".png")):
            shutil.copyfile(src, dest)
        else:
            dest = dest.with_suffix(".png")
        pixels_from = dest
        entry = {"image": dest.as_posix()}
    theme = palette.derive(palette.load_pixels(str(pixels_from)))["theme"]
    data["packs"][name] = {"key": None, **entry, "theme": theme}
    assign_key(data, name, key)
    save_json(PACKS, validate(data))
    print(f"added {name} ({data['packs'][name]['key'] or 'stash'}): {dest}")
    print("palette:", json.dumps(theme))

def assign_key(data: dict, name: str, key: str | None) -> list[str]:
    """Give a pack a hotkey. The pack that had it is NOT deleted — it only loses the key
    and stays in the stash (no "key" in packs.json), from where `livery key` brings it back."""
    if key and key.lower() not in STASH_WORDS:
        key = canonical(key)
        if key not in hotkeys(data):
            raise ValueError(f"{key} is not a hotkey slot ({', '.join(hotkeys(data))}) — see `livery hotkeys`")
    else:
        key = None
    moved = []
    if key:
        for other, p in data["packs"].items():
            if other != name and p.get("key") and canonical(p["key"]) == key:
                p["key"] = None
                moved.append(other)
    data["packs"][name]["key"] = key
    for m in moved:
        print(f"  {m} → stash (freed {key})")
    return moved

def set_key(name: str, key: str | None) -> None:
    data = load_packs()
    if name not in data["packs"]:
        sys.exit(f"no pack {name!r}")
    try:
        assign_key(data, name, key)
    except ValueError as e:
        sys.exit(str(e))
    save_json(PACKS, validate(data))
    print(f"{name}: {data['packs'][name]['key'] or 'stash'}")

def set_hotkeys(data: dict, new: list[str], drop: int | None = None) -> list[str]:
    """Replace the slot list; packs follow by slot NUMBER (slot 3 stays slot 3). A pack whose
    slot no longer exists — the list got shorter, or slot `drop` (0-based) was removed and the
    rest moved up — goes to the stash. Returns the stashed pack names."""
    new = [canonical(c) for c in new]
    if not 1 <= len(new) <= MAX_SLOTS or len(set(new)) != len(new):
        raise ValueError(f"need 1–{MAX_SLOTS} different combos")
    old = hotkeys(data)
    stashed = []
    for name, p in data["packs"].items():
        if p.get("key"):
            i = old.index(canonical(p["key"]))
            if drop is not None:
                i = None if i == drop else (i - 1 if i > drop else i)
            if i is not None and i < len(new):
                p["key"] = new[i]
            else:
                p["key"] = None
                stashed.append(name)
    data["hotkeys"] = new
    validate(data)
    return stashed

HOTKEYS_USAGE = ("usage: livery hotkeys                   list the slots\n"
                 f"       livery hotkeys PRESET [N]        {' / '.join(PRESETS)}, N slots (default: as many as now)\n"
                 "       livery hotkeys set N COMBO       slot N (N = count + 1 adds one)\n"
                 "       livery hotkeys add COMBO         a new slot at the end\n"
                 "       livery hotkeys remove N          drop slot N; its pack goes to the stash")

def cmd_hotkeys(args: list[str]) -> None:
    data = load_packs()
    slots = hotkeys(data)
    try:
        if args and args[0] in PRESETS:
            n = int(args[1]) if len(args) > 1 else min(len(slots), len(PRESETS[args[0]]))
            stashed = set_hotkeys(data, preset(args[0], n))
        elif len(args) == 3 and args[0] == "set" and args[1].isdigit() and 1 <= int(args[1]) <= len(slots) + 1:
            i = int(args[1]) - 1
            stashed = set_hotkeys(data, slots[:i] + [args[2]] + slots[i + 1:])
        elif len(args) == 2 and args[0] == "add":
            stashed = set_hotkeys(data, slots + [args[1]])
        elif len(args) == 2 and args[0] == "remove" and args[1].isdigit() and 1 <= int(args[1]) <= len(slots):
            i = int(args[1]) - 1
            stashed = set_hotkeys(data, slots[:i] + slots[i + 1:], drop=i)
        elif args:
            sys.exit(HOTKEYS_USAGE)
        else:
            stashed = None
    except ValueError as e:
        sys.exit(str(e))
    if stashed is not None:
        save_json(PACKS, data)
        if stashed:
            print("  to the stash (no slot left):", ", ".join(stashed))
    by_key = {canonical(p["key"]): n for n, p in data["packs"].items() if p.get("key")}
    for i, k in enumerate(hotkeys(data), 1):
        print(f"  {i:<3}{k:18} {by_key.get(k, '—')}")
    print(f"presets: {', '.join(PRESETS)}; add / remove / set N COMBO   (the listener picks changes up by itself)")

def fit_image(src: Path, dst: Path, size: tuple[int, int] | None = None) -> bool:
    """An image larger than the monitor → scaled down to "cover" it (PNG, bicubic). A 29 MB
    7000 px file would be decoded by WE on every switch. False = no need to scale."""
    if size is None:
        try:
            import winwall
            dw = winwall.DesktopWallpaper()
            try:
                r = max(dw.monitors(), key=lambda m: m["area"])["rect"]
            finally:
                dw.close()
            size = (r[2] - r[0], r[3] - r[1])
        except Exception:
            size = (2560, 1440)
    ps = ("Add-Type -AssemblyName System.Drawing; $i=[System.Drawing.Image]::FromFile($env:LIVERY_SRC); "
          "$s=[Math]::Max([double]$env:LIVERY_W/$i.Width,[double]$env:LIVERY_H/$i.Height); "
          "if ($s -ge 1) { $i.Dispose(); 'small'; exit } "
          "$w=[int][Math]::Round($i.Width*$s); $h=[int][Math]::Round($i.Height*$s); "
          "$b=New-Object System.Drawing.Bitmap $w,$h; $g=[System.Drawing.Graphics]::FromImage($b); "
          "$g.InterpolationMode='HighQualityBicubic'; $g.PixelOffsetMode='HighQuality'; $g.DrawImage($i,0,0,$w,$h); "
          "$b.Save($env:LIVERY_DST,[System.Drawing.Imaging.ImageFormat]::Png); $g.Dispose(); $b.Dispose(); $i.Dispose(); \"$w`x$h\"")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=120,
                       env={**os.environ, "LIVERY_SRC": str(src), "LIVERY_DST": str(dst),
                            "LIVERY_W": str(size[0]), "LIVERY_H": str(size[1])})
    out = r.stdout.strip()
    if r.returncode != 0 or out in ("", "small") or not dst.exists():
        return False
    print(f"  scaled down to {out} (monitor {size[0]}×{size[1]})")
    return True

def set_color(name: str, key: str, value: str) -> None:
    """Fix one pack color (e.g. accent=#...) or the LED color (led=#..., "led=" removes it)."""
    data = load_packs()
    if name not in data["packs"]:
        sys.exit(f"no pack {name!r}")
    p = data["packs"][name]
    if key == "led":
        if value in ("", "none", "-"):
            p.pop("led", None)
        else:
            p["led"] = value
    elif key in THEME_KEYS:
        p["theme"][key] = value
    else:
        sys.exit(f"unknown color {key!r}; there are: {', '.join(THEME_KEYS)}, led")
    save_json(PACKS, validate(data))
    print(f"{name}: {key} = {value or '—'}")

def set_transition(name: str, style: str, ms: int | None = None) -> None:
    """How the page brings a pack in; NAME "all" sets the default for every pack."""
    data = load_packs()
    if style not in TRANSITIONS:
        sys.exit(f"style is one of: {', '.join(TRANSITIONS)}")
    t = {"style": style, **({"ms": ms} if ms is not None else {})}
    if name == "all":
        data["transition"] = t
    elif name in data["packs"]:
        data["packs"][name]["transition"] = t
    else:
        sys.exit(f"no pack {name!r}")
    save_json(PACKS, validate(data))
    print(f"{name}: {style}" + (f" {ms} ms" if ms is not None else ""))


def cmd_mute(args: list[str]) -> None:
    """livery mute [on|off] — wallpaper sound. On: kept muted after every engine reload."""
    data = load_packs()
    if not args:
        print(f"mute: {'on' if data.get('mute') else 'off'}   (livery mute on|off)")
        return
    if args[0] not in ("on", "off"):
        sys.exit("livery mute on|off")
    on = args[0] == "on"
    data["mute"] = on
    save_json(PACKS, validate(data))
    print(f"mute {args[0]}: {set_mute(data, on)}")


def cmd_port(args: list[str]) -> None:
    """livery port [N|auto] — the listener's local port (the wallpaper page talks to it)."""
    data = load_packs()
    if not args:
        owner = port_owner(LIVERY_PORT)
        print(f"port {LIVERY_PORT}: " + {"livery": "the livery listener answers",
                                        "free": "free — the listener is not running",
                                        "other": "TAKEN BY ANOTHER PROGRAM — run `livery port auto`"}[owner])
        return
    if args[0] == "auto":
        port = LIVERY_PORT if port_owner(LIVERY_PORT) in ("livery", "free") else free_port(DEFAULT_PORT)
    elif args[0].isdigit():
        port = int(args[0])
    else:
        sys.exit("livery port N|auto")
    data["port"] = port
    save_json(PACKS, validate(data))
    print(f"port {port} saved — restart the listener (log off and on, or: livery restart)")


def cmd_engine(args: list[str]) -> None:
    """livery engine [we|lively|windows] — who shows the wallpapers."""
    data = load_packs()
    if not args:
        print(f"engine: {engine_of(data)}   (we | lively | windows)")
        for n, p in data["packs"].items():
            if p.get("engine"):
                print(f"  {n}: {p['engine']}")
        return
    if len(args) == 2 and args[0] in data["packs"]:  # one pack's own engine
        p = data["packs"][args[0]]
        if args[1] == "default":
            p.pop("engine", None)
        elif args[1] in ENGINES:
            p["engine"] = args[1]
        else:
            sys.exit(f"engine is one of {', '.join(ENGINES)} or default")
        save_json(PACKS, validate(data))
        print(f"{args[0]}: {p.get('engine', 'default (' + engine_of(data) + ')')}"
              + (" — WE plays its live scene (no baked loop)" if p.get("engine") == "we" and p.get("wallpaper") else ""))
        return
    if args[0] not in ENGINES:
        sys.exit(f"engine is one of {', '.join(ENGINES)}")
    data.pop("host", None)
    data["engine"] = args[0]
    save_json(PACKS, validate(data))
    hint = {"windows": "images only; close Wallpaper Engine / Lively so they don't cover it",
            "lively": "images, videos and web pages; baked WE scenes play as videos, unbaked ones don't",
            "we": "Wallpaper Engine plays everything, its own projects too"}[args[0]]
    print(f"engine: {args[0]} — {hint}. Apply a pack to see it.")


def cmd_screens(args: list[str]) -> None:
    """livery screens                 → the monitors, their names and every engine's number
       livery screens name NAME N     → call display N "NAME" (then use it in packs)"""
    from .screens import displays, screen_map
    data = load_packs()
    if len(args) == 3 and args[0] == "name" and args[2].isdigit():
        data.setdefault("screens", {})[args[1]] = int(args[2])
        save_json(PACKS, validate(data))
    elif args:
        sys.exit("usage: livery screens | livery screens name NAME N")
    present = displays()
    by_n = {s["n"]: name for name, s in screen_map(data, present).items()}
    smap = screen_map(data, present)
    print(f"engine: {engine_of(data)}")
    for d in present:
        name = by_n.get(d["n"], "")
        s = smap.get(name, {})
        where = "left" if d["rect"][0] < 0 else "right" if d["rect"][0] > 0 else "origin"
        print(f"  display {d['n']}  {name:10} {d['w']}×{d['h']} at {d['rect'][0]},{d['rect'][1]} ({where})"
              f"{'  primary' if d['primary'] else ''}   WE {s.get('we', '?')}  Lively {s.get('lively', '?')}")


def place(name: str, screen: str, file: str | None) -> None:
    """livery place PACK SCREEN FILE|none — what a pack shows on one screen. The kind comes from
    the file: an image, a video, an .html page, or a WE project (project.json / scene.pkg)."""
    data = load_packs()
    p = data["packs"].get(name)
    if p is None:
        sys.exit(f"no pack {name!r}")
    if file is None:
        (p.get("screens") or {}).pop(screen, None)
        if not p.get("screens"):
            p.pop("screens", None)
    else:
        web = file.lower().startswith("web:")  # web:PATH = a web wallpaper inside livery's page
        f = Path(file[4:] if web else file)
        ext = f.suffix.lower()
        kind = ("image" if ext in IMAGE_EXTS else "video" if ext in VIDEO_EXTS else
                ("web" if web else "page") if ext in (".html", ".htm") else
                "wallpaper" if ext in (".pkg", ".json", ".mp4") else None)
        if kind is None or not f.exists():
            sys.exit(f"not an image, video, .html page (web:PATH = inside livery's page) or WE project: {file}")
        if screen == "main":
            for k in ("image", "video", "web", "wallpaper", "page"):
                p.pop(k, None)
            p[kind] = f.as_posix()
        else:
            p.setdefault("screens", {})[screen] = {kind: f.as_posix()}
    save_json(PACKS, validate(data))
    print(f"{name} on {screen}: {file or 'left alone'}")
    if file and screen != "main":
        warn = clash(p["theme"], screen_pixels(kind, f.as_posix()))
        if warn:
            print(f"  warning: {screen} may clash with the palette: {warn}. `livery palette {name} all` computes "
                  "the palette from every screen instead.")


def screen_pixels(kind: str, path: str) -> list | None:
    """Pixels to compute a palette from, for anything a screen can show: the image, a frame
    of the video, else the wallpaper folder's preview (Workshop scenes and web wallpapers)."""
    import palette
    p = Path(path)
    try:
        if kind == "image":
            return palette.load_pixels(path)
        if kind == "video":
            return palette.load_pixels(str(video_frame(p, STATE / "frame-screen.png")))
        prev = next((x for x in sorted(p.parent.glob("preview.*"))
                     if x.suffix.lower() in (".gif", ".jpg", ".jpeg", ".png")), None)
        return palette.load_pixels(str(prev)) if prev else None
    except (RuntimeError, OSError):
        return None


def weighted_pixels(sources: list[tuple[list, float]]) -> list:
    """Pixel lists merged so each counts by its weight (a screen's area), not its sample size."""
    sources = [(px, w) for px, w in sources if px]
    if not sources:
        return []
    total = max(len(px) for px, _ in sources) * len(sources)
    wsum = sum(w for _, w in sources)
    out: list = []
    for px, w in sources:
        n = max(1, round(total * w / wsum))
        step = len(px) / n
        out += [px[int(i * step) % len(px)] for i in range(n)]
    return out


def pack_pixel_sources(pack: dict, data: dict, which: str = "all") -> list[tuple[str, list, float]]:
    """(screen, pixels, area) for every screen the pack itself fills — a screen's default
    (termwall, say) isn't part of the pack's look."""
    from .screens import displays, pack_screens, screen_map, shown
    try:
        present = displays()
    except Exception:
        present = []
    areas = {d["n"]: d["w"] * d["h"] for d in present}
    smap = screen_map(data, present)
    own = set(pack.get("screens") or {}) | ({"main"} if pack_source(pack) else set())
    out = []
    for sname, entry in pack_screens(pack, data).items():
        if sname not in own or (which == "main" and sname != "main"):
            continue
        what = shown(entry)
        px = screen_pixels(*what) if what else None
        if px:
            out.append((sname, px, float(areas.get(smap.get(sname, {}).get("n"), 1))))
    return out


def screen_grab_pixels(n: int, wait: float = 60.0) -> list:
    """What display n really shows right now, once nothing covers it (waits up to `wait` s
    for Win+D) — for wallpapers whose Workshop preview differs from how they render."""
    import time
    import winwall
    from .screens import rect_of
    rect = rect_of(n, work=True)  # without the taskbar: its icons would count as wallpaper colors
    if rect is None:
        sys.exit(f"no display {n}")
    end = time.monotonic() + wait
    told = False
    while (cover := winwall.covering_windows(rect)):
        if time.monotonic() > end:
            sys.exit(f"display {n} stayed covered by {', '.join(cover[:3])}")
        if not told:
            print(f"show the desktop (Win+D) — waiting up to {wait:.0f} s for display {n}…")
            told = True
        time.sleep(1)
    time.sleep(0.5)  # let the wallpaper repaint after the windows go
    w, h, bgra = winwall.grab(rect)
    step = max(1, (w * h) // 20000) * 4  # ~20k pixels is plenty for k-means
    return [(bgra[i + 2], bgra[i + 1], bgra[i]) for i in range(0, len(bgra) - 3, step)]


def cmd_palette(name: str, which: str = "all") -> None:
    """livery palette PACK [all|main|screen] — recompute the palette: from every screen the
    pack fills (weighted by monitor area), from the main screen only, or from what the main
    screen really shows now (the pack must be on it; for previews that lie)."""
    import palette
    from .screens import main_display
    data = load_packs()
    p = data["packs"].get(name)
    if p is None:
        sys.exit(f"no pack {name!r}")
    if which not in ("all", "main", "screen"):
        sys.exit("usage: livery palette PACK [all|main|screen]")
    if which == "screen":
        try:
            cur = json.loads(config.CURRENT.read_text(encoding="utf-8")).get("pack")
        except (OSError, ValueError):
            cur = None
        if cur != name:
            sys.exit(f"{name} is not on screen — apply it first (livery apply {name})")
        sources = [("the screen", screen_grab_pixels(main_display(data)), 1.0)]
    else:
        sources = pack_pixel_sources(p, data, which)
    px = weighted_pixels([(s[1], s[2]) for s in sources])
    if not px:
        sys.exit(f"{name}: nothing to compute a palette from")
    new = palette.derive(px)["theme"]
    for k in THEME_KEYS:
        print(f"  {k:10} {p['theme'][k]} → {new[k]}")
    p["theme"] = {k: new[k] for k in THEME_KEYS}
    save_json(PACKS, validate(data))
    print(f"{name}: palette from {', '.join(s[0] for s in sources)} — apply the pack to see it")


def clash(theme: dict, pixels: list) -> str | None:
    """A screen's picture vs the pack's palette: warn when both are clearly colored and their
    accents sit far apart on the color wheel (> 60°)."""
    import math
    import palette
    if not pixels:
        return None
    other = palette.derive(pixels)["theme"]["accent"]
    _, c1, h1 = palette.hex_to_lch(theme["accent"])
    _, c2, h2 = palette.hex_to_lch(other)
    if c1 > 0.04 and c2 > 0.04 and palette.hue_gap(h1, h2) > math.radians(60):
        return f"its accent {other} is far from the palette's {theme['accent']}"
    return None


def remove(name: str) -> None:
    data = load_packs()
    if data["packs"].pop(name, None) is None:
        sys.exit(f"no pack {name!r}")
    save_json(PACKS, data)
    print(f"removed {name}")

def cmd_list() -> None:
    data = load_packs()
    print(f"main monitor: {data['monitor']}")

    def row(n, p, key):
        t = p["theme"]
        src = pack_source(p)
        gone = "" if not src or os.path.exists(src) else "  file missing (unsubscribed?)"
        kind = {"image": "img", "video": "vid", "baked": "bak", "scene": "we ", "screens": "scr", "web": "web"}[pack_kind(p)]
        more = f"  +{', '.join(p['screens'])}" if p.get("screens") else ""
        print(f"  {key:16} {kind} {n:12} {t['bg']} {t['accent']} {t['secondary']}{more}{gone}")

    by_key = {canonical(p["key"]): (n, p) for n, p in data["packs"].items() if p.get("key")}
    for k in hotkeys(data):
        if k in by_key:
            row(by_key[k][0], by_key[k][1], k)
        else:
            print(f"  {k:16} —")
    stash = [(n, p) for n, p in data["packs"].items() if not p.get("key")]
    if stash:
        print("stash (`livery key NAME KEY` brings one back):")
        for n, p in stash:
            row(n, p, "")
