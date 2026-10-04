"""firefox — Firefox in the pack's colors, live, through a small extension (integrations/firefox/).

The extension polls the listener's /palette once a second and applies the "firefox" colors
with browser.theme.update() — Firefox's dynamic theme API, so there is nothing to restart.
This plugin only turns the palette into Firefox theme colors (payload).

Installing: release Firefox only installs extensions signed by Mozilla. Until a signed .xpi
ships with livery, load integrations/firefox/manifest.json via about:debugging → "This
Firefox" → "Load Temporary Add-on" (gone after a restart), or use Firefox Developer Edition /
Nightly / ESR with xpinstall.signatures.required = false.
"""

from __future__ import annotations

from liverylib.apps import intensity, mix  # noqa: F401


def firefox_colors(t: dict, k: int = 40) -> dict:
    """Firefox theme keys (see MDN "theme" manifest key) from the six palette roles. k 0-100:
    how much accent tints the surfaces."""
    a = max(0, min(100, k)) / 100
    frame = mix(t["bg"], t["accent"], 0.10 * a)
    bar = mix(t["faint"], t["accent"], 0.12 * a)
    field = mix(t["bg"], t["accent"], 0.06 * a)
    return {
        "frame": frame, "frame_inactive": t["bg"], "tab_background_text": t["text"],
        "tab_selected": bar, "tab_text": t["accent"], "tab_line": t["accent"], "tab_loading": t["accent"],
        "toolbar": bar, "toolbar_text": t["text"], "icons": t["text"], "icons_attention": t["accent"],
        "toolbar_field": field, "toolbar_field_text": t["text"], "toolbar_field_border": t["dim"],
        "toolbar_field_focus": field, "toolbar_field_text_focus": t["text"], "toolbar_field_border_focus": t["accent"],
        "toolbar_field_highlight": t["accent"], "toolbar_field_highlight_text": t["bg"],
        "toolbar_bottom_separator": t["faint"], "toolbar_top_separator": t["faint"],
        "popup": bar, "popup_text": t["text"], "popup_border": t["dim"],
        "popup_highlight": t["accent"], "popup_highlight_text": t["bg"],
        "sidebar": t["bg"], "sidebar_text": t["text"], "sidebar_border": t["faint"],
        "sidebar_highlight": t["accent"], "sidebar_highlight_text": t["bg"],
        "button_background_hover": mix(bar, t["text"], 0.12), "button_background_active": mix(bar, t["text"], 0.2),
        "ntp_background": t["bg"], "ntp_text": t["text"],
    }


def apply(theme: dict, data: dict) -> str:
    return "live via the livery extension (integrations/firefox)"


def off(data: dict) -> str:
    return "the extension resets to Firefox's own theme within a second; remove it in about:addons if you like"


def payload(theme: dict, data: dict) -> dict:
    return firefox_colors(theme, intensity(data, "firefox"))


def status(data: dict) -> tuple[bool, str]:
    return True, "needs livery's extension loaded in Firefox (see README: Apps)"
