"""folder_icons — EXPERIMENTAL: Explorer folder icons in the pack's colors, through folder-icons.

folder-icons (https://github.com/PantoYT/folder-icons) is a separate tool. It gives project
folders VS Code icon-theme icons through desktop.ini. Its "palette" set takes Catppuccin's
css-variables icons and fills them from livery's palette: folder outlines get the pack's text
color, and each motif color moves toward the accent. `livery apps intensity N folder_icons`
sets how far, where 0 keeps Catppuccin's own colors and 100 makes every motif the accent.

livery only asks folder-icons to switch. It does not ship it, render anything or touch
desktop.ini itself. The switch runs in the background, so a pack change never waits for it.
The first switch to a pack renders its icons (seconds); later ones reuse that pack's cache
and are instant. Explorer windows that are already open may need F5.

Setup, once:
  1. install folder-icons: the installer's "folder-icons" extra (install.ps1 -FolderIcons) puts
     it in %LOCALAPPDATA%\\Programs\\folder-icons, or follow its README;
  2. `folder-icons apply D:\\Projects` once, so it knows which folders to recolor;
  3. livery apps on folder_icons
A folder-icons somewhere else is found through packs.json
    "folder_icons": {"path": "D:/tools/folder-icons", "python": "C:/Python313/python.exe"}
or FOLDER_ICONS_HOME. "python" must be an interpreter with Pillow (livery's own bundled one has
no pip); by default the py launcher, else python.

`off` switches folder-icons back to the set it used before `on`.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

from liverylib.apps import intensity, load_state, save_state
from liverylib.config import STATE

CREATE_NO_WINDOW = 0x08000000
NAME = "folder_icons"
LOG = STATE / "folder_icons.log"
_running: subprocess.Popen | None = None


def _cfg(data: dict) -> dict:
    c = data.get(NAME)
    return c if isinstance(c, dict) else {}


def tool_dir(data: dict) -> Path | None:
    """packs.json "folder_icons": {"path"}, else FOLDER_ICONS_HOME, else where the livery
    installer puts it (%LOCALAPPDATA%\\Programs\\folder-icons)."""
    local = os.environ.get("LOCALAPPDATA")
    for p in (_cfg(data).get("path"), os.environ.get("FOLDER_ICONS_HOME"),
              local and str(Path(local) / "Programs" / "folder-icons")):
        if p and (Path(p) / "folder_icons.py").is_file():
            return Path(p)
    return None


_resolved: dict[str, str] = {}


def _python(data: dict) -> str:
    """The interpreter that has Pillow: packs.json "python", else the py launcher's Python, else
    python (the same order as folder-icons.cmd, so it is the one the installer gave Pillow to).
    The launcher is resolved to its python.exe once: terminating py.exe would leave the real
    interpreter running, and an older switch would keep working after a newer one started."""
    if _cfg(data).get("python"):
        return _cfg(data)["python"]
    name = "py" if shutil.which("py") else "python"
    if name not in _resolved:
        try:
            r = subprocess.run([name, *(["-3"] if name == "py" else []), "-c", "import sys; print(sys.executable)"],
                               capture_output=True, text=True, timeout=30, creationflags=CREATE_NO_WINDOW)
            _resolved[name] = r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else name
        except (OSError, subprocess.SubprocessError):
            _resolved[name] = name
    return _resolved[name]


def _tool_state(tool: Path) -> dict:
    try:
        return json.loads((tool / "icons" / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _cmd(data: dict, tool: Path, *args: str) -> list[str]:
    py = _python(data)
    return [py, *(["-3"] if py == "py" else []), str(tool / "folder_icons.py"), "use", *args]


def status(data: dict) -> tuple[bool, str]:
    tool = tool_dir(data)
    if not tool:
        return False, ("needs folder-icons (experimental) - install.ps1 -FolderIcons installs it, "
                       'or set "folder_icons": {"path": ...} in packs.json')
    if "root" not in _tool_state(tool):
        return False, "run `folder-icons apply <your projects folder>` once first"
    return True, f"folder-icons at {tool}"


def apply(theme: dict, data: dict) -> str:
    global _running
    ok, why = status(data)
    if not ok:
        return why
    tool = tool_dir(data)
    strength = max(0, min(100, intensity(data, NAME))) / 100
    if _running and _running.poll() is None:
        _running.terminate()  # a newer pack wins; its icons are what Explorer should end up with
    STATE.mkdir(parents=True, exist_ok=True)
    with open(LOG, "w", encoding="utf-8") as log:  # the child keeps its own handle; the listener must not
        _running = subprocess.Popen(                 # collect one open file per switch for weeks
            _cmd(data, tool, "palette", "--palette", json.dumps(theme), "--strength", f"{strength:.2f}"),
            cwd=tool, stdout=log, stderr=subprocess.STDOUT, creationflags=CREATE_NO_WINDOW)
    return f"folder icons switching in the background (strength {strength:.2f}, log {LOG.name})"


def on(theme: dict, data: dict) -> str:
    ok, why = status(data)
    if not ok:
        return why
    st = load_state()
    st.setdefault(NAME, {})["previous_set"] = _tool_state(tool_dir(data)).get("set", "material")
    save_state(st)
    return apply(theme, data)


def off(data: dict) -> str:
    tool = tool_dir(data)
    if not tool:
        return "folder-icons not found, nothing to put back"
    prev = load_state().get(NAME, {}).get("previous_set", "material")
    if prev.startswith("palette-"):
        prev = "material"
    r = subprocess.run(_cmd(data, tool, prev), cwd=tool, capture_output=True, text=True,
                       timeout=300, creationflags=CREATE_NO_WINDOW)
    return f"folder icons back to {prev}" if r.returncode == 0 else (r.stdout + r.stderr).strip()
