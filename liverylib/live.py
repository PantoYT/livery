"""A Wallpaper Engine scene drawn in characters while it plays.

WE plays the scene as always. livery-live (the Rust program in live/) lays a window right above it
on that monitor, below every app and the taskbar, with live.html from the listener, and hands the
page the desktop as WE draws it (a capture of the desktop window itself: no taskbar, no app
windows, no mouse pointer). The page draws every frame with ascii.js. A pack asks for it with a WE
wallpaper and ASCII on:

    "wallpaper": "D:/.../431960/3344347988/scene.pkg", "ascii": {"size": 10}

current.json then calls that screen "live". switch.py lets the characters on (let_live) once WE
has loaded the scene, so the first ones are of the new scene and not of the wallpaper before it;
the listener starts a livery-live for that screen then (keep_live, twice a second), and its page
shows the window at the first frame that is not WE's flat in-between. Leaving the scene, the
characters go on moving over WE's reload; switch.py lays its glass (a still of them) over the
screen once the new picture is up, and takes the characters away under it (drop_live). The host
does not quit then: its page hides the window and stops the capture, and the next time the scene
comes back it shows again in a fraction of a second instead of starting WebView2 anew. It quits
when the listener is gone. Wallpaper Engine only: Lively and Windows show the scene, or its baked
loop, as they are.

"live_mask" in packs.json hides a rectangle of the desktop from the capture (monitor pixels,
[x, y, w, h], false for none). The default, "auto", hides the "Evaluation copy" watermark that
Explorer paints in the corner of every monitor on Windows Insider builds.
"""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import threading
import time
from ctypes import wintypes
from pathlib import Path
from urllib.parse import quote

from . import config
from .config import *  # noqa: F401,F403

EXE = "livery-live.exe"
LIVE_STATE = STATE / "live.json"  # screen → {"pid", "rect"}: a command-line run reads it to stop one
LIVE_GO = STATE / "live-go.json"  # screen → the scene switch.py has let a host draw (let_live)
SETTLE_STOP = 10.0     # seconds after a switch before the listener stops a host that still shows (fallback)
RETRY = (5, 30, 120)   # seconds before starting again after the 1st, 2nd, 3rd+ failure in a row
CREATE_NO_WINDOW = 0x08000000

_lock = threading.RLock()
_procs: dict[str, subprocess.Popen] = {}         # in the listener: the hosts it started
_tries: dict[str, tuple[int, float]] = {}        # screen → (failures in a row, not before)
_said: set[str] = set()                          # what keep_live has logged once already


def live_exe() -> Path | None:
    """livery-live.exe: LIVERY_LIVE_EXE, next to livery.py (installed), or a build in live/."""
    root = Path(__file__).resolve().parent.parent
    for p in (os.environ.get("LIVERY_LIVE_EXE"), root / EXE, root / "live" / "target" / "release" / EXE):
        if p and Path(p).is_file():
            return Path(p)
    return None


def live_look(pack: dict, data: dict, entry: dict, own: bool = True) -> dict | None:
    """The ASCII settings for a screen that shows a WE wallpaper drawn live, else None. A baked
    loop ("video") wins over the scene, as in apply_wallpaper, unless the pack asks for WE."""
    from .ascii import ascii_for
    from .screens import shown
    wall = entry.get("wallpaper")
    if not wall or (pack.get("engine") or engine_of(data)) != "we":
        return None
    if (shown(entry) or ("",))[0] != "wallpaper" and pack.get("engine") != "we":
        return None
    return ascii_for(pack, "wallpaper", wall, own=own)


def live_entry(screen: str) -> dict:
    """The screen's entry in current.json if it shows a live scene ("media", "ascii", ...), else {}."""
    try:
        cur = json.loads(config.CURRENT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    e = (cur.get("screens") or {}).get(screen) or {}
    return e if e.get("kind") == "live" else {}


def is_live(screen: str) -> bool:
    return bool(live_entry(screen))


def _go() -> dict:
    try:
        d = json.loads(LIVE_GO.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def live_state(screen: str) -> dict:
    """What live.html is told: is this screen live, with which settings, and may the characters
    show ("go"). switch.py lets them on once WE has the scene, and takes them away (drop_live) only
    once the next picture is up: leaving the scene, current.json names the next pack seconds before
    that (theme, lights and apps go first), and the characters go on moving meanwhile. "key"
    changes when any of that does (the long poll waits on it)."""
    e = live_entry(screen)
    g = _go().get(screen)
    go = bool(g) and (not e or g == e.get("media"))
    return {"kind": e.get("kind"), "version": e.get("version"), "ascii": e.get("ascii"), "go": go,
            "key": f"{e.get('version') or ''}|{int(go)}"}


def wait_live(screen: str, seen: str, limit: float = 25.0) -> None:
    """Hold live.html's request until live_state(screen)["key"] is no longer `seen` (both files
    are watched by their modification time, every 15 ms)."""
    end = time.monotonic() + limit
    last = None
    while time.monotonic() < end:
        try:
            m = (config.CURRENT.stat().st_mtime_ns, LIVE_GO.stat().st_mtime_ns if LIVE_GO.exists() else 0)
        except OSError:
            m = None
        if m != last:
            last = m
            if live_state(screen)["key"] != seen:
                return
        time.sleep(0.015)


def let_live(screen: str, media: str | None) -> None:
    """switch.py: the listener may draw this scene on this screen now (None: not yet, or not any
    more). Kept by the scene and not by the version, so a change of settings needs no new go."""
    with _lock:
        d = _go()
        if d.get(screen) == media:
            return
        if media is None:
            d.pop(screen, None)
        else:
            d[screen] = media
        try:
            save_json(LIVE_GO, d)
        except OSError:
            pass


# ── processes ───────────────────────────────────────────────────────────────

def _read() -> dict:
    try:
        d = json.loads(LIVE_STATE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(d: dict) -> None:
    try:
        save_json(LIVE_STATE, d)
    except OSError:
        pass


def _open(pid: int, access: int):
    k32 = ctypes.windll.kernel32
    k32.OpenProcess.restype = wintypes.HANDLE
    return k32.OpenProcess(access, False, int(pid))


def alive(pid) -> bool:
    """Is pid a running livery-live (and not a reused number)?"""
    if not isinstance(pid, int) or pid <= 0:
        return False
    k32 = ctypes.windll.kernel32
    h = _open(pid, 0x1000)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    try:
        code = wintypes.DWORD()
        if not k32.GetExitCodeProcess(h, ctypes.byref(code)) or code.value != 259:  # STILL_ACTIVE
            return False
        buf, n = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        return bool(k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n))) and buf.value.lower().endswith(EXE)
    finally:
        k32.CloseHandle(h)


def _kill(pid: int) -> None:
    h = _open(pid, 0x1001)  # PROCESS_TERMINATE | PROCESS_QUERY_LIMITED_INFORMATION
    if h:
        ctypes.windll.kernel32.TerminateProcess(h, 0)
        ctypes.windll.kernel32.WaitForSingleObject(h, 2000)
        ctypes.windll.kernel32.CloseHandle(h)


def stop_live(screen: str) -> bool:
    """Take a screen's host away. True if one was running."""
    with _lock:
        d = _read()
        e = d.pop(screen, None) or {}
        p = _procs.pop(screen, None)
        pid = e.get("pid") or (p.pid if p else None)
        was = alive(pid)
        if was:
            _kill(pid)
        if e:
            _write(d)
        return was


def stop_all() -> None:
    for screen in list(_read()) + list(_procs):
        stop_live(screen)


def window_of(pid) -> int | None:
    """livery-live's window (process pid), or None."""
    if not alive(pid):
        return None
    user32 = ctypes.windll.user32
    found: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        p = wintypes.DWORD()
        user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(p))
        if p.value == pid:
            cls = ctypes.create_unicode_buffer(32)
            user32.GetClassNameW(wintypes.HWND(hwnd), cls, 32)
            if cls.value == "liveryLive":
                found.append(hwnd)
                return False
        return True

    user32.EnumWindows(each, 0)
    return found[0] if found else None


def running(screen: str) -> bool:
    """Is there a host for this screen (showing or waiting hidden), seen from any process?"""
    return alive((_read().get(screen) or {}).get("pid"))


def showing(screen: str) -> bool:
    """Are this screen's characters on screen now?"""
    hwnd = window_of((_read().get(screen) or {}).get("pid"))
    return bool(hwnd) and bool(ctypes.windll.user32.IsWindowVisible(wintypes.HWND(hwnd)))


def drop_live(screen: str, wait: float = 1.0) -> str | None:
    """switch.py, right before the glass over a switch lifts: the characters go if this screen
    doesn't show a live scene any more (else the glass would lift onto the old pack in characters).
    The host's page hides its window when the listener tells it (live_state, at once); one that
    doesn't within `wait` seconds is stopped."""
    if is_live(screen):
        return None
    let_live(screen, None)  # coming back to the same scene later waits for WE again
    if screen not in _read() and screen not in _procs:
        return None
    end = time.monotonic() + wait
    while showing(screen):
        if time.monotonic() > end:
            return "live host stopped (it didn't hide)" if stop_live(screen) else None
        time.sleep(0.02)
    return "characters hidden" if running(screen) else None


# ── where, and what it is started with ──────────────────────────────────────

def _insider() -> bool:
    """A Windows Insider build, whose desktop carries the "Evaluation copy" watermark."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\WindowsSelfHost\Applicability") as k:
            return winreg.QueryValueEx(k, "IsRetailOS")[0] == 0
    except OSError:
        return False


def _scale(rect) -> float:
    """The monitor's scale (1.0 = 100 %)."""
    try:
        user32, shcore = ctypes.windll.user32, ctypes.windll.shcore
        user32.MonitorFromPoint.restype = wintypes.HANDLE
        hmon = user32.MonitorFromPoint(wintypes.POINT((rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2), 2)
        x, y = wintypes.UINT(), wintypes.UINT()
        if shcore.GetDpiForMonitor(hmon, 0, ctypes.byref(x), ctypes.byref(y)) == 0 and x.value:
            return x.value / 96
    except (OSError, AttributeError):
        pass
    return 1.0


def live_mask(data: dict, d: dict, insider: bool | None = None, scale: float | None = None) -> str | None:
    """--mask for a display (from screens.displays()), in its own pixels, or None."""
    m = data.get("live_mask", "auto")
    if isinstance(m, list) and len(m) == 4 and all(isinstance(v, int) and v >= 0 for v in m):
        return ",".join(map(str, m))
    if m != "auto" or not (_insider() if insider is None else insider):
        return None
    # the watermark sits in the work area's bottom right corner, just above the taskbar
    left, top = d["rect"][:2]
    wr, wb = d["work"][2:]
    s = _scale(d["rect"]) if scale is None else scale
    w, h = round(400 * s), round(44 * s)
    return f"{max(0, wr - left - w)},{max(0, wb - top - h)},{w},{h}"


def host_args(screen: str, d: dict, data: dict, token: str, exe: Path) -> list[str]:
    left, top, right, bottom = d["rect"]
    url = f"http://127.0.0.1:{LIVERY_PORT}/live?screen={quote(screen)}&t={quote(token)}"
    args = [str(exe), "--rect", f"{left},{top},{right - left},{bottom - top}", "--url", url,
            "--data", str(STATE / "webview2")]
    if m := live_mask(data, d):
        args += ["--mask", m]
    return args


def start_live(screen: str, d: dict, data: dict, token: str) -> str:
    exe = live_exe()
    if exe is None:
        return f"no {EXE}: build it (cargo build --release in live\\) or set LIVERY_LIVE_EXE"
    STATE.mkdir(parents=True, exist_ok=True)
    log_path = STATE / f"live-{screen}.log"
    if log_path.exists() and log_path.stat().st_size > 256_000:
        log_path.unlink()
    with open(log_path, "ab") as log:
        log.write(f"--- {time.strftime('%Y-%m-%d %H:%M:%S')}\n".encode())
        log.flush()
        p = subprocess.Popen(host_args(screen, d, data, token, exe), stdout=log, stderr=subprocess.STDOUT,
                             stdin=subprocess.DEVNULL, cwd=str(exe.parent), creationflags=CREATE_NO_WINDOW)
    with _lock:
        _procs[screen] = p
        s = _read()
        s[screen] = {"pid": p.pid, "rect": list(d["rect"]), "started": time.time()}
        _write(s)
    return f"live host started on display {d['n']} (pid {p.pid})"


def _tail(screen: str) -> str:
    try:
        lines = (STATE / f"live-{screen}.log").read_text(encoding="utf-8", errors="replace").splitlines()
        return " / ".join(lines[-3:])
    except OSError:
        return ""


EXIT = {0: "asked to quit", 1: "no window or no WebView2", 2: "bad arguments", 3: "the displays changed",
        4: "the desktop window went away", 5: "the capture didn't start"}


def wanted() -> set[str]:
    """The screens that get a host now: live in current.json, and let by switch.py."""
    try:
        cur = json.loads(config.CURRENT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    go = _go()
    return {s for s, v in (cur.get("screens") or {}).items()
            if (v or {}).get("kind") == "live" and go.get(s) == v.get("media")}


def keep_live(token: str, log=print) -> None:
    """The listener's half, twice a second: a host for every screen current.json calls "live"
    and switch.py has let draw that scene. A host of a screen that shows something else waits
    hidden (its page hides it); one that still shows once a switch has had time to settle is
    stopped."""
    try:
        changed = max(config.CURRENT.stat().st_mtime, LIVE_GO.stat().st_mtime if LIVE_GO.exists() else 0.0)
    except OSError:
        changed = 0.0
    want = wanted()
    with _lock:
        have = _read()
        for s in set(have) | set(_procs):
            p = _procs.get(s)
            if p is not None and p.poll() is not None and s not in have:
                _procs.pop(s, None)  # taken away by switch.py in another process (the command line)
                continue
            if s in want:
                continue
            # not live here now: the host waits hidden. One that ended goes off the books; one still
            # showing its characters once a switch has had time to settle is stopped (a fallback)
            if not alive((have.get(s) or {}).get("pid")) or time.time() - changed > SETTLE_STOP and showing(s):
                stop_live(s)
    if not want:
        return
    if live_exe() is None:  # a source install without a build: say so once, not twice a second
        if "exe" not in _said:
            _said.add("exe")
            log(f"  live: no {EXE}, the scene stays as it is: build it (cargo build --release in live\\)"
                " or set LIVERY_LIVE_EXE")
        return
    _said.discard("exe")
    from .screens import displays, screen_map
    data = load_packs()
    present = displays()
    smap = screen_map(data, present)
    for s in sorted(want):
        with _lock:
            p = _procs.get(s)
            if p is not None and p.poll() is not None:  # it ended by itself
                _procs.pop(s, None)
                st = _read()
                started = (st.pop(s, None) or {}).get("started", 0)
                _write(st)
                fails = _tries.get(s, (0, 0.0))[0]
                if p.returncode in (0, 3, 4):  # quit, displays, Explorer: start again, not a failure
                    fails, wait = 0, 0.0 if p.returncode == 0 else 2.0
                else:
                    fails = 1 if time.time() - started > 60 else fails + 1
                    wait = RETRY[min(fails, len(RETRY)) - 1]
                _tries[s] = (fails, time.monotonic() + wait)
                log(f"  live {s}: host ended ({EXIT.get(p.returncode, f'exit {p.returncode}')})"
                    + (f", again in {wait:.0f} s: {_tail(s)}" if wait > 2 else ""))
                continue
            e = _read().get(s) or {}
        scr = smap.get(s)
        d = next((x for x in present if scr and x["n"] == scr["n"]), None)
        if d is None:
            continue  # that monitor isn't connected
        if alive(e.get("pid")):
            if e.get("rect") == list(d["rect"]):
                continue
            stop_live(s)  # the monitor moved or changed size
        if time.monotonic() < _tries.get(s, (0, 0.0))[1]:
            continue
        log(f"  live {s}: {start_live(s, d, data, token)}")


def keeper(token: str) -> None:
    """The listener's thread. Hosts left by an earlier listener carry its token: they go first."""
    stop_all()
    while True:
        try:
            keep_live(token)
        except Exception as e:  # never let it take the listener down
            print("  live error:", e)
            time.sleep(5)
        time.sleep(0.5)
