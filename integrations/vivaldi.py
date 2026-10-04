"""vivaldi — Vivaldi's UI in the pack's colors.

A CSS mod sets Vivaldi's theme variables, derived the way Vivaldi derives them (chroma.js
darken/brighten = Lab L -/+ 18*k); a small JS mod in window.html polls /palette and swaps them
live. Vivaldi reads mods only at start; an update drops the JS mod, tick() re-adds it.
`livery apps on vivaldi`, then restart Vivaldi once.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from liverylib.apps import *  # noqa: F401,F403 — color math, write_in_place, merge_block, intensity, state
from liverylib.apps import load_state, save_state  # noqa: F401

# ─── Vivaldi ─────────────────────────────────────────────────────────────────

VIVALDI_MODS = STATE / "vivaldi"


def vivaldi_colors(t: dict, intensity: int = DEFAULT_INTENSITY) -> dict:
    """Vivaldi's own derivation (bundle.js, 8.2) from four editor colors. intensity 0–100:
    how much accent goes into the highlight and the accent bar (100 = the full accent)."""
    k = max(0, min(100, intensity)) / 100
    bg = mix(t["bg"], t["faint"], 0.5)
    fg = mix(t["text"], "#ffffff", 0.55)
    hi = mix(mix(bg, t["text"], 0.45), t["accent"], 0.35 + 0.65 * k)
    acc = mix(t["bg"], t["accent"], 0.3 * k)
    # livery palettes are dark, so Vivaldi's dark-background branches apply
    c = {"colorBg": bg, "colorBgDark": darken(bg, 0.15), "colorBgDarker": darken(bg, 0.3),
         "colorBgLight": brighten(bg, 0.1), "colorBgLighter": brighten(bg, 0.5),
         "colorBgLightIntense": brighten(bg, 0.2), "colorBgIntense": darken(bg, 0.5),
         "colorBgIntenser": darken(bg, 0.7), "colorBgInverse": brighten(bg, 0.1),
         "colorBgInverser": brighten(bg, 0.4), "colorBgFaded": brighten(bg, 0.3),
         "colorFg": fg, "colorFgIntense": brighten(fg, 0.75),
         "colorFgFaded": mix(fg, bg, 0.1), "colorFgFadedMore": mix(fg, bg, 0.2), "colorFgFadedMost": mix(fg, bg, 0.4),
         "colorHighlightBg": hi, "colorHighlightBgFaded": brighten(hi, 1), "colorHighlightBgDark": darken(hi, 0.5),
         "colorHighlightFg": "#000000" if hsl(hi)[2] > 55 else "#ffffff",
         "colorAccentBg": acc, "colorAccentBgDark": darken(acc, 0.4), "colorAccentBgDarker": darken(acc, 1),
         "colorAccentBgFaded": darken(acc, 0.3), "colorAccentBgFadedMore": brighten(acc, 0.5),
         "colorAccentBgFadedMost": brighten(acc, 1.2), "colorAccentBorder": brighten(acc, 0.3),
         "colorAccentBorderDark": acc, "colorAccentFg": fg, "colorAccentFgFaded": mix(fg, acc, 0.4),
         "colorBorder": mix(bg, fg, 0.12), "colorBorderSubtle": mix(bg, fg, 0.07),
         "colorBorderIntense": mix(bg, fg, 0.25)}
    return c


def vivaldi_css(t: dict, intensity: int = DEFAULT_INTENSITY) -> str:
    body = "".join(f"  --{k}: {v} !important;\n" for k, v in vivaldi_colors(t, intensity).items())
    return ("/* livery: Vivaldi's theme colors from the current pack. Vivaldi reads CSS mods only at\n"
            "   start — the colors follow the pack from the next launch. */\n"
            f":root, #browser, #browser.theme-dark {{\n{body}}}\n")


# Live colors: a JS mod. Vivaldi's UI is a web page (resources/vivaldi/window.html); livery
# adds one <script> to it that polls /palette and swaps the variables — no restart per switch.
# A Vivaldi update replaces window.html, so the listener re-adds the tag (vivaldi_ensure).
VIVALDI_TAG = '<script src="livery.js"></script><!-- livery: live palette, `livery apps off vivaldi` removes -->'
VIVALDI_JS = """// livery: live palette for Vivaldi's UI. Polls the livery listener's /palette (colors only)
// and overrides Vivaldi's theme variables; the CSS mod gives the same colors at start.
(function livery() {
  let last = "";
  const style = document.createElement("style");
  style.id = "livery-palette";
  async function tick() {
    try {
      const r = await fetch("http://127.0.0.1:%PORT%/palette", {cache: "no-store"});
      const v = (await r.json()).vivaldi;
      const key = JSON.stringify(v);
      if (v && key !== last) {
        last = key;
        style.textContent = ":root, #browser, #browser.theme-dark {" +
          Object.entries(v).map(([k, c]) => `--${k}: ${c} !important;`).join("") + "}";
        document.head.appendChild(style);  // re-append keeps it last, after the CSS mods
      }
    } catch (e) { /* livery not running — keep the colors we have */ }
  }
  setInterval(tick, 250); tick();
})();
"""


def vivaldi_dirs(data: dict | None = None) -> list[Path]:
    """resources/vivaldi of every installed version: "vivaldi_dir" in packs.json, else the
    per-user install in %LOCALAPPDATA%\\Vivaldi\\Application."""
    if data and data.get("vivaldi_dir"):
        return [Path(data["vivaldi_dir"])]
    app = LOCALAPPDATA / "Vivaldi" / "Application"
    out = []
    for v in app.glob("*"):
        res = v / "resources" / "vivaldi"
        if v.is_dir() and v.name[:1].isdigit() and (res / "window.html").exists():
            out.append(res)
    return out


def vivaldi_patch(html: str) -> str:
    """window.html with livery's script tag (idempotent)."""
    if VIVALDI_TAG in html:
        return html
    return html.replace("</body>", f"  {VIVALDI_TAG}\n</body>", 1) if "</body>" in html else html + VIVALDI_TAG


def vivaldi_unpatch(html: str) -> str:
    return html.replace(f"  {VIVALDI_TAG}\n", "").replace(VIVALDI_TAG, "")


def vivaldi_ensure(data: dict | None = None) -> list[str]:
    """Add the script to every Vivaldi version that lacks it (after an update). Returns the
    versions patched now — those need one Vivaldi restart."""
    patched = []
    for res in vivaldi_dirs(data):
        write_in_place(res / "livery.js", VIVALDI_JS.replace("%PORT%", str(LIVERY_PORT)))
        win = res / "window.html"
        html = win.read_text(encoding="utf-8")
        if VIVALDI_TAG not in html:
            backup = res / "window.html.livery-orig"
            if not backup.exists():
                write_in_place(backup, html)
            write_in_place(win, vivaldi_patch(html))
            patched.append(res.parent.parent.name)
    return patched


def vivaldi_apply(t: dict) -> str:
    write_in_place(VIVALDI_MODS / "livery.css", vivaldi_css(t, intensity(app="vivaldi")))
    return "live via livery.js (CSS mod for the start)"


def vivaldi_on(t: dict) -> str:
    vivaldi_apply(t)
    patched = vivaldi_ensure(load_packs())
    if not vivaldi_dirs(load_packs()):
        return "no Vivaldi install found — set \"vivaldi_dir\" in packs.json"
    return ("JS mod added to Vivaldi " + ", ".join(patched) + " — restart Vivaldi once; after that "
            "colors switch live" if patched else "JS mod already in place")


def vivaldi_off() -> str:
    for res in vivaldi_dirs(load_packs()):
        win = res / "window.html"
        write_in_place(win, vivaldi_unpatch(win.read_text(encoding="utf-8")))
        (res / "livery.js").unlink(missing_ok=True)
    (VIVALDI_MODS / "livery.css").unlink(missing_ok=True)
    return "JS mod and CSS mod removed — restart Vivaldi for its own colors"


def apply(theme: dict, data: dict) -> str:
    return vivaldi_apply(theme)


def on(theme: dict, data: dict) -> str:
    return vivaldi_on(theme)


def off(data: dict) -> str:
    return vivaldi_off()


def tick(data: dict) -> str | None:
    again = vivaldi_ensure(data)
    return f"JS mod re-added to {', '.join(again)} (restart Vivaldi once)" if again else None


def payload(theme: dict, data: dict) -> dict:
    return vivaldi_colors(theme, intensity(data, "vivaldi"))


def selftest() -> int:
    ok = fail = 0
    theme = {"bg": "#171717", "accent": "#b5f4e7", "secondary": "#7faca3", "text": "#939fa1",
             "dim": "#4b5252", "faint": "#242626"}

    def check(c, m):
        nonlocal ok, fail
        ok, fail = (ok + 1, fail) if c else (ok, fail + 1)
        if not c:
            print("  FAIL:", m)

    win = "<html>\n<body>\n</body>\n</html>\n"
    once = vivaldi_patch(win)
    check("livery.js" in once and vivaldi_patch(once) == once and vivaldi_unpatch(once) == win,
          "window.html: script tag added once, removed exactly")
    vc = vivaldi_colors(theme)
    check(to_lab(vc["colorBgDark"])[0] < to_lab(vc["colorBg"])[0] < to_lab(vc["colorBgLight"])[0],
          "derived shades ordered like Vivaldi's")
    check(vivaldi_colors(theme, 100)["colorHighlightBg"] == theme["accent"]
          and vivaldi_colors(theme, 18)["colorHighlightBg"] != theme["accent"],
          "intensity: 100 = the full accent, lower = softer")
    print(f"selftest: {ok}/{ok + fail} OK")
    return 0 if fail == 0 else 1


def status(data: dict) -> tuple[bool, str]:
    if vivaldi_dirs(data):
        return True, "Vivaldi found"
    return False, "Vivaldi not found (per-user install, or set \"vivaldi_dir\")"
