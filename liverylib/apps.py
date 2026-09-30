"""The palette in everyday apps — each app keeps its own default look, only the colors move.

    "apps": ["discord", "spotify"]      in packs.json; `livery apps on|off NAME`

Every app is a plugin: a .py file in livery's integrations/ folder, or in LIVERY_HOME/plugins/
for your own (never shipped). A plugin defines

    apply(theme, data) -> str       required: recolor now (called on every pack switch)
    on(theme, data) -> str          optional: one-time install (a theme, a mod)
    off(data) -> str                optional: put the app's own colors back
    tick(data) -> str | None        optional: every 10 minutes (e.g. re-add a mod after an update)
    payload(theme, data) -> dict    optional: extra colors served at /palette under its name,
                                    for app themes that poll the listener live

An LED plugin defines led(color, data) (or set_color(color)) instead — see switch.apply_leds.
Shared here: color math, in-place writes, marked blocks, intensity, per-app state.
Every write goes in place (some Windows Home installs refuse temp-file + rename in AppData).
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

from . import config
from .config import *  # noqa: F401,F403

APPDATA = Path(os.environ.get("APPDATA", ""))
LOCALAPPDATA = Path(os.environ.get("LOCALAPPDATA", ""))
APPS_STATE = STATE / "apps.json"
MARK_START, MARK_END = "/* livery:start — generated on every pack switch; edit outside this block */", "/* livery:end */"

DEFAULT_INTENSITY = 40


def intensity(data: dict | None = None, app: str | None = None) -> int:
    """How strongly an app takes the accent: "<app>_intensity" in packs.json, else
    "apps_intensity", else the default."""
    try:
        data = data if data is not None else load_packs()
    except (OSError, ValueError):
        return DEFAULT_INTENSITY
    v = data.get(f"{app}_intensity") if app else None
    return int(v if v is not None else data.get("apps_intensity", DEFAULT_INTENSITY))


# ─── color math ──────────────────────────────────────────────────────────────

def rgb(h: str) -> tuple[int, int, int]:
    return int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)


def hexc(c) -> str:
    return "#" + "".join(f"{max(0, min(255, round(v))):02x}" for v in c)


def mix(a: str, b: str, t: float) -> str:
    """Linear-light mix (chroma.js "lrgb", which Vivaldi uses)."""
    return hexc(((1 - t) * x ** 2 + t * y ** 2) ** 0.5 for x, y in zip(rgb(a), rgb(b)))


def _lin(v):
    v /= 255
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def _gam(v):
    v = 12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055
    return v * 255


_M = ((0.4124564, 0.3575761, 0.1804375), (0.2126729, 0.7151522, 0.0721750), (0.0193339, 0.1191920, 0.9503041))
_MI = ((3.2404542, -1.5371385, -0.4985314), (-0.9692660, 1.8760108, 0.0415560), (0.0556434, -0.2040259, 1.0572252))
_WHITE = (0.95047, 1.0, 1.08883)


def to_lab(h: str) -> tuple[float, float, float]:
    r, g, b = (_lin(v) for v in rgb(h))
    xyz = [sum(m * c for m, c in zip(row, (r, g, b))) / w for row, w in zip(_M, _WHITE)]
    f = [t ** (1 / 3) if t > 216 / 24389 else (24389 / 27 * t + 16) / 116 for t in xyz]
    return 116 * f[1] - 16, 500 * (f[0] - f[1]), 200 * (f[1] - f[2])


def from_lab(L: float, a: float, b: float) -> str:
    fy = (L + 16) / 116
    fx, fz = fy + a / 500, fy - b / 200
    inv = [t ** 3 if t ** 3 > 216 / 24389 else (116 * t - 16) / (24389 / 27) for t in (fx, fy, fz)]
    xyz = [v * w for v, w in zip(inv, _WHITE)]
    return hexc(_gam(max(0.0, min(1.0, sum(m * c for m, c in zip(row, xyz))))) for row in _MI)


def darken(h: str, k: float) -> str:
    """chroma.js darken(k): Lab lightness − 18·k."""
    L, a, b = to_lab(h)
    return from_lab(max(0.0, L - 18 * k), a, b)


def brighten(h: str, k: float) -> str:
    return darken(h, -k)


def hsl(h: str) -> tuple[float, float, float]:
    import colorsys
    r, g, b = (v / 255 for v in rgb(h))
    hh, ll, ss = colorsys.rgb_to_hls(r, g, b)
    return hh * 360, ss * 100, ll * 100


def write_in_place(path: Path, text: str) -> None:
    """No temp + rename: in this machine's AppData, replacing a file fails (EFS flag)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "r+" if path.exists() else "w", encoding="utf-8", newline="\n") as f:
        f.truncate(0)  # empty first: a reader never sees new text followed by an old tail
        f.seek(0)
        f.write(text)


def merge_block(existing: str, block: str | None) -> str:
    """Replace livery's marked block (or remove it with block=None); the rest stays as it is."""
    if MARK_START in existing and MARK_END in existing:
        before, rest = existing.split(MARK_START, 1)
        existing = before + rest.split(MARK_END, 1)[1]
    existing = existing.strip("\n")
    if block is None:
        return existing + "\n" if existing else ""
    return block + "\n" + (existing + "\n" if existing else "")


# ─── plugins ─────────────────────────────────────────────────────────────────

_PLUGINS: dict[str, object] = {}


def plugin_dirs() -> list[Path]:
    return [HERE / "integrations", HOME / "plugins"]


def plugin_names() -> list[str]:
    seen: list[str] = []
    for d in plugin_dirs():
        if d.is_dir():
            seen += [f.stem for f in sorted(d.glob("*.py")) if not f.stem.startswith("_") and f.stem not in seen]
    return seen


def load_plugin(name: str):
    """integrations/NAME.py, else LIVERY_HOME/plugins/NAME.py — imported once."""
    if name in _PLUGINS:
        return _PLUGINS[name]
    for d in plugin_dirs():
        f = d / f"{name}.py"
        if f.is_file():
            spec = importlib.util.spec_from_file_location(f"livery_plugin_{name}", f)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            _PLUGINS[name] = mod
            return mod
    raise KeyError(f"no plugin {name!r} (looked in {', '.join(str(d) for d in plugin_dirs())})")


def app_names() -> list[str]:
    out = []
    for n in plugin_names():
        try:
            if hasattr(load_plugin(n), "apply"):
                out.append(n)
        except Exception:
            pass  # a broken plugin just isn't offered
    return out


# ─── plumbing ────────────────────────────────────────────────────────────────

def load_state() -> dict:
    try:
        return json.loads(APPS_STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(d: dict) -> None:
    save_json(APPS_STATE, d)


def palette_payload(pack: dict) -> dict:
    """What /palette serves: colors only (nothing secret), for live-polling app themes."""
    t = pack["theme"]
    out: dict = {"theme": {k: t[k] for k in THEME_KEYS}}
    try:
        data = load_packs()
    except (OSError, ValueError):
        return out
    for name in data.get("apps", []):
        try:
            mod = load_plugin(name)
            if hasattr(mod, "payload"):
                out[name] = mod.payload(t, data)
        except Exception:
            pass
    return out


def apply_apps(data: dict, pack: dict) -> str:
    notes = []
    for name in data.get("apps", []):
        try:
            notes.append(f"{name} {load_plugin(name).apply(pack['theme'], data)}")
        except Exception as e:  # an app must never block a switch
            notes.append(f"{name} error: {e}")
    return ", ".join(notes) or "none"


def tick_apps(data: dict) -> list[str]:
    """Every 10 minutes from the listener: plugins that need upkeep get a call."""
    notes = []
    for name in data.get("apps", []):
        try:
            mod = load_plugin(name)
            if hasattr(mod, "tick") and (note := mod.tick(data)):
                notes.append(f"{name}: {note}")
        except Exception as e:
            notes.append(f"{name} tick error: {e}")
    return notes


def cmd_apps(args: list[str]) -> None:
    """livery apps                       → which apps follow the palette
       livery apps on|off NAME           → any app plugin (integrations/ or LIVERY_HOME/plugins/)
       livery apps intensity N [NAME]    → how much accent the apps take (0-100)"""
    data = load_packs()
    on = data.setdefault("apps", [])
    names = app_names()
    if not args:
        for a in names:
            print(f"  {a:10} {'on ' if a in on else 'off'}   intensity {intensity(data, a)}")
        print("  livery apps on|off NAME;  livery apps intensity 0-100 [NAME]")
        return
    if args[0] == "intensity" and len(args) in (2, 3):
        if len(args) == 3 and args[2] not in names:
            sys.exit(f"no app {args[2]!r} ({', '.join(names)})")
        key = f"{args[2]}_intensity" if len(args) == 3 else "apps_intensity"
        data[key] = max(0, min(100, int(args[1])))
        save_json(PACKS, validate(data))
        cur = json.loads(config.CURRENT.read_text(encoding="utf-8")).get("pack")
        print(f"{key} {data[key]}:", apply_apps(data, data["packs"][cur]))
        return
    if args == ["off", "all"]:  # the uninstaller: every app back to its own colors
        for app in list(on):
            cmd_apps(["off", app])
        return
    if len(args) != 2 or args[0] not in ("on", "off") or args[1] not in names:
        sys.exit(f"usage: livery apps [on|off {'|'.join(names)}] | livery apps intensity 0-100 [NAME]")
    what, app = args
    mod = load_plugin(app)
    try:
        cur = json.loads(config.CURRENT.read_text(encoding="utf-8")).get("pack")
        theme = data["packs"][cur]["theme"]
    except (OSError, ValueError, KeyError):
        theme = next(iter(data["packs"].values()))["theme"]
    if what == "on":
        if app not in on:
            on.append(app)
        save_json(PACKS, validate(data))
        print(f"{app}: {mod.apply(theme, data)}")
        if hasattr(mod, "on"):
            print(f"{app}: {mod.on(theme, data)}")
    else:
        if app in on:
            on.remove(app)
        save_json(PACKS, validate(data))
        print(f"{app}: {mod.off(data) if hasattr(mod, 'off') else 'off'}")
