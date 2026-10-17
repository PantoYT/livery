"""spotify — Spotify in the pack's colors through Spicetify.

A tiny "livery" Spicetify theme whose theme.js polls the listener's /palette and sets the
--spice-* variables, so switching is live after one `spicetify apply` (`livery apps on
spotify` runs it; Spotify restarts once). `off` restores the theme you had before.
Needs Spicetify (spicetify.app).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from liverylib.apps import *  # noqa: F401,F403 — color math, write_in_place, merge_block, intensity, state
from liverylib.apps import load_state, save_state  # noqa: F401

# ─── Spotify (Spicetify) ─────────────────────────────────────────────────────

SPICE_THEME = APPDATA / "spicetify" / "Themes" / "livery"
SPICE_KEYS = ("text", "subtext", "main", "sidebar", "player", "card", "shadow", "selected-row", "button",
              "button-active", "button-disabled", "tab-active", "notification", "notification-error", "misc")


def spotify_colors(t: dict) -> dict:
    bright = mix(t["text"], "#ffffff", 0.55)
    return {"text": bright, "subtext": t["text"], "main": t["bg"], "sidebar": darken(t["bg"], 0.25),
            "player": mix(t["bg"], t["faint"], 0.6), "card": t["faint"], "shadow": "#000000",
            "selected-row": t["text"], "button": t["accent"], "button-active": brighten(t["accent"], 0.3),
            "button-disabled": t["dim"], "tab-active": mix(t["faint"], t["accent"], 0.15),
            "notification": t["secondary"], "notification-error": "#e06c75", "misc": t["dim"]}


SPICE_JS = """// livery: live palette. Polls the livery listener's /palette (colors only, no token needed)
// and sets Spicetify's --spice-* variables, so Spotify follows pack switches instantly.
(function livery() {
  let last = "";
  async function tick() {
    try {
      const r = await fetch("http://127.0.0.1:%PORT%/palette", {cache: "no-store"});
      const p = (await r.json()).spotify;
      const key = JSON.stringify(p);
      if (p && key !== last) {
        last = key;
        const s = document.documentElement.style;
        for (const [k, hex] of Object.entries(p)) {
          s.setProperty("--spice-" + k, hex);
          s.setProperty("--spice-rgb-" + k, [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16)).join(","));
        }
      }
    } catch (e) { /* livery not running — keep the colors we have */ }
  }
  setInterval(tick, 250); tick();
})();
"""


def spicetify_exe() -> Path | None:
    import shutil
    found = shutil.which("spicetify")
    if found:
        return Path(found)
    p = LOCALAPPDATA / "spicetify" / "spicetify.exe"
    return p if p.exists() else None


def spicetify(*args: str) -> tuple[bool, str]:
    exe = spicetify_exe()
    if exe is None:
        return False, "spicetify not found"
    r = subprocess.run([str(exe), *args], capture_output=True, text=True, timeout=180,
                       creationflags=0x08000000 if os.name == "nt" else 0)  # CREATE_NO_WINDOW
    return r.returncode == 0, (r.stdout + r.stderr).strip()


def spotify_files(t: dict) -> None:
    c = spotify_colors(t)
    ini = "[livery]\n" + "".join(f"{k:<19}= {c[k][1:]}\n" for k in SPICE_KEYS)
    write_in_place(SPICE_THEME / "color.ini", ini)
    write_in_place(SPICE_THEME / "theme.js", SPICE_JS.replace("%PORT%", str(LIVERY_PORT)))
    css = SPICE_THEME / "user.css"
    if not css.exists():
        write_in_place(css, "/* livery: colors come from color.ini and theme.js — add your own tweaks here */\n")


def spotify_apply(t: dict) -> str:
    if not (APPDATA / "spicetify").exists():
        return "no Spicetify"
    spotify_files(t)  # the start colors; theme.js takes over live
    return "live via theme.js"


def spotify_on(t: dict) -> str:
    ok, out = spicetify("config")
    if not ok:
        return out
    prev = {}
    for ln in out.splitlines():
        parts = ln.split(None, 1)
        if parts and parts[0] in ("current_theme", "color_scheme", "inject_theme_js"):
            prev[parts[0]] = parts[1].strip() if len(parts) > 1 else ""
    st = load_state()
    st.setdefault("spotify_prev", prev)
    save_state(st)
    spotify_files(t)
    ok, out = spicetify("config", "current_theme", "livery", "color_scheme", "livery", "inject_theme_js", "1",
                        "inject_css", "1", "replace_colors", "1")
    if not ok:
        return out
    ok, out = spicetify("apply")  # restarts Spotify once; after that theme.js switches live
    return "Spicetify theme 'livery' applied (Spotify restarted)" if ok else out


def spotify_off() -> str:
    prev = load_state().get("spotify_prev", {"current_theme": "", "color_scheme": ""})
    args = ["config", "current_theme", prev.get("current_theme") or "marketplace",
            "color_scheme", prev.get("color_scheme") or " "]
    ok, out = spicetify(*args)
    if ok:
        ok, out = spicetify("apply")
    return f"Spicetify back to '{prev.get('current_theme') or 'marketplace'}'" if ok else out


def apply(theme: dict, data: dict) -> str:
    return spotify_apply(theme)


def on(theme: dict, data: dict) -> str:
    return spotify_on(theme)


def off(data: dict) -> str:
    return spotify_off()


def payload(theme: dict, data: dict) -> dict:
    return spotify_colors(theme)


def status(data: dict) -> tuple[bool, str]:
    if spicetify_exe() is not None:
        return True, "Spicetify found"
    return False, "needs Spicetify (spicetify.app) — install.ps1 -Spicetify installs it"
