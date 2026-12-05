"""ASCII wallpapers: a pack's own picture or video drawn as characters, and animations that are
characters from the start.

The drawing happens in livery's page (ascii.js, WebGL2; ascii_scenes.js has the animations). Here:
the settings, what the page is told, and the `livery ascii` command. Off unless a pack says so:

    "ascii": {"size": 10}     the pack's picture (or video) as characters; {} = every default
    "anim": "tree"            an animation instead of a picture
"""

from __future__ import annotations

import functools
import hashlib
import json
import re
import sys
from pathlib import Path

from . import config
from .config import *  # noqa: F401,F403

ANIMATIONS = {
    "tree": "a Christmas tree turning in falling snow, with lights and presents",
    "rain": "rain over a city at night: windows, neon, cars, a wet street, now and then lightning",
    "spin": "a solid turning in space that becomes another one: a knot, a cube, a wavy sphere",
}

# setting → (what it takes, default, what it does). A tuple of words = one of them; (low, high) =
# a number in between (whole when both ends are).
ASCII_SETTINGS = {
    "chars": (("classic", "lines", "braille", "blocks", "kana", "binary"), "classic",
              "which characters: every letter and sign, only thin ones, braille dots, blocks, half-width katakana"
              " and digits, or 0 and 1"),
    "size": ((6, 40), 10, "height of a character in pixels: small reads as the picture, big as text"),
    "color": (("picture", "palette", "accent"), "picture",
              "the picture's own colors, the palette's (accent, secondary, text for greys), or the accent alone"),
    "ground": ((0.0, 0.8), 0.4, "color=picture: how much of its color shows between the characters; 0 = black"),
    "contrast": ((0.5, 2.5), 1.0, "more = fewer mid tones"),
    "glow": ((0.0, 1.5), 0.0, "light spilling around the characters"),
    "scanlines": ((0.0, 0.8), 0.0, "dark lines of an old monitor"),
    "backdrop": (("auto", "drop", "keep"), "auto",
                 "a flat background: drop leaves it dark, keep draws it; auto = keep in the picture's own colors, else drop"),
    "effect": (("none", "fall"), "none",
               "what moves on it: fall = streams of characters running down the screen (a picture is then drawn 24 times a second)"),
    "speed": ((0.25, 3.0), 1.0, "how fast the effect runs"),
}
ANIM_DEFAULTS = {"size": 16, "color": "palette", "glow": 0.5, "scanlines": 0.15}

# Starting points: livery ascii PACK look=NAME, then change what you like.
LOOKS = {
    "full": ({}, "the whole picture in its own colors; the characters show up close"),
    "cutout": ({"size": 12, "ground": 0.0, "glow": 0.5, "scanlines": 0.15, "backdrop": "drop"},
               "its own colors on near black, a flat background left out"),
    "single": ({"size": 12, "color": "accent", "glow": 0.5, "scanlines": 0.15},
               "one color, the pack's accent, on near black, like an old terminal"),
}

# how far one press goes in the board
ASCII_STEPS = {"size": 1, "ground": 0.1, "contrast": 0.1, "glow": 0.1, "scanlines": 0.05, "speed": 0.25}


def ascii_step(key: str, value, by: int):
    """The next value of a setting in that direction: numbers stop at their ends, words go round."""
    takes = ASCII_SETTINGS[key][0]
    if isinstance(takes[0], str):
        return takes[(takes.index(value) + by) % len(takes)]
    v = round(min(takes[1], max(takes[0], value + by * ASCII_STEPS[key])), 3)
    return int(v) if isinstance(takes[0], int) else v


CODE = Path(__file__).resolve().parent


@functools.lru_cache(maxsize=1)
def ascii_js() -> str:
    """The page's ascii.js: the renderer and the animations in one file. Read once per run: the
    page's version comes from it, and a listener that saw the code change under it (an update)
    would name a version its pages on disk don't have, and they would reload for ever."""
    return (CODE / "ascii.js").read_text(encoding="utf-8") + "\n" + (CODE / "ascii_scenes.js").read_text(encoding="utf-8")


def ascii_value(key: str, text) -> object:
    """A setting's value from text or packs.json; ValueError with what it takes."""
    if key not in ASCII_SETTINGS:
        raise ValueError(f"unknown ascii setting {key!r}; there are: {', '.join(ASCII_SETTINGS)}")
    takes = ASCII_SETTINGS[key][0]
    if isinstance(takes[0], str):
        if text in takes:
            return text
        raise ValueError(f"ascii {key} is one of: {', '.join(takes)}")
    try:
        if isinstance(text, bool):
            raise ValueError
        v = float(text)
        if not takes[0] <= v <= takes[1] or isinstance(takes[0], int) and v != int(v):
            raise ValueError
    except (TypeError, ValueError):
        raise ValueError(f"ascii {key} is a number from {takes[0]} to {takes[1]}") from None
    return int(v) if isinstance(takes[0], int) else v


def check_ascii(name: str, pack: dict) -> None:
    """ValueError when a pack's "ascii" isn't settings livery knows."""
    s = pack.get("ascii")
    if s is None:
        return
    if not isinstance(s, dict) or not isinstance(s.get("on", True), bool):
        raise ValueError(f'{name}: "ascii" is an object of settings: {", ".join(ASCII_SETTINGS)} (and "on": true|false)')
    for k, v in s.items():
        if k != "on":
            try:
                ascii_value(k, v)
            except ValueError as e:
                raise ValueError(f"{name}: {e}") from None


def ascii_on(pack: dict) -> bool:
    """Does this pack turn its pictures into characters?"""
    s = pack.get("ascii")
    return s is not None and s.get("on", True)


def ascii_for(pack: dict, kind: str, what: str, own: bool = True) -> dict | None:
    """What the page needs to draw this screen in characters, or None for the plain thing. own:
    the pack itself put it there; a monitor's default picture stays a picture."""
    if kind != "anim" and not (own and kind in ("image", "video", "wallpaper") and ascii_on(pack)):
        return None
    mine = {k: v for k, v in (pack.get("ascii") or {}).items() if k != "on"}
    out = {k: d for k, (_, d, _) in ASCII_SETTINGS.items()}
    if kind == "anim":
        out = {**out, **ANIM_DEFAULTS, "anim": what}
    return {**out, **mine, "colors": {k: pack["theme"][k] for k in THEME_KEYS}}


def ascii_tag(payload: dict | None) -> str:
    """Added to a screen's version, so the page draws again when a setting or a color changes."""
    return "" if payload is None else "~" + hashlib.sha1(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:8]


def scene_theme(name: str) -> dict[str, str]:
    """An animation's own colors (from ascii_scenes.js) as a pack's palette."""
    text = (CODE / "ascii_scenes.js").read_text(encoding="utf-8")
    cls = re.search(r"root\.LiveryScenes = \{[^}]*\b" + re.escape(name) + r": (\w+)", text)
    own = cls and re.search(cls.group(1) + r"\.OWN = \{(.*?)\};", text)
    colors = dict(re.findall(r'(\w+): "(#[0-9a-fA-F]{6})"', own.group(1))) if own else {}
    return {k: colors[k] for k in THEME_KEYS}


# ─── livery ascii ────────────────────────────────────────────────────────────

USAGE = """livery ascii                          packs drawn in characters, the settings, the animations
livery ascii PACK on | off            the pack's picture or video as characters (off keeps the settings)
livery ascii PACK look=full|cutout|single   a starting point: every setting at once
livery ascii PACK KEY=VALUE ...       change settings (and turn it on), e.g. size=8 chars=braille
livery ascii PACK default             every setting back to its default
livery ascii new NAME ANIMATION [KEY] a pack that is an animation"""


def look_of(settings: dict | None) -> str | None:
    """The look these settings are, None when somebody changed something since."""
    mine = {k: v for k, v in (settings or {}).items() if k != "on"}
    return next((n for n, (d, _) in LOOKS.items() if d == mine), None)


def _show(v) -> str:
    return f"{v:g}" if isinstance(v, float) else str(v)


def ascii_text(pack: dict) -> str:
    """One line: what a pack's ASCII looks like ("" when it has none)."""
    if not pack.get("anim") and not ascii_on(pack):
        return ""
    s = ascii_for(pack, "anim" if pack.get("anim") else "image", pack.get("anim") or "")
    return ", ".join([s["chars"] if not pack.get("anim") else f"animation {pack['anim']}", f"{s['size']} px", f"color {s['color']}"]
                     + [f"{k} {_show(s[k])}" for k in ("ground", "contrast", "glow", "scanlines", "backdrop", "effect", "speed")
                        if s[k] != {**{n: d for n, (_, d, _) in ASCII_SETTINGS.items()}, **(ANIM_DEFAULTS if pack.get("anim") else {})}[k]])


def cmd_ascii(args: list[str]) -> None:
    """livery ascii: see USAGE."""
    data = load_packs()
    if not args:
        for n, p in data["packs"].items():
            if line := ascii_text(p):
                print(f"  {n:14} {line}")
            elif p.get("ascii") is not None:
                print(f"  {n:14} off")
        print("\nlooks (livery ascii PACK look=NAME):")
        for n, (_, what) in LOOKS.items():
            print(f"  {n:10} {what}")
        print("\nsettings (livery ascii PACK KEY=VALUE ...):")
        for k, (takes, default, what) in ASCII_SETTINGS.items():
            print(f"  {k:10} {' | '.join(takes) if isinstance(takes[0], str) else f'{_show(takes[0])}-{_show(takes[1])}'}"
                  f"   (default {_show(default)})\n             {what}")
        print("\nanimations (livery ascii new NAME ANIMATION [KEY], or livery place PACK SCREEN anim:NAME):")
        for n, what in ANIMATIONS.items():
            print(f"  {n:10} {what}")
        return
    if args[0] in ("help", "-h", "--help", "/?"):
        print(USAGE)
        return
    if args[0] == "new" and len(args) in (3, 4) and "=" not in args[1]:
        return ascii_new(args[1], args[2], args[3] if len(args) > 3 else None)
    name, rest = args[0], args[1:]
    p = data["packs"].get(name)
    if p is None:
        sys.exit(f"no pack {name!r}; there are: {', '.join(data['packs'])}")
    if not rest:
        print(f"{name}: {ascii_text(p) or 'a plain picture'}")
        return
    from .screens import pack_screens, shown
    we = (p.get("engine") or engine_of(data)) == "we"
    if not any(w and (w[0] in ("image", "video", "anim") or w[0] == "wallpaper" and we)
               for w in map(shown, pack_screens(p, data).values())):
        sys.exit(f"{name} shows nothing livery can draw in characters (a picture, a video, an animation, "
                 f"or a Wallpaper Engine scene with the we engine)"
                 + (f"; livery bake {name} turns its scene into a video first" if p.get("wallpaper") else ""))
    if rest == ["off"]:
        if p.get("anim"):
            sys.exit(f"{name} is an animation, there is no plain picture under it. Delete it: livery remove {name}")
        if p.get("ascii"):
            p["ascii"] = {**p["ascii"], "on": False}  # the settings stay for the next time
        else:
            p.pop("ascii", None)
    elif rest == ["default"]:
        p["ascii"] = {}
    else:
        new = {k: v for k, v in (p.get("ascii") or {}).items() if k != "on"}
        for a in rest if rest != ["on"] else []:
            k, sep, v = a.partition("=")
            if not sep:
                sys.exit(f"error: {a!r}\n{USAGE}")
            if k == "look":
                if v not in LOOKS:
                    sys.exit(f"error: look is one of: {', '.join(LOOKS)}")
                new = dict(LOOKS[v][0])
                continue
            try:
                new[k] = ascii_value(k, v)
            except ValueError as e:
                sys.exit(f"error: {e}")
        p["ascii"] = new
    save_json(PACKS, validate(data))
    print(f"{name}: {ascii_text(p) or 'a plain picture'}")
    if (p.get("engine") or engine_of(data)) == "windows":
        print("  the windows engine shows the plain picture: characters need livery's page (livery engine lively | we)")
    from .live import live_exe, live_look
    if live_look(p, data, p) and live_exe() is None:
        print("  a Wallpaper Engine scene is drawn by livery-live.exe, which this copy doesn't have: build it"
              " (cargo build --release in live\\) or set LIVERY_LIVE_EXE")
    refresh_current(name, p)


def ascii_new(name: str, anim: str, key: str | None) -> None:
    """A pack that is an animation, in the animation's own colors."""
    from .manage import assign_key
    data = load_packs()
    if name in data["packs"]:
        sys.exit(f"pack {name!r} already exists")
    if anim not in ANIMATIONS:
        sys.exit(f"no animation {anim!r}; there are: {', '.join(ANIMATIONS)}")
    data["packs"][name] = {"key": None, "anim": anim, "theme": scene_theme(anim), "ascii": {"color": "picture"}}
    try:
        assign_key(data, name, key)
    except ValueError as e:
        sys.exit(str(e))
    save_json(PACKS, validate(data))
    print(f"added {name} ({data['packs'][name]['key'] or 'stash'}): {anim}, {ANIMATIONS[anim]}")
    print(f"it has its own colors; livery ascii {name} color=palette follows the pack's (livery color {name} accent=#rrggbb)")


def refresh_current(name: str, pack: dict) -> None:
    """The pack on screen changed its look: the page fades to the new one, nothing else switches."""
    from .page import write_current
    try:
        if json.loads(config.CURRENT.read_text(encoding="utf-8")).get("pack") == name:
            write_current(name, pack)
    except (OSError, ValueError):
        pass
