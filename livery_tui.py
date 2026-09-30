"""livery board — the packs in the terminal (Textual). `livery` with no arguments opens it.

m opens the menu with everything the board can do (all of the CLI); the everyday keys:
enter apply · i new pack from a picture · k hotkey · p put on a screen · q quit.

Everything goes through the same functions as the CLI (livery.py), so the board and the
hotkeys can never disagree. Slow things (Wallpaper Engine, palette from an image) run in a
worker thread; their output lands in the log at the bottom.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import socket

from rich.text import Text
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import DataTable, Footer, Header, Input, Label, RichLog, Static

import livery

SWATCH_KEYS = ("bg", "faint", "dim", "text", "secondary", "accent")
FREE = "__free__"
# every pack kind (config.pack_kind); anything new still shows, just by its raw name
KIND_LABELS = {"image": "img", "video": "vid", "baked": "bak", "scene": "we", "web": "web", "screens": "scr"}
KIND_NAMES = {"image": "image", "video": "video", "baked": "baked WE scene (loop)", "scene": "Wallpaper Engine scene",
              "screens": "other screens only", "web": "web wallpaper"}


def swatch(hex_color: str, width: int = 3) -> Text:
    return Text(" " * width, style=f"on {hex_color}")


def palette_strip(theme: dict) -> Text:
    t = Text()
    for k in SWATCH_KEYS:
        t.append_text(swatch(theme[k], 2))
    return t


def port_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.2):
            return True
    except OSError:
        return False


def listener_running() -> bool | None:
    try:
        import psutil
    except ImportError:
        return None
    for p in psutil.process_iter(["cmdline"]):
        cmd = " ".join(p.info.get("cmdline") or [])
        if "livery.py" in cmd and "listen" in cmd:
            return True
    return False


def run_captured(fn, *args) -> str:
    """livery.py functions print and sys.exit on errors — turn both into text for the log."""
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            fn(*args)
    except SystemExit as e:
        if e.code not in (None, 0):
            buf.write(f"error: {e.code}\n")
    except Exception as e:  # the board must survive anything a command does
        buf.write(f"error: {type(e).__name__}: {e}\n")
    return buf.getvalue().rstrip()


class Prompt(ModalScreen[str | None]):
    """One-line question. Enter = answer, Esc = cancel."""

    BINDINGS = [Binding("escape", "cancel", "cancel")]
    DEFAULT_CSS = """
    Prompt { align: center middle; }
    #box { width: 76; height: auto; border: round $accent; padding: 1 2; background: $surface; }
    #q { margin-bottom: 1; }
    """

    def __init__(self, question: str, placeholder: str = "", value: str = "", default: str | None = None):
        super().__init__()
        self.question, self.placeholder, self.value, self.default = question, placeholder, value, default

    def compose(self) -> ComposeResult:
        with Vertical(id="box"):
            yield Label(self.question, id="q")
            yield Input(value=self.value, placeholder=self.placeholder)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.dismiss(event.value.strip() or self.default)  # empty Enter = the default, if there is one

    def action_cancel(self) -> None:
        self.dismiss(None)


class Choice(ModalScreen[str | None]):
    """Pick one option from a list. Enter = pick, Esc = cancel."""

    BINDINGS = [Binding("escape", "cancel", "cancel")]
    DEFAULT_CSS = """
    Choice { align: center middle; }
    #cbox { width: 76; height: auto; max-height: 80%; border: round $accent; padding: 1 2; background: $surface; }
    #cq { margin-bottom: 1; }
    #cbox OptionList { height: auto; max-height: 24; }
    """

    def __init__(self, question: str, options: list[tuple[str, str]]):
        super().__init__()
        self.question, self.options = question, options

    def compose(self) -> ComposeResult:
        from textual.widgets import OptionList
        from textual.widgets.option_list import Option
        with Vertical(id="cbox"):
            yield Label(self.question, id="cq")
            yield OptionList(*[Option(label, id=oid) for oid, label in self.options])

    def on_option_list_option_selected(self, event) -> None:
        self.dismiss(event.option.id)

    def action_cancel(self) -> None:
        self.dismiss(None)


# Everything the board can do: (action, key, label). The menu (m) lists them all, so nothing
# has to be remembered; the footer only shows the everyday ones.
ACTIONS = [
    ("apply", "enter", "Switch to the selected pack"),
    ("add_image", "i", "New pack from an image or a video"),
    ("add_workshop", "a", "New pack from a Wallpaper Engine wallpaper"),
    ("set_key", "k", "Give the pack a hotkey (or put it in the stash)"),
    ("place", "p", "Put something on another screen for this pack"),
    ("edit_color", "e", "Change one color of the palette"),
    ("palette", "c", "Recompute the palette (all screens / main / what's on screen)"),
    ("transition", "t", "How this pack fades in"),
    ("pack_engine", "g", "This pack's own engine (e.g. a WE scene live in WE)"),
    ("bake", "b", "Bake a WE scene into a loop / play it live again"),
    ("poster", "o", "Re-grab a WE scene's poster frame"),
    ("remove", "x", "Delete the pack for good"),
    ("engine", "E", "Wallpaper engine: Windows / Lively / Wallpaper Engine"),
    ("screens", "s", "Monitors: list them, name one"),
    ("apps", "A", "Apps in the pack's colors: Discord, Spotify, browsers…"),
    ("hotkeys", "h", "Hotkey slots: preset, add, remove, change"),
    ("auto", "S", "Schedule, shuffle, the pack at logon"),
    ("refresh", "r", "Refresh"),
    ("quit", "q", "Quit"),
]
EVERYDAY = {"apply", "menu", "set_key", "add_image", "place", "quit"}


class LiveryApp(App):
    TITLE = "livery"
    SUB_TITLE = "wallpaper + palette → apps, LEDs, every screen   ·   m = everything"
    CSS = """
    #main { height: 1fr; }
    #left { width: 2fr; }
    #right { width: 1fr; min-width: 34; border-left: tall $panel; padding: 0 1; }
    DataTable { height: auto; max-height: 50%; }
    .caption { color: $text-muted; margin-top: 1; }
    #log { height: 9; border-top: tall $panel; }
    """
    BINDINGS = [Binding("m", "menu", "menu")] + [
        Binding(key, action, label.split(":")[0].split(" (")[0][:22], show=action in EVERYDAY)
        for action, key, label in ACTIONS if key != "enter"
    ] + [Binding("enter", "apply", "apply")]

    def compose(self) -> ComposeResult:
        yield Header()
        with Horizontal(id="main"):
            with Vertical(id="left"):
                yield Label("Hotkeys", classes="caption", id="keys-caption")
                yield DataTable(id="keys", cursor_type="row", zebra_stripes=True)
                yield Label("Stash (no hotkey)", classes="caption")
                yield DataTable(id="stash", cursor_type="row", zebra_stripes=True)
            with Vertical(id="right"):
                yield Static(id="detail")
                yield Static(id="status")
        yield RichLog(id="log", markup=False, wrap=True)
        yield Footer()

    def on_mount(self) -> None:
        for tid in ("#keys", "#stash"):
            t = self.query_one(tid, DataTable)
            t.add_columns("hotkey", "pack", "type", "palette", "LED", "")
        self.refresh_all()
        self.query_one("#keys", DataTable).focus()
        self.set_interval(5, self.refresh_status)

    # ─── data ─────────────────────────────────────────────────────────────

    def packs(self) -> dict:
        return livery.load_packs()

    def current_pack(self) -> str | None:
        try:
            return json.loads(livery.CURRENT.read_text(encoding="utf-8")).get("pack")
        except (OSError, ValueError):
            return None

    def selected(self) -> str | None:
        table = self.focused if isinstance(self.focused, DataTable) else self.query_one("#keys", DataTable)
        if table.row_count == 0:
            return None
        try:
            return table.coordinate_to_cell_key(table.cursor_coordinate).row_key.value
        except Exception:
            return None

    def selected_pack(self) -> str | None:
        name = self.selected()
        return None if not name or name.startswith(FREE) else name

    def refresh_all(self) -> None:
        try:
            data = self.packs()
        except Exception as e:
            self.log_line(f"packs.json: {e}")
            return
        cur = self.current_pack()
        keys = self.query_one("#keys", DataTable)
        stash = self.query_one("#stash", DataTable)
        keys.clear()
        stash.clear()
        by_key = {livery.canonical(p["key"]): (n, p) for n, p in data["packs"].items() if p.get("key")}
        for k in livery.hotkeys(data):
            if k in by_key:
                n, p = by_key[k]
                keys.add_row(*self.row(k, n, p, cur), key=n)
            else:
                keys.add_row(k, Text("— free —", style="dim"), "", "", "", "", key=f"{FREE}{k}")
        for n, p in data["packs"].items():
            if not p.get("key"):
                stash.add_row(*self.row("", n, p, cur), key=n)
        self.show_detail()
        self.refresh_status()

    def row(self, key: str, name: str, p: dict, cur: str | None):
        import orgb
        led = "#{:02x}{:02x}{:02x}".format(*orgb.led_rgb(p.get("led") or p["theme"]["accent"]))
        src = livery.pack_source(p)
        mark = Text("● now", style="bold green") if name == cur else (
            Text("⚠ file missing", style="yellow") if src and not os.path.exists(src) else Text(""))
        kind = livery.pack_kind(p)
        return (key, Text(name, style="bold"), KIND_LABELS.get(kind, kind),
                palette_strip(p["theme"]), swatch(led), mark)

    def show_detail(self) -> None:
        name = self.selected_pack()
        box = self.query_one("#detail", Static)
        data = self.packs()
        if not name or name not in data["packs"]:
            box.update(Text("Free slot — [a] from Workshop, [i] from an image.", style="dim"))
            return
        p = data["packs"][name]
        t = Text()
        t.append(f"{name}\n", style="bold")
        kind = KIND_NAMES.get(livery.pack_kind(p), livery.pack_kind(p))
        engine = p.get("engine") or livery.engine_of(data)
        t.append(f"{p.get('key') or 'stash'} · {kind} · engine {engine}{' (own)' if p.get('engine') else ''}\n\n")
        for k in SWATCH_KEYS:
            t.append_text(swatch(p["theme"][k], 4))
            t.append(f" {k:10} {p['theme'][k]}\n")
        if p.get("led"):
            t.append_text(swatch(p["led"], 4))
            t.append(f" led        {p['led']}\n")
        from liverylib.screens import pack_screens, shown
        t.append("\n")
        own = set(p.get("screens") or {}) | ({"main"} if livery.pack_source(p) else set())
        for sname, entry in pack_screens(p, data).items():
            what = shown(entry)
            if what:
                note = "" if sname in own else "  (screen default)"
                t.append(f"{sname:9} {what[0]:9} {os.path.basename(what[1])}{note}\n", style="dim")
        t.append("[p] put something on a screen", style="dim italic")
        box.update(t)

    def refresh_status(self) -> None:
        def dot(ok):
            return ("●", "green") if ok else (("?", "yellow") if ok is None else ("○", "red"))

        t = Text("\n")
        try:
            data = self.packs()
            t.append("engine ", style="bold")
            t.append(f"{livery.engine_of(data)}   ")
            t.append("screens ", style="bold")
            t.append(", ".join(self.screen_names()) + "\n")
        except Exception:
            pass
        t.append("\nServices\n", style="bold")
        for label, ok in (("hotkey listener", listener_running()),
                          ("termwall API :9002", port_open(9002)),
                          ("images :9003", port_open(livery.LIVERY_PORT)),
                          ("OpenRGB :6742", port_open(6742))):
            ch, col = dot(ok)
            t.append(f" {ch} ", style=col)
            t.append(f"{label}\n")
        try:
            walls = livery.we_current(livery.we_exe().parent / "config.json")
            t.append("\nWallpaper Engine\n", style="bold")
            for mon, path in sorted(walls.items()):
                t.append(f" {mon}: {os.path.basename(os.path.dirname(path))}/{os.path.basename(path)}\n", style="dim")
        except Exception:
            pass
        self.query_one("#status", Static).update(t)

    def log_line(self, text: str) -> None:
        if text:
            self.query_one("#log", RichLog).write(text)

    def on_data_table_row_highlighted(self, _event) -> None:
        self.show_detail()

    def on_data_table_row_selected(self, _event) -> None:
        # DataTable keeps Enter for itself (select row), so the app's "enter" binding never
        # fires while a table has focus — the selection event is the real "apply".
        self.action_apply()

    # ─── actions ──────────────────────────────────────────────────────────

    @work(thread=True, exclusive=True)
    def run_job(self, label: str, fn, *args) -> None:
        self.call_from_thread(self.log_line, f"▶ {label}")
        out = run_captured(fn, *args)
        self.call_from_thread(self.log_line, out)
        self.call_from_thread(self.refresh_all)

    def action_apply(self) -> None:
        name = self.selected_pack()
        if name:
            self.run_job(f"apply {name}", livery.apply, name)

    def action_refresh(self) -> None:
        self.refresh_all()

    def action_set_key(self) -> None:
        name = self.selected_pack()
        if not name:
            return
        slots = ", ".join(livery.hotkeys(self.packs()))

        def done(v):
            if v:
                self.log_line(run_captured(livery.set_key, name, v))
                self.refresh_all()
        self.push_screen(Prompt(f"Hotkey for {name} ({slots}, or 'none' = stash):", "F16"), done)

    def free_key_hint(self) -> str:
        name = self.selected() or ""
        return name.removeprefix(FREE) if name.startswith(FREE) else ""

    def action_add_workshop(self) -> None:
        key = self.free_key_hint()

        def got_id(item):
            if item is not None:
                self.push_screen(Prompt("Pack name:", "city"), lambda n: n and got_name(n, item))

        def got_name(name, item):
            self.push_screen(Prompt("Hotkey (empty = stash):", "F16", key),
                             lambda k: self.run_job(f"add {name}", livery.add, name, k, item or None))

        self.push_screen(Prompt("Workshop id (empty = whatever is on the main monitor now):", "3401768495"),
                         lambda v: got_id(v or ""))

    def action_add_image(self) -> None:
        key = self.free_key_hint()

        def got_path(path):
            if path:
                path = path.strip('"')
                self.push_screen(Prompt("Pack name:", "rain"), lambda n: n and got_name(n, path))

        def got_name(name, path):
            self.push_screen(Prompt("Hotkey (empty = stash):", "F16", key),
                             lambda k: self.run_job(f"add {name}", livery.add_media, name, livery.Path(path), k))

        self.push_screen(Prompt("Path to the image or video (PNG/JPG/MP4/WEBM):", r"C:\Users\me\Downloads\wallpaper.png"), got_path)

    def action_place(self) -> None:
        name = self.need_pack()
        if not name:
            return

        def got_file(screen, f):
            if f:
                f = f.strip().strip('"')
                self.run_job(f"place {name} {screen}", livery.place, name, screen, None if f == "none" else f)

        def got_screen(screen):
            if screen:
                self.push_screen(Prompt(f"What goes on {screen} for {name}? An image, a video, an .html page, "
                                        "web:PATH (a web wallpaper) or a WE project — 'none' = the screen's default",
                                        r"C:\path\to\file.png"), lambda f: got_file(screen, f))

        self.push_screen(Choice(f"Which screen, for {name}?", [(s, s) for s in self.screen_names()]), got_screen)

    def action_edit_color(self) -> None:
        name = self.selected_pack()
        if not name:
            return

        def done(v):
            if not v or "=" not in v:
                return
            k, val = (s.strip() for s in v.split("=", 1))
            self.log_line(run_captured(livery.set_color, name, k, val))
            self.refresh_all()
        self.push_screen(Prompt("Color to change (accent/secondary/bg/text/dim/faint/led = #rrggbb):",
                                "accent=#b5f4e7"), done)

    # ─── everything else (the menu) ────────────────────────────────────────

    def action_menu(self) -> None:
        opts = [(a, f"{label}   [{key}]") for a, key, label in ACTIONS]
        self.push_screen(Choice("What do you want to do?", opts), lambda a: a and getattr(self, f"action_{a}")())

    def quick(self, fn, *args) -> None:
        """A fast command: run it now, show what it printed, redraw."""
        self.log_line(run_captured(fn, *args))
        self.refresh_all()

    def need_pack(self) -> str | None:
        name = self.selected_pack()
        if not name:
            self.log_line("pick a pack first (arrows)")
        return name

    def screen_names(self) -> list[str]:
        try:
            from liverylib.screens import displays, screen_map
            return list(screen_map(self.packs(), displays()))
        except Exception:
            return ["main"]

    def action_engine(self) -> None:
        opts = [("windows", "Windows — pictures only, nothing to install"),
                ("lively", "Lively — free: pictures, videos, web pages"),
                ("we", "Wallpaper Engine — everything, its own scenes too")]
        cur = livery.engine_of(self.packs())
        self.push_screen(Choice(f"Who shows the wallpapers? (now: {cur})", opts),
                         lambda v: v and self.quick(livery.cmd_engine, [v]))

    def action_pack_engine(self) -> None:
        name = self.need_pack()
        if not name:
            return
        opts = [("default", "the global engine"), ("we", "Wallpaper Engine (a scene plays live)"),
                ("lively", "Lively"), ("windows", "Windows (pictures only)")]
        self.push_screen(Choice(f"Engine for {name}:", opts), lambda v: v and self.quick(livery.cmd_engine, [name, v]))

    def action_palette(self) -> None:
        name = self.need_pack()
        if not name:
            return
        opts = [("all", "from every screen the pack fills (weighted by monitor size)"),
                ("main", "from the main screen only"),
                ("screen", "from what the main screen really shows now — press Win+D after picking")]
        self.push_screen(Choice(f"Recompute the palette of {name}:", opts),
                         lambda v: v and self.run_job(f"palette {name} {v}", livery.cmd_palette, name, v))

    def action_transition(self) -> None:
        name = self.need_pack()
        if not name:
            return
        opts = [(s, s) for s in livery.TRANSITIONS]

        def got_style(style):
            if style:
                self.push_screen(Prompt(f"{style}: how long, in ms (0-5000)? Enter = 350", "350", default="350"),
                                 lambda ms: ms and ms.isdigit() and self.quick(livery.set_transition, name, style, int(ms)))
        self.push_screen(Choice(f"How {name} fades in:", opts), got_style)

    def action_bake(self) -> None:
        name = self.need_pack()
        if not name:
            return
        p = self.packs()["packs"][name]
        if not p.get("wallpaper"):
            self.log_line(f"{name} has no Wallpaper Engine scene to bake")
            return
        opts = [("bake", "bake it into a loop (40 s recording — keep the screen uncovered)"),
                ("unbake", "play the live scene in WE again")]
        self.push_screen(Choice(f"{name}:", opts), lambda v: v and (
            self.run_job(f"bake {name}", livery.cmd_bake, name, 40.0) if v == "bake" else self.quick(livery.unbake, name)))

    def action_poster(self) -> None:
        name = self.need_pack()
        if name:
            self.run_job(f"poster {name} (show the desktop: Win+D)", livery.cmd_poster, name)

    def action_screens(self) -> None:
        self.log_line(run_captured(livery.cmd_screens, []))

        def got_n(n):
            if n and n.isdigit():
                self.push_screen(Prompt(f"Name for display {n}:", "side"),
                                 lambda nm: nm and self.quick(livery.cmd_screens, ["name", nm, n]))
        self.push_screen(Prompt("Monitors are listed in the log. Name one? Its number (Esc = no):", "2"), got_n)

    def action_apps(self) -> None:
        from liverylib.apps import app_names, intensity
        data = self.packs()
        on = set(data.get("apps", []))
        opts = [(f"toggle:{a}", f"{'● on ' if a in on else '○ off'}  {a}   (intensity {intensity(data, a)})")
                for a in app_names()] + [("intensity", "change how much accent the apps take…")]

        def picked(v):
            if not v:
                return
            if v.startswith("toggle:"):
                app = v.split(":", 1)[1]
                self.run_job(f"apps {app}", livery.cmd_apps, ["off" if app in on else "on", app])
            else:
                self.push_screen(Prompt("Intensity 0-100, optionally an app (e.g. '15' or '18 vivaldi'):", "15"),
                                 lambda s: s and self.quick(livery.cmd_apps, ["intensity", *s.split()]))
        self.push_screen(Choice("Apps that follow the palette (Enter toggles):", opts), picked)

    def action_hotkeys(self) -> None:
        opts = [(f"preset:{p}", f"preset: {p}") for p in livery.PRESETS] + [
            ("add", "add a slot…"), ("remove", "remove a slot…"), ("set", "change one slot…")]

        def picked(v):
            if not v:
                return
            if v.startswith("preset:"):
                self.quick(livery.cmd_hotkeys, [v.split(":", 1)[1]])
            elif v == "add":
                self.push_screen(Prompt("New slot's combo:", "ctrl+alt+8"), lambda c: c and self.quick(livery.cmd_hotkeys, ["add", c]))
            elif v == "remove":
                self.push_screen(Prompt("Slot number to remove (its pack goes to the stash):", "7"),
                                 lambda n: n and self.quick(livery.cmd_hotkeys, ["remove", n]))
            else:
                self.push_screen(Prompt("Slot number and combo, e.g. '3 ctrl+shift+f1':", "1 ctrl+alt+1"),
                                 lambda s: s and len(s.split()) == 2 and self.quick(livery.cmd_hotkeys, ["set", *s.split()]))
        self.push_screen(Choice("Hotkey slots:", opts), picked)

    def action_auto(self) -> None:
        name = self.selected_pack()
        opts = ([("at", f"switch to {name} every day at a time…")] if name else []) + [
            ("at_clear", "clear the daily schedule"), ("shuffle", "a random pack every N minutes…"),
            ("shuffle_off", "shuffle off"), ("boot_last", "at logon: the last pack"),
            ("boot_random", "at logon: a random pack")] + ([("boot_this", f"at logon: always {name}")] if name else [])

        def picked(v):
            if v == "at":
                self.push_screen(Prompt(f"Time for {name} (HH:MM):", "07:30"), lambda t: t and self.quick(livery.cmd_at, [t, name]))
            elif v == "at_clear":
                self.quick(livery.cmd_at, ["clear"])
            elif v == "shuffle":
                self.push_screen(Prompt("Every how many minutes?", "45"), lambda m: m and self.quick(livery.cmd_shuffle, [m]))
            elif v == "shuffle_off":
                self.quick(livery.cmd_shuffle, ["off"])
            elif v and v.startswith("boot_"):
                self.quick(livery.cmd_boot, [name if v == "boot_this" else v.split("_", 1)[1]])
        self.push_screen(Choice("Packs without a key press:", opts), picked)

    def action_remove(self) -> None:
        name = self.selected_pack()
        if not name:
            return

        def done(v):
            if v == name:
                self.log_line(run_captured(livery.remove, name))
                self.refresh_all()
            elif v is not None:
                self.log_line("not deleted (name didn't match)")
        self.push_screen(Prompt(f"Delete {name} FOR GOOD? Type its name to confirm "
                                f"(to stash it instead: k → none):"), done)


def main() -> None:
    LiveryApp().run()


if __name__ == "__main__":
    main()
