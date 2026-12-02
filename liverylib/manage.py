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
from .ascii import ascii_on
from .bake import BakeError, to_webm
from .screens import KINDS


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
    elif len(args) >= 2 and args[0] == "default":
        return screen_default(args[1], None if len(args) < 3 or args[2] == "none" else " ".join(args[2:]))
    elif len(args) == 2 and args[0] == "main" and args[1].isdigit():
        return set_main_screen(int(args[1]))
    elif len(args) == 2 and args[0] == "forget":
        return forget_screen(args[1])
    elif args == ["identify"]:
        from .screens import identify
        identify()
        return
    elif args:
        sys.exit("usage: livery screens [name NAME N | main N | default SCREEN WHAT|none | forget NAME | identify]")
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


def resolve_content(spec: str, data: dict) -> tuple[str, str]:
    """What a screen should show, from whatever the user typed -> (kind, path): a picture or
    video file, an .html page, `web:PATH` (a web wallpaper inside livery's page), `anim:NAME` (an
    ASCII animation), a Workshop id or link, a wallpaper folder, or the word "termwall". A video for Wallpaper Engine's page
    is converted to VP9 once (its browser plays no H.264)."""
    s = spec.strip().strip('"').strip("'")
    if not s:
        raise ValueError("nothing given")
    if s.lower() == "termwall":
        page = termwall_dir() / "index.html"
        if not page.exists():
            raise ValueError(f"termwall not found ({page}) — get it from github.com/PantoYT/termwall "
                             'and set "termwall" in packs.json, or run livery setup')
        return "page", page.as_posix()
    if s.lower().startswith("anim:"):
        from .ascii import ANIMATIONS
        a = s[5:].strip().lower()
        if a not in ANIMATIONS:
            raise ValueError(f"no animation {a!r}; there are: {', '.join(ANIMATIONS)}")
        return "anim", a
    if "id=" in s and "steam" in s.lower():  # a pasted Workshop link
        s = s.split("id=", 1)[1].split("&", 1)[0]
    web = s.lower().startswith("web:")
    if web:
        s = s[4:].strip().strip('"')
    if s.isdigit() or Path(s).is_dir():  # a Workshop id or a wallpaper folder
        folder = Path(s) if Path(s).is_dir() else workshop_dir() / s
        if not (folder / "project.json").exists():
            raise ValueError(f"no Wallpaper Engine wallpaper {s} ({folder / 'project.json'} missing) — "
                             "subscribe to it in Wallpaper Engine first")
        meta = json.loads((folder / "project.json").read_text(encoding="utf-8"))
        target = folder / meta.get("file", "")
        typ = meta.get("type", "").lower()
        if typ == "web" and target.is_file():
            return "web", target.as_posix()
        if typ == "video" and target.is_file():
            s = str(target)  # a video wallpaper: handled like any video file below
        else:
            pkg = folder / "scene.pkg"
            return "wallpaper", (pkg if pkg.exists() else target).as_posix()
    f = Path(s)
    if not f.is_file():
        raise ValueError(f"no such file: {s}  (in Explorer: right-click the file, Copy as path)")
    ext = f.suffix.lower()
    if ext in IMAGE_EXTS:
        return "image", f.as_posix()
    if ext in VIDEO_EXTS:
        if engine_of(data) == "we" and ext != ".webm":
            import hashlib
            out = media_root() / "videos" / f"{f.stem}-{hashlib.sha1(str(f).encode()).hexdigest()[:6]}.webm"
            try:
                if not out.exists():
                    to_webm(f, out)
            except BakeError as e:
                raise ValueError(str(e)) from None
            return "video", out.as_posix()
        return "video", f.as_posix()
    if ext in (".html", ".htm"):
        return ("web" if web else "page"), f.as_posix()
    if ext in (".pkg", ".json"):
        return "wallpaper", f.as_posix()
    raise ValueError(f"{f.name}: not a picture ({', '.join(IMAGE_EXTS)}), a video ({', '.join(VIDEO_EXTS)}), "
                     "an .html page, a Workshop id or a wallpaper folder")


def _screen_names(data: dict) -> list[str]:
    from .screens import displays, screen_map
    return list(screen_map(data, displays()))


def place(name: str, screen: str, file: str | None) -> None:
    """livery place PACK SCREEN WHAT|none — what a pack shows on one screen (resolve_content
    lists what WHAT can be). none = the screen's default (nothing, when it has none)."""
    data = load_packs()
    p = data["packs"].get(name)
    if p is None:
        sys.exit(f"no pack {name!r}; there are: {', '.join(data['packs'])}")
    names = _screen_names(data)
    if screen not in names:
        sys.exit(f"no screen {screen!r}; there are: {', '.join(names)}")
    kind = path = None
    if file is None:
        if screen == "main":
            sys.exit("the main screen always shows the pack's own wallpaper — give it something else instead")
        (p.get("screens") or {}).pop(screen, None)
        if not p.get("screens"):
            p.pop("screens", None)
    else:
        try:
            kind, path = resolve_content(file, data)
        except ValueError as e:
            sys.exit(f"error: {e}")
        if screen == "main":
            for k in KINDS:
                p.pop(k, None)
            p[kind] = path
        else:
            p.setdefault("screens", {})[screen] = {kind: path}
    save_json(PACKS, validate(data))
    print(f"{name} on {screen}: {f'{kind} {path}' if kind else 'the screen default'}")
    if kind and screen != "main":
        warn = clash(p["theme"], screen_pixels(kind, path))
        if warn:
            print(f"  warning: {screen} may clash with the palette: {warn}. `livery palette {name} all` computes "
                  "the palette from every screen instead.")
    try:
        if json.loads(config.CURRENT.read_text(encoding="utf-8")).get("pack") == name:
            print("  it is the current pack — apply it again to see the change")
    except (OSError, ValueError):
        pass


def screen_default(screen: str, what: str | None) -> None:
    """livery screens default SCREEN WHAT|none — what a screen shows whenever a pack doesn't
    say (termwall on the side monitor, say)."""
    from .screens import displays, screen_map
    data = load_packs()
    smap = screen_map(data, displays())
    if screen not in smap:
        sys.exit(f"no screen {screen!r}; there are: {', '.join(smap)}")
    if screen == "main":
        sys.exit("the main screen shows each pack's own wallpaper — defaults are for the other screens")
    screens = data.setdefault("screens", {})
    old = screens.get(screen)
    entry = dict(old) if isinstance(old, dict) else {"display": smap[screen]["n"]}
    if what is None:
        entry.pop("default", None)
    else:
        try:
            kind, path = resolve_content(what, data)
        except ValueError as e:
            sys.exit(f"error: {e}")
        entry["default"] = {kind: path}
    # a bare display number when nothing else is left (displayN screens need no entry at all)
    if set(entry) == {"display"}:
        if screen.startswith("display") and screen[7:] == str(entry["display"]):
            screens.pop(screen, None)
        else:
            screens[screen] = entry["display"]
    else:
        screens[screen] = entry
    save_json(PACKS, validate(data))
    shown_now = next(iter(entry["default"].items())) if entry.get("default") else None
    print(f"{screen} default: {f'{shown_now[0]} {shown_now[1]}' if shown_now else 'nothing'}")


def set_main_screen(n: int) -> None:
    """livery screens main N — which display shows the packs' own wallpapers."""
    from .screens import displays
    data = load_packs()
    present = [d["n"] for d in displays()]
    if n not in present:
        sys.exit(f"no display {n}; there are: {', '.join(map(str, present))}")
    screens = data.setdefault("screens", {})
    for name, v in list(screens.items()):  # a named screen on that display would be filled twice
        if name != "main" and (v.get("display") if isinstance(v, dict) else v) == n:
            sys.exit(f"display {n} is the screen {name!r} — forget it first: livery screens forget {name}")
    screens["main"] = n
    data["monitor"] = f"Monitor{n - 1}"
    save_json(PACKS, validate(data))
    print(f"main screen: display {n}")


def forget_screen(name: str) -> None:
    """livery screens forget NAME — drop a screen's name and default; packs' entries for it go too."""
    data = load_packs()
    if name == "main" or name not in (data.get("screens") or {}):
        sys.exit(f"{name!r} is not a named screen")
    data["screens"].pop(name)
    for p in data["packs"].values():
        (p.get("screens") or {}).pop(name, None)
        if p.get("screens") == {}:
            p.pop("screens")
    save_json(PACKS, validate(data))
    print(f"forgot screen {name}")


def screen_pixels(kind: str, path: str) -> list | None:
    """Pixels to compute a palette from, for anything a screen can show: the image, a frame
    of the video, else the wallpaper folder's preview (Workshop scenes and web wallpapers)."""
    import palette
    if kind == "anim":
        return None  # no picture: an animation takes the pack's colors, not the other way round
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
        gone = "  file missing (unsubscribed?)" if source_missing(p) else ""
        kind = {"image": "img", "video": "vid", "baked": "bak", "scene": "we ", "screens": "scr", "web": "web", "anim": "asc"}[pack_kind(p)]
        more = f"  +{', '.join(p['screens'])}" if p.get("screens") else ""
        if ascii_on(p) and not p.get("anim"):
            more += "  ascii"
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


LED_BUILTIN = ("openrgb", "wled")


def led_names() -> list[str]:
    """Built-in LED drivers plus plugin files that have led() or set_color()."""
    from .apps import load_plugin, plugin_names
    out = list(LED_BUILTIN)
    for name in plugin_names():
        try:
            mod = load_plugin(name)
            # an app plugin (apply) may have its own set_color — that one isn't a light
            if hasattr(mod, "led") or hasattr(mod, "set_color") and not hasattr(mod, "apply"):
                out.append(name)
        except Exception:
            pass
    return out


def cmd_leds(args: list[str]) -> None:
    """livery leds                     → which lights follow the palette
       livery leds on|off NAME         → openrgb, wled or an LED plugin
       livery leds wled HOST [BRI]     → the WLED strip's address (and brightness 1-255)
       livery leds role NAME ROLE      → which palette color it shows (accent, secondary, ...)"""
    data = load_packs()
    on = data.setdefault("leds", [])
    if not args:
        for n in dict.fromkeys(list(LED_BUILTIN) + on):
            role = (data.get("led_roles") or {}).get(n, "accent")
            extra = f"  {data['wled'].get('host')}" if n == "wled" and data.get("wled") else ""
            print(f"  {n:10} {'on ' if n in on else 'off'}  {role}{extra}")
        return
    if args[0] in ("on", "off") and len(args) == 2:
        name = args[1]
        if args[0] == "on":
            if name == "wled" and not (data.get("wled") or {}).get("host"):
                sys.exit("set the strip's address first: livery leds wled 192.168.x.y")
            if name not in on:
                on.append(name)
        elif name in on:
            on.remove(name)
        save_json(PACKS, validate(data))
        print(f"{name}: {args[0]}")
        return
    if args[0] == "wled" and len(args) in (2, 3):
        w = data.setdefault("wled", {})
        w["host"] = args[1]
        if len(args) == 3:
            w["bri"] = max(1, min(255, int(args[2])))
        if "wled" not in on:
            on.append("wled")
        save_json(PACKS, validate(data))
        print(f"wled: {w['host']}" + (f", brightness {w['bri']}" if w.get("bri") else ""))
        return
    if args[0] == "role" and len(args) == 3:
        if args[2] not in LED_ROLES:
            sys.exit(f"role is one of {', '.join(LED_ROLES)}")
        data.setdefault("led_roles", {})[args[1]] = args[2]
        save_json(PACKS, validate(data))
        print(f"{args[1]} shows {args[2]}")
        return
    sys.exit("usage: livery leds [on|off NAME | wled HOST [BRI] | role NAME ROLE]")


def cmd_termwall(args: list[str]) -> None:
    """livery termwall [FOLDER|auto|off] — where termwall lives (it gets the palette on every
    switch); auto finds it; off leaves termwall's colors alone (its own theme) and removes the
    theme.json livery wrote."""
    data = load_packs()
    usage = ("livery termwall                  where termwall is, and whether livery colors it\n"
             "livery termwall on | auto        livery colors termwall again (finds its folder)\n"
             "livery termwall off              livery leaves termwall's colors alone\n"
             "livery termwall FOLDER           termwall lives there\n"
             "livery termwall look PACK|all ... | style KEY VALUE   its look and settings")
    if not args:
        tw = termwall_dir()
        print(f"termwall: {tw}" + ("" if (tw / "index.html").exists() else "  (not found)")
              + ("" if termwall_linked() else "  (off: livery doesn't color it; livery termwall on)"))
        return
    if args[0] in ("help", "-h", "--help", "/?"):
        print(usage)
        return
    if args == ["--suggest"]:  # install.ps1: where a fresh termwall should go
        try:
            if engine_of(data) == "we" and we_exe().exists():
                print(we_projects() / "termwall")  # inside WE's projects: WE plays it without a copy
                return
        except Exception:
            pass
        print(HOME / "termwall")
        return
    if args[0] == "look":
        return termwall_look(args[1:])
    if args[0] == "style":  # termwall's own settings, through its own command (its validation)
        return termwall_style(args[1:])
    side = "--side" in args
    args = [a for a in args if a != "--side"]
    if args[0] in ("off", "none"):
        tw = termwall_dir()
        data["termwall"] = "off"
        save_json(PACKS, validate(data))
        try:
            (tw / "theme.json").unlink()
        except OSError:
            pass
        print(f"termwall: off. livery no longer colors it; its own settings decide ({tw / 'termwall.toml'})."
              "  livery termwall auto turns it back on")
        return
    if args[0] in ("auto", "on"):
        data.pop("termwall", None)
    else:
        folder = Path(" ".join(args).strip().strip('"'))
        if len(args) == 1 and not any(c in args[0] for c in "\\/:.~"):  # a word, not a path
            sys.exit(f"unknown: {args[0]}\n{usage}")
        if folder.is_file():
            folder = folder.parent
        if not (folder / "index.html").exists():
            sys.exit(f"error: no termwall in {folder} (index.html missing) — github.com/PantoYT/termwall")
        data["termwall"] = folder.as_posix()
    save_json(PACKS, validate(data))
    print(f"termwall: {data.get('termwall') or 'found automatically'} ({termwall_dir()}); livery colors it on every switch")
    own = termwall_settings()
    if own.get("theme", "auto") != "auto" or own.get("colors"):
        print(f"note: termwall.toml has {'colors' if own.get('colors') else 'theme = ' + repr(own['theme'])}, and that wins"
              " over livery's colors. To let livery color it: livery termwall style theme auto")
    if side and args[0] != "none":  # install.ps1: termwall on the biggest other monitor, unless one has a default
        from .screens import displays, screen_map
        smap = screen_map(data, displays())
        if any(isinstance(v, dict) and v.get("default") for v in (data.get("screens") or {}).values()):
            print("  a monitor already has a default — left as it is")
            return
        dims = {d["n"]: d["w"] * d["h"] for d in displays()}
        others = sorted((n for n in smap if n != "main"), key=lambda n: -dims.get(smap[n]["n"], 0))
        if not others:
            print("  one monitor only — put termwall on it per pack: livery place PACK main termwall")
            return
        screen_default(others[0], "termwall")


def termwall_look(args: list[str]) -> None:
    """livery termwall look PACK|all [layout=board] [bars=dots] [logo=match|arch|...] [logo_colors=own]
    [theme=logo] [visualizer=bars|pulse|both] [layout=custom blocks=logo,clock/cpu:2,memory] [rotate=20] | none
    — one pack's own termwall look, or the look of every pack without one (termwall.json)."""
    if not args:
        sys.exit("usage: livery termwall look PACK|all key=value ... (layout, bars, logo, logo_colors, theme, visualizer, blocks; rotate for all) | none")
    data = load_packs()
    target, rest = args[0], args[1:]
    if (i := next((i for i, a in enumerate(rest) if a.startswith("blocks=")), None)) is not None:
        # "blocks=logo, clock / cpu" without quotes comes as several words: they are one value
        j = next((j for j in range(i + 1, len(rest)) if "=" in rest[j] or rest[j] == "none"), len(rest))
        rest = [*rest[:i], "".join(rest[i:j]), *rest[j:]]
    wants: dict = {}
    for a in rest:
        k, sep, v = a.partition("=")
        if a == "none":
            continue
        if not sep or (k not in TERMWALL_LOOKS and k not in ("logo", "blocks") and not (k == "rotate" and target == "all")):
            sys.exit(f"error: {a!r} — use layout=..., bars=..., logo=..., logo_colors=..., theme=..., visualizer=..., blocks=...{' or rotate=MIN' if target == 'all' else ''}")
        if k == "logo":
            if not termwall_logo_ok(v):
                sys.exit("error: logo is match (the distro nearest the wallpaper), auto, windows, tux, none or a distro id")
            wants[k] = v
        elif k == "blocks":
            wants[k] = termwall_blocks(v)
            if wants[k] is None:
                sys.exit("error: blocks is rows of blocks, a row / apart: logo,info,clock/cpu:2,memory (name:2 = twice as wide); "
                         f"there are {', '.join(TERMWALL_BLOCKS)} and your own [block.NAME] from termwall.toml")
        elif k == "rotate":
            if not v.isdigit() or int(v) > 1440:
                sys.exit("error: rotate is minutes, 0-1440")
            wants[k] = int(v)
        elif v not in TERMWALL_LOOKS[k]:
            sys.exit(f"error: {k} is one of {', '.join(TERMWALL_LOOKS[k])}")
        else:
            wants[k] = v
    if "blocks" in wants:
        wants.setdefault("layout", "custom")  # the grid shows in that layout only
    if target == "all":  # termwall's own settings file, changed by termwall (it validates)
        logo = wants.pop("logo", None)
        own = termwall_settings()  # lists every setting this termwall knows; an older one lacks some
        sets = [(k, "default") for k in (*TERMWALL_LOOKS, "blocks", "rotate") if k in own] if "none" in rest else \
            [(k, "/".join(",".join(r) for r in v) if k == "blocks" else str(v)) for k, v in wants.items()]
        if logo == "match" or "none" in rest:  # matching runs in livery on every switch, not in termwall
            sets.append(("logo", "default"))
            data["termwall_logo"] = "match" if logo == "match" else None
            if data["termwall_logo"] is None:
                data.pop("termwall_logo")
        elif logo:
            sets.append(("logo", logo))
            data.pop("termwall_logo", None)
        for k, v in sets:
            termwall_run(["--style", k, v])
        save_json(PACKS, validate(data))
        cur = {k: v for k, v in termwall_settings().items() if k in ("layout", "bars", "rotate", "logo")}
        print(f"termwall look for every pack: {cur or 'termwall defaults'}"
              + ("; logo and colors: the distro nearest each wallpaper" if data.get("termwall_logo") == "match" else ""))
        _reapply_current(data)
        return
    p = data["packs"].get(target)
    if p is None:
        sys.exit(f"no pack {target!r}; there are: {', '.join(data['packs'])}")
    if "none" in rest:
        p.pop("termwall", None)
    else:
        p["termwall"] = {**(p.get("termwall") or {}), **wants}
    save_json(PACKS, validate(data))
    print(f"{target}: termwall look {p.get('termwall') or 'the common one'}")
    _reapply_current(data, only=target)


def _reapply_current(data: dict, only: str | None = None) -> None:
    """termwall restyles within a second when the current pack's look changed."""
    try:
        cur = json.loads(config.CURRENT.read_text(encoding="utf-8")).get("pack")
    except (OSError, ValueError):
        return
    if cur in data["packs"] and (only is None or only == cur):
        apply_theme(data["packs"][cur])
        logo = json.loads((termwall_dir() / "theme.json").read_text(encoding="utf-8")).get("style", {}).get("logo")
        if logo:
            print(f"  now: logo {logo}")


def termwall_style(args: list[str]) -> None:
    """livery termwall style [KEY VALUE | KEY default | reset] — termwall's settings
    (hide, clock, date, prompt, private, font, scale, effects...), passed to termwall itself.
    A pack's own layout, bars and logo: livery termwall look PACK ..."""
    print(termwall_run(["--style", *args]))


def termwall_run(args: list[str]) -> str:
    """termwall ARGS (the program, or a 2.x install's script with its own Python); its output, or
    exit with its error."""
    cmd = termwall_cmd(termwall_dir())
    if cmd is None:
        sys.exit(f"error: no termwall in {termwall_dir()} — livery termwall FOLDER, or install termwall")
    r = subprocess.run([*cmd, *args], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", creationflags=0x08000000 if os.name == "nt" else 0)
    out = (r.stdout + r.stderr).strip()
    if r.returncode != 0:
        sys.exit(out or f"error: termwall {' '.join(args)} failed ({r.returncode})")
    return out


def cmd_config(args: list[str]) -> None:
    """livery config [termwall] — open settings.toml (or termwall's termwall.toml) in an editor."""
    from . import settings
    if args and args[0] == "termwall":
        print(termwall_run(["--config"]))
        return
    f = settings.path_for(PACKS)
    if not f.exists():
        load_packs()  # creates it from packs.json
    try:
        open_in_editor(f)
        print(f"opening {f}")
    except OSError as e:
        print(f"{f}\n(could not open an editor: {e}; set EDITOR, or open the file yourself)")
    print("save it and the next key press uses it; livery check if something doesn't apply")


def cmd_check(args: list[str]) -> None:
    """livery check — is settings.toml (and packs.json) usable; termwall's file too."""
    from . import settings
    f = settings.path_for(PACKS)
    try:
        load_packs()
        print(f"{f.name} and {PACKS.name}: fine")
    except ValueError as e:
        print(f"error: {e}")
        if not has_termwall(termwall_dir()):
            sys.exit(1)
    cmd = termwall_cmd(termwall_dir())
    if cmd:
        r = subprocess.run([*cmd, "--check"], capture_output=True,
                           text=True, encoding="utf-8", errors="replace",
                           creationflags=0x08000000 if os.name == "nt" else 0)
        print((r.stdout + r.stderr).strip() or "termwall: no --check in this version")
