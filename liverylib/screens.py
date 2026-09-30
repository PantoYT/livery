"""Screens: which monitors exist, what a pack puts on each, and how every engine numbers them.

livery names a monitor by its Windows display number n (\\\\.\\DISPLAYn — stable, and what
Windows' own display settings call "1", "2", …). The engines number monitors differently:

    Wallpaper Engine   -monitor n-1   ("MonitorK" in its config.json, K = n-1)
    Lively             --monitor n    (its screen Index = the display number)
    Windows            by the monitor's rectangle (IDesktopWallpaper)

packs.json may name screens, override an engine's number if a setup disagrees, and give a
screen a default — what it shows whenever a pack doesn't mention it (termwall, say):

    "screens": {"main": 2, "side": {"display": 1, "default": {"page": "E:/termwall/index.html"}}}

Without "screens", the main screen comes from "monitor" (WE's "MonitorK" → display K+1) and
every other display is "displayN". A pack's own top-level "image"/"video"/"wallpaper" go to
the main screen; "screens" in a pack puts things on the others:

    "screens": {"side": {"page": "E:/termwall/index.html"}, "third": {"image": "C:/x.png"}}

Content kinds: image, video, web (a Workshop web wallpaper's index.html, shown in an iframe
inside livery's page — instant like images), wallpaper (a WE project, played by WE), page
(an HTML wallpaper the engine opens itself — termwall; a WE project in WE). A screen a pack doesn't mention is left alone.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes

KINDS = ("image", "video", "web", "wallpaper", "page")
PAGE_KINDS = ("image", "video", "web")  # shown inside livery's own page: switching needs no reload


def displays() -> list[dict]:
    """[{"n": 2, "device": "\\\\.\\DISPLAY2", "rect": (l, t, r, b), "w", "h", "primary"}] by n."""
    import winwall
    winwall._dpi_aware()  # real pixels, the same numbers IDesktopWallpaper reports
    user32 = ctypes.windll.user32

    class MONITORINFOEXW(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD), ("szDevice", wintypes.WCHAR * 32)]

    out: list[dict] = []

    @ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)
    def each(hmon, _dc, _rc, _lp):
        mi = MONITORINFOEXW()
        mi.cbSize = ctypes.sizeof(MONITORINFOEXW)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            r, wk = mi.rcMonitor, mi.rcWork
            dev = mi.szDevice
            digits = "".join(ch for ch in dev.rsplit("DISPLAY", 1)[-1] if ch.isdigit())
            out.append({"n": int(digits) if digits else len(out) + 1, "device": dev,
                        "rect": (r.left, r.top, r.right, r.bottom), "work": (wk.left, wk.top, wk.right, wk.bottom),
                        "w": r.right - r.left,
                        "h": r.bottom - r.top, "primary": bool(mi.dwFlags & 1)})
        return 1

    user32.EnumDisplayMonitors(None, None, each, 0)
    return sorted(out, key=lambda d: d["n"])


def main_display(data: dict) -> int:
    """The main screen's display number: "screens" → "main", else from "monitor" (MonitorK)."""
    s = (data.get("screens") or {}).get("main")
    if s is not None:
        return int(s["display"] if isinstance(s, dict) else s)
    return int(str(data.get("monitor", "Monitor0")).removeprefix("Monitor")) + 1


def screen_map(data: dict, present: list[dict] | None = None) -> dict[str, dict]:
    """name → {"n", "we": "MonitorK", "lively": n}. Named screens from packs.json first, then
    every other display present as "displayN"."""
    out: dict[str, dict] = {}
    named = dict(data.get("screens") or {})
    named.setdefault("main", main_display(data))
    for name, v in named.items():
        n = int(v["display"] if isinstance(v, dict) else v)
        extra = v if isinstance(v, dict) else {}
        out[name] = {"n": n, "we": extra.get("we", f"Monitor{n - 1}"), "lively": int(extra.get("lively", n))}
    taken = {s["n"] for s in out.values()}
    for d in present or []:
        if d["n"] not in taken:
            out[f"display{d['n']}"] = {"n": d["n"], "we": f"Monitor{d['n'] - 1}", "lively": d["n"]}
    return out


def pack_screens(pack: dict, data: dict) -> dict[str, dict]:
    """What a pack puts where: {screen name: {kind: path}}. Top-level fields = the main screen."""
    out: dict[str, dict] = {}
    main = {k: pack[k] for k in KINDS if pack.get(k)}
    if main:
        out["main"] = main
    for name, entry in (pack.get("screens") or {}).items():
        if isinstance(entry, str):
            entry = {"image": entry}
        out[name] = {k: v for k, v in entry.items() if k in KINDS and v}
    for name, v in (data.get("screens") or {}).items():  # a screen's "default": what it shows
        if isinstance(v, dict) and v.get("default") and name not in out:  # when a pack is silent
            d = v["default"] if isinstance(v["default"], dict) else {"image": v["default"]}
            out[name] = {k: x for k, x in d.items() if k in KINDS and x}
    return out


def shown(entry: dict) -> tuple[str, str] | None:
    """(kind, path) a screen actually shows: a baked scene has "video" plus its source
    "wallpaper" — the video wins; a plain WE project is shown as itself."""
    for k in ("image", "video", "web", "page", "wallpaper"):
        if entry.get(k):
            return k, entry[k]
    return None


def validate_screens(pack_name: str, pack: dict, data: dict) -> None:
    names = set(screen_map(data)) | {f"display{n}" for n in range(1, 17)}
    for name, entry in (pack.get("screens") or {}).items():
        if name not in names:
            raise ValueError(f'{pack_name}: screen {name!r} is not in "screens" (or displayN)')
        if isinstance(entry, str):
            continue
        if not isinstance(entry, dict) or not any(entry.get(k) for k in KINDS):
            raise ValueError(f'{pack_name}: screen {name!r} needs one of {", ".join(KINDS)}')
    for name, v in (data.get("screens") or {}).items():
        n = v.get("display") if isinstance(v, dict) else v
        if not isinstance(n, int) or n < 1:
            raise ValueError(f'"screens": {name!r} must be a display number (1, 2, …)')
        d = v.get("default") if isinstance(v, dict) else None
        if d is not None and not (isinstance(d, str) or isinstance(d, dict) and any(d.get(k) for k in KINDS)):
            raise ValueError(f'"screens": {name!r} "default" needs one of {", ".join(KINDS)}')


def rect_of(n: int, work: bool = False) -> tuple[int, int, int, int] | None:
    """A display's rectangle; work=True leaves out the taskbar."""
    return next((d["work" if work else "rect"] for d in displays() if d["n"] == n), None)
