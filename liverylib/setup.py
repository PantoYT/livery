"""livery setup — the first run as a few questions, so nobody has to edit packs.json by hand.

Finds the monitors and what can show wallpapers (Wallpaper Engine, Lively — both looked up
where Windows keeps installed programs), asks only what it can't know, remembers any path
it had to ask for, and can make the first pack from a picture. Safe to run again: it keeps
your packs and only changes what you answer.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from .config import *  # noqa: F401,F403


def ask(question: str, default: str = "") -> str:
    """One question; Enter keeps the default. Without a console (piped), the default."""
    if not sys.stdin or not sys.stdin.isatty():
        return default
    try:
        got = input(f"{question}{f' [{default}]' if default else ''}: ").strip()
    except EOFError:
        return default
    return got.strip().strip('"').strip("'") or default


def ask_path(question: str, must_end: str) -> str | None:
    """A file path from the user (quotes from "Copy as path" are fine); None = skipped."""
    while True:
        got = ask(question + " (Enter = skip)")
        if not got:
            return None
        p = Path(got)
        if p.is_dir():
            hits = list(p.rglob(must_end))
            if hits:
                return str(hits[0])
        if p.is_file() and p.name.lower() == must_end.lower():
            return str(p)
        print(f"  no {must_end} there — paste the full path to {must_end}, or its folder")


def setup(args: list[str]) -> None:
    from .screens import describe, displays, identify, positions
    from .switch import lively_exe, lively_data_dir
    HOME.mkdir(parents=True, exist_ok=True)
    try:
        from . import settings
        data = settings.merge(json.loads(PACKS.read_text(encoding="utf-8")), PACKS)
        print(f"livery setup — updating {PACKS} and {settings.path_for(PACKS).name}")
    except (OSError, ValueError):
        data = {"packs": {}}
        print(f"livery setup — your settings go to {HOME}")

    # 1. screens
    present = displays()
    pos = positions(present)
    print("\nMonitors (the same numbers as Windows' display settings):")
    for d in present:
        print("  " + describe(d, pos[d["n"]]))
    biggest = max(present, key=lambda d: d["w"] * d["h"])["n"] if present else 1
    main_n = biggest
    if len(present) > 1:
        if sys.stdin and sys.stdin.isatty():
            print("  showing each monitor's number on the screen for 4 seconds...")
            identify(present)
        numbers = [d["n"] for d in present]
        while True:
            main = ask(f"Which monitor shows your wallpaper packs? ({', '.join(map(str, numbers))})", str(biggest))
            if main.isdigit() and int(main) in numbers:
                main_n = int(main)
                break
            print(f"  type one of: {', '.join(map(str, numbers))}")
    print(f"  wallpapers go to monitor {main_n}")
    data.setdefault("screens", {})["main"] = main_n
    data["monitor"] = f"Monitor{main_n - 1}"  # Wallpaper Engine's name for it

    # 2. engine
    we = we_exe()
    have_we = we.exists()
    lively = lively_exe(data)
    have_lively = lively is not None
    print("\nFound: Wallpaper Engine " + ("yes" if have_we else "no") + ", Lively " + ("yes" if have_lively else "no"))
    default = "we" if have_we else "lively" if have_lively else "windows"
    print("  windows = pictures only, nothing to install · lively = free, pictures + videos + web pages ·"
          " we = Wallpaper Engine")
    engine = ask("Engine", default).lower()
    if engine not in ENGINES:
        print(f"  {engine!r} isn't one of {', '.join(ENGINES)}: using {default}")
        engine = default
    data.pop("host", None)
    data["engine"] = engine
    if engine == "lively" and not have_lively:
        p = ask_path("Where is Lively.exe? (paste its path or its folder)", "Lively.exe")
        if p:
            data["lively_exe"] = p
    if engine == "lively" and lively_data_dir() is None:
        print("  start Lively once (so it creates its library), then apply a pack")
    if engine == "we" and not have_we:
        p = ask_path("Where is wallpaper64.exe? (Steam\\steamapps\\common\\wallpaper_engine)", "wallpaper64.exe")
        if p:
            data["we_exe"] = p

    # 3. the listener's local port (the wallpaper page asks it what to show)
    want_port = data.get("port") or DEFAULT_PORT
    owner = port_owner(want_port)
    if owner == "other":
        new = free_port(want_port + 1)
        print(f"\nPort {want_port} is used by another program — livery will use {new} instead")
        data["port"] = new
    elif owner == "livery":
        print(f"\nPort {want_port}: the livery listener is running — restart it after setup: livery restart")

    # 4. hotkeys
    now = "fkeys" if (data.get("hotkeys") or [""])[0] == "F13" else "ctrl-alt"
    print("\nHotkeys: ctrl-alt = Ctrl+Alt+1…9 (any keyboard) · fkeys = F13–F24 (macro keys) · ctrl-alt-numpad")
    preset_name = ask("Hotkey preset", now)
    if preset_name not in PRESETS:
        print(f"  {preset_name!r} isn't a preset ({', '.join(PRESETS)}): hotkeys stay as they are")
    else:
        n = max(len(data.get("hotkeys") or []), DEFAULT_SLOTS)
        data["hotkeys"] = preset(preset_name, min(n, len(PRESETS[preset_name])))
        for p in data["packs"].values():  # keys from another preset would not validate
            if p.get("key") and canonical(p["key"]) not in data["hotkeys"]:
                p["key"] = None

    # 5. termwall (optional): the live system-stats wallpaper that follows the palette
    tw = termwall_dir()
    if (tw / "termwall_api.py").exists():
        print(f"\ntermwall: found in {tw} — it follows the palette")
        others = [d for d in present if d["n"] != main_n]
        has_default = any(isinstance(v, dict) and v.get("default") for v in (data.get("screens") or {}).values())
        if others and not has_default:
            side = max(others, key=lambda d: d["w"] * d["h"])
            if ask(f"Show termwall on monitor {side['n']} whenever a pack doesn't say? (y/n)", "y").lower().startswith("y"):
                entry = {"display": side["n"], "default": {"page": (tw / "index.html").as_posix()}}
                data.setdefault("screens", {})["side"] = entry
                print(f"  monitor {side['n']} is now 'side' and shows termwall by default")
    else:
        p = ask_path("\ntermwall (github.com/PantoYT/termwall) — where is its folder? Only if you use it",
                     "termwall_api.py")
        if p:
            data["termwall"] = str(Path(p).parent)

    # 6. RGB through OpenRGB (its SDK server on 127.0.0.1:6742)
    import socket
    try:
        socket.create_connection(("127.0.0.1", 6742), timeout=0.5).close()
        orgb_up = True
    except OSError:
        orgb_up = False
    leds = data.setdefault("leds", [])
    print("\nRGB: OpenRGB (openrgb.org) colors RAM, motherboard, fans… — it must run with "
          "Settings → SDK Server → Start server" + ("  (found it running)" if orgb_up else ""))
    want = ask("Color your RGB with OpenRGB? (y/n)", "y" if orgb_up or "openrgb" in leds else "n").lower()
    if want.startswith("y") and "openrgb" not in leds:
        leds.append("openrgb")
    elif want.startswith("n") and "openrgb" in leds:
        leds.remove("openrgb")

    # 7. apps whose mods are installed (Vencord, Spicetify): offer to color them
    try:
        from .apps import app_names, load_plugin
        apps = data.setdefault("apps", [])
        for app in ("discord", "spotify"):
            if app in app_names() and app not in apps and hasattr(load_plugin(app), "status") \
                    and load_plugin(app).status(data)[0]:
                label = {"discord": "Discord (Vencord found)", "spotify": "Spotify (Spicetify found)"}[app]
                if ask(f"\nColor {label} with each pack? (y/n)", "y").lower().startswith("y"):
                    apps.append(app)
                    print("  on — the first pack switch applies it")
    except Exception as e:
        print(f"  (apps skipped: {e})")

    if engine in ("we", "lively"):
        m = ask("\nMute wallpaper sound? (y/n)", "y" if data.get("mute") else "n").lower()
        data["mute"] = m.startswith("y")

    save_json(PACKS, validate(data))
    print(f"\nsaved {PACKS}")
    if data.get("mute"):
        from .switch import set_mute
        print("  wallpaper sound: off (" + set_mute(data, True) + "); it stays off after restarts")

    # 7. first pack
    if not data["packs"]:
        pic = ask("\nA picture for your first pack (paste a path, Enter = later)")
        if pic and Path(pic).is_file():
            from .manage import add_media
            name = "".join(c for c in Path(pic).stem.lower() if c.isalnum() or c in "-_")[:20] or "first"
            add_media(name, Path(pic), data["hotkeys"][0])
        elif pic:
            print(f"  not a file: {pic} — later: livery image NAME FILE {data['hotkeys'][0]}")

    # 8. what's next
    print("\nNext:")
    if not shutil.which("ffmpeg"):
        print("  · videos and baking need ffmpeg — install.ps1 -Ffmpeg gets it (optional)")
    print("  · livery             the board: add pictures and Workshop wallpapers, switch, colors"
          " (press ? there for help)")
    print("  · livery listen      the hotkeys (they also start by themselves at logon)")
    if engine in ("we", "lively") and not data.get("mute"):
        print("  · livery mute on     silence Wallpaper Engine / Lively wallpapers")

    # 9. the listener: started now when the logon task exists and nothing runs yet
    try:
        import subprocess
        from .listener import TASK, listener_pids, start_listener
        has_task = subprocess.run(["schtasks", "/query", "/tn", TASK], capture_output=True,
                                  creationflags=0x08000000).returncode == 0
        if has_task and not listener_pids():
            print("\n" + start_listener())
    except Exception as e:
        print(f"  (start the listener yourself: livery restart — {e})")
