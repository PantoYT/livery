"""Switching a pack: palette, LEDs, the cover under WE, posters, the WE call."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from . import config
from .config import *  # noqa: F401,F403
from .page import *  # noqa: F401,F403
from .ascii import ascii_on
from .live import drop_live, let_live, live_entry, live_exe, running, showing
from .screens import PAGE_KINDS


LED_BUILTIN = ("openrgb", "wled")


def apply_leds(data: dict, pack: dict) -> str:
    """LED plugins from packs.json ("leds": ["openrgb", "wled", ...]). Each plugin shows the
    palette role from "led_roles" (default: accent), e.g. {"wled": "secondary"}. OpenRGB
    zones can get their own role and a channel-order fix via "openrgb_zones":
    {"DEVICE": {"ZONE": {"role": "secondary", "order": "brg"}}}. Built in: openrgb, wled;
    any other name is a plugin file (integrations/NAME.py or LIVERY_HOME/plugins/NAME.py)
    with led(color, data) or set_color(color). Every plugin is optional and can never block
    a switch."""
    roles = data.get("led_roles") or {}

    def one(name: str) -> str:  # plugins run side by side, so the slowest sets the pace
        try:
            color = role_color(pack, roles.get(name, "accent"))
            if name == "openrgb":  # the LED driver: RAM, motherboard, whatever OpenRGB detected
                import orgb
                zones = {dev: {z: {"color": role_color(pack, v.get("role", "accent")), "order": v.get("order")}
                               for z, v in zs.items()}
                         for dev, zs in (data.get("openrgb_zones") or {}).items()}
                orgb.set_color(color, zones=zones)
            elif name == "wled":  # WLED strip over its JSON API; host in packs.json "wled": {"host": ...}
                import wled
                host = (data.get("wled") or {}).get("host")
                if not host:
                    raise ValueError('set "wled": {"host": "192.168.x.y"} in packs.json')
                wled.set_color(host, color, bri=(data.get("wled") or {}).get("bri"))
            else:  # a plugin file: your own device, e.g. a keyboard with a vendor protocol
                from .apps import load_plugin
                mod = load_plugin(name)
                if hasattr(mod, "led"):
                    mod.led(color, data)
                elif hasattr(mod, "set_color"):
                    mod.set_color(color)
                else:
                    raise ValueError(f"plugin {name} has no led(color, data) or set_color(color)")
            return f"{name} {color}"
        except Exception as e:
            return f"{name} error: {e}"

    from concurrent.futures import ThreadPoolExecutor
    names = list(data.get("leds", []))
    if not names:
        return "no plugins"
    with ThreadPoolExecutor(max_workers=len(names)) as pool:
        return ", ".join(pool.map(one, names))

def leds_off(data: dict) -> str:
    """LEDs that outlive the PC go dark at shutdown/logoff/sleep: WLED (it has its own power),
    OpenRGB devices (ARGB headers run on 5 V standby, so a cooler on one keeps the last colour
    the controller stored, and Static is stored), and any LED plugin with an off(data)
    function, e.g. one that drives a WLED strip its own way. Static black on every device:
    the controller keeps it after power-off; the next switch or resume brings the pack back."""
    out = []
    names = data.get("leds", [])
    if "openrgb" in names:
        try:
            import orgb
            c = orgb.OpenRGB()
            try:
                c.color_all((0, 0, 0))
            finally:
                c.close()
            out.append("openrgb off")
        except Exception as e:
            out.append(f"openrgb off error: {e}")
    if "wled" in names:
        host = (data.get("wled") or {}).get("host")
        if not host:
            out.append("wled: no host")
        else:
            try:
                import wled
                wled.turn_off(host)
                out.append("wled off")
            except Exception as e:
                out.append(f"wled off error: {e}")
    for name in names:
        if name in LED_BUILTIN:
            continue
        try:
            from .apps import load_plugin
            mod = load_plugin(name)
            if hasattr(mod, "off"):
                mod.off(data)
                out.append(f"{name} off")
        except Exception as e:
            out.append(f"{name} off error: {e}")
    return ", ".join(out) or "nothing to turn off"

def distro_colors(folder: Path | None = None) -> dict[str, list[str]]:
    """{distro id: [accent, secondary]} from termwall's logos.js (window.DISTRO_COLORS = {...})."""
    import re
    f = (folder or termwall_dir()) / "logos.js"
    try:
        m = re.search(r"window\.DISTRO_COLORS\s*=\s*(\{.*?\});", f.read_text(encoding="utf-8"), re.S)
        return json.loads(m.group(1)) if m else {}
    except (OSError, ValueError):
        return {}


def nearest_distro(theme: dict, colors: dict[str, list[str]]) -> str | None:
    """The distro whose two colors sit closest to the palette's accent and secondary (CIELAB
    distance, accent weighted double). Equal colors (opensuse, opensuse-leap) keep the first."""
    from .apps import to_lab

    def d(a: str, b: str) -> float:
        return sum((x - y) ** 2 for x, y in zip(to_lab(a), to_lab(b))) ** 0.5

    best, best_d = None, None
    for distro, (acc, sec) in colors.items():
        dist = 2 * d(theme["accent"], acc) + d(theme["secondary"], sec)
        if best_d is None or dist < best_d:
            best, best_d = distro, dist
    return best


def matched_theme(theme: dict, distro_pair: list[str], pull: float = 0.75) -> dict:
    """The distro's colors moved part of the way toward the wallpaper's (in CIELAB), on the
    pack's own background and text: recognizably the distro, still sitting with the wallpaper."""
    from .apps import from_lab, to_lab

    def toward(a: str, b: str) -> str:
        la, lb = to_lab(a), to_lab(b)
        return from_lab(*(x + (y - x) * pull for x, y in zip(la, lb)))

    acc, sec = distro_pair
    return {**{k: theme[k] for k in THEME_KEYS},
            "accent": toward(acc, theme["accent"]), "secondary": toward(sec, theme["secondary"])}


def termwall_body(pack: dict, data: dict | None = None, folder: Path | None = None) -> dict:
    """What theme.json gets for a pack: its palette and its look. logo "match" (the pack's own,
    else "termwall_logo" in packs.json) swaps in the nearest distro's logo and colors, pulled
    toward the wallpaper."""
    look = dict(pack.get("termwall") or {})
    logo = look.get("logo") or (data or {}).get("termwall_logo")
    body = {k: pack["theme"][k] for k in THEME_KEYS}
    if logo == "match":
        colors = distro_colors(folder)
        distro = nearest_distro(pack["theme"], colors) if colors else None
        if distro:
            body = matched_theme(pack["theme"], colors[distro])
            look["logo"] = distro
        else:
            look.pop("logo", None)  # no logos.js (an older termwall): just the palette
    elif logo:
        look["logo"] = logo
    if look:
        body["style"] = look
    return body


def apply_theme(pack: dict) -> Path:
    """Palette → termwall/theme.json; the API hands it to the page, which swaps CSS variables.
    termwall is optional: without its folder there is nothing to recolor."""
    out = termwall_dir() / "theme.json"
    if not out.parent.is_dir() or not termwall_linked():
        return out
    try:
        data = load_packs()
    except (OSError, ValueError):
        data = {}
    save_json(out, termwall_body(pack, data, out.parent))
    return out

POSTERS = STATE / "posters"

POSTER_SETTLE = 20.0  # seconds a WE pack must be on screen before its frame is trusted

def poster_path(wallpaper: str, look: dict | None = None) -> Path:
    """A WE pack's poster, keyed by the wallpaper file — a pack that changes its wallpaper
    (or is renamed) never shows a stale frame. A scene drawn live in characters (live.py) has its
    own, keyed by its ASCII settings too: a still of the characters, not of the scene."""
    import hashlib
    from .ascii import ascii_tag
    key = os.path.normcase(os.path.normpath(wallpaper)) + (f"\0live{ascii_tag(look)}" if look else "")
    return POSTERS / (hashlib.sha1(key.encode("utf-8")).hexdigest()[:16] + ".png")

def page_poster_path(version: str) -> Path:
    """A still of livery's page showing one pack's picture (its version: the pack, its file and
    its look), grabbed once it has been on screen a while (the listener): a switch from a scene in
    characters turns into it at once instead of waiting for WE to load the page."""
    import hashlib
    return POSTERS / (hashlib.sha1(("page\0" + version).encode("utf-8")).hexdigest()[:16] + ".png")


def page_poster(screen: str) -> Path | None:
    """The poster of what livery's page is about to show on this screen (current.json), if one
    has been grabbed."""
    try:
        e = (json.loads(config.CURRENT.read_text(encoding="utf-8")).get("screens") or {}).get(screen) or {}
    except (OSError, ValueError):
        return None
    if e.get("kind") not in PAGE_KINDS or not e.get("version"):
        return None
    p = page_poster_path(e["version"])
    return p if p.exists() else None


def capture_poster(pack: dict, to: Path | None = None) -> str:
    """Grab the live wallpaper on the main monitor as the pack's poster (or as `to`) — only when
    nothing covers that monitor and the frame is not a flat color (WE loading/paused/cover). The
    caller makes sure this pack's wallpaper is the one on screen and has settled."""
    import winwall
    dw = winwall.DesktopWallpaper()
    try:
        rect = max(dw.monitors(), key=lambda m: m["area"])["rect"]
    finally:
        dw.close()
    if blocking := winwall.covering_windows(rect):
        return "covered by " + ", ".join(blocking[:3])
    w, h, px = winwall.grab(rect)
    if winwall.is_flat(px):
        return "flat frame (WE not drawing yet)"
    if winwall.covering_windows(rect):  # something popped up during the grab
        return "covered during the grab"
    out = winwall.write_png(to or poster_path(pack["wallpaper"]), w, h, px)
    return f"poster {w}×{h} → {out.name}"

def cover(pack: dict, entry: dict | None = None, display: int | None = None) -> str:
    """Windows wallpaper under WE during a reload: the screen's image, its poster (a frame of
    the WE wallpaper) or the pack's background color. Without a display number: the largest
    monitor (the main screen of older setups)."""
    try:
        import winwall
        entry = entry if entry is not None else pack
        img = entry.get("image") if not ascii_on(pack) else None  # the plain picture would flash before its characters
        poster = poster_path(entry["wallpaper"]) if not img and entry.get("wallpaper") else None
        if img:
            path = img
        elif poster and poster.exists():
            path = str(poster)
        else:
            path = str(winwall.solid_bmp(pack["theme"]["bg"],
                                         STATE / f"solid-{pack['theme']['bg'].lstrip('#')}.bmp"))
        set_windows_wallpaper(path, display)
        return "cover: " + ("image" if img else "poster" if path == str(poster) else "color")
    except Exception as e:  # cosmetic — must never block a switch
        return f"cover failed ({e})"


def set_windows_wallpaper(path: str, display: int | None = None) -> None:
    """Windows' own wallpaper on one display (by its rectangle), or on the largest one."""
    import winwall
    from .screens import rect_of
    dw = winwall.DesktopWallpaper()
    try:
        mons = dw.monitors()
        rect = rect_of(display) if display is not None else None
        if rect is None:
            idx = max(mons, key=lambda m: m["area"])["index"]
        else:  # the monitor whose rectangle overlaps this display's the most
            def overlap(m):
                l, t, r, b = m["rect"]
                return max(0, min(r, rect[2]) - max(l, rect[0])) * max(0, min(b, rect[3]) - max(t, rect[1]))
            idx = max(mons, key=overlap)["index"]
        dw.set(path, idx)
    finally:
        dw.close()


HOST_STATE = STATE / "host.json"  # what each engine was last told to show, per screen


def _host_state() -> dict:
    try:
        return json.loads(HOST_STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def host_name(data: dict | None = None) -> str:
    """The wallpaper engine: "we", "lively" or "windows" ("host" is the older key)."""
    try:
        data = data if data is not None else load_packs()
    except (OSError, ValueError):
        return "we"
    return engine_of(data)


# ─── Lively ──────────────────────────────────────────────────────────────────
#
# Measured on Lively 2.2 (Microsoft Store build): its CLI (`Lively.exe setwp --file X
# --monitor N`) refuses to import an HTML file ("Unsupported command import file") but sets
# any FOLDER inside its library. So livery writes its page (or a pointer to your page) as a
# library folder with a LivelyInfo.json (Type 1 = web) and sets that folder. Lively serves
# it from its own https virtual host; the page still reaches 127.0.0.1. The Store build
# sees %LOCALAPPDATA%\Lively Wallpaper but its files really live in its package folder.

LIVELY_PKG = "12030rocksdanister.LivelyWallpaper"
CREATE_NO_WINDOW = 0x08000000


def lively_data_dir() -> tuple[Path, Path] | None:
    """(Lively's data folder as Lively sees it, the same folder on disk), or None."""
    local = Path(os.environ.get("LOCALAPPDATA", ""))
    virtual = local / "Lively Wallpaper"
    packages = local / "Packages"
    if packages.is_dir():
        for d in sorted(packages.glob(LIVELY_PKG + "_*")):
            real = d / "LocalCache" / "Local" / "Lively Wallpaper"
            if (real / "Settings.json").exists():
                return virtual, real  # Store (MSIX) build: writes are redirected here
    if (virtual / "Settings.json").exists():
        return virtual, virtual
    return None


def lively_library() -> tuple[Path, Path]:
    """(the wallpapers folder as Lively sees it, the same folder on disk)."""
    dd = lively_data_dir()
    if dd is None:
        raise RuntimeError("Lively not found — install Lively Wallpaper (free) and start it once")
    virtual, real = dd
    wd = Path(json.loads((real / "Settings.json").read_text(encoding="utf-8-sig")).get("WallpaperDir")
              or virtual / "Library")
    try:
        real_wd = real / wd.relative_to(virtual)
    except ValueError:
        real_wd = wd  # a library moved elsewhere by the user: same path for both
    return wd / "wallpapers", real_wd / "wallpapers"


def lively_exe(data: dict | None = None) -> Path | None:
    """$LIVERY_LIVELY_EXE, "lively_exe" in packs.json, Lively/Livelycu on PATH, the installer's
    folder, else the Store build's (asked from Windows once, then remembered)."""
    import shutil
    if os.environ.get("LIVERY_LIVELY_EXE"):
        return Path(os.environ["LIVERY_LIVELY_EXE"])
    if data and data.get("lively_exe"):
        return Path(data["lively_exe"])
    for name in ("Livelycu", "Lively"):
        if found := shutil.which(name):
            return Path(found)
    for base in (os.environ.get("LOCALAPPDATA", "") + r"\Programs", os.environ.get("ProgramFiles", ""),
                 os.environ.get("ProgramFiles(x86)", "")):
        for sub in (r"Lively Wallpaper\Lively.exe", r"Lively Wallpaper\Build\Lively.exe"):
            if base and (inst := Path(base) / sub).exists():
                return inst
    if found := _lively_from_registry():
        return found
    cache = STATE / "lively_exe.txt"
    try:
        p = Path(cache.read_text(encoding="utf-8").strip())
        if p.exists():
            return p
    except OSError:
        pass
    try:  # WindowsApps can't be listed, but Windows knows where the package is
        r = subprocess.run(["powershell", "-NoProfile", "-Command", f"(Get-AppxPackage {LIVELY_PKG}).InstallLocation"],
                           capture_output=True, text=True, timeout=20, creationflags=CREATE_NO_WINDOW)
        loc = r.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        loc = ""
    if loc and (exe := Path(loc) / "Build" / "Lively.exe").exists():
        STATE.mkdir(parents=True, exist_ok=True)
        cache.write_text(str(exe), encoding="utf-8")
        return exe
    return None


def _lively_from_registry() -> Path | None:
    """The installer build wherever it was installed: Windows' own list of installed programs
    (the Uninstall keys) knows its folder."""
    try:
        import winreg
    except ImportError:
        return None
    subs = (r"Software\Microsoft\Windows\CurrentVersion\Uninstall",
            r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall")
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for sub in subs:
            try:
                key = winreg.OpenKey(root, sub)
            except OSError:
                continue
            with key:
                for i in range(winreg.QueryInfoKey(key)[0]):
                    try:
                        with winreg.OpenKey(key, winreg.EnumKey(key, i)) as app:
                            name = str(winreg.QueryValueEx(app, "DisplayName")[0])
                            if "lively" not in name.lower():
                                continue
                            dirs = []
                            for value in ("InstallLocation", "DisplayIcon"):
                                try:
                                    v = str(winreg.QueryValueEx(app, value)[0]).strip().strip('"').split(",")[0]
                                except OSError:
                                    continue
                                if v:
                                    dirs.append(Path(v) if value == "InstallLocation" else Path(v).parent)
                            for d in dirs:
                                for exe in (d / "Lively.exe", d / "Build" / "Lively.exe"):
                                    if exe.exists():
                                        return exe
                    except OSError:
                        continue
    return None


def lively_command(exe: Path, file: str, monitor: int) -> list[str]:
    # Lively's documented CLI: setwp --file <library folder> --monitor <its screen index>
    return [str(exe), "setwp", "--file", file, "--monitor", str(monitor)]


def lively_info(title: str, file: str, absolute: bool) -> dict:
    return {"AppVersion": "1.0.0.0", "Title": title, "Desc": "livery", "Author": "livery", "License": "",
            "Contact": "https://github.com/PantoYT/livery", "Type": 1, "FileName": file,
            # livery's own page is told when Lively pauses it (ASCII animations stop working then)
            "Arguments": None if absolute else "--pause-event true",
            "IsAbsolutePath": absolute}


def lively_folder(screen: str, kind: str, path: str, real_lib: Path) -> str:
    """Write the library folder for this screen's content; returns the folder's name."""
    import hashlib
    if kind in PAGE_KINDS:  # livery's own page, which swaps images, videos, web wallpapers, animations
        name = f"livery-{screen}"
        folder = real_lib / name
        install_page(folder, screen)
        info = lively_info(f"livery {screen}", "index.html", False)
    else:  # "page": your HTML wallpaper (termwall…), pointed at where it lives
        name = "livery-page-" + hashlib.sha1(os.path.normcase(path).encode()).hexdigest()[:10]
        folder = real_lib / name
        folder.mkdir(parents=True, exist_ok=True)
        info = lively_info(Path(path).parent.name or "page", str(Path(path)), True)
    text = json.dumps(info, indent=2) + "\n"
    f = folder / "LivelyInfo.json"
    if not f.exists() or f.read_text(encoding="utf-8") != text:
        f.write_text(text, encoding="utf-8")
    return name


def show_lively(screen: str, scr: dict, kind: str, path: str, data: dict, dry_run: bool) -> str:
    if kind == "wallpaper":
        return "Lively can't play Wallpaper Engine projects — bake the scene (livery bake NAME)"
    virt_lib, real_lib = lively_library()
    name = lively_folder(screen, kind, path, real_lib)
    target = str(virt_lib / name)
    exe = lively_exe(data)
    cmd = lively_command(exe or Path("Lively.exe"), target, scr["lively"])
    if dry_run:
        return "Lively: " + subprocess.list2cmdline(cmd)
    st = _host_state()
    if st.get("lively", {}).get(screen) == target and isinstance(st.get("lively"), dict):
        return "no Lively reload"
    if exe is None:
        return "Lively.exe not found — set \"lively_exe\" in packs.json"
    subprocess.run(cmd, check=False, timeout=30, creationflags=CREATE_NO_WINDOW)
    keep_muted()
    lv = st.get("lively") if isinstance(st.get("lively"), dict) else {}
    lv[screen] = target
    save_json(HOST_STATE, {**st, "lively": lv})
    return "Lively: set"


def lively_close(screen: str, scr: dict, data: dict) -> str:
    """Take Lively off one screen (a pack there plays in WE now) — WE shows through."""
    exe = lively_exe(data)
    st = _host_state()
    lv = st.get("lively") if isinstance(st.get("lively"), dict) else {}
    lv.pop(screen, None)
    save_json(HOST_STATE, {**st, "lively": lv})
    if exe is None:
        return "Lively.exe not found"
    subprocess.run([str(exe), "closewp", "--monitor", str(scr["lively"])], check=False, timeout=30,
                   creationflags=CREATE_NO_WINDOW)
    return "Lively closed"


# ─── Wallpaper Engine and Windows ────────────────────────────────────────────

def show_we(screen: str, scr: dict, kind: str, path: str, entry: dict, pack: dict, dry_run: bool) -> str:
    """WE is called only when the project on that monitor changes: images and videos all live
    in the screen's one livery project, whose page swaps them."""
    if kind in PAGE_KINDS:
        project_page = page_path() if screen == "main" else we_projects() / f"{PROJECT}-{screen}" / "index.html"
        wall = str(project_page if dry_run else ensure_project(screen=screen))
    else:
        wall = path
    exe = we_exe()
    reload_page = not dry_run and take_rewritten(wall)  # the page changed (a new port): WE must reload it
    live = live_entry(screen) if kind == "wallpaper" and not dry_run else {}  # the scene in characters
    chars = not dry_run and showing(screen)  # a scene in characters is on this screen now
    try:
        if same_path(we_current(exe.parent / "config.json").get(scr["we"], ""), wall) and not reload_page:
            if live:  # the scene is up already: the characters come over it as soon as they can
                let_live(screen, live["media"])
                return "no WE reload; live"
            if dry_run:
                return "no WE reload"
            glass = open_glass(scr["n"]) if chars else None  # the same scene without characters: a crossfade
            gone = drop_live(screen)
            if glass is not None:
                glass.fade(glass_ms())
            return "no WE reload" + (f"; {gone}" if gone else "")
    except (OSError, ValueError, RuntimeError, KeyError):
        pass  # can't read it — set it blindly
    cmd = we_command(exe, scr["we"], wall)
    if dry_run:
        return "WE: " + subprocess.list2cmdline(cmd)
    if not exe.exists():
        return f"{exe} not found — set LIVERY_WE_EXE, or use another engine (livery engine lively|windows)"
    if chars and kind in PAGE_KINDS:
        return leave_live(screen, scr, cmd, transition_of(pack, load_packs())["ms"])
    # The poster: a still of the new wallpaper, or of its characters when it is drawn live and its
    # host has to start first (two seconds). With a host waiting hidden, or without a poster, the
    # glass holds the old picture: the characters are there in a moment, and a still of the bare
    # scene would flash between.
    warm = bool(live) and running(screen)
    poster = (poster_path(path, live.get("ascii")) if live else poster_path(path)) if kind == "wallpaper" else None
    glass = open_glass(scr["n"], poster if poster is not None and poster.exists() and not warm else None)
    was = bool(live) and chars  # from one live scene to another: the characters stay and follow WE
    let_live(screen, live["media"] if was else None)
    if glass is None:  # no glass: the Windows wallpaper underneath hides WE's loading instead
        note = cover(pack, entry, scr["n"])
        subprocess.run(cmd, check=False, timeout=30, creationflags=CREATE_NO_WINDOW)
        keep_muted()
        if live:
            let_live(screen, live["media"])
        gone = drop_live(screen)
        return f"WE reload ({note})" + (f"; {gone}" if gone else "")
    forget_shown(screen)  # an old "shown" of the same pack would lift the glass before WE reloads
    if kind not in PAGE_KINDS:
        # While WE swaps its window the Windows wallpaper shows through for a moment; a stale
        # picture there looked "drawn" to the watcher. A flat color is ignored as a loading frame.
        try:
            import winwall
            set_windows_wallpaper(str(winwall.solid_bmp(pack["theme"]["bg"],
                                                        STATE / f"solid-{pack['theme']['bg'].lstrip('#')}.bmp")), scr["n"])
        except Exception:
            pass
    if not wall.lower().endswith((".html", ".htm")):
        try:  # under the glass: unloading it, WE would flash the old page on the primary monitor
            import winwall
            winwall.hide_web_wallpaper(glass.rect)
        except Exception:
            pass
    subprocess.run(cmd, check=False, timeout=30, creationflags=CREATE_NO_WINDOW)
    keep_muted()
    waited = settle_live(screen, live, was, warm, glass) if live else settle(screen, kind, glass)
    if gone := drop_live(screen):  # before the glass lifts, or it would lift onto the old scene in characters
        waited += f"; {gone}"
    glass.fade(transition_of(pack, load_packs())["ms"] if kind in PAGE_KINDS else glass_ms())
    return f"WE reload under glass ({waited})"


def leave_live(screen: str, scr: dict, cmd: list, ms: int) -> str:
    """From a scene in characters to livery's page, which WE has to load (about a second, and WE
    drops the scene at once). With a poster of the next picture (page_poster) the moving
    characters turn into it on the glass right away and WE reloads under it. Without one the
    characters go on moving until WE drops the scene, hold their last frame of it, and once the
    page has the new picture up, a still of them crossfades to it."""
    import time
    forget_shown(screen)
    poster = page_poster(screen)
    glass = open_glass(scr["n"], poster, ms) if poster is not None else None
    if glass is not None and not glass.has_poster:  # grabbed at another resolution
        glass.fade(0)
        glass = None
    if glass is not None:
        gone = drop_live(screen)  # under the glass
        subprocess.run(cmd, check=False, timeout=30, creationflags=CREATE_NO_WINDOW)
        keep_muted()
        up = wait_shown(screen, 6.0)
        time.sleep(ms / 1000)  # the page fades its picture in, under the poster of it
        glass.fade(glass_ms())
        return ("WE reload under its poster (" + (f"page up after {up:.1f} s" if up is not None else
                "page didn't report in 6 s") + (f"; {gone}" if gone else "") + ")")
    subprocess.run(cmd, check=False, timeout=30, creationflags=CREATE_NO_WINDOW)
    keep_muted()
    up = wait_shown(screen, 6.0)
    glass = open_glass(scr["n"])
    gone = drop_live(screen)
    if glass is not None:
        glass.fade(ms)
    return ("WE reload under the characters (" + (f"page up after {up:.1f} s" if up is not None else
            "page didn't report in 6 s") + (f"; {gone}" if gone else "") + ")")


def glass_ms() -> int:
    """How long the glass takes to fade over a scene ("glass_fade_ms" in packs.json)."""
    try:
        return int(load_packs().get("glass_fade_ms", 500))
    except (OSError, ValueError, TypeError):
        return 500


def set_mute(data: dict, on: bool) -> str:
    """Wallpaper sound off/on in the engine: WE `-control mute|unmute` (all its wallpapers),
    Lively `app --volume 0|100`. livery's own page always plays videos muted."""
    notes = []
    used = {engine_of(data)} | {p.get("engine") for p in data.get("packs", {}).values() if p.get("engine")}
    exe = we_exe()  # only engines livery uses: a -control call would start one that isn't running
    if "we" in used and exe.exists():
        subprocess.run([str(exe), "-control", "mute" if on else "unmute"], check=False, timeout=30,
                       creationflags=CREATE_NO_WINDOW)
        notes.append("WE " + ("muted" if on else "unmuted"))
    lv = lively_exe(data) if "lively" in used else None
    if lv is not None:
        subprocess.run([str(lv), "app", "--volume", "0" if on else "100"], check=False, timeout=30,
                       creationflags=CREATE_NO_WINDOW)
        notes.append("Lively " + ("muted" if on else "volume 100"))
    return ", ".join(notes) or "no Wallpaper Engine or Lively found"


def keep_muted() -> None:
    """After an engine reload: "mute": true in packs.json keeps wallpapers silent."""
    try:
        data = load_packs()
        if data.get("mute"):
            set_mute(data, True)
    except Exception:
        pass


def open_glass(display: int, poster=None, poster_ms: int | None = None):
    """A still of the monitor over the wallpaper layer while WE reloads (winwall.Glass), or
    None: no WE window there, "glass": false in packs.json, or anything going wrong. With the
    new wallpaper's poster the still turns into it at once (in `poster_ms`), and the live scene
    fades in later."""
    try:
        forced = os.environ.get("LIVERY_GLASS")  # "1"/"0" overrides packs.json for one run
        if forced == "0" or forced != "1" and load_packs().get("glass", True) is False:
            return None
        import winwall
        from .screens import rect_of
        rect = rect_of(display)
        if rect is None:
            return None
        g = winwall.Glass(rect, poster, poster_ms)
        return g if g.open() else None
    except Exception:
        return None  # cosmetic — a switch never waits on it


def forget_shown(screen: str) -> None:
    try:
        done = json.loads(SHOWN.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if done.pop(screen, None) is not None:
        save_json(SHOWN, done)


def wait_shown(screen: str, limit: float, want: str | None = None) -> float | None:
    """Seconds until livery's page (or the live page) reports this screen's new version, or None."""
    import time
    if want is None:
        try:
            want = (json.loads(config.CURRENT.read_text(encoding="utf-8")).get("screens") or {}).get(screen, {}).get("version")
        except (OSError, ValueError):
            want = None
    t0 = time.monotonic()
    while want and time.monotonic() - t0 < limit:
        try:
            if json.loads(SHOWN.read_text(encoding="utf-8")).get(screen) == want:
                return time.monotonic() - t0
        except (OSError, ValueError):
            pass
        time.sleep(0.05)
    return None


def settle_live(screen: str, live: dict, was: bool, warm: bool, glass) -> str:
    """The glass over a switch to a scene drawn in characters (live.py), once WE has loaded it.
    From another live scene the characters stay and follow WE: the glass goes once they change
    under it. Else the characters are let on now (WE's command returns with the scene loaded): a
    host waiting hidden shows them at its first frame that isn't WE's flat in-between, a new one
    after WebView2 has started, and the glass goes when its page reports them."""
    if was:
        import winwall
        try:
            if winwall.covered(glass.rect):  # windows over the monitor: nobody sees it change
                return "covered by windows, no wait"
        except Exception:
            pass
        seen = glass.wait_changed(timeout=8.0)
        return f"characters changed after {seen:.2f} s" if seen is not None else "characters not seen to change in 8 s"
    let_live(screen, live["media"])
    if not live_exe():
        return "no livery-live.exe"
    limit = 4.0 if warm else 10.0  # WebView2 starting cold takes a while
    up = wait_shown(screen, limit, live.get("version"))
    return (f"characters up after {up:.1f} s" if up is not None else f"characters didn't report in {limit:.0f} s") + (
        " (warm)" if warm else "")


def settle(screen: str, kind: str, glass=None) -> str:
    """How long the glass stays: until livery's page reports the new picture is up (images,
    videos, web); for a WE scene, until the glass sees it drawn underneath (the glass is
    excluded from screen capture), else after "scene_settle_ms"."""
    import time
    if kind in PAGE_KINDS:
        up = wait_shown(screen, 6.0)
        return f"page up after {up:.1f} s" if up is not None else "page didn't report — lifted after 6 s"
    if glass is not None:
        import winwall
        try:
            if winwall.covered(glass.rect):
                return "covered by windows, no wait"
        except Exception:
            pass
        # Behind a poster a longer wait doesn't show (it looks like the scene), and lifting
        # early bared a scene WE hadn't drawn yet. Without one the old picture would hang on.
        limit = 8.0 if getattr(glass, "has_poster", False) else 3.0
        seen = glass.wait_changed(timeout=limit)
        if seen is not None:
            time.sleep(0.08)  # one more frame: the first changed one can be half drawn
            return f"scene seen after {seen:.2f} s" + (" (poster)" if limit > 3 else "")
        return f"scene not seen in {limit:.0f} s"
    try:
        ms = int(load_packs().get("scene_settle_ms", 1200))
    except (OSError, ValueError):
        ms = 1200
    time.sleep(ms / 1000)
    return f"scene given {ms} ms"


def show_windows(scr: dict, kind: str, path: str, dry_run: bool) -> str:
    if kind != "image":
        return (f"the windows engine shows images only — {'an animation' if kind == 'anim' else 'a ' + kind} "
                "needs lively or we (livery engine lively)")
    if dry_run:
        return f"Windows wallpaper on display {scr['n']}: {path}"
    set_windows_wallpaper(path, scr["n"])
    return "Windows wallpaper set"


def apply_wallpaper(monitor: str, pack: dict, dry_run: bool = False) -> str:
    """Every screen the pack mentions, through the engine in packs.json ("engine")."""
    from .screens import displays, pack_screens, screen_map, shown
    try:
        data = load_packs()
    except (OSError, ValueError):
        data = {"monitor": monitor}
    entries = pack_screens(pack, data)
    if not entries:
        return "no wallpaper in pack"
    try:
        present = displays()
    except Exception:
        present = []
    smap = screen_map(data, present)
    engine = pack.get("engine") or engine_of(data)
    notes = []
    for sname, entry in entries.items():
        scr = smap.get(sname)
        what = shown(entry)
        if pack.get("engine") == "we" and entry.get("wallpaper"):
            what = ("wallpaper", entry["wallpaper"])  # the pack asked for WE itself: the live scene, not its baked loop
        if scr is None or what is None:
            notes.append(f"{sname}: no such screen" if scr is None else f"{sname}: nothing to show")
            continue
        kind, path = what
        try:
            if engine != "we" and not dry_run and (gone := drop_live(sname)):
                notes.append(f"{sname}: {gone}")  # only WE's scenes are drawn live
            if engine == "lively":
                note = show_lively(sname, scr, kind, path, data, dry_run)
            elif engine == "windows":
                note = show_windows(scr, kind, path, dry_run)
            else:
                note = show_we(sname, scr, kind, path, entry, pack, dry_run)
                if not dry_run and sname in (_host_state().get("lively") or {}):
                    note += "; " + lively_close(sname, scr, data)  # Lively sat on top of WE here
        except Exception as e:  # one screen must never stop the others
            note = f"error: {e}"
        notes.append(note if len(entries) == 1 else f"{sname}: {note}")
    return "; ".join(notes)

def apply(name: str, dry_run: bool = False) -> None:
    data = load_packs()
    if name not in data["packs"]:
        sys.exit(f"no pack {name!r}; there are: {', '.join(data['packs'])}")
    p = data["packs"][name]
    print(f"> {name}")
    if dry_run:
        print("  termwall:", termwall_dir() / "theme.json", p["theme"])
    else:
        write_current(name, p)
        print("  termwall:", apply_theme(p))
        print("  led:", apply_leds(data, p))
        if data.get("apps"):
            from .apps import apply_apps
            print("  apps:", apply_apps(data, p))
    print(f"  wallpaper {data['monitor']}:", apply_wallpaper(data["monitor"], p, dry_run))

def cmd_poster(name: str, wait: float = 60.0) -> None:
    """Re-grab a WE pack's poster: the pack must be on the main monitor; waits (up to `wait`
    seconds) for the monitor to be uncovered, e.g. after Win+D."""
    import time
    data = load_packs()
    p = data["packs"].get(name)
    if p is None:
        sys.exit(f"no pack {name!r}")
    if not p.get("wallpaper"):
        sys.exit(f"{name} is shown by the livery page — its own file is the cover")
    if not same_path(we_current(we_exe().parent / "config.json").get(data["monitor"], ""), p["wallpaper"]):
        sys.exit(f"{name} is not on {data['monitor']} now — switch to it first")
    end = time.monotonic() + wait
    note = capture_poster(p)
    if not note.startswith("poster"):
        print(f"{note} — show the desktop (Win+D), waiting up to {wait:.0f} s…")
    while not note.startswith("poster") and time.monotonic() < end:
        time.sleep(1)
        note = capture_poster(p)
    print(f"{name}: {note}")
    if not note.startswith("poster"):
        sys.exit(1)
