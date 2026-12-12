"""The hotkey listener (autostart) and its background helpers."""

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
from .manage import *  # noqa: F401,F403
from . import auto as autopacks
from .bake import BakeError, bake, ffmpeg_ok


WE_AFTER_RESUME = (20, 40, 60)  # seconds between looks for Wallpaper Engine after a resume


def we_running() -> bool:
    """Is wallpaper64.exe / wallpaper32.exe up? True when that can't be told: better not start a second."""
    try:
        r = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, text=True,
                           errors="replace", timeout=30, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return True
    out = r.stdout.lower()
    return r.returncode != 0 or '"wallpaper64.exe"' in out or '"wallpaper32.exe"' in out


def revive_we(data: dict, pack: str | None, running=we_running, exe=None, sleep=None) -> str | None:
    """A sleep/resume can leave Wallpaper Engine gone, and with it every wallpaper it draws.
    Start it again if the current pack is Wallpaper Engine's. What was done, or None."""
    import time
    p = data.get("packs", {}).get(pack)
    if p is None or (p.get("engine") or engine_of(data)) != "we":
        return None
    exe = exe or we_exe()
    for wait in WE_AFTER_RESUME:
        (sleep or time.sleep)(wait)
        if running():
            continue  # it can still die a while after the resume
        try:
            subprocess.Popen([str(exe)], cwd=str(exe.parent), creationflags=0x00000008 | 0x00000200)
        except OSError as e:
            return f"Wallpaper Engine was gone after the resume and didn't start: {e}"
        return "Wallpaper Engine was gone after the resume: started it"
    return None


def listen() -> None:
    """Hotkey listener. The palette goes out immediately in the key thread; the wallpaper in
    its own thread, last-wins — several quick presses give ONE WE call, not a queue of scene
    loads. Nothing is broadcast to Explorer. Changes to the hotkey slots in packs.json are
    picked up while running (checked about once a second)."""
    import ctypes
    import datetime
    import threading
    import time
    from ctypes import wintypes
    if sys.stdout is None or not sys.stdout.isatty():  # pythonw / started hidden: log to a file
        STATE.mkdir(parents=True, exist_ok=True)
        sys.stdout = sys.stderr = open(STATE / "listen.log", "a", encoding="utf-8", buffering=1)
    print(f"--- start {datetime.datetime.now():%Y-%m-%d %H:%M:%S}")

    load_packs()  # a broken packs.json should fail at start, not on the first key press
    MOD_NOREPEAT, WM_HOTKEY, PM_REMOVE = 0x4000, 0x0312, 0x0001
    user32 = ctypes.windll.user32
    registered: dict[int, str] = {}

    def register(slots: list[str]) -> None:
        for hid in list(registered):
            user32.UnregisterHotKey(None, hid)
            registered.pop(hid)
        for i, combo in enumerate(slots, 1):
            flags, vk, name = parse_hotkey(combo)
            if not user32.RegisterHotKey(None, i, MOD_NOREPEAT | flags, vk):
                print(f"  {name}: taken (another app or a second livery) — skipped")
                continue
            registered[i] = name
        print("  hotkeys:", ", ".join(registered.values()) or "none")

    slots_now = hotkeys(load_packs())
    register(slots_now)

    cond = threading.Condition()
    pending: list[str] = []

    def wallpaper_worker():
        while True:
            with cond:
                while not pending:
                    cond.wait()
                name = pending.pop()
                pending.clear()
            try:
                d = load_packs()
                print(f"  wallpaper {name}: {apply_wallpaper(d['monitor'], d['packs'][name])}")
            except Exception as e:  # the listener must survive a bad pack
                print("  wallpaper error:", e)

    threading.Thread(target=wallpaper_worker, daemon=True).start()
    try:
        httpd = serve_media()
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        print(f"  images: http://127.0.0.1:{LIVERY_PORT}")
        # WE scenes drawn in characters while they play: one livery-live per such screen
        from . import page as page_mod
        from .live import keeper
        threading.Thread(target=keeper, args=(page_mod._token[0],), daemon=True).start()
    except OSError as e:
        owner = port_owner(LIVERY_PORT)
        if owner == "livery":
            print(f"  port {LIVERY_PORT}: another livery listener already runs — this one only does hotkeys")
        else:
            print(f"  ERROR: port {LIVERY_PORT} is used by another program ({e}). Image, video and web "
                  f"packs will not show. Fix: run `livery setup` (it picks a free port) or set "
                  f"\"port\" in {PACKS}")

    # At start, re-send the last pack's LEDs — RAM likes to fall back to rainbow after a reboot.
    def restore_leds():
        try:
            # Logon tasks start livery and OpenRGB together: wait until OpenRGB's server answers
            # (it detects devices first), then retry a few times if a plugin fails.
            if "openrgb" in load_packs().get("leds", []):
                import socket
                for _ in range(90):
                    try:
                        socket.create_connection(("127.0.0.1", 6742), timeout=0.5).close()
                        break
                    except OSError:
                        time.sleep(1)
                time.sleep(2)
            for attempt in range(3):
                # Read the pack only now: a boot pick or a key press during the wait wins.
                cur = json.loads(config.CURRENT.read_text(encoding="utf-8"))
                d0 = load_packs()
                if cur.get("pack") not in d0["packs"]:
                    break
                note = apply_leds(d0, d0["packs"][cur["pack"]])
                print("  start, led:", note)
                if "error" not in note:
                    break
                time.sleep(10)
        except (OSError, ValueError):
            pass

    threading.Thread(target=restore_leds, daemon=True).start()
    threading.Thread(target=keep_muted, daemon=True).start()  # "mute": true survives a reboot

    # Posters: a WE pack without one gets it the first time its wallpaper has been on screen
    # for POSTER_SETTLE seconds with the main monitor uncovered. Only reads the screen.
    # Desktop icons are not hidden for the grab — with icons shown they end up in the frame.
    baked_tries: dict[str, float] = {}

    def maybe_bake(d: dict, name: str, p: dict) -> None:
        """A scene that has been on screen, uncovered, gets baked into a loop once — then it
        switches like an image. Off per pack ("autobake": false, set by `livery unbake`) or for
        all ("autobake": false in packs.json)."""
        import winwall
        from .bake import main_rect
        if d.get("autobake", True) is False or p.get("autobake") is False or p.get("engine") == "we" \
                or engine_of(d) == "we" and not d.get("autobake") or not ffmpeg_ok():
            return
        if ascii_on(p) and engine_of(d) == "we":
            return  # drawn in characters while it plays (live.py): a baked loop would take its place
        if time.monotonic() - baked_tries.get(name, -1e9) < 600:
            return  # at most one attempt per pack every 10 minutes
        if winwall.covering_windows(main_rect()):
            return
        baked_tries[name] = time.monotonic()
        print(f"  {name}: baking the scene into a loop (auto)…")
        try:
            print("  " + bake(name, auto=True))
        except BakeError as e:
            print(f"  {name}: bake skipped — {e}")

    tried: dict[str, float] = {}

    def page_poster_watch(d: dict, cur: str, p: dict, now: dict) -> None:
        """A still of livery's page showing this pack, when WE shows the page and a scene in
        characters could hand over to it (switch.leave_live): that switch then turns into it at
        once instead of waiting for WE to load the page."""
        from .ascii import ascii_on
        if (p.get("engine") or engine_of(d)) != "we":
            return
        if not any(q.get("wallpaper") and ascii_on(q) for q in d["packs"].values()):
            return
        v = ((now.get("screens") or {}).get("main") or {}).get("version")
        if not v or json.loads(SHOWN.read_text(encoding="utf-8")).get("main") != v:
            return  # the page hasn't got this one up (yet)
        to = page_poster_path(v)
        if to.exists() or time.monotonic() - tried.get(str(to), -1e9) < 10:
            return  # don't hammer while a window sits on the monitor
        tried[str(to)] = time.monotonic()
        note = capture_poster(p, to)
        if note.startswith("poster"):
            print(f"  {cur} (page): {note}")

    def poster_watch():
        while True:
            time.sleep(3)
            try:
                if not config.CURRENT.exists():
                    continue  # nothing applied yet (a fresh setup)
                if time.time() - config.CURRENT.stat().st_mtime < POSTER_SETTLE:
                    continue  # current.json is rewritten on every switch (keys, CLI, board)
                d = load_packs()
                now = json.loads(config.CURRENT.read_text(encoding="utf-8"))
                cur = now.get("pack")
                p = d["packs"].get(cur, {})
                wall = p.get("wallpaper")
                if page_media(p):
                    page_poster_watch(d, cur, p, now)
                    continue
                if not wall:
                    continue
                # drawn live in characters: a still of them, once the host's page has them up
                from .live import live_entry
                live = live_entry("main")
                to = poster_path(wall, live["ascii"]) if live and live.get("media") == wall else None
                if to is not None:
                    try:
                        if json.loads(SHOWN.read_text(encoding="utf-8")).get("main") != live.get("version"):
                            continue
                    except (OSError, ValueError):
                        continue
                if (to or poster_path(wall)).exists():
                    maybe_bake(d, cur, p)
                    continue
                if not same_path(we_current(we_exe().parent / "config.json").get(d["monitor"], ""), wall):
                    continue
                if time.monotonic() - tried.get(str(to or wall), -1e9) < 10:
                    continue  # don't hammer while a window sits on the monitor
                tried[str(to or wall)] = time.monotonic()
                note = capture_poster(p, to)
                if note.startswith("poster"):
                    print(f"  {cur}: {note}")
            except Exception as e:  # never let a poster attempt take the listener down
                print("  poster error:", e)
                time.sleep(30)

    threading.Thread(target=poster_watch, daemon=True).start()

    def last_wins(fn, label: str):
        """One worker thread that runs fn(pack name) for the newest request only. A thread per
        switch let quick presses race: maomao's LED color could land after frieren's and stay."""
        c = threading.Condition()
        box: list[str] = []

        def run():
            while True:
                with c:
                    while not box:
                        c.wait()
                    name = box.pop()
                    box.clear()
                try:
                    fn(name)
                except Exception as e:  # the listener must survive a bad pack
                    print(f"  {label} error:", e)

        threading.Thread(target=run, daemon=True).start()

        def submit(name: str) -> None:
            with c:
                box.append(name)
                c.notify()
        return submit

    def leds_for(name: str) -> None:
        d = load_packs()
        print("  led:", apply_leds(d, d["packs"][name]))

    def apps_for(name: str) -> None:
        from .apps import apply_apps
        d = load_packs()
        if d.get("apps"):
            print("  apps:", apply_apps(d, d["packs"][name]))

    submit_leds = last_wins(leds_for, "led")
    submit_apps = last_wins(apps_for, "apps")

    def switch(name: str) -> None:
        """Palette now; LEDs, apps and the wallpaper through last-wins workers."""
        try:
            packs = load_packs()["packs"]
            write_current(name, packs[name])  # the livery page reads this right away
            apply_theme(packs[name])
            submit_leds(name)
            submit_apps(name)
        except Exception as e:
            print("  palette error:", e)
            return
        with cond:
            pending.append(name)
            cond.notify()

    def on_hotkey(combo: str) -> None:
        try:
            packs = load_packs()["packs"]  # re-read — edits work without a restart
            name = next((n for n, p in packs.items() if p.get("key") and canonical(p["key"]) == combo), None)
        except Exception as e:
            print("  packs.json error:", e)
            return
        print(f"{datetime.datetime.now():%H:%M:%S} {combo} → {name or 'no pack'}")
        if name is not None:
            switch(name)

    # Schedule and shuffle (liverylib/auto.py). Any switch rewrites current.json, which restarts
    # the shuffle timer — a key press is never undone a minute later.
    def auto_loop():
        last = datetime.datetime.now()
        ticks = 0
        while True:
            if ticks % 40 == 0:  # at start, then every 10 min: app plugins that need upkeep
                try:
                    from .apps import tick_apps
                    for note in tick_apps(load_packs()):
                        print("  " + note)
                except Exception as e:
                    print("  apps tick error:", e)
            ticks += 1
            time.sleep(15)
            now = datetime.datetime.now()
            try:
                d = load_packs()
                a = d.get("auto") or {}
                name = autopacks.due_entry(a.get("schedule", []), last, now)
                why = "schedule"
                sh = a.get("shuffle")
                if name is None and sh:
                    idle = time.time() - config.CURRENT.stat().st_mtime
                    if idle >= float(sh["every"]) * 60:
                        name = autopacks.shuffle_pick(autopacks.shuffle_pool(d, sh.get("pool", "keys")),
                                                      autopacks.current_pack())
                        why = "shuffle"
                if name and name in d["packs"]:
                    print(f"{now:%H:%M:%S} {why} → {name}")
                    switch(name)
            except Exception as e:  # never let automation take the listener down
                print("  auto error:", e)
            last = now

    threading.Thread(target=auto_loop, daemon=True).start()

    try:  # "boot": "random" etc. — a fresh pack at logon
        first = autopacks.boot_pick(load_packs(), autopacks.current_pack())
        if first:
            print(f"  boot → {first}")
            switch(first)
    except Exception as e:
        print("  boot error:", e)

    # Lights out with the PC. WLED has its own power, so it would keep shining after shutdown.
    # A hidden top-level window gets what Windows sends every window: WM_ENDSESSION on
    # shutdown/restart/logoff and WM_POWERBROADCAST on sleep/resume — no logoff task needed
    # (Windows Home has no logoff scripts). A message-only window would miss these broadcasts.
    WM_QUERYENDSESSION, WM_ENDSESSION, WM_POWERBROADCAST = 0x0011, 0x0016, 0x0218
    PBT_APMSUSPEND, PBT_APMRESUMEAUTOMATIC = 0x0004, 0x0012
    LRESULT = ctypes.c_ssize_t
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.DefWindowProcW.restype = LRESULT

    lights_out_done = threading.Event()

    def lights_out(why: str) -> None:
        try:
            print(f"{datetime.datetime.now():%H:%M:%S} {why}: {leds_off(load_packs())}")
            lights_out_done.set()
        except Exception as e:
            print(f"  {why}: {e}")

    def keep_warm():
        """WLED: after minutes of silence the first packet can take seconds, and shutdown
        doesn't wait that long — so touch the strip every 20 s."""
        import wled
        while True:
            time.sleep(20)
            try:
                d = load_packs()
                host = (d.get("wled") or {}).get("host")
                if "wled" in d.get("leds", []) and host:
                    wled.ping(host)
                for name in d.get("leds", []):  # LED plugins with their own keep-alive
                    if name not in ("openrgb", "wled"):
                        from .apps import load_plugin
                        mod = load_plugin(name)
                        if hasattr(mod, "ping"):
                            mod.ping(d)
            except Exception:
                pass

    threading.Thread(target=keep_warm, daemon=True).start()

    reviving = threading.Lock()  # one look after Wallpaper Engine at a time

    def after_resume() -> None:
        if not reviving.acquire(blocking=False):
            return
        try:
            cur = json.loads(config.CURRENT.read_text(encoding="utf-8"))
            note = revive_we(load_packs(), cur.get("pack"))
            if note:
                print(f"{datetime.datetime.now():%H:%M:%S} {note}")
        except Exception as e:  # never let it take the listener down
            print("  resume:", e)
        finally:
            reviving.release()

    def power_proc(hwnd, message, wparam, lparam):
        if message == WM_QUERYENDSESSION:
            # The first sign of a shutdown: start now, in the background — WM_ENDSESSION comes
            # later and Windows gives only a few seconds after it.
            lights_out_done.clear()
            threading.Thread(target=lights_out, args=("shutdown/logoff",), daemon=True).start()
            return 1  # never block a shutdown
        if message == WM_ENDSESSION:
            if wparam:
                if not lights_out_done.wait(4):
                    lights_out("shutdown/logoff (retry)")
            else:  # shutdown cancelled (an app said no) — the strip went dark early, bring it back
                print(f"{datetime.datetime.now():%H:%M:%S} shutdown cancelled")
                threading.Thread(target=restore_leds, daemon=True).start()
            return 0
        if message == WM_POWERBROADCAST:
            if wparam == PBT_APMSUSPEND:
                lights_out("sleep")
            elif wparam == PBT_APMRESUMEAUTOMATIC:  # sent on every resume, with or without a user
                print(f"{datetime.datetime.now():%H:%M:%S} resume")
                threading.Thread(target=restore_leds, daemon=True).start()
                threading.Thread(target=after_resume, daemon=True).start()
            return 1
        return user32.DefWindowProcW(hwnd, message, wparam, lparam)

    class WNDCLASSW(ctypes.Structure):
        _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                    ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                    ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                    ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]

    power_cb = WNDPROC(power_proc)  # keep a reference, or ctypes frees the callback
    hinst = ctypes.windll.kernel32.GetModuleHandleW(None)
    wc = WNDCLASSW(lpfnWndProc=power_cb, hInstance=hinst, lpszClassName="liveryListenerPower")
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                       ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND,
                                       wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
    if user32.RegisterClassW(ctypes.byref(wc)) and \
            user32.CreateWindowExW(0, "liveryListenerPower", "livery", 0, 0, 0, 0, 0, None, None, hinst, None):
        print("  power: lights out on shutdown/logoff/sleep")
    else:
        print("  power: hidden window failed — no lights-out on shutdown")

    msg = wintypes.MSG()
    last_check = 0.0
    while True:
        while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_REMOVE):
            if msg.message == WM_HOTKEY and msg.wParam in registered:
                on_hotkey(registered[msg.wParam])
            elif msg.hWnd:
                user32.DispatchMessageW(ctypes.byref(msg))
        now = time.monotonic()
        if now - last_check > 1.0:
            last_check = now
            try:
                slots = hotkeys(load_packs())
                if slots != slots_now:
                    slots_now = slots
                    register(slots)
            except Exception:
                pass  # a half-written packs.json — try again next second
        time.sleep(0.02)


# ─── starting and stopping the listener from the board / CLI ─────────────────

TASK = "livery listener"  # install.ps1 registers it (starts at logon)
NO_WINDOW = 0x08000000


def listener_pids(port: int | None = None) -> list[int]:
    """Running `livery.py listen` processes of THIS setup: the one serving our port, plus any
    that serve no port at all (it lost the port to another program). A listener of another
    LIVERY_HOME, on its own port, is left alone."""
    port = LIVERY_PORT if port is None else port
    # A launcher stub (py.exe / the Store's Python manager) serves no port itself: it counts
    # as whatever its child listener is.
    ps = (f"$own = @((Get-NetTCPConnection -State Listen -LocalPort {int(port)} -ErrorAction SilentlyContinue).OwningProcess); "
          "$any = @((Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue).OwningProcess); "
          "$l = @(Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'python*' -and "
          "$_.CommandLine -like '*livery.py*listen*' }); "
          "function Mine($p) { if ($own -contains $p.ProcessId) { return $true }; "
          "if ($any -contains $p.ProcessId) { return $false }; "
          "$kids = @($l | Where-Object { $_.ParentProcessId -eq $p.ProcessId }); "
          "if ($kids.Count) { return [bool](@($kids | Where-Object { Mine $_ }).Count) }; return $true }; "
          "$l | Where-Object { Mine $_ } | ForEach-Object { $_.ProcessId }")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                           timeout=30, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return []
    return [int(x) for x in r.stdout.split() if x.isdigit() and int(x) != os.getpid()]


def start_listener() -> str:
    """The logon task when there is one (same settings as at logon), else pythonw directly."""
    if "LIVERY_HOME" not in os.environ:  # the task knows only the default setup folder
        r = subprocess.run(["schtasks", "/run", "/tn", TASK], capture_output=True, text=True,
                           creationflags=NO_WINDOW)
        if r.returncode == 0:
            return f"listener started (task \"{TASK}\")"
    exe = Path(sys.executable)
    pyw = exe.with_name("pythonw.exe") if exe.with_name("pythonw.exe").exists() else exe
    subprocess.Popen([str(pyw), str(config.HERE / "livery.py"), "listen"], cwd=str(config.HERE),
                     creationflags=0x00000008 | 0x00000200 | NO_WINDOW)  # detached, own group
    # no stdout redirect: pythonw then has none and listen() logs to state/listen.log
    # (a redirect to NUL looks like a console — NUL is a character device, isatty() says yes)
    return f"listener started ({pyw.name}); its log: {STATE / 'listen.log'}"


def restart_listener() -> str:
    """Stop every running listener, start one. Picks up a new port or hotkey code."""
    import time
    pids = listener_pids()
    for pid in pids:
        subprocess.run(["taskkill", "/pid", str(pid), "/t", "/f"], capture_output=True, creationflags=NO_WINDOW)
    if pids:
        time.sleep(0.5)  # let Windows release the hotkeys and the port
    return (f"stopped {len(pids)} · " if pids else "") + start_listener()


def cmd_restart(_args: list[str]) -> None:
    print(restart_listener())


def autostart(on: bool) -> str:
    """The listener at logon: a Task Scheduler task "livery listener" (starts at once; the
    Startup folder can lag minutes). No admin needed: the task runs as you, when you log on."""
    if not on:
        r = subprocess.run(["schtasks", "/delete", "/tn", TASK, "/f"], capture_output=True, text=True,
                           creationflags=NO_WINDOW)
        return "autostart off" if r.returncode == 0 else "autostart was off"
    exe = Path(sys.executable)
    pyw = exe.with_name("pythonw.exe") if exe.with_name("pythonw.exe").exists() else exe
    script = str(config.HERE / "livery.py")
    ps = (f"$me = \"$env:USERDOMAIN\\$env:USERNAME\"; "
          f"$a = New-ScheduledTaskAction -Execute '{pyw}' -Argument '\"{script}\" listen' -WorkingDirectory '{config.HERE}'; "
          "$t = New-ScheduledTaskTrigger -AtLogOn -User $me; "
          "$s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries "
          "-ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew; "
          "$p = New-ScheduledTaskPrincipal -UserId $me -LogonType Interactive -RunLevel Limited; "
          f"Register-ScheduledTask -TaskName '{TASK}' -Action $a -Trigger $t -Settings $s -Principal $p -Force | Out-Null")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                       creationflags=NO_WINDOW)
    if r.returncode != 0:
        return f"error: could not create the logon task: {(r.stderr or r.stdout).strip()[-300:]}"
    return f"autostart on: the listener starts at logon ({pyw.name} {script} listen)"


def cmd_autostart(args: list[str]) -> None:
    if args not in (["on"], ["off"]):
        sys.exit("livery autostart on|off")
    print(autostart(args[0] == "on"))


def cmd_stop(_args: list[str]) -> None:
    pids = listener_pids()
    for pid in pids:
        subprocess.run(["taskkill", "/pid", str(pid), "/t", "/f"], capture_output=True, creationflags=NO_WINDOW)
    print(f"stopped {len(pids)} listener(s)")
