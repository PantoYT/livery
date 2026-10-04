"""chrome — Chrome's own "Customize Chrome" color set to the pack's accent, at Chrome's next start.

Chrome has no API for an extension to change its theme, and ignores registry policies on PCs
that aren't in a domain. What works (tested on Chrome 2026-09): the user color Chrome itself
saves in each profile's Preferences — browser.theme.user_color2 (a signed 32-bit ARGB seed
Chrome builds its whole palette from) with extensions.theme.id = "user_color_theme_id". The
key isn't among the MAC-protected ones in Secure Preferences.

Chrome reads Preferences at start and writes them back on exit, so livery only touches the
file while Chrome is closed: a switch while Chrome runs is remembered and written the moment
Chrome closes (a small watcher in the listener). `on` saves each profile's previous theme;
`off` puts it back.
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from pathlib import Path

from liverylib.apps import load_state, save_state  # noqa: F401

USER_DATA = Path(os.environ.get("LOCALAPPDATA", "")) / "Google" / "Chrome" / "User Data"
USER_COLOR_THEME = "user_color_theme_id"
CREATE_NO_WINDOW = 0x08000000
_watch: list[threading.Thread] = []


def profiles(root: Path = USER_DATA) -> list[Path]:
    """Every profile's Preferences file (Default, Profile 1, …)."""
    if not root.is_dir():
        return []
    return sorted(p / "Preferences" for p in root.iterdir() if (p / "Preferences").is_file())


def chrome_running() -> bool:
    try:
        r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq chrome.exe", "/NH"], capture_output=True, text=True,
                           timeout=10, creationflags=CREATE_NO_WINDOW)
        return "chrome.exe" in r.stdout.lower()
    except (OSError, subprocess.SubprocessError):
        return True  # can't tell — don't touch the file under a running Chrome


def argb(hex_color: str) -> int:
    """#rrggbb → the signed 32-bit ARGB Chrome stores (opaque)."""
    v = 0xFF000000 | int(hex_color.lstrip("#"), 16)
    return v - (1 << 32) if v >= 1 << 31 else v


def _write(pref: Path, fn) -> None:
    """Load, change with fn(dict), write back in place (some AppData refuses create+rename)."""
    d = json.loads(pref.read_text(encoding="utf-8"))
    fn(d)
    text = json.dumps(d, separators=(",", ":"), ensure_ascii=False)
    with open(pref, "r+", encoding="utf-8") as f:
        f.seek(0)
        f.truncate()
        f.write(text)


def set_color(hex_color: str, root: Path = USER_DATA) -> int:
    def change(d):
        th = d.setdefault("browser", {}).setdefault("theme", {})
        th["user_color2"] = argb(hex_color)
        th.setdefault("color_variant2", 1)
        d.setdefault("extensions", {})["theme"] = {"id": USER_COLOR_THEME}
    n = 0
    for pref in profiles(root):
        _write(pref, change)
        n += 1
    return n


def _flush_when_closed() -> None:
    while True:
        time.sleep(3)
        st = load_state()
        want = st.get("chrome_pending")
        if not want:
            continue
        if not chrome_running():
            try:
                set_color(want)
                st.pop("chrome_pending", None)
                save_state(st)
                print(f"  chrome: {want} written (Chrome closed)")
            except (OSError, ValueError) as e:
                print(f"  chrome: write failed ({e})")
                time.sleep(30)


def _snapshot() -> None:
    """Each profile's theme before livery's first write — what `off` restores."""
    st = load_state()
    if "chrome_prev" in st:
        return
    prev = {}
    for pref in profiles():
        d = json.loads(pref.read_text(encoding="utf-8"))
        prev[str(pref)] = {"browser.theme": (d.get("browser") or {}).get("theme"),
                           "extensions.theme": (d.get("extensions") or {}).get("theme")}
    st["chrome_prev"] = prev
    save_state(st)


def _start_watch() -> None:
    if not _watch:  # lives on in the listener; a one-off CLI run just leaves the color pending
        t = threading.Thread(target=_flush_when_closed, daemon=True)
        t.start()
        _watch.append(t)


def tick(data: dict) -> str | None:
    """Called at listener start and every 10 minutes: make sure a pending color gets written."""
    _start_watch()
    return None


def apply(theme: dict, data: dict) -> str:
    color = theme["accent"]
    if not profiles():
        return "no Chrome profile found"
    _snapshot()
    if chrome_running():
        st = load_state()
        st["chrome_pending"] = color
        save_state(st)
        _start_watch()
        return "Chrome is open — the color goes in when it closes (shown at its next start)"
    n = set_color(color)
    st = load_state()
    st.pop("chrome_pending", None)
    save_state(st)
    return f"{n} profile(s) set — shown at Chrome's next start"


def on(theme: dict, data: dict) -> str:
    _snapshot()
    return "previous theme saved; `livery apps off chrome` restores it"


def off(data: dict) -> str:
    st = load_state()
    prev = st.pop("chrome_prev", None)
    st.pop("chrome_pending", None)
    save_state(st)
    if not prev:
        return "nothing saved to restore"
    if chrome_running():
        return "close Chrome first, then run `livery apps off chrome` again"
    for pref, old in prev.items():
        def restore(d, old=old):
            for key, val in (("browser", old["browser.theme"]), ("extensions", old["extensions.theme"])):
                sect = d.setdefault(key, {})
                if val is None:
                    sect.pop("theme", None)
                else:
                    sect["theme"] = val
        if Path(pref).is_file():
            _write(Path(pref), restore)
    return "Chrome's previous theme restored"


def selftest() -> int:
    import tempfile
    ok = fail = 0

    def check(c, m):
        nonlocal ok, fail
        ok, fail = (ok + 1, fail) if c else (ok, fail + 1)
        if not c:
            print("  FAIL:", m)

    check(argb("#e5d5fc") == -1714692, "ARGB matches what Chrome itself saved for #e5d5fc")
    check(argb("#b5f4e7") == -4852505 and argb("#000000") == -16777216, "opaque, signed")
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        for prof in ("Default", "Profile 1"):
            (root / prof).mkdir()
            (root / prof / "Preferences").write_text(json.dumps({"browser": {"theme": {"color_variant2": 1}},
                                                                 "other": {"keep": True}}), encoding="utf-8")
        check(set_color("#b5f4e7", root) == 2, "every profile")
        d = json.loads((root / "Profile 1" / "Preferences").read_text(encoding="utf-8"))
        check(d["browser"]["theme"]["user_color2"] == -4852505 and d["extensions"]["theme"]["id"] == USER_COLOR_THEME
              and d["other"] == {"keep": True}, "color + user-color theme, the rest untouched")
    print(f"selftest: {ok}/{ok + fail} OK")
    return 0 if fail == 0 else 1


def status(data: dict) -> tuple[bool, str]:
    if profiles():
        return True, "Chrome profiles found (colors apply when Chrome is closed)"
    return False, "Chrome not found"
