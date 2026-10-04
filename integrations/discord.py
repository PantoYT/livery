"""discord — Discord in the pack's colors through Vencord's quickCss.css.

Vencord watches quickCss.css and reloads it live. livery writes one marked block that sets
Discord's own theme-mixing variables (--custom-theme-*, the mechanism behind Nitro's colour
themes: every surface is color-mix()ed with a base color) plus the brand scale from the
accent. Your CSS outside the block is untouched; `livery apps off discord` removes the block.
Needs Vencord (vencord.dev).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from liverylib.apps import *  # noqa: F401,F403 — color math, write_in_place, merge_block, intensity, state
from liverylib.apps import load_state, save_state  # noqa: F401

# ─── Discord (Vencord) ───────────────────────────────────────────────────────

QUICKCSS = APPDATA / "Vencord" / "settings" / "quickCss.css"
# Discord's brand scale (step: saturation %, lightness %) at brand-500 = #5865f2, read from
# discord.com's CSS on 2026-09-28. livery keeps these steps and moves them onto the accent.
BRAND = {100: (77.778, 98.235), 130: (87.5, 96.863), 160: (84.615, 94.902), 200: (83.333, 92.941),
         230: (86.957, 90.98), 260: (86.207, 88.627), 300: (86.111, 85.882), 330: (85.106, 81.569),
         345: (85.185, 78.824), 360: (86.087, 77.451), 400: (86.111, 71.765), 430: (85.714, 69.804),
         460: (85.542, 67.451), 500: (85.556, 64.706), 530: (66.667, 58.824), 560: (51.44, 52.353),
         600: (46.667, 44.118), 630: (46.667, 38.235), 660: (47.059, 33.333), 700: (46.97, 25.882),
         730: (46.774, 24.314), 760: (46.903, 22.157), 800: (47.475, 19.412), 830: (47.368, 14.902),
         860: (46.939, 9.608), 900: (50.0, 3.137)}




def discord_css(t: dict, intensity: int = DEFAULT_INTENSITY) -> str:
    """intensity 0–100: how much of the accent goes into the color Discord mixes into every
    surface. Discord's own mix tops out at 50/50 with its greys, and livery palettes are near
    black, so the tint has to come from a stronger mix-in color, not a larger amount."""
    k = max(0, min(100, intensity)) / 100
    base = mix(t["bg"], t["accent"], 0.55 * k)
    text = mix(t["text"], t["accent"], 0.35 * k)
    ah, as_, al = hsl(t["accent"])
    al = max(45.0, min(al, 72.0))  # buttons need white text to stay readable
    # !important: a Nitro colour theme (.theme-dark.custom-theme-background) sets the same
    # variables with a more specific selector and paints its own gradient behind the app
    grad = f"linear-gradient(160deg, {t['bg']} 0%, {mix(t['bg'], t['faint'], 0.7)} 55%, {mix(t['bg'], t['accent'], 0.1 + 0.3 * k)} 100%)"
    lines = [MARK_START,
             ".theme-dark, .theme-darker, .theme-midnight, .theme-dark.custom-theme-background,",
             ".custom-theme-background .theme-dark, html.theme-dark {",
             # Discord mixes every surface with this color (Nitro colour themes); 0% = off
             f"  --custom-theme-base-color: {base} !important;",
             f"  --custom-theme-base-color-dark: {base} !important;",
             f"  --custom-theme-base-color-amount: {round(60 + 40 * k)}% !important;",
             f"  --custom-theme-text-color: {text} !important;",
             f"  --custom-theme-text-color-dark: {text} !important;",
             "  --custom-theme-text-color-amount: 35% !important;",
             "  --custom-theme-border-color-amount: 60% !important;",
             f"  --custom-theme-background: {grad} !important;"]
    for step, (s, l) in BRAND.items():
        sat = min(100.0, as_ * s / 85.556)
        lig = max(0.0, min(100.0, al + (l - 64.706)))
        lines.append(f"  --brand-{step}-hsl: {ah:.1f} calc(var(--saturation-factor, 1)*{sat:.1f}%) {lig:.1f}% !important;")
    lines += ["}", MARK_END]
    return "\n".join(lines)



def discord_apply(t: dict) -> str:
    if not QUICKCSS.parent.exists():
        return "no Vencord"
    import threading
    cur = QUICKCSS.read_text(encoding="utf-8") if QUICKCSS.exists() else ""
    text = merge_block(cur, discord_css(t, intensity(app="discord")))
    write_in_place(QUICKCSS, text)

    def nudge():  # Vencord's watcher may have read mid-write during fast switching
        if QUICKCSS.read_text(encoding="utf-8") == text:
            write_in_place(QUICKCSS, text)
    threading.Timer(0.3, nudge).start()
    return "quickCss (live)"


def discord_off() -> str:
    if QUICKCSS.exists():
        write_in_place(QUICKCSS, merge_block(QUICKCSS.read_text(encoding="utf-8"), None))
    return "livery block removed — Discord's default colors are back"


def apply(theme: dict, data: dict) -> str:
    return discord_apply(theme)


def off(data: dict) -> str:
    return discord_off()


def status(data: dict) -> tuple[bool, str]:
    """(ready, note) for the board: Vencord's settings folder is what livery writes into."""
    if QUICKCSS.parent.is_dir():
        return True, "Vencord found"
    return False, "needs Vencord (vencord.dev) — install.ps1 -Vencord installs it"
