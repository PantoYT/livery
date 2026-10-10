"""settings.toml: livery's global settings in one commented file, next to packs.json.

Every setting is listed with what it does and what it accepts; a setting that isn't set
stays as a commented-out line with its default. load_packs() lays this file over
packs.json, and save_json(PACKS, ...) writes these keys here and the rest (packs, screens,
the schedule, OpenRGB zones) to packs.json, so every command and the TUI keep working on
one dict. The listener reads it on every event, so an edit lands on the next key press.
"""

from __future__ import annotations

import json
from pathlib import Path

ENGINE_CHOICES = ("we", "lively", "windows")
TRANSITION_STYLES = ("fade", "blur", "zoom", "slide", "none")
APPS = ("discord", "spotify", "vivaldi", "chrome", "firefox")


def _str_in(*allowed):
    return lambda v: isinstance(v, str) and v in allowed


def _int_in(lo, hi):
    return lambda v: isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi


def _str_list(v):
    return isinstance(v, list) and all(isinstance(x, str) and x for x in v)


def _boot(v):
    return isinstance(v, str) and bool(v)  # a pack name is checked against the packs by validate()


def _logo(v):
    import re
    return isinstance(v, str) and re.fullmatch(r"match|auto|windows|tux|none|[a-z0-9-]{1,30}", v) is not None


def _wled(v):
    return (isinstance(v, dict) and set(v) <= {"host", "bri"} and isinstance(v.get("host", ""), str)
            and _int_in(1, 255)(v.get("bri", 1)))


def _transition(v):
    return (isinstance(v, dict) and set(v) <= {"style", "ms"} and v.get("style", "fade") in TRANSITION_STYLES
            and _int_in(0, 5000)(v.get("ms", 350)))


def _roles(v):
    return isinstance(v, dict) and all(r in ("accent", "secondary", "text", "bg", "dim", "faint") for r in v.values())


def _path(v):
    return isinstance(v, str) and bool(v)


# key, what it does (lines), choices, default (None = unset), check
SPEC = [
    ("engine", ["Who shows the wallpapers: we = Wallpaper Engine, lively = Lively Wallpaper (free),",
                "windows = Windows itself (images only)"], "we | lively | windows", "we", _str_in(*ENGINE_CHOICES)),
    ("boot", ["The pack shown when you log on: last = leave what was there, random = a random",
              "hotkey pack, random:all = any pack, random:a,b,c = one of those, or a pack name"],
     "last | random | random:all | random:a,b | PACK", "last", _boot),
    ("hotkeys", ["One key combination per slot; packs are put on these slots (livery key PACK SLOT).",
                 "Modifiers: Ctrl, Alt, Shift, Win. Keys: A-Z, 0-9, Num0-Num9, F1-F24 (F13-F24 for macro keys)"],
     None, [f"Ctrl+Alt+{n}" for n in range(1, 8)],
     _str_list),
    ("apps", ["Apps that take each pack's colors"], ", ".join(APPS) + " (and app plugins)", [], _str_list),
    ("apps_intensity", ["How strongly the apps take the accent color, 0 (none) to 100"], "0-100", 40, _int_in(0, 100)),
    *[(f"{a}_intensity", ["The same per app, 0-100; wins over apps_intensity"] if i == 0 else [], None, None,
       _int_in(0, 100)) for i, a in enumerate(APPS)],
    ("leds", ["Lights that follow the palette"], "openrgb, wled (and LED plugins)", [], _str_list),
    ("led_roles", ["Which palette color a light takes, per light: { wled = \"secondary\" }"],
     "accent | secondary | text | bg | dim | faint (default: accent)", None, _roles),
    ("wled", ["A WLED controller: its address, brightness 1-255 (optional)"], None, None, _wled),
    ("mute", ["true keeps the wallpapers silent (also after Wallpaper Engine restarts)"], "true | false", False,
     lambda v: isinstance(v, bool)),
    ("transition", ["How a new wallpaper comes in, for packs without their own; ms = how long"],
     "style: " + " | ".join(TRANSITION_STYLES) + "; ms: 0-5000", {"style": "fade", "ms": 350}, _transition),
    ("termwall_logo", ["termwall's logo and colors for every pack: match = the Linux distro whose colors",
                       "are nearest the pack's (its logo, colors pulled toward the pack); otherwise",
                       "termwall's own setting (termwall.toml) is used"], "match", None, _logo),
    ("port", ["The listener's port on 127.0.0.1. Change it only if another program has 9003;",
              "restart the listener after (livery restart)"], "1024-65535", 9003, _int_in(1024, 65535)),
    ("glass_fade_ms", ["Fade of the cover shown while Wallpaper Engine swaps a scene"], "0-5000", 500,
     _int_in(0, 5000)),
    ("scene_settle_ms", ["How long a Wallpaper Engine scene gets to load before the cover lifts"], "0-10000", 1200,
     _int_in(0, 10000)),
    ("monitor", ["Wallpaper Engine's name for the main monitor (livery setup finds it)"], "Monitor1, Monitor2, ...",
     "Monitor1", lambda v: isinstance(v, str) and v.startswith("Monitor")),
    ("termwall", ["termwall's folder, if livery doesn't find it by itself; \"off\" = livery leaves",
                  "termwall's colors alone (livery termwall off / auto)"], "a folder | off", None, _path),
    ("we_exe", ["wallpaper64.exe (or 32), if livery doesn't find Wallpaper Engine by itself"], "a file", None, _path),
    ("lively_exe", ["Lively.exe, if livery doesn't find Lively by itself"], "a file", None, _path),
]
KEYS = tuple(k for k, *_ in SPEC)


def _toml(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)  # a JSON string is a valid TOML basic string
    if isinstance(v, list):
        return "[" + ", ".join(_toml(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{json.dumps(k) if not k.replace('_', '').replace('-', '').isalnum() else k} = {_toml(x)}"
                                for k, x in v.items()) + " }"
    raise TypeError(type(v))


EXAMPLES = {"wled": {"host": "192.168.1.50", "bri": 128}, "led_roles": {"wled": "secondary"},
            "termwall_logo": "match", "termwall": "C:/Users/you/termwall",
            "we_exe": "C:/Program Files (x86)/Steam/steamapps/common/wallpaper_engine/wallpaper64.exe",
            "lively_exe": "C:/Program Files/Lively Wallpaper/Lively.exe",
            **{f"{a}_intensity": 40 for a in APPS}}


def render(data: dict) -> str:
    out = ["# livery settings. Edit a value and save: it applies from the next key press",
           "# (port: after livery restart). A line starting with # is off and shows the default",
           "# or an example; remove the # to set it. Packs, screens and the schedule stay in",
           "# packs.json. livery check tells you which line is wrong. This file is rewritten",
           "# whenever livery changes a setting (setup, the TUI, commands), so keep notes elsewhere.",
           ""]
    for i, (key, doc, choices, default, _) in enumerate(SPEC):
        out += [f"# {line}" for line in doc]
        if choices or default is not None:
            parts = ([f"choices: {choices}"] if choices else []) + (
                [f"default: {_toml(default)}"] if default is not None and key != "hotkeys" else [])
            out.append("# " + "   ".join(parts))
        if key in data and data[key] is not None:
            out.append(f"{key} = {_toml(data[key])}")
        else:
            out.append(f"# {key} = {_toml(default if default is not None else EXAMPLES[key])}")
        if i + 1 == len(SPEC) or SPEC[i + 1][1]:  # entries without their own comment stay together
            out.append("")
    return "\n".join(out).rstrip("\n") + "\n"


def parse(text: str, name: str = "settings.toml") -> dict:
    """The file as a dict; a syntax error or a value livery can't use is a ValueError that
    names the line, like packs.json's errors."""
    import tomllib
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise ValueError(f"{name} is not valid TOML: {e}") from None
    problems = check(raw)
    if problems:
        raise ValueError(f"{name}: " + "; ".join(problems))
    return raw


def check(raw: dict) -> list[str]:
    checks = {k: (c, ch) for k, _, ch, _, c in SPEC}
    out = []
    for k, v in raw.items():
        if k not in checks:
            out.append(f"{k}: unknown setting")
        elif not checks[k][0](v):
            out.append(f"{k} = {_toml(v) if not isinstance(v, dict) else 'table'}: not accepted"
                       + (f" ({checks[k][1]})" if checks[k][1] else ""))
    return out


def path_for(packs: Path) -> Path:
    return packs.with_name("settings.toml")


def merge(data: dict, packs: Path) -> dict:
    """data (from packs.json) with settings.toml laid over it. Without settings.toml, the
    global keys still in packs.json are used as they are (an older livery)."""
    f = path_for(packs)
    if not f.exists():
        return data
    own = parse(f.read_text(encoding="utf-8"), f.name)
    out = {k: v for k, v in data.items() if k not in KEYS}
    out.update(own)
    if "engine" in own:
        out.pop("host", None)  # the older name of "engine"
    return out


def split(data: dict) -> tuple[dict, dict]:
    """(settings for settings.toml, the rest for packs.json)."""
    return ({k: v for k, v in data.items() if k in KEYS and v is not None},
            {k: v for k, v in data.items() if k not in KEYS})


def write(f: Path, settings: dict) -> None:
    with open(f, "a+", encoding="utf-8") as fh:  # in place: no temp+rename (EFS-broken AppData)
        fh.seek(0)
        fh.truncate()
        fh.write(render(settings))
