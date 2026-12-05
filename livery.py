"""livery — desktop packs: a wallpaper on the main monitor + a matching termwall palette + LEDs.

A pack = one wallpaper on the main monitor (a Wallpaper Engine project, an image or a video),
a 6-color palette computed from it, and what follows the palette: termwall on another monitor,
Discord / Spotify, LEDs (OpenRGB, WLED) and your own plugins. Switch from
the command line, the board (`livery` with no arguments) or global hotkeys.

Your setup (packs.json, state/) lives in LIVERY_HOME, else next to this file if a packs.json
is there, else %APPDATA%/livery. Start from packs.example.json.

    livery setup                        first run: monitors, engine, hotkeys, a first pack
    livery                              the board (TUI): tabs packs, screens, apps, settings, console
    livery list                         packs, hotkeys, stash
    livery apply NAME [--dry-run]       switch to a pack
    livery add NAME [KEY] [WORKSHOP_ID] pack from a Wallpaper Engine wallpaper
                                        (a Workshop id, or whatever is on the main monitor now)
    livery image NAME FILE [KEY]        pack from an image or a video file (PNG/JPG/MP4/WEBM...)
    livery ascii NAME on|off|look=...   the pack's picture or video drawn in characters, live; settings:
                                        size, color, chars... (livery ascii lists them all)
    livery ascii new NAME tree|rain|spin [KEY]   a pack that is an ASCII animation
    livery bake NAME [SECONDS]          record a WE scene pack (40 s) and cut a seamless loop out of
                                        it, so it lives in the livery project too (no WE reloads); the
                                        listener does this by itself for new scenes
    livery unbake NAME                  play the scene in WE again (the loop file stays)
    livery key NAME KEY|none            move a pack to a hotkey slot, or to the stash
    livery color NAME accent=#rrggbb    fix one color (bg/faint/dim/text/secondary/accent, led)
    livery remove NAME                  delete a pack for good
    livery transition NAME|all STYLE [MS]   fade, blur, zoom, slide or none (default fade 350)
    livery at [HH:MM PACK|off]          daily schedule (livery at 07:30 sunset; livery at clear)
    livery shuffle [MIN [POOL]|off]     a random pack now / every MIN minutes (pool: keys, all,
                                        stash or a,b,c); any switch restarts the timer
    livery boot [last|random|random:POOL|PACK]   the pack at logon (default: last)
    livery apps [on|off APP]            Discord / Spotify (+ your plugins) in the pack's colors (default
                                        look, only colors; off puts the original back);
    livery apps intensity N [APP]       how much accent they take (0-100, all or one app)
    livery engine [we|lively|windows]   who shows wallpapers: Wallpaper Engine, Lively (free) or
                                        Windows itself (images only, nothing to install)
    livery engine PACK we|lively|windows|default   one pack's own engine (a WE scene with "we"
                                        plays live in WE even when the rest runs on Lively)
    livery screens [name NAME N]        the monitors, their names, every engine's number
    livery screens main N               which display shows the packs' own wallpapers
    livery screens default SCREEN WHAT|none   what a screen shows when a pack doesn't say
    livery screens forget NAME | identify     drop a screen name / show each monitor's number
    livery place PACK SCREEN WHAT|none  what a pack shows on a screen: a picture or video file,
                                        anim:NAME (an ASCII animation: tree, rain, spin), an
                                        .html page, web:PATH (a web wallpaper inside livery's page),
                                        a Workshop id or link, or "termwall"; none = the screen's
                                        default. Warns when its colors clash with the palette
    livery palette PACK [all|main|screen]  recompute the palette from every screen the pack fills
                                        (weighted by monitor area), the main one, or what the main
                                        screen really shows now (when a preview lies)
    livery poster NAME                  re-grab a WE pack's poster (the frame shown while WE loads;
                                        the listener grabs one by itself when there is none)
    livery hotkeys [PRESET [N]]         show slots / N slots from a preset: ctrl-alt, ctrl-alt-numpad, fkeys
    livery hotkeys set N COMBO          set slot N to any combo, e.g. ctrl+shift+f1 (count+1 adds one)
    livery hotkeys add COMBO | remove N as many slots as you like; a removed slot's pack goes to the stash
    livery termwall [FOLDER|auto|off]   where termwall lives (it follows the palette); off = livery
                                        stops coloring it, termwall's own theme decides
    livery termwall look PACK|all layout=board bars=dots logo=match|arch [rotate=20] | none
                                        termwall's look for one pack, or for all the others; your
                                        own grid: layout=custom blocks=logo,clock/cpu:2,memory
    livery termwall style [KEY VALUE]   termwall's own settings: hide, clock, date, prompt,
                                        private, font, scale, effects (passed to termwall)
    livery leds [on|off NAME | wled HOST [BRI] | role NAME ROLE]   lights that follow the palette
    livery config                       open settings.toml: every global setting, with its choices
                                        in comments (packs stay in packs.json)
    livery config termwall              open termwall's own settings file
    livery check                        which line of settings.toml / packs.json is wrong
    livery mute [on|off]                wallpaper sound (Wallpaper Engine / Lively); on = stays muted
    livery port [N|auto]                the listener's local port (default 9003); auto = a free one
    livery listen                       hotkey listener (install.ps1 starts it at logon)
    livery restart                      stop every running listener and start one
    livery stop                         stop this setup's listener
    livery autostart on|off             the listener at logon (a Task Scheduler task)
    livery version                      this version and where code and settings live
    livery update FILE.zip              update from a newer livery ZIP (settings stay); without a
                                        file: the newest GitHub release
    livery selftest

Taking a hotkey that another pack uses does not delete that pack — it goes to the stash.
Standard library only (the board needs textual). Windows 10/11.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

if __name__ == "__main__" and sys.argv[1:2] == ["selftest"] and not os.environ.get("LIVERY_HOME"):
    import tempfile  # the selftest never touches your real packs.json or state/
    os.environ["LIVERY_HOME"] = tempfile.mkdtemp(prefix="livery-selftest-")

from liverylib.config import *  # noqa: F401,F403
from liverylib.page import *  # noqa: F401,F403
from liverylib.switch import *  # noqa: F401,F403
from liverylib.bake import *  # noqa: F401,F403
from liverylib.manage import *  # noqa: F401,F403
from liverylib.listener import *  # noqa: F401,F403
from liverylib.auto import *  # noqa: F401,F403
from liverylib.ascii import *  # noqa: F401,F403
from liverylib.apps import cmd_apps, merge_block, darken, brighten, to_lab, from_lab, app_names, load_plugin
from liverylib import config


# ─── selftest ────────────────────────────────────────────────────────────────

def selftest() -> int:
    import tempfile
    import zipfile
    ok = fail = 0

    def check(cond, msg):
        nonlocal ok, fail
        if cond:
            ok += 1
        else:
            fail += 1
            print("  FAIL:", msg)

    def raises(fn, msg):
        try:
            fn()
            check(False, msg)
        except (ValueError, KeyError):
            check(True, msg)

    theme = {"bg": "#171717", "accent": "#b5f4e7", "secondary": "#7faca3",
             "text": "#939fa1", "dim": "#4b5252", "faint": "#242626"}
    check(is_hex("#A0b1C2") and not is_hex("#123") and not is_hex("url(x)"), "color validation")

    # hotkeys
    check(parse_hotkey("F13") == (0, 0x7C, "F13"), "F13 alone is fine (not on normal keyboards)")
    check(parse_hotkey("ctrl+alt+1") == (0x0003, 0x31, "Ctrl+Alt+1"), "ctrl+alt+1 → flags, VK '1', canonical")
    check(parse_hotkey("alt+ctrl+num5")[2] == "Ctrl+Alt+Num5" and parse_hotkey("ctrl+alt+num5")[1] == 0x65,
          "modifier order normalized, numpad VK")
    check(parse_hotkey("win-shift-f1") == (0x000C, 0x70, "Shift+Win+F1"), "dash separator, win+shift")
    raises(lambda: parse_hotkey("1"), "a plain '1' would steal the key from every app")
    raises(lambda: parse_hotkey("ctrl+alt+enter"), "unsupported key rejected")
    raises(lambda: parse_hotkey("hyper+1"), "unknown modifier rejected")
    check(preset("fkeys") == [f"F{n}" for n in range(13, 20)] and PRESETS["fkeys"][-1] == "F24"
          and len(preset("ctrl-alt", 10)) == 10 and preset("ctrl-alt", 10)[-1] == "Ctrl+Alt+0",
          "presets: first N combos, fkeys up to F24, ctrl-alt 1-9 then 0")
    raises(lambda: preset("fkeys", 13), "a preset can't give more slots than it has")
    FK = preset("fkeys")

    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        pf = td / "p.json"

        def write(d):
            pf.write_text(json.dumps(d), encoding="utf-8")

        base = {"monitor": "Monitor1", "hotkeys": FK, "packs": {
            "a": {"key": "F13", "wallpaper": "D:/a/scene.pkg", "theme": theme},
            "b": {"key": "F14", "image": "D:/i/b.png", "theme": theme}}}
        write(base)
        check(len(load_packs(pf)["packs"]) == 2, "packs load")
        write({k: v for k, v in base.items() if k != "hotkeys"} | {"packs": {"c": {"key": "Ctrl+Alt+2", "image": "x", "theme": theme}}})
        check(hotkeys(load_packs(pf))[:2] == ["Ctrl+Alt+1", "Ctrl+Alt+2"], "no hotkeys → Ctrl+Alt+1… (any keyboard)")
        write({**base, "hotkeys": [f"Ctrl+Shift+F{n}" for n in range(1, 13)] + preset("fkeys", 12)})
        check(len(hotkeys(load_packs(pf))) == 24, "24 slots are fine — no limit of 7")
        write({**base, "packs": {**base["packs"], "b": {"key": "F13", "image": "D:/i/b.png", "theme": theme}}})
        raises(lambda: load_packs(pf), "duplicate hotkey rejected")
        write({**base, "packs": {"b": {"key": "F20", "image": "D:/i/b.png", "theme": theme}}})
        raises(lambda: load_packs(pf), "F20 is not a slot")
        write({**base, "packs": {"b": {"image": "D:/i/b.png", "theme": {**theme, "dim": "#12"}}}})
        raises(lambda: load_packs(pf), "bad color rejected")
        write({**base, "monitor": "1"})
        raises(lambda: load_packs(pf), "monitor must be MonitorN")
        write({**base, "hotkeys": ["F13"] * 7})
        raises(lambda: load_packs(pf), "identical slots rejected")
        write({**base, "packs": {"b": {"theme": theme}}})
        raises(lambda: load_packs(pf), "pack with neither wallpaper nor image rejected")
        write({**base, "packs": {"b": {"wallpaper": "x", "image": "y", "theme": theme}}})
        raises(lambda: load_packs(pf), "pack with both wallpaper and image rejected")

        d = {"monitor": "Monitor1", "hotkeys": FK, "packs": {"a": {"key": "F13", "image": "x", "theme": theme},
                                              "b": {"key": None, "image": "y", "theme": theme}}}
        check(assign_key(d, "b", "f13") == ["a"] and d["packs"]["a"]["key"] is None
              and d["packs"]["b"]["key"] == "F13", "taking a key sends the old pack to the stash, not the bin")
        assign_key(d, "b", "none")
        check(d["packs"]["b"]["key"] is None and len(d["packs"]) == 2, "`livery key NAME none` = stash")
        raises(lambda: assign_key(d, "b", "ctrl+alt+1"), "a combo that isn't a slot is rejected")
        validate(d)
        check(True, "the stash (packs without a key) passes validation")

        d = {"monitor": "Monitor1", "hotkeys": FK, "packs": {"a": {"key": "F15", "image": "x", "theme": theme},
                                                            "z": {"key": "F19", "image": "x", "theme": theme}}}
        set_hotkeys(d, preset("ctrl-alt"))
        check(d["packs"]["a"]["key"] == "Ctrl+Alt+3" and d["hotkeys"][0] == "Ctrl+Alt+1",
              "switching preset keeps packs on the same slot number")
        raises(lambda: set_hotkeys(d, ["F13"] * 7), "preset with duplicates rejected")
        check(set_hotkeys(d, preset("ctrl-alt", 5)) == ["z"] and d["packs"]["z"]["key"] is None,
              "fewer slots: the pack on a slot that's gone goes to the stash")
        check(set_hotkeys(d, d["hotkeys"] + ["Ctrl+Shift+F12"]) == [] and len(d["hotkeys"]) == 6, "add a slot")
        check(set_hotkeys(d, d["hotkeys"][:1] + d["hotkeys"][2:], drop=1) == []
              and d["packs"]["a"]["key"] == "Ctrl+Alt+3" == d["hotkeys"][1],
              "remove slot 2: later packs keep their combo and move up")
        check(set_hotkeys(d, d["hotkeys"][:1] + d["hotkeys"][2:], drop=1) == ["a"], "remove a used slot → stash")

        cfg = td / "config.json"
        cfg.write_text(json.dumps({
            "?installdirectory": "x",
            "TempAdmin": {"general": {"wallpaperconfig": {"selectedwallpapers": {}}}},
            "someuser": {"general": {"wallpaperconfig": {"selectedwallpapers": {
                "Monitor0": {"file": "D:/t/index.html"},
                "Monitor1": {"file": "D:/a/scene.pkg", "playlist": {}}}}}},
        }), encoding="utf-8")
        cur = we_current(cfg)
        check(cur == {"Monitor0": "D:/t/index.html", "Monitor1": "D:/a/scene.pkg"}, "reads WE wallpapers")
        check(we_command(Path("we.exe"), "Monitor1", "D:/a/scene.pkg")[-2:] == ["-monitor", "1"], "monitor index")
        check(same_path("D:/a/scene.pkg", r"d:\A\scene.pkg"), "Windows-style path comparison")

        # apply_wallpaper: same wallpaper → no WE call (that was the 5–10 s)
        (td / "wallpaper64.exe").write_text("")
        old = os.environ.get("LIVERY_WE_EXE")
        os.environ["LIVERY_WE_EXE"] = str(td / "wallpaper64.exe")
        try:
            check(apply_wallpaper("Monitor1", {"wallpaper": "D:/a/scene.pkg"}) == "no WE reload",
                  "same wallpaper doesn't call WE")
            r = apply_wallpaper("Monitor1", {"wallpaper": "D:/b/other.pkg"}, dry_run=True)
            check(r.startswith("WE:") and "other.pkg" in r, "another wallpaper → WE command")
            check(apply_wallpaper("Monitor1", {}) == "no wallpaper in pack", "pack without a wallpaper")
        finally:
            if old is None:
                os.environ.pop("LIVERY_WE_EXE")
            else:
                os.environ["LIVERY_WE_EXE"] = old

        # posters: keyed by the wallpaper path (case/slash-insensitive), PNG writer, flat-frame guard
        import winwall
        check(poster_path("D:/a/scene.pkg") == poster_path(r"d:\A\scene.pkg")
              and poster_path("D:/a/scene.pkg") != poster_path("D:/b/scene.pkg"), "poster key = wallpaper path")
        px = bytes(range(256)) * (8 * 6 * 4 // 256 + 1)
        png = winwall.write_png(td / "p.png", 8, 6, px[:8 * 6 * 4]).read_bytes()
        import struct as _st, zlib as _z
        check(png[:8] == bytes.fromhex("89504e470d0a1a0a") and _st.unpack(">II", png[16:24]) == (8, 6),
              "poster PNG header")
        idat = png[png.index(b"IDAT") + 4:png.index(b"IEND") - 8]
        raw = _z.decompress(idat)
        check(len(raw) == 6 * (1 + 8 * 3) and raw[1:4] == bytes((2, 1, 0)), "poster PNG rows, BGRA → RGB")
        check(winwall.is_flat(bytes.fromhex("171717ff") * 50000) and not winwall.is_flat(bytes(range(256)) * 40000),
              "a flat frame (cover / WE loading) is never saved as a poster")

        # apply_theme writes exactly 6 keys to termwall/theme.json
        oldtw = os.environ.get("LIVERY_TERMWALL")
        os.environ["LIVERY_TERMWALL"] = str(td)
        try:
            out = apply_theme({"theme": {**theme, "extra": "#000000"}})
            check(json.loads(out.read_text(encoding="utf-8")) == theme, "theme.json = 6 colors")
        finally:
            if oldtw is None:
                os.environ.pop("LIVERY_TERMWALL")
            else:
                os.environ["LIVERY_TERMWALL"] = oldtw

    # the shared livery project (images + videos) + media server
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        legacy = td / "myprojects" / "rice"
        (legacy / "images").mkdir(parents=True)
        (legacy / "images" / "a.png").write_bytes(b"x")
        (legacy / "project.json").write_text(json.dumps({"file": "index.html", "title": "rice",
                                                          "type": "web"}), encoding="utf-8")
        page = ensure_project(td / "myprojects")
        proj = json.loads((page.parent / "project.json").read_text(encoding="utf-8"))
        check(page.parent.name == PROJECT and (page.parent / "images" / "a.png").exists() and not legacy.exists(),
              "the old rice project moved to livery, images kept")
        check((page.parent / "videos").is_dir(), "videos/ next to images/")
        check(proj == {"file": "index.html", "title": "livery", "type": "web"}, "project title is plain 'livery'")
        html = page.read_text(encoding="utf-8")
        check(f"127.0.0.1:{LIVERY_PORT}" in html and "%PORT%" not in html, "page knows the listener port")
        check('src="token.js"' in html and "LIVERY_TOKEN" in html, "page loads the token")
        tok = write_token(td / "tk")
        check(f'"{tok}"' in (td / "tk" / "token.js").read_text(encoding="utf-8") and len(tok) >= 30, "token.js with a random token")
        check(ensure_project(td / "myprojects") == page, "second call breaks nothing")

        import threading
        import urllib.request
        saved = config.CURRENT
        config.CURRENT = td / "current.json"
        img = td / "x.png"
        img.write_bytes(b"\x89PNG fake")
        try:
            httpd = serve_media(port=0, token="tok")  # any free port
            port = httpd.server_address[1]
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            base_url = f"http://127.0.0.1:{port}"
            config.CURRENT.write_text(json.dumps({"pack": "x", "image": str(img), "version": "x:1"}), encoding="utf-8")
            try:
                urllib.request.urlopen(base_url + "/state")
                check(False, "no token must be 403")
            except urllib.error.HTTPError as e:
                check(e.code == 403, "no token → 403")
            check(not request_ok("/state?t=tok", "evil.example", "tok"), "foreign Host rejected (DNS rebinding)")
            st = json.loads(urllib.request.urlopen(base_url + "/state?t=tok").read())
            check(st["version"] == "x:1", "server returns state")
            r = urllib.request.urlopen(base_url + "/image?v=x:1&t=tok")
            check(r.read() == b"\x89PNG fake" and r.headers["Content-Type"] == "image/png", "server returns the image with its type")
            check(r.headers["Access-Control-Allow-Origin"] == "*", "CORS for the file:// page")
            import time as _t
            from liverylib import page as _pg
            t0 = _t.monotonic()
            _pg.wait_change("main", "x:1", limit=0.2)
            check(_t.monotonic() - t0 >= 0.18, "long poll holds while nothing changes")

            def _later():
                _t.sleep(0.1)
                config.CURRENT.write_text(json.dumps({"pack": "y", "version": "y:2"}), encoding="utf-8")
            threading.Thread(target=_later, daemon=True).start()
            t0 = _t.monotonic()
            _pg.wait_change("main", "x:1", limit=3)
            check(_t.monotonic() - t0 < 1.0, "long poll answers as soon as the version changes")
            _pg.wait_change("main", "y:2", pv="old-page", limit=3)  # must return at once
            check(_t.monotonic() - t0 < 1.5, "a page of another version is not held")
            config.CURRENT.write_text(json.dumps({"pack": "x", "image": str(img), "version": "x:1"}), encoding="utf-8")
            st = json.loads(urllib.request.urlopen(base_url + "/state?t=tok&wait=other").read())
            check(st["version"] == "x:1" and isinstance(st.get("preload"), list), "state with wait= and a preload list")
            try:
                urllib.request.urlopen(base_url + "/media?v=nopack:1&t=tok")
                check(False, "an unknown version must be 404")
            except urllib.error.HTTPError as e:
                check(e.code == 404, "media for an unknown version → 404 (no paths from the URL)")
            vid = td / "v.mp4"
            vid.write_bytes(bytes(range(256)) * 4)
            write_current("v", {"video": str(vid)})
            st = json.loads(urllib.request.urlopen(base_url + "/state?t=tok").read())
            check(st["kind"] == "video" and st["media"] == str(vid), "state says video")
            r = urllib.request.urlopen(urllib.request.Request(base_url + "/media?t=tok", headers={"Range": "bytes=10-19"}))
            check(r.status == 206 and r.read() == bytes(range(10, 20))
                  and r.headers["Content-Range"] == "bytes 10-19/1024", "video Range request → 206 slice")
            r = urllib.request.urlopen(base_url + "/media?t=tok")
            check(r.status == 200 and len(r.read()) == 1024 and r.headers["Accept-Ranges"] == "bytes",
                  "whole video, ranges advertised")
            try:
                urllib.request.urlopen(base_url + "/image/../../packs.json?t=tok")
                check(False, "path from the URL must be 404")
            except urllib.error.HTTPError as e:
                check(e.code == 404, "path from the URL → 404")
            httpd.shutdown()
        finally:
            config.CURRENT = saved

    check(byte_range("bytes=0-", 100) == (0, 99) and byte_range("bytes=-10", 100) == (90, 99)
          and byte_range("bytes=5-500", 100) == (5, 99), "Range forms")
    check(byte_range("bytes=200-", 100) is None and byte_range("bytes=1-2,4-5", 100) is None
          and byte_range("items=0-1", 100) is None, "unsatisfiable / multi / foreign ranges → whole file")
    lf = loop_filter(25, 154, 6)
    from liverylib.bake import FPS as BFPS
    check(lf.startswith(f"[0:v]fps={BFPS},trim=start_frame=25:end_frame=160,") and "trim=start_frame=6," in lf
          and "trim=end_frame=6," in lf and f"duration={6 / BFPS:.4f}:offset={(154 - 25 - 6) / BFPS:.4f}" in lf,
          "loop [i, j): plays from i+fade, its tail crossfades into [i, i+fade) — j-i frames long")
    import math
    import random
    rnd = random.Random(7)
    frames = [bytes(min(255, max(0, int(128 + 60 * math.sin(2 * math.pi * k / 129 + px / 40)
                                        + rnd.randint(-2, 2)))) for px in range(64)) for k in range(400)]
    i, j, score = find_loop(frames, 120, 60)
    check((j - i) % 129 == 0 and score < 3, f"loop point = the animation's period (got {j - i} frames, {score:.1f})")
    still = [bytes(64)] * 5
    try:
        find_loop(still, 10, 2)
        check(False, "too short a recording must fail")
    except BakeError:
        check(True, "too short a recording fails")
    check(pack_kind({"image": "a"}) == "image" and pack_kind({"video": "v"}) == "video"
          and pack_kind({"video": "v", "wallpaper": "w"}) == "baked" and pack_kind({"wallpaper": "w"}) == "scene",
          "pack kinds")
    check(page_media({"video": "v", "wallpaper": "w"}) == "v" and page_media({"wallpaper": "w"}) is None,
          "a baked scene is played by the page, a plain scene by WE")

    vdf = '"libraryfolders"\n{\n "0" { "path" "C:\\\\Program Files (x86)\\\\Steam" }\n "1" { "path"\t\t"D:\\\\Games\\\\Lib" } }'
    check(steam_libraries(vdf) == [Path(r"C:\Program Files (x86)\Steam"), Path(r"D:\Games\Lib")],
          "Steam libraries from libraryfolders.vdf (escaped backslashes)")

    import datetime as _dt
    D = _dt.datetime
    sched = [{"at": "07:30", "pack": "a"}, {"at": "21:00", "pack": "b"}]
    check(due_entry(sched, D(2026, 9, 28, 7, 29, 50), D(2026, 9, 28, 7, 30, 5)) == "a", "schedule fires when crossed")
    check(due_entry(sched, D(2026, 9, 28, 7, 30, 5), D(2026, 9, 28, 7, 30, 20)) is None, "…and only once")
    check(due_entry(sched, D(2026, 9, 28, 23, 59, 50), D(2026, 9, 29, 7, 31)) == "a", "across midnight / after sleep")
    check(due_entry(sched, D(2026, 9, 28, 7, 0), D(2026, 9, 28, 22, 0)) == "b", "several crossed → the latest")
    pdata = {"packs": {"a": {"key": "F13"}, "b": {}, "c": {"key": "F14"}}}
    check(shuffle_pool(pdata, "keys") == ["a", "c"] and shuffle_pool(pdata, "stash") == ["b"]
          and shuffle_pool(pdata, ["c", "zz"]) == ["c"], "shuffle pools")
    check(shuffle_pick(["a", "c"], "a") == "c" and shuffle_pick(["a"], "a") is None, "shuffle never repeats the current")
    check(boot_pick(pdata, "a") is None and boot_pick({**pdata, "boot": "random"}, "a") == "c"
          and boot_pick({**pdata, "boot": "random:stash"}, "a") == "b" and boot_pick({**pdata, "boot": "b"}, "a") == "b"
          and boot_pick({**pdata, "boot": "zz"}, "a") is None, "boot: last / random / random:POOL / a pack")
    check(transition_of({}, {}) == {"style": "fade", "ms": 350}
          and transition_of({"transition": {"style": "blur"}}, {"transition": {"ms": 800}}) == {"style": "blur", "ms": 800},
          "transition: pack over packs.json over fade 350")
    check(lively_command(Path("L.exe"), "D:/p/index.html", 1) == ["L.exe", "setwp", "--file", "D:/p/index.html",
                                                                  "--monitor", "1"], "Lively setwp command")

    # apps: color math matches chroma.js, the Discord block merges without touching user CSS
    check(abs(to_lab("#ffffff")[0] - 100) < 0.01 and to_lab("#000000")[0] < 0.01
          and from_lab(*to_lab("#b5f4e7")) == "#b5f4e7", "Lab round trip")
    check(darken("#808080", 1) == from_lab(to_lab("#808080")[0] - 18, *to_lab("#808080")[1:]),
          "darken(k) = Lab L − 18·k (chroma.js)")
    discord_css = load_plugin("discord").discord_css
    spotify_colors = load_plugin("spotify").spotify_colors
    block = discord_css(theme)
    user_css = "/* mine */\n.x{color:red}\n"
    merged = merge_block(user_css, block)
    check(merged.startswith("/* livery:start") and merged.endswith(user_css) and merged.count("livery:start") == 1
          and merge_block(merged, block) == merged, "Discord block: added on top, replaced in place, user CSS kept")
    check(merge_block(merged, None) == user_css, "Discord block removed → the user's CSS exactly as before")
    check(f"--custom-theme-base-color: {theme['bg']} !important" in discord_css(theme, 0) and "--brand-500-hsl:" in block,
          "Discord: native theme-mix variables + brand scale")
    sc = spotify_colors(theme)
    check(sc["main"] == theme["bg"] and sc["button"] == theme["accent"] and len(sc) == 15, "Spotify: 15 spice colors")
    check({"discord", "spotify"} <= set(app_names()), "shipped integrations found as app plugins")
    for n in ("discord", "spotify"):
        m = load_plugin(n)
        check(callable(getattr(m, "apply", None)) and callable(getattr(m, "off", None)), f"{n}: apply + off")
    with tempfile.TemporaryDirectory() as td:  # a user plugin in LIVERY_HOME/plugins
        plug = config.HOME / "plugins"
        plug.mkdir(parents=True, exist_ok=True)
        (plug / "zz_test_app.py").write_text("def apply(theme, data):\n    return 'ok ' + theme['bg']\n",
                                             encoding="utf-8")
        check("zz_test_app" in app_names() and load_plugin("zz_test_app").apply(theme, {}) == f"ok {theme['bg']}",
              "a plugin in LIVERY_HOME/plugins/ is found and called")
        (plug / "zz_test_app.py").unlink()

    pk = {"theme": theme, "led": "#123456"}
    check(role_color(pk, "accent") == "#123456" and role_color(pk, "secondary") == theme["secondary"],
          "LED roles: accent honours the led override, secondary comes from the palette")
    raises(lambda: role_color(pk, "primary"), "unknown LED role rejected")
    check(len(load_packs(config.HERE / "packs.example.json")["packs"]) >= 1, "packs.example.json is valid")


    # screens and engines
    from liverylib.screens import screen_map, pack_screens, shown, validate_screens
    base = {"monitor": "Monitor1", "packs": {}}
    sm = screen_map(base, [{"n": 1}, {"n": 2}, {"n": 3}])
    check(sm["main"] == {"n": 2, "we": "Monitor1", "lively": 2} and sm["display1"]["we"] == "Monitor0"
          and sm["display3"]["lively"] == 3, "screens: main from \"monitor\", WE = n-1, Lively = n, others displayN")
    sm = screen_map({**base, "screens": {"side": {"display": 1, "we": "Monitor5"}}}, [{"n": 1}, {"n": 2}])
    check(sm["side"]["we"] == "Monitor5" and sm["side"]["lively"] == 1 and "display1" not in sm,
          "a named screen with an engine override")
    pk = {"image": "C:/a.png", "screens": {"side": {"page": "C:/t/index.html"}, "third": "C:/b.png"}, "theme": theme}
    ps = pack_screens(pk, base)
    check(ps == {"main": {"image": "C:/a.png"}, "side": {"page": "C:/t/index.html"}, "third": {"image": "C:/b.png"}},
          "pack: top level = main, \"screens\" = the others, a bare path = an image")
    check(shown({"video": "v.webm", "wallpaper": "s.pkg"}) == ("video", "v.webm"), "a baked scene shows its loop")
    raises(lambda: validate_screens("x", {"screens": {"nowhere": {"image": "a"}}}, base), "unknown screen rejected")
    raises(lambda: validate_screens("x", {"screens": {"display2": {"font": "a"}}}, base), "screen without content rejected")
    raises(lambda: validate({**base, "hotkeys": preset("fkeys"), "packs": {"x": {**pk, "engine": "vlc"}}}),
           "unknown pack engine rejected")
    check(validate({**base, "hotkeys": preset("fkeys"), "engine": "windows",
                    "packs": {"x": {"screens": {"display1": "C:/b.png"}, "theme": theme}}}) is not None,
          "a pack with only another screen, engine windows")
    check("images only" in show_windows({"n": 1}, "video", "v.webm", True)
          and "display 1" in show_windows({"n": 1}, "image", "a.png", True), "windows engine: images only")
    with tempfile.TemporaryDirectory() as td:
        lib = Path(td)
        n1 = lively_folder("side", "page", r"E:\x\termwall\index.html", lib)
        info = json.loads((lib / n1 / "LivelyInfo.json").read_text(encoding="utf-8"))
        check(n1.startswith("livery-page-") and info["IsAbsolutePath"] is True and info["Type"] == 1
              and info["FileName"].endswith("index.html"), "Lively: a page becomes a library folder pointing at it")
        check(lively_folder("side", "page", r"E:\x\termwall\index.html", lib) == n1, "same page, same folder")
        n2 = lively_folder("main", "image", "C:/a.png", lib)
        page_text = (lib / n2 / "index.html").read_text(encoding="utf-8")
        check(n2 == "livery-main" and 'const SCREEN = "main"' in page_text and "%SCREEN%" not in page_text,
              "Lively: livery's own page for a screen knows its screen")

    # palette from several screens, clash warning
    from liverylib.manage import weighted_pixels, clash
    wp = weighted_pixels([([(255, 0, 0)] * 10, 3.0), ([(0, 0, 255)] * 50, 1.0)])
    check(abs(wp.count((255, 0, 0)) / len(wp) - 0.75) < 0.02, "pixels weighted by screen area, not sample size")
    mint = {"accent": "#b5f4e7"}
    check(clash(mint, [(230, 30, 60)] * 50) is not None and clash(mint, [(120, 240, 210)] * 50) is None,
          "clash: a red picture vs a mint palette warns, a mint one doesn't")

    # a web wallpaper inside the page: /web/SCREEN/VERSION/file, only from its own folder
    import threading
    import urllib.error
    import urllib.request
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        wall = td / "wall"
        (wall / "js").mkdir(parents=True)
        (wall / "index.html").write_text("<p>web</p>", encoding="utf-8")
        (wall / "js" / "a.js").write_text("1", encoding="utf-8")
        (td / "secret.txt").write_text("no", encoding="utf-8")
        saved = config.CURRENT
        config.CURRENT = td / "current.json"
        config.CURRENT.write_text(json.dumps({"pack": "w", "screens": {"main": {
            "media": str(wall / "index.html"), "kind": "web", "version": "w:1"}}}), encoding="utf-8")
        httpd = serve_media(port=0, token="tok")
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{httpd.server_address[1]}"

        def code(path):
            try:
                return urllib.request.urlopen(base + path).status
            except urllib.error.HTTPError as e:
                return e.code
        try:
            st = json.loads(urllib.request.urlopen(base + "/state?screen=main&t=tok").read())
            check(st["kind"] == "web" and st["entry"] == "index.html", "state: a web wallpaper and its entry file")
            r = urllib.request.urlopen(base + "/web/main/w%3A1/js/a.js")
            check(r.status == 200 and r.headers["Content-Type"].startswith("text/javascript"),
                  "web: its files, scripts typed as JavaScript")
            check(code("/web/main/w%3A1/..%2Fsecret.txt") == 404 and code("/web/main/w%3A1/../secret.txt") == 404,
                  "web: nothing outside the wallpaper's folder")
            check(code("/web/main/old%3A0/index.html") == 404 and code("/web/side/w%3A1/index.html") == 404,
                  "web: only the version and screen shown now")
            port = httpd.server_address[1]
            check(port_owner(port) == "livery", "port check: a livery listener answers /ping")
            try:
                serve_media(port=port, token="tok").server_close()
                check(False, "a second listener can't bind the same port")
            except OSError:
                check(True, "a second listener can't bind the same port")
            check(free_port(port) != port, "free_port skips a port in use")
        finally:
            httpd.shutdown()
            config.CURRENT = saved
        import socket
        other = socket.socket()
        other.bind(("127.0.0.1", 0))
        other.listen(1)
        try:  # something that accepts and says nothing a listener would say
            check(port_owner(other.getsockname()[1]) == "other", "port check: another program is told apart")
        finally:
            other.close()

        bad = td / "bad.json"
        bad.write_text('{"a": 1,\n  "b": }\n', encoding="utf-8")
        try:
            read_json(bad)
            check(False, "broken JSON reported")
        except ValueError as e:
            check("line 2" in str(e) and '"b": }' in str(e), "broken JSON: line number and the line itself")
        good = td / "packs.json"
        save_json(good, {"v": 1})
        save_json(good, {"v": 2})
        check(json.loads((td / "packs.json.bak").read_text(encoding="utf-8")) == {"v": 1},
              "packs.json keeps the previous version as packs.json.bak")

    with tempfile.TemporaryDirectory() as td:
        pic = Path(td) / "a.png"
        pic.write_bytes(b"\x89PNG")
        d0 = {"engine": "windows", "packs": {}}
        check(resolve_content(f'"{pic}"', d0) == ("image", pic.as_posix()), "content: a quoted picture path")
        page = Path(td) / "index.html"
        page.write_text("<p>", encoding="utf-8")
        check(resolve_content(str(page), d0)[0] == "page" and resolve_content(f"web:{page}", d0)[0] == "web",
              "content: an .html page, or web: for inside livery's page")
        raises(lambda: resolve_content(str(Path(td) / "nope.png"), d0), "content: a missing file is refused")
        raises(lambda: resolve_content("WE project", d0), "content: an option's name typed as a path is refused")
        saved_tw = os.environ.get("LIVERY_TERMWALL")
        os.environ["LIVERY_TERMWALL"] = str(Path(td) / "no-termwall")
        raises(lambda: resolve_content("termwall", d0), "content: termwall without termwall is refused")
        (Path(td) / "no-termwall").mkdir()
        (Path(td) / "no-termwall" / "index.html").write_text("<p>", encoding="utf-8")
        check(resolve_content("termwall", d0)[0] == "page", "content: the word termwall")
        if saved_tw is None:
            os.environ.pop("LIVERY_TERMWALL")
        else:
            os.environ["LIVERY_TERMWALL"] = saved_tw

    from liverylib import update as upd
    with tempfile.TemporaryDirectory() as td:
        old, zp = Path(td) / "old", Path(td) / "new.zip"
        (old / "liverylib").mkdir(parents=True)
        (old / "livery.py").write_text("old", encoding="utf-8")
        (old / "liverylib" / "gone.py").write_text("x", encoding="utf-8")
        (old / "liverylib" / "same.py").write_text("same", encoding="utf-8")
        (old / "packs.json").write_text("{}", encoding="utf-8")
        import zipfile
        with zipfile.ZipFile(zp, "w") as z:
            z.writestr("livery/livery.py", "new")
            z.writestr("livery/VERSION", "9.9.9\n")
            z.writestr("livery/liverylib/same.py", "same")
            z.writestr("livery/liverylib/added.py", "+")
            z.writestr("livery/packs.json", '{"not": "mine"}')
        files = upd.read_source(zp)
        check(files["VERSION"].strip() == b"9.9.9" and "packs.json" not in files, "update: a ZIP read, settings skipped")
        check(upd.install_files(files, old) == (1, 2, 1), "update: 1 changed, 2 added, 1 removed (unchanged left alone)")
        check((old / "livery.py").read_text(encoding="utf-8") == "new" and (old / "packs.json").read_text(encoding="utf-8") == "{}"
              and not (old / "liverylib" / "gone.py").exists(), "update: code replaced, packs.json kept")
    check(upd.version_of("v0.10.1") > upd.version_of("0.9.9") and upd.version_of("x") == (0,), "update: versions compare as numbers")

    with tempfile.TemporaryDirectory() as td:
        (Path(td) / "logos.js").write_text('window.DISTRO_LOGOS = {};\nwindow.DISTRO_COLORS = {"arch":["#1793d1","#4fb3e6"],'
                                           '"ubuntu":["#e95420","#f2a17c"],"linuxmint":["#87cf3e","#d8e8c8"]};\n',
                                           encoding="utf-8")
        cols = distro_colors(Path(td))
        check(set(cols) == {"arch", "ubuntu", "linuxmint"}, "termwall: distro colors read from logos.js")
        blue = {**theme, "accent": "#2a8fd8", "secondary": "#5aaee0"}
        orange = {**theme, "accent": "#f06a30", "secondary": "#e8a080"}
        check(nearest_distro(blue, cols) == "arch" and nearest_distro(orange, cols) == "ubuntu",
              "termwall: the nearest distro to a blue / an orange wallpaper")
        body = termwall_body({"theme": blue, "termwall": {"logo": "match", "layout": "htop"}}, {}, Path(td))
        check(body["style"] == {"logo": "arch", "layout": "htop"} and body["bg"] == blue["bg"]
              and body["accent"] not in (blue["accent"], "#1793d1"), "termwall: match = the distro's logo, colors nudged toward the wallpaper")
        body = termwall_body({"theme": blue}, {"termwall_logo": "match"}, Path(td))
        check(body["style"]["logo"] == "arch", "termwall: packs.json termwall_logo=match covers packs without a logo")
        check(termwall_body({"theme": blue, "termwall": {"logo": "nixos"}}, {}, Path(td))["accent"] == blue["accent"],
              "termwall: a fixed logo keeps the pack's colors")
    raises(lambda: validate({"monitor": "Monitor0", "packs": {"x": {"image": "a.png", "theme": theme,
                                                                  "termwall": {"logo": "../evil"}}}}),
           "termwall: a bad logo is refused")
    check(termwall_blocks("logo, info,clock / cpu:2,memory;procs") == [["logo", "info", "clock"], ["cpu:2", "memory"], ["procs"]],
          "termwall: blocks written like termwall --style takes them")
    check(all(termwall_blocks(b) is None for b in ("", "cpu:9", "Cpu", "a/../b", "/".join("abcdefghi"), "a,b,c,d,e,f,g", 5))
          and termwall_blocks([["cpu:1", "my-block"]]) == [["cpu", "my-block"]],
          "termwall: blocks outside termwall's limits are refused, a block of your own passes")
    grid = {"image": "a.png", "theme": theme, "termwall": {"layout": "custom", "blocks": [["logo"], ["cpu:2", "memory"]]}}
    check(validate({"monitor": "Monitor0", "packs": {"x": grid}}) and termwall_body(grid)["style"] == grid["termwall"],
          "termwall: a pack's own grid (layout custom) reaches theme.json")
    raises(lambda: validate({"monitor": "Monitor0", "packs": {"x": {**grid, "termwall": {"blocks": "logo/cpu"}}}}),
           "termwall: blocks in packs.json are rows of names")
    with tempfile.TemporaryDirectory() as td:
        check(termwall_cmd(Path(td)) is None and not has_termwall(Path(td)), "termwall: an empty folder is no termwall")
        (Path(td) / "termwall_api.py").write_text("", encoding="utf-8")
        check(termwall_cmd(Path(td)) == [sys.executable, str(Path(td) / "termwall_api.py")], "termwall: a 2.x install runs its script")
        (Path(td) / "termwall.exe").write_text("", encoding="utf-8")
        check(termwall_cmd(Path(td)) == [str(Path(td) / "termwall.exe")], "termwall: the 3.x program wins")

    selftest_ascii(theme, check, raises)
    selftest_live(theme, check)

    from liverylib.screens import positions
    two =[{"n": 1, "rect": (2560, 0, 4480, 1080)}, {"n": 2, "rect": (0, 0, 2560, 1440)}]
    check(positions(two) == {1: "right", 2: "left"}, "monitor positions from the layout")
    check(positions(two[:1]) == {1: "only"}, "one monitor")

    # settings.toml: global settings move out of packs.json, hand edits apply, saves keep them
    import tomllib
    from liverylib import settings as lsettings
    with tempfile.TemporaryDirectory() as td:
        pj = Path(td) / "packs.json"
        pack = {"image": "a.png", "theme": {k: "#101010" for k in THEME_KEYS}}
        orig = {"monitor": "Monitor1", "packs": {"a": pack}, "engine": "lively", "apps": ["discord"],
                "apps_intensity": 15, "wled": {"host": "10.0.0.5", "bri": 50}, "mute": True,
                "auto": {"schedule": []}}
        pj.write_text(json.dumps(orig), encoding="utf-8")
        d = load_packs(pj)
        st = lsettings.path_for(pj)
        check(d == validate(json.loads(json.dumps(orig))), "settings.toml: nothing lost moving out of packs.json")
        rest_keys = set(json.loads(pj.read_text(encoding="utf-8")))
        check(rest_keys == {"packs", "auto"}, f"settings.toml: packs.json keeps only packs and the schedule ({rest_keys})")
        text = st.read_text(encoding="utf-8")
        check('engine = "lively"' in text and "# choices: we | lively | windows" in text and "# port = 9003" in text,
              "settings.toml: values, choices and defaults are in it")
        un = "\n".join(line[2:] if line.startswith("# ") and line[2:].split(" = ")[0] in lsettings.KEYS else line
                       for line in text.splitlines())
        check(lsettings.check(tomllib.loads(un)) == [], "settings.toml: every commented line is valid once uncommented")
        st.write_text(text.replace("# port = 9003", "port = 9010").replace("mute = true", "mute = false"), encoding="utf-8")
        d = load_packs(pj)
        check(d["port"] == 9010 and d["mute"] is False, "settings.toml: a hand edit applies")
        save_json(pj, {**d, "apps_intensity": 30})
        d = load_packs(pj)
        check(d["port"] == 9010 and d["apps_intensity"] == 30 and "port" not in json.loads(pj.read_text(encoding="utf-8")),
              "settings.toml: a command's save keeps the hand edit")
        st.write_text(st.read_text(encoding="utf-8").replace('engine = "lively"', 'engine = "lively'), encoding="utf-8")
        try:
            load_packs(pj)
            check(False, "settings.toml: broken TOML is reported")
        except ValueError as e:
            check("not valid TOML" in str(e), "settings.toml: broken TOML is reported")
        st.write_text(st.read_text(encoding="utf-8").replace('engine = "lively', 'engine = "wee"'), encoding="utf-8")
        try:
            load_packs(pj)
            check(False, "settings.toml: a bad value is reported")
        except ValueError as e:
            check("engine" in str(e) and "we | lively | windows" in str(e), "settings.toml: a bad value is reported")
    print(f"selftest: {ok}/{ok + fail} OK")
    return 0 if fail == 0 else 1

def selftest_live(theme: dict, check) -> None:
    """A WE scene in characters while it plays (live.py): what the listener is told and serves,
    and what livery-live is started with. The program itself has its own tests (cargo test)."""
    import os
    import tempfile
    import threading
    import urllib.error
    import urllib.request
    from liverylib import live, page
    scene = "D:/workshop/431960/1/scene.pkg"
    on = {"theme": theme, "wallpaper": scene, "ascii": {"size": 12}}
    we, win = {"monitor": "Monitor0"}, {"monitor": "Monitor0", "engine": "windows"}
    look = live.live_look(on, we, {"wallpaper": scene})
    check(look and look["size"] == 12 and look["colors"] == theme, "live: a WE scene with ASCII on is drawn live")
    check(live.live_look(on, win, {"wallpaper": scene}) is None and live.live_look({**on, "engine": "lively"}, we, {"wallpaper": scene}) is None,
          "live: only with Wallpaper Engine")
    check(live.live_look({"theme": theme, "wallpaper": scene}, we, {"wallpaper": scene}) is None
          and live.live_look({**on, "ascii": {"on": False}}, we, {"wallpaper": scene}) is None, "live: off unless the pack says so")
    baked = {"wallpaper": scene, "video": "v.webm"}
    check(live.live_look(on, we, baked) is None and live.live_look({**on, "engine": "we"}, we, baked),
          "live: a baked loop wins, unless the pack asks for WE itself")
    check(live.live_look(on, we, {"wallpaper": scene}, own=False) is None, "live: a monitor's default scene stays as it is")

    d = {"n": 2, "rect": (-2560, -288, 0, 1152), "work": (-2560, -288, 0, 1104)}
    check(live.live_mask({}, d, insider=True, scale=1.0) == "2160,1348,400,44", "live: the Insider watermark's corner is hidden")
    check(live.live_mask({}, d, insider=True, scale=1.5) == "1960,1326,600,66", "live: ... scaled with the monitor")
    check(live.live_mask({}, d, insider=False) is None and live.live_mask({"live_mask": False}, d, insider=True) is None,
          "live: no mask on a release build, or when turned off")
    check(live.live_mask({"live_mask": [1, 2, 3, 4]}, d, insider=False) == "1,2,3,4", "live: a mask of your own")
    a = live.host_args("main", d, we, "t k", Path("C:/x/livery-live.exe"))
    check(a[a.index("--rect") + 1] == "-2560,-288,2560,1440" and "/live?screen=main&t=t%20k" in a[a.index("--url") + 1],
          "live: livery-live gets the monitor and the page with the token")
    check(not live.alive(0) and not live.alive(os.getpid()), "live: only a running livery-live counts as one")

    from liverylib.switch import poster_path
    check(len({poster_path(scene), poster_path(scene, look), poster_path(scene, {**look, "size": 9})}) == 3
          and poster_path(scene, look) == poster_path(scene.replace("/", "\\"), dict(look)),
          "live: the still of the characters has its own poster, kept by the settings")
    from liverylib import switch as sw
    check(len({sw.page_poster_path("pic:1~a"), sw.page_poster_path("pic:2~a"), poster_path("pic:1~a")}) == 3
          and sw.page_poster_path("pic:1~a") == sw.page_poster_path("pic:1~a"),
          "live: livery's page has a poster per version of a pack, apart from WE's")
    with tempfile.TemporaryDirectory() as td:
        td, kept = Path(td), (config.CURRENT, sw.POSTERS)
        try:
            config.CURRENT, sw.POSTERS = td / "current.json", td
            config.CURRENT.write_text(json.dumps({"screens": {"main": {"kind": "image", "version": "pic:1"}}}), encoding="utf-8")
            before = sw.page_poster("main")
            sw.page_poster_path("pic:1").write_bytes(b"x")
            check(before is None and sw.page_poster("main") == sw.page_poster_path("pic:1") and sw.page_poster("side") is None,
                  "live: leaving the characters, the switch finds the poster of the picture coming next")
        finally:
            config.CURRENT, sw.POSTERS = kept

    saved = config.CURRENT, page.load_packs, live.LIVE_STATE, live.LIVE_GO, os.environ.get("LIVERY_LIVE_EXE")
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        data = {"monitor": "Monitor0", "packs": {"scene": on, "plain": {"theme": theme, "wallpaper": scene}}}
        config.CURRENT, live.LIVE_STATE, live.LIVE_GO = td / "current.json", td / "live.json", td / "live-go.json"
        page.load_packs = lambda *a: data
        try:
            fake = td / "livery-live.exe"
            fake.write_bytes(b"")
            os.environ["LIVERY_LIVE_EXE"] = str(fake)
            check(live.live_exe() == fake, "live: LIVERY_LIVE_EXE points at a build of your own")
            httpd = serve_media(port=0, token="tok")
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{httpd.server_address[1]}"

            def get(path):
                try:
                    with urllib.request.urlopen(base + path) as r:
                        return r.status, r.read().decode("utf-8")
                except urllib.error.HTTPError as e:
                    return e.code, ""
            write_current("scene", on)
            st = json.loads(get("/state?screen=main&t=tok")[1])
            check(st["kind"] == "live" and st["media"] == scene and st["version"].startswith("scene:live~") and st["ascii"] == look,
                  "live: the screen is live, with the settings to draw it")
            check(live.is_live("main") and live.drop_live("main") is None, "live: a live screen keeps its host")
            check(live.wanted() == set(), "live: no host before the switch lets it (WE draws the scene first)")
            st0 = json.loads(get("/live-state?screen=main&t=tok")[1])
            live.let_live("main", scene)
            check(live.wanted() == {"main"}, "live: ... and one once it does")
            st1 = json.loads(get("/live-state?screen=main&t=tok&wait=" + st0["key"])[1])
            check(not st0["go"] and st1["go"] and st1["key"] != st0["key"] and st1["ascii"] == look,
                  "live: the page is told at once when its characters may show")
            write_current("scene", {**on, "ascii": {"size": 9}})
            check(live.wanted() == {"main"}, "live: new settings need no new go")
            code, html = get("/live?screen=main&t=tok")
            check(code == 200 and 'SCREEN = "main"' in html and "t=tok" in html and "%TOKEN%" not in html,
                  "live: the listener serves the page with its screen and token")
            check(get("/live?screen=main&t=no")[0] == 403 and get("/live?screen=%3C/script%3E&t=tok")[0] == 400,
                  "live: not without the token, and no screen name that isn't a name")
            check(get("/ascii.js?t=tok") == (200, ascii_js()), "live: and ascii.js")
            write_current("plain", data["packs"]["plain"])
            check(not live.is_live("main") and "main" not in json.loads(config.CURRENT.read_text(encoding="utf-8"))["screens"],
                  "live: the same scene without characters is WE's own again")
            check(json.loads(get("/live-state?screen=main&t=tok")[1])["go"],
                  "live: leaving, the characters go on moving until the switch takes them away")
            live.drop_live("main")
            check(not json.loads(get("/live-state?screen=main&t=tok")[1])["go"], "live: ... and when they must go")
            write_current("scene", on)
            check(live.wanted() == set(), "live: leaving takes the go back: coming back waits for WE again")
            httpd.shutdown()
        finally:
            config.CURRENT, page.load_packs, live.LIVE_STATE, live.LIVE_GO = saved[:4]
            if saved[4] is None:
                os.environ.pop("LIVERY_LIVE_EXE", None)
            else:
                os.environ["LIVERY_LIVE_EXE"] = saved[4]


def selftest_ascii(theme: dict, check, raises) -> None:
    """ASCII wallpapers without the picture: settings, what the page is told, the files it gets."""
    import io
    import re
    import tempfile
    import threading
    import urllib.request
    from contextlib import redirect_stdout
    from liverylib import ascii as asc, page
    js = ascii_js()

    check(ascii_value("size", "8") == 8 and ascii_value("glow", "0.5") == 0.5 and ascii_value("chars", "braille") == "braille",
          "ascii: values from the command line")
    for k, v in (("size", "8.5"), ("size", 99), ("size", True), ("glow", "nan"), ("glow", "x"), ("chars", "emoji"), ("look", "full")):
        raises(lambda: ascii_value(k, v), f"ascii: {k}={v} is refused")
    check(ascii_step("size", 10, 1) == 11 and ascii_step("size", 6, -1) == 6 and ascii_step("size", 40, 1) == 40
          and ascii_step("glow", 0.2, 1) == 0.3 and ascii_step("glow", 0.0, -1) == 0 and ascii_step("color", "accent", 1) == "picture"
          and ascii_step("chars", "classic", -1) == "binary", "ascii: one step of a setting; numbers stop, words go round")
    check(set(ASCII_STEPS) == {k for k, (t, _, _) in ASCII_SETTINGS.items() if not isinstance(t[0], str)}, "ascii: every number has a step")
    check(look_of({}) == "full" and look_of({**LOOKS["single"][0], "on": False}) == "single" and look_of({"size": 9}) is None,
          "ascii: which look a pack has")
    for n, (d, _) in LOOKS.items():
        check(all(ascii_value(k, v) == v for k, v in d.items()), f"ascii: look {n} is made of valid settings")
    check(all(ascii_value(k, d) == d for k, (_, d, _) in ASCII_SETTINGS.items())
          and all(ascii_value(k, d) == d for k, d in ANIM_DEFAULTS.items()), "ascii: the defaults are valid")

    def pack(**kw):
        return {"theme": theme, **kw}

    def ok(p, **data):
        return validate({"monitor": "Monitor0", "packs": {"x": p}, **data})
    check(ok(pack(image="a.png", ascii={})) and ok(pack(image="a.png", ascii={"on": False, "size": 8}))
          and ok(pack(anim="tree")) and ok(pack(image="a.png", screens={"display2": {"anim": "rain"}})), "ascii: packs with it are valid")
    for bad in (pack(image="a.png", ascii={"size": 99}), pack(image="a.png", ascii=[]), pack(image="a.png", ascii={"on": 1}),
                pack(anim="fireworks"), pack(anim="tree", image="a.png"), pack(image="a.png", screens={"display2": {"anim": "x"}})):
        raises(lambda: ok(bad), f"ascii: refused: { {k: v for k, v in bad.items() if k != 'theme'} }")
    raises(lambda: ok(pack(image="a.png"), screens={"side": {"display": 2, "default": {"anim": "x"}}}),
           "ascii: a monitor's default animation is checked too")
    check(pack_kind(pack(anim="tree")) == "anim" and page_media(pack(anim="tree")) and not source_missing(pack(anim="tree"))
          and source_missing(pack(image="Z:/gone.png")), "ascii: an animation is a kind of its own, and no missing file")
    check(resolve_content("anim:Tree", {}) == ("anim", "tree"), "ascii: anim:NAME for a monitor")
    raises(lambda: resolve_content("anim:nope", {}), "ascii: an unknown animation is refused")

    plain, on, off = pack(image="a.png"), pack(image="a.png", ascii={"size": 8}), pack(image="a.png", ascii={"on": False, "size": 8})
    check(ascii_for(plain, "image", "a.png") is None and ascii_for(off, "image", "a.png") is None and ascii_tag(None) == "",
          "ascii: off unless the pack says so")
    look = ascii_for(on, "image", "a.png")
    check(look["size"] == 8 and look["color"] == "picture" and look["colors"] == theme and ascii_for(on, "video", "v.webm") == look,
          "ascii: the page gets every setting and the pack's colors")
    check(ascii_for(on, "image", "a.png", own=False) is None and ascii_for(on, "web", "i.html") is None,
          "ascii: a monitor's default picture and web wallpapers stay as they are")
    check(ascii_for(plain, "anim", "tree")["anim"] == "tree" and ascii_for(plain, "anim", "tree")["size"] == ANIM_DEFAULTS["size"],
          "ascii: an animation needs no settings")
    other = {**on, "theme": {**theme, "accent": "#ff0000"}}
    check(len({ascii_tag(ascii_for(p, "image", "a.png")) for p in (on, other, pack(image="a.png", ascii={"size": 9}))}) == 3,
          "ascii: another setting or color is another version, so the page draws again")

    # the JavaScript side has what the settings promise
    sets = js[js.index("const CHARSETS"):js.index("const DEFAULTS")]
    check(set(re.findall(r"^  (\w+): \{chars", sets, re.M)) == set(ASCII_SETTINGS["chars"][0]), "ascii: every character set is in ascii.js")
    effects = re.search(r"const EFFECTS = \{(.*?)\};", js).group(1)
    check({n.split(":")[0].strip() for n in effects.split(",")} == set(ASCII_SETTINGS["effect"][0]), "ascii: every effect is in ascii.js")
    names = re.search(r"root\.LiveryScenes = \{(.*?)\};", js).group(1)
    check({n.split(":")[0].strip() for n in names.split(",")} == set(ANIMATIONS), "ascii: every animation is in ascii_scenes.js")
    check(all(is_hex(c) for n in ANIMATIONS for c in scene_theme(n).values())
          and all(ok(pack(anim=n) | {"theme": scene_theme(n)}) for n in ANIMATIONS), "ascii: an animation's colors make a palette")

    saved = config.CURRENT, asc.PACKS, page.load_packs
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        img = td / "a.png"
        img.write_bytes(b"png")
        packs = {"plain": pack(image=str(img)), "chars": pack(image=str(img), ascii={}), "xmas": pack(anim="tree"),
                 "mixed": pack(image=str(img), ascii={}, screens={"side": {"anim": "rain"}})}
        data = {"monitor": "Monitor0", "screens": {"main": 1, "side": {"display": 2, "default": {"image": str(img)}}}, "packs": packs}
        config.CURRENT = td / "current.json"
        try:
            page.load_packs = lambda *a: data
            f = install_page(td / "page")
            check((f.parent / "ascii.js").read_text(encoding="utf-8") == js and 'src="ascii.js"' in f.read_text(encoding="utf-8"),
                  "ascii: the page's folder has ascii.js")
            httpd = serve_media(port=0, token="tok")
            threading.Thread(target=httpd.serve_forever, daemon=True).start()

            def state(name, screen="main"):
                write_current(name, packs[name])
                return json.loads(urllib.request.urlopen(
                    f"http://127.0.0.1:{httpd.server_address[1]}/state?screen={screen}&t=tok").read())
            a, b, c, d = state("plain"), state("chars"), state("xmas"), state("mixed", "side")
            check(a["ascii"] is None and "~" not in a["version"], "ascii: a plain pack's state is what it always was")
            check(b["ascii"]["color"] == "picture" and b["version"].startswith(a["version"].replace("plain", "chars") + "~"),
                  "ascii: state says how to draw it")
            check(c["kind"] == "anim" and c["media"] is None and c["ascii"]["anim"] == "tree", "ascii: state of an animation")
            check(d["kind"] == "anim" and d["ascii"]["anim"] == "rain", "ascii: an animation on the other monitor")
            check(state("chars", "side")["ascii"] is None, "ascii: the other monitor's default picture stays a picture")
            pre = {p["version"]: p.get("ascii") for p in a["preload"]}
            check(pre.get(b["version"]) == b["ascii"] and a["version"] in pre and pre[a["version"]] is None,
                  "ascii: the page draws ahead under the version the switch will name")
            import winwall
            real, hidden = winwall.covered, [True]
            winwall.covered = lambda rect, points=(): hidden[0]
            try:
                from liverylib import screens as scr
                keep_rect, scr.rect_of = scr.rect_of, lambda n, work=False: (0, 0, 100, 100)
                url = f"http://127.0.0.1:{httpd.server_address[1]}/covered?screen=main&t=tok&was="
                check(urllib.request.urlopen(url + "0").read() == b"1", "ascii: the page is told when a window covers the monitor")
                check(page.wait_covered("main", True, limit=0.2) is True, "ascii: held while that stays so")
                hidden[0] = False
                check(urllib.request.urlopen(url + "1").read() == b"0", "ascii: and told at once when it doesn't")
            finally:
                winwall.covered, scr.rect_of = real, keep_rect
            check(image_for_version(b["version"], "main") == str(img) and image_for_version(b["version"] + "0", "main") is None,
                  "ascii: the picture is served for exactly that version")
            httpd.shutdown()
        finally:
            config.CURRENT, asc.PACKS, page.load_packs = saved

        # the command, on a setup of its own
        pj = td / "packs.json"
        save_json(pj, {"monitor": "Monitor0", "engine": "windows", "packs": {"a": pack(image=str(img))}})
        keep = asc.load_packs, asc.PACKS
        asc.load_packs, asc.PACKS = (lambda path=pj: load_packs(path)), pj
        config.CURRENT = td / "none.json"
        out = io.StringIO()
        try:
            def run(*args):
                with redirect_stdout(out):
                    cmd_ascii(list(args))
                return load_packs(pj)["packs"]["a"].get("ascii")
            check(run("a", "on") == {} and run("a", "size=8", "glow=0.5") == {"size": 8, "glow": 0.5}, "ascii: on, then settings")
            check(run("a", "off") == {"size": 8, "glow": 0.5, "on": False} and run("a", "on") == {"size": 8, "glow": 0.5},
                  "ascii: off keeps the settings for the next time")
            check(run("a", "look=single", "size=14")["size"] == 14 and run("a", "look=full") == {}, "ascii: a look replaces them, then changes apply")
            check("windows engine shows the plain picture" in out.getvalue(), "ascii: the windows engine can't, and it says so")
            try:
                run("a", "size=1")
                check(False, "ascii: a bad value changes nothing")
            except SystemExit as e:
                check("6 to 40" in str(e) and run("a", "on") == {}, "ascii: a bad value changes nothing")
        finally:
            asc.load_packs, asc.PACKS = keep
            config.CURRENT = saved[0]


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    if not argv and not PACKS.exists():
        print(f"livery isn't set up yet (no {PACKS}) — run: livery setup")
        return 1
    if not argv:
        try:
            import livery_tui  # the pack board (Textual)
        except ImportError:
            print(__doc__)
            print("(the board needs: pip install textual)")
            return 0
        livery_tui.main()
        return 0
    if argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    cmd, rest = argv[0], argv[1:]
    if cmd == "setup":
        from liverylib.setup import setup
        setup(rest)
        return 0
    if cmd not in ("selftest", "version", "update", "autostart", "stop") and not PACKS.exists():
        print(f"livery isn't set up yet (no {PACKS}) — run: livery setup")
        return 1
    if cmd == "list":
        cmd_list()
    elif cmd == "apply" and rest:
        apply(rest[0], dry_run="--dry-run" in rest)
    elif cmd == "add" and rest:
        add(rest[0], rest[1] if len(rest) > 1 else None, rest[2] if len(rest) > 2 else None)
    elif cmd in ("image", "media") and len(rest) >= 2:
        add_media(rest[0], Path(rest[1]), rest[2] if len(rest) > 2 else None)
    elif cmd == "bake" and rest:
        cmd_bake(rest[0], float(rest[1]) if len(rest) > 1 else 40.0)
    elif cmd == "unbake" and rest:
        unbake(rest[0])
    elif cmd == "color" and len(rest) >= 2 and "=" in rest[1]:
        k, v = rest[1].split("=", 1)
        set_color(rest[0], k.strip(), v.strip())
    elif cmd == "key" and len(rest) >= 2:
        set_key(rest[0], rest[1])
    elif cmd == "hotkeys":
        cmd_hotkeys(rest)
    elif cmd == "transition" and len(rest) >= 2:
        set_transition(rest[0], rest[1], int(rest[2]) if len(rest) > 2 else None)
    elif cmd == "at":
        cmd_at(rest)
    elif cmd == "apps":
        cmd_apps(rest)
    elif cmd == "boot":
        cmd_boot(rest)
    elif cmd == "shuffle":
        cmd_shuffle(rest)
    elif cmd in ("engine", "host"):  # "host" = the older name
        cmd_engine(rest)
    elif cmd == "screens":
        cmd_screens(rest)
    elif cmd == "palette" and rest:
        cmd_palette(rest[0], rest[1] if len(rest) > 1 else "all")
    elif cmd == "place" and len(rest) == 3:
        place(rest[0], rest[1], None if rest[2] == "none" else rest[2])
    elif cmd == "remove" and rest:
        remove(rest[0])
    elif cmd == "poster" and rest:
        cmd_poster(rest[0])
    elif cmd == "listen":
        listen()
    elif cmd == "version":
        from liverylib.update import cmd_version
        cmd_version(rest)
    elif cmd == "update":
        from liverylib.update import cmd_update
        cmd_update(rest)
    elif cmd == "autostart":
        cmd_autostart(rest)
    elif cmd == "stop":
        cmd_stop(rest)
    elif cmd == "restart":
        cmd_restart(rest)
    elif cmd == "termwall":
        cmd_termwall(rest)
    elif cmd == "ascii":
        cmd_ascii(rest)
    elif cmd == "leds":
        cmd_leds(rest)
    elif cmd == "mute":
        cmd_mute(rest)
    elif cmd == "config":
        cmd_config(rest)
    elif cmd == "check":
        cmd_check(rest)
    elif cmd == "port":
        cmd_port(rest)
    elif cmd == "selftest":
        return selftest()
    else:
        print(__doc__)
        return 2
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
