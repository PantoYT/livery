"""Paths, packs.json, hotkey parsing, Steam / Wallpaper Engine discovery, pack kinds."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path



HERE = Path(__file__).resolve().parent.parent  # the code folder


def _home() -> Path:
    """Where packs.json and state/ live — separate from the code, so the code can be a clean
    checkout and your setup a folder of its own. LIVERY_HOME wins; a packs.json
    next to the code means a portable/dev setup; otherwise %APPDATA%\\livery."""
    env = os.environ.get("LIVERY_HOME")
    if env:
        return Path(env)
    if (HERE / "packs.json").exists():
        return HERE
    base = os.environ.get("APPDATA")
    return Path(base) / "livery" if base else Path.home() / ".config" / "livery"


HOME = _home()

PACKS = HOME / "packs.json"

STATE = HOME / "state"

WE_APPID = "431960"  # Wallpaper Engine on Steam

WT_SETTINGS = Path(os.environ.get("LOCALAPPDATA", "")) / (
    r"Packages\Microsoft.WindowsTerminal_8wekyb3d8bbwe\LocalState\settings.json")

THEME_KEYS = ("bg", "accent", "secondary", "text", "dim", "faint")

# The part of termwall's settings (termwall --style lists them all) a pack's "termwall" can set,
# besides "logo" and "blocks" below. A termwall too old for a value keeps its own.
TERMWALL_LOOKS = {"layout": ("fetch", "board", "minimal", "htop", "portrait", "phone", "logo", "custom"),
                  "bars": ("blocks", "shade", "dots", "line"),
                  "logo_colors": ("auto", "own", "palette"),  # own: the logo's own colors (a rainbow apple)
                  "theme": ("auto", "logo"),                   # logo: the whole screen in the logo's colors
                  "visualizer": ("off", "bars", "pulse", "both")}  # layout logo: the music, from WE


def termwall_logo_ok(v) -> bool:
    """match (the distro nearest the wallpaper), auto, windows, tux, none or a distro id."""
    import re
    return isinstance(v, str) and bool(re.fullmatch(r"match|auto|windows|tux|none|[a-z0-9-]{1,30}", v))


TERMWALL_BLOCKS = ("prompt", "logo", "info", "clock", "music", "sound", "swatches", "cpu", "cores", "gpu",
                   "memory", "disks", "network", "procs")  # built in; [block.NAME] in termwall.toml adds your own


def termwall_blocks(v) -> list[list[str]] | None:
    """The grid of layout "custom" (termwall 3.1+): rows of block names, "cpu:2" = twice as wide.
    Text is what termwall --style takes (logo,clock / cpu:2,memory). None = not a grid termwall
    accepts: 1-8 rows of 1-6 names, widths 1-6. Any name passes, since it can be your own block."""
    import re
    if isinstance(v, str):
        v = [[b.strip() for b in row.split(",") if b.strip()] for row in re.split(r"[/;]", v) if row.strip(" ,")]
    if not isinstance(v, list) or not 1 <= len(v) <= 8:
        return None
    if not all(isinstance(r, list) and 1 <= len(r) <= 6 and
               all(isinstance(b, str) and re.fullmatch(r"[a-z0-9-]{1,24}(:[1-6])?", b) for b in r) for r in v):
        return None
    return [[b.removesuffix(":1") for b in r] for r in v]


def termwall_look_ok(look) -> bool:
    """A pack's "termwall" object: every key known, every value one termwall takes."""
    def one(k, v) -> bool:
        if k == "logo":
            return termwall_logo_ok(v)
        if k == "blocks":
            return isinstance(v, list) and termwall_blocks(v) is not None
        return k in TERMWALL_LOOKS and v in TERMWALL_LOOKS[k]
    return isinstance(look, dict) and all(one(k, v) for k, v in look.items())


# ─── hotkeys ─────────────────────────────────────────────────────────────────
#
# A list of slots, each a key combo — as many as you like (up to MAX_SLOTS). Presets fill
# the list for you; any combo of ctrl/alt/shift/win + one key works. Packs point at a
# slot's combo; a pack without one sits in the stash.

MAX_SLOTS = 36

DEFAULT_SLOTS = 7

PRESETS = {
    "ctrl-alt": [f"Ctrl+Alt+{n}" for n in (*range(1, 10), 0)],          # any keyboard
    "ctrl-alt-numpad": [f"Ctrl+Alt+Num{n}" for n in (*range(1, 10), 0)],
    "fkeys": [f"F{n}" for n in range(13, 25)],                         # macro keys F13–F24
}

DEFAULT_PRESET = "ctrl-alt"

def preset(name: str, n: int | None = None) -> list[str]:
    """The first n combos of a preset (default: DEFAULT_SLOTS)."""
    keys = PRESETS[name]
    n = DEFAULT_SLOTS if n is None else n
    if not 1 <= n <= len(keys):
        raise ValueError(f"preset {name} has 1–{len(keys)} slots")
    return keys[:n]

MODS = {"ctrl": 0x0002, "alt": 0x0001, "shift": 0x0004, "win": 0x0008}

MOD_ORDER = ("ctrl", "alt", "shift", "win")

def key_vk(key: str) -> int | None:
    k = key.lower()
    if k.startswith("f") and k[1:].isdigit() and 1 <= int(k[1:]) <= 24:
        return 0x6F + int(k[1:])                      # F1 = 0x70
    if k.startswith("num") and k[3:].isdigit() and len(k) == 4:
        return 0x60 + int(k[3:])                      # Num0 = 0x60
    if len(k) == 1 and k.isdigit():
        return ord(k)
    if len(k) == 1 and "a" <= k <= "z":
        return ord(k.upper())
    return None

def parse_hotkey(combo: str) -> tuple[int, int, str]:
    """"ctrl+alt+1" → (modifier flags, virtual key, canonical "Ctrl+Alt+1")."""
    parts = [p.strip() for p in str(combo).replace("-", "+").split("+") if p.strip()]
    if not parts:
        raise ValueError("empty hotkey")
    *mods, key = parts
    flags, seen = 0, []
    for m in mods:
        ml = {"control": "ctrl", "windows": "win", "super": "win"}.get(m.lower(), m.lower())
        if ml not in MODS:
            raise ValueError(f"unknown modifier {m!r} in {combo!r} (use ctrl/alt/shift/win)")
        flags |= MODS[ml]
        seen.append(ml)
    vk = key_vk(key)
    if vk is None:
        raise ValueError(f"unsupported key {key!r} in {combo!r} (F1–F24, 0–9, A–Z, Num0–Num9)")
    if not flags and not (0x7C <= vk <= 0x87):
        raise ValueError(f"{combo!r}: a plain key would be stolen from every app — add a modifier "
                         "(only F13–F24 are safe alone)")
    k = key.upper() if len(key) == 1 else (key[0].upper() + key[1:].lower() if key.lower().startswith("num")
                                           else key.upper())
    name = "+".join([m.capitalize() for m in MOD_ORDER if m in seen] + [k])
    return flags, vk, name

def canonical(combo: str) -> str:
    return parse_hotkey(combo)[2]

def hotkeys(data: dict) -> list[str]:
    return [canonical(c) for c in data.get("hotkeys") or preset(DEFAULT_PRESET)]

# ─── packs ───────────────────────────────────────────────────────────────────

def is_hex(v) -> bool:
    return (isinstance(v, str) and len(v) == 7 and v[0] == "#"
            and all(c in "0123456789abcdefABCDEF" for c in v[1:]))

def read_json(path: Path):
    """json.loads of a file, with an error a person can act on. A read that lands while
    another livery process is rewriting the file is retried a few times first."""
    import time
    for attempt in range(5):
        text = path.read_text(encoding="utf-8")
        try:
            return json.loads(text)
        except ValueError as e:
            if attempt < 4:
                time.sleep(0.05)
                continue
            line = text.splitlines()[e.lineno - 1] if 0 < getattr(e, "lineno", 0) <= len(text.splitlines()) else ""
            bak = path.with_suffix(path.suffix + ".bak")
            hint = f" — the last good copy is {bak.name}" if bak.exists() else ""
            raise ValueError(f"{path.name} is not valid JSON, line {e.lineno} column {e.colno}: {e.msg}"
                             f"{chr(10)}    {line.strip()[:120]}{hint}") from None

def load_packs(path: Path = PACKS) -> dict:
    """packs.json with settings.toml (the global settings, commented) laid over it. The first
    time, the global settings move out of packs.json into a new settings.toml."""
    from . import settings
    data = read_json(path)
    if path.name == "packs.json" and not settings.path_for(path).exists() and isinstance(data, dict) and "packs" in data:
        try:
            save_json(path, data)  # splits: settings.toml + packs.json without them
        except OSError:
            return validate(data)
    return validate(settings.merge(data, path))


def termwall_linked() -> bool:
    """False after livery termwall off: no theme.json, termwall keeps its own colors."""
    return setting("termwall") != "off"


def termwall_settings(folder: Path | None = None) -> dict:
    """termwall's own settings: termwall.toml (1.2+), else termwall.json (1.1). Display only;
    changes go through termwall --style so termwall validates them."""
    folder = folder or termwall_dir()
    try:
        f = folder / "termwall.toml"
        if f.exists():
            import tomllib
            return tomllib.loads(f.read_text(encoding="utf-8"))
        v = json.loads((folder / "termwall.json").read_text(encoding="utf-8"))
        return v if isinstance(v, dict) else {}
    except (OSError, ValueError):
        return {}


def editor_for(path: Path) -> list[str] | None:
    """$LIVERY_EDITOR / $EDITOR, else the app Windows associates with the extension (None:
    os.startfile), else VS Code, else Notepad. A .toml file has no app on a fresh Windows."""
    import shlex
    import shutil
    for var in ("LIVERY_EDITOR", "EDITOR"):
        if os.environ.get(var):
            return [*shlex.split(os.environ[var], posix=os.name != "nt"), str(path)]
    if os.name != "nt":
        return ["xdg-open", str(path)]
    import winreg
    ext = path.suffix
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                       rf"Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\{ext}\UserChoice"))
        return None
    except OSError:
        pass
    try:
        prog = winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, ext)
        if prog:
            winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, rf"{prog}\shell\open\command"))
            return None
    except OSError:
        pass
    code = shutil.which("code")
    return [code, str(path)] if code else ["notepad.exe", str(path)]


def open_in_editor(path: Path) -> None:
    cmd = editor_for(path)
    if cmd is None:
        os.startfile(str(path))  # type: ignore[attr-defined]
    else:
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=0x08000000 if os.name == "nt" and cmd[0].lower().endswith(".cmd") else 0)


def setting(key: str, path: Path = PACKS):
    """One global setting without validating everything: settings.toml, else packs.json."""
    from . import settings
    try:
        f = settings.path_for(path)
        if f.exists():
            import tomllib
            v = tomllib.loads(f.read_text(encoding="utf-8")).get(key)
            if v is not None:
                return v
        return json.loads(path.read_text(encoding="utf-8")).get(key)
    except (OSError, ValueError):
        return None

def validate(data: dict) -> dict:
    if not str(data.get("monitor", "")).startswith("Monitor"):
        raise ValueError('packs.json: "monitor" must look like "Monitor1"')
    slots = hotkeys(data)
    if not 1 <= len(slots) <= MAX_SLOTS or len(set(slots)) != len(slots):
        raise ValueError(f"packs.json: \"hotkeys\" must be 1–{MAX_SLOTS} different combos")
    keys = []
    for name, p in data["packs"].items():
        bad = [k for k in THEME_KEYS if not is_hex(p.get("theme", {}).get(k))]
        if bad:
            raise ValueError(f"{name}: missing or invalid color: {', '.join(bad)}")
        img, vid, we, pg = bool(p.get("image")), bool(p.get("video")), bool(p.get("wallpaper")), bool(p.get("page"))
        web, anim = bool(p.get("web")), bool(p.get("anim"))
        if sum((img, vid or we, pg, web, anim)) > 1 or not (img or vid or we or pg or web or anim or p.get("screens")):
            raise ValueError(f'{name}: a pack needs "image", "video", "anim" or "wallpaper" (the main screen) '
                             'or "screens" (a baked scene has "video" plus its source "wallpaper")')
        from .ascii import check_ascii
        check_ascii(name, p)
        from .screens import validate_screens
        validate_screens(name, p, data)
        t = p.get("transition")
        if t is not None and (t.get("style", "fade") not in TRANSITIONS or not 0 <= int(t.get("ms", 350)) <= 5000):
            raise ValueError(f'{name}: "transition" is {{"style": {"|".join(TRANSITIONS)}, "ms": 0–5000}}')
        if p.get("engine") is not None and p["engine"] not in ENGINES:
            raise ValueError(f'{name}: "engine" is one of {", ".join(ENGINES)}')
        if p.get("termwall") is not None and not termwall_look_ok(p["termwall"]):
            raise ValueError(f'{name}: "termwall" is {{' + ", ".join(f'"{k}": {"|".join(v)}' for k, v in TERMWALL_LOOKS.items())
                             + ', "logo": match|auto|windows|tux|none|DISTRO, "blocks": [["logo", "clock"], ["cpu:2", "memory"]]}')
        if p.get("led") is not None and not is_hex(p["led"]):
            raise ValueError(f'{name}: "led" must be a #rrggbb color')
        if p.get("key"):
            if canonical(p["key"]) not in slots:
                raise ValueError(f"{name}: {p['key']} is not one of the hotkey slots ({', '.join(slots)})")
            keys.append(canonical(p["key"]))
    if len(keys) != len(set(keys)):
        raise ValueError("two packs share a hotkey")
    if data.get("termwall_logo") is not None and not termwall_logo_ok(data["termwall_logo"]):
        raise ValueError('packs.json: "termwall_logo" is match, auto, windows, tux, none or a distro id')
    port = data.get("port")
    if port is not None and not (isinstance(port, int) and 1024 <= port <= 65535):
        raise ValueError('packs.json: "port" is a number 1024–65535')
    if data.get("engine", data.get("host", "we")) not in ENGINES:
        raise ValueError(f'packs.json: "engine" is one of {", ".join(ENGINES)}')
    return data

# Who shows wallpapers. "windows" = Windows itself, images only, nothing to install;
# "lively" = Lively Wallpaper (free): images, videos, web pages; "we" = Wallpaper Engine,
# which also plays its own projects. "host" is the older name of the same setting.
ENGINES = ("we", "lively", "windows")

def engine_of(data: dict) -> str:
    return data.get("engine") or data.get("host") or "we"

def save_json(path: Path, data) -> None:
    import time
    if path.name == "packs.json" and isinstance(data, dict) and "packs" in data:
        from . import settings  # the global settings go to settings.toml, the rest stays here
        own, data = settings.split(data)
        settings.write(settings.path_for(path), own)
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    if path.name == "packs.json" and path.exists():
        try:  # the previous good version, for when an edit by hand goes wrong
            old = path.read_text(encoding="utf-8")
            json.loads(old)
            path.with_suffix(".json.bak").write_text(old, encoding="utf-8")
        except (OSError, ValueError):
            pass
    tmp = path.with_suffix(path.suffix + ".tmp")
    try:  # tmp + replace: a crash never leaves half a file
        tmp.write_text(text, encoding="utf-8")
        for attempt in range(10):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:  # another livery process has it open this instant
                if attempt == 9:
                    raise
                time.sleep(0.05)
    except OSError:
        # Some Windows Home installs carry a broken EFS flag on AppData: creating or renaming
        # files there fails, while writing an existing file in place works.
        tmp.unlink(missing_ok=True)
        path.write_text(text, encoding="utf-8")

def has_termwall(folder: Path) -> bool:
    """A termwall lives there: the compiled program (3.0 on: termwall.exe, termwall on Linux) or the
    Python server it used to be (termwall_api.py)."""
    return any((folder / n).exists() for n in ("termwall.exe", "termwall", "termwall_api.py"))


def termwall_cmd(folder: Path) -> list[str] | None:
    """How to run that termwall's commands: the program itself, else its script with its own Python
    (a 2.x install) or this one. None when there is no termwall."""
    for name in ("termwall.exe", "termwall"):
        if (folder / name).is_file():
            return [str(folder / name)]
    script = folder / "termwall_api.py"
    if script.exists():
        py = folder / "python" / "python.exe"
        return [str(py) if py.exists() else sys.executable, str(script)]
    return None


def termwall_dir() -> Path:
    """Where termwall (github.com/PantoYT/termwall) reads its theme.json: $LIVERY_TERMWALL,
    "termwall" in packs.json, a termwall folder next to livery, else the one Wallpaper Engine
    holds (projects/myprojects/termwall, when it is a junction to the repo: the API reads
    theme.json next to itself). A path that doesn't exist = no termwall, skipped."""
    if os.environ.get("LIVERY_TERMWALL"):
        return Path(os.environ["LIVERY_TERMWALL"])
    try:
        cfg = setting("termwall")
        if cfg and cfg != "off":  # off: livery leaves the colors alone, but still knows the folder
            return Path(cfg)
    except (OSError, ValueError):
        pass
    sibling = HERE.parent / "termwall"
    if has_termwall(sibling):
        return sibling
    installed = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "termwall"  # its installer / winget
    if has_termwall(installed):
        return installed
    try:
        we = we_exe().parent / "projects" / "myprojects" / "termwall"
        if has_termwall(we):  # a junction to the repo or the install; a plain WE copy has no server
            return we
    except Exception:
        pass
    return sibling

# ─── Wallpaper Engine ────────────────────────────────────────────────────────

def steam_root() -> Path | None:
    """Steam's folder: $STEAM_DIR, else the registry (per user, then machine-wide)."""
    if os.environ.get("STEAM_DIR"):
        return Path(os.environ["STEAM_DIR"])
    try:
        import winreg
    except ImportError:
        return None
    for hive, key, value in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                             (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
                             (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath")):
        try:
            with winreg.OpenKey(hive, key) as k:
                return Path(winreg.QueryValueEx(k, value)[0])
        except OSError:
            continue
    return None

def steam_libraries(vdf_text: str) -> list[Path]:
    """Library folders from steamapps/libraryfolders.vdf (every "path" entry)."""
    import re
    return [Path(m.replace("\\\\", "\\")) for m in re.findall(r'"path"\s+"([^"]+)"', vdf_text)]

_found_we: list[Path] = []

def find_we() -> Path | None:
    """wallpaper64.exe in whichever Steam library holds Wallpaper Engine."""
    root = steam_root()
    if root is None:
        return None
    libs = [root]
    vdf = root / "steamapps" / "libraryfolders.vdf"
    try:
        libs += steam_libraries(vdf.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        pass
    for lib in libs:
        exe = lib / "steamapps" / "common" / "wallpaper_engine" / "wallpaper64.exe"
        if exe.is_file():
            return exe
    return None

def we_exe() -> Path:
    """Wallpaper Engine: $LIVERY_WE_EXE, else "we_exe" in packs.json, else found through Steam
    (registry → libraryfolders.vdf). Nothing machine-specific is baked into the code."""
    if os.environ.get("LIVERY_WE_EXE"):
        return Path(os.environ["LIVERY_WE_EXE"])
    try:
        cfg = setting("we_exe")
        if cfg:
            return Path(cfg)
    except (OSError, ValueError):
        pass
    if not _found_we:
        _found_we.append(find_we() or Path("wallpaper64.exe"))  # not found → clear errors later
    return _found_we[0]

def workshop_dir() -> Path:
    """Workshop items live in the same Steam library as the app."""
    return we_exe().parents[2] / "workshop" / "content" / WE_APPID

def we_current(config_path: Path, user: str | None = None) -> dict[str, str]:
    """Current wallpapers {"Monitor0": path, …} from Wallpaper Engine's config.json."""
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    users = [k for k, v in cfg.items() if isinstance(v, dict) and "general" in v]
    if user is None:
        # the account that actually has wallpapers selected (skips TempAdmin etc.)
        users = [u for u in users
                 if cfg[u]["general"].get("wallpaperconfig", {}).get("selectedwallpapers")]
        if not users:
            raise RuntimeError("no wallpapers selected in config.json")
        user = users[0]
    sel = cfg[user]["general"]["wallpaperconfig"]["selectedwallpapers"]
    return {mon: v["file"] for mon, v in sel.items() if v.get("file")}

def same_path(a: str, b: str) -> bool:
    """Also through links: WE's projects folder often holds a junction to the real folder
    (myprojects/termwall -> E:/.../termwall), and the same page under two names must not
    count as a new wallpaper — that reloaded the monitor on every switch."""
    norm = lambda p: os.path.normcase(os.path.normpath(p))
    if norm(a) == norm(b):
        return True
    try:
        return bool(a) and bool(b) and norm(os.path.realpath(a)) == norm(os.path.realpath(b))
    except (OSError, ValueError):
        return False

def we_command(exe: Path, monitor: str, wallpaper: str) -> list[str]:
    return [str(exe), "-control", "openWallpaper", "-file", wallpaper,
            "-monitor", monitor.removeprefix("Monitor")]

# ─── switching ───────────────────────────────────────────────────────────────
#
# Three kinds of packs:
#   "image":     a plain image  ┐ all of them live in ONE WE project ("livery") whose page
#   "video":     a video loop   ┘ crossfades between them: no WE reload, no flash, no waiting.
#                A video can be a Workshop video wallpaper, any file, or a WE scene baked
#                into a loop (`livery bake`) — then the pack keeps "wallpaper" as its source.
#   "wallpaper": a WE project played by WE itself (a scene nobody baked) — a WE reload.
# Before any WE reload the Windows wallpaper underneath is set to the pack's image, its
# poster (a frame of the scene) or its background color — WE shows the desktop while loading.

DEFAULT_PORT = 9003

def _port() -> int:
    """The listener's local port: $LIVERY_PORT, else "port" in packs.json, else 9003.
    `livery setup` picks another one when 9003 belongs to some other program (Xdebug
    uses 9003 by default)."""
    try:
        if os.environ.get("LIVERY_PORT"):
            return int(os.environ["LIVERY_PORT"])
        return int(setting("port") or DEFAULT_PORT)
    except (OSError, ValueError, TypeError):
        return DEFAULT_PORT

LIVERY_PORT = _port()

def port_owner(port: int) -> str:
    """"livery" (a livery listener answers), "other" (something else holds it) or "free"."""
    import socket
    import urllib.request
    try:
        socket.create_connection(("127.0.0.1", port), timeout=0.3).close()
    except OSError:
        return "free"
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/ping", timeout=1) as r:
            return "livery" if r.read(16) == b"livery" else "other"
    except Exception:
        return "other"

def free_port(start: int = DEFAULT_PORT) -> int:
    """The first port from `start` that nothing listens on and that can be bound."""
    import socket
    for port in range(start, start + 200):
        if port_owner(port) != "free":
            continue
        try:
            with socket.socket() as s:
                s.bind(("127.0.0.1", port))
            return port
        except OSError:
            continue
    raise RuntimeError(f"no free port in {start}–{start + 199}")

CURRENT = STATE / "current.json"

PROJECT = "livery"

LEGACY_PROJECTS = ("rice", "rice-image")  # older names (livery grew out of "rice"), moved on first use

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")

VIDEO_EXTS = (".mp4", ".webm", ".m4v", ".mov")

def we_projects() -> Path:
    return we_exe().parent / "projects" / "myprojects"

def page_path() -> Path:
    return we_projects() / PROJECT / "index.html"

def page_media(pack: dict) -> str | None:
    """What the livery page shows for this pack (None = WE plays the pack itself)."""
    return pack.get("image") or pack.get("video") or pack.get("web") or pack.get("anim")

def media_kind(path: str) -> str:
    return "video" if Path(path).suffix.lower() in VIDEO_EXTS else "image"

def pack_kind(pack: dict) -> str:
    """image · video · baked (a WE scene recorded into a loop) · scene (played by WE) · anim
    (an ASCII animation) · web · screens (nothing on the main screen)."""
    if pack.get("image"):
        return "image"
    if pack.get("video"):
        return "baked" if pack.get("wallpaper") else "video"
    if pack.get("web"):
        return "web"
    if pack.get("anim"):
        return "anim"
    if not pack.get("wallpaper") and pack.get("screens"):
        return "screens"  # nothing on the main screen, only on others
    return "scene"

TRANSITIONS = ("fade", "blur", "zoom", "slide", "none")
DEFAULT_TRANSITION = {"style": "fade", "ms": 350}


def transition_of(pack: dict, data: dict | None = None) -> dict:
    """How the page brings this pack in: the pack's own "transition", else packs.json's, else fade."""
    t = {**DEFAULT_TRANSITION, **((data or {}).get("transition") or {}), **(pack.get("transition") or {})}
    return {"style": t["style"], "ms": int(t["ms"])}


def pack_source(pack: dict) -> str:
    return (pack.get("image") or pack.get("video") or pack.get("web") or pack.get("wallpaper") or pack.get("page")
            or pack.get("anim") or "")


def source_missing(pack: dict) -> bool:
    """The pack's file is gone (deleted, or unsubscribed in the Workshop)."""
    src = pack_source(pack)
    return bool(src) and not pack.get("anim") and not os.path.exists(src)

LED_ROLES = ("accent", "secondary", "text", "bg", "dim", "faint")

def role_color(pack: dict, role: str) -> str:
    """A palette role → hex. "accent" honours the pack's own "led" override."""
    if role not in LED_ROLES:
        raise ValueError(f"unknown LED role {role!r} (use one of {', '.join(LED_ROLES)})")
    if role == "accent" and pack.get("led"):
        return pack["led"]
    return pack["theme"][role]

STASH_WORDS = ("none", "-", "stash", "magazyn")
