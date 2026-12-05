"""livery board — the packs in the terminal (Textual). `livery` with no arguments opens it.

Five tabs, switched with the number keys: 1 packs (make, switch, hotkeys, colors),
2 screens (the monitors and what each pack shows on each), 3 apps (Discord, Spotify,
browsers, lights), 4 settings, 5 console (full output and the listener's log). Each tab shows
its own keys in the footer; ctrl+p searches every action by name, ? explains it all.

Everything goes through the same functions as the CLI (livery.py), so the board and the
hotkeys can never disagree. Slow things (Wallpaper Engine, palettes, previews) run in worker
threads; their output lands in the log at the bottom and in the console tab.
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
from textual.command import Hit, Hits, Provider
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.theme import Theme
from textual.widgets import (DataTable, Footer, Input, Label, OptionList, RichLog, Static, TabbedContent,
                             TabPane)
from textual.widgets.option_list import Option

import livery
from liverylib.update import cmd_update as livery_update

SWATCH_KEYS = ("bg", "faint", "dim", "text", "secondary", "accent")
FREE = "__free__"
THUMB_W, THUMB_H = 56, 32  # pixels before the layout is known; then the card width decides
# every pack kind (config.pack_kind); anything new still shows, just by its raw name
KIND_LABELS = {"image": "img", "video": "vid", "baked": "bak", "scene": "we", "web": "web", "screens": "scr", "anim": "asc"}
KIND_NAMES = {"image": "image", "video": "video", "baked": "baked WE scene (loop)", "scene": "Wallpaper Engine scene",
              "screens": "other screens only", "web": "web wallpaper", "anim": "ASCII animation"}
TABS = ("packs", "screens", "apps", "settings", "console")


def swatch(hex_color: str, width: int = 3) -> Text:
    return Text(" " * width, style=f"on {hex_color}")


def palette_strip(theme: dict, width: int = 2) -> Text:
    t = Text()
    for k in SWATCH_KEYS:
        t.append_text(swatch(theme[k], width))
    return t


def port_open(port: int, host: str = "127.0.0.1") -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.2):
            return True
    except OSError:
        return False


def line_style(line: str) -> str:
    """Errors stand out; a traceback's inner lines stay quiet (they are for the bug report)."""
    low = line.strip().lower()
    if low.startswith(("error", "warning")) or any(w in low for w in (" error:", "error in ", "taken", "not found")):
        return "bold red"
    if line.startswith(("  ", "Traceback")) and ("File \"" in line or line.startswith("Traceback") or
                                                 line.strip().startswith(("~", "^"))):
        return "dim"
    return "bold" if line.startswith(">") else ""


def listener_state() -> str:
    """"livery" (the listener answers on its port), "other" (another program holds the port)
    or "free" (nothing there: the listener isn't running)."""
    return livery.port_owner(livery.LIVERY_PORT)


BOARD_LOG = livery.STATE / "board.log"


def _to_file(text: str) -> None:
    """Everything the board shows also goes to state/board.log — for bug reports."""
    import datetime
    try:
        BOARD_LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(BOARD_LOG, "a", encoding="utf-8") as f:
            for line in text.splitlines():
                f.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {line}\n")
    except OSError:
        pass


def run_captured(fn, *args) -> str:
    """livery.py functions print and sys.exit on errors — turn both into text for the log.
    stderr and the full traceback of anything unexpected are kept too: a bug report needs them."""
    import traceback
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            fn(*args)
    except SystemExit as e:
        if e.code not in (None, 0):
            buf.write(f"error: {e.code}\n" if not str(e.code).startswith("error") else f"{e.code}\n")
    except Exception as e:  # the board must survive anything a command does
        buf.write(f"error: {type(e).__name__}: {e}\n")
        buf.write("".join(traceback.format_exc()))
    return buf.getvalue().rstrip()


def pack_theme(name: str, t: dict) -> Theme:
    """The board in the pack's colors — the same six roles termwall and the apps get."""
    from liverylib.apps import mix
    return Theme(name=f"livery-{name}", primary=t["accent"], secondary=t["secondary"], accent=t["accent"],
                 foreground=t["text"], background=t["bg"], surface=mix(t["bg"], t["faint"], 0.6),
                 panel=t["faint"], success=t["secondary"], warning=mix(t["accent"], "#e0b050", 0.5),
                 error="#e06070", dark=True)


def layout_map(present: list[dict], names: dict[int, str], main_n: int, width: int = 64,
               max_rows: int = 9) -> Text:
    """The monitors drawn where Windows places them, each box labelled with its number,
    its livery name and its size — the same picture as Windows' display settings."""
    if not present:
        return Text("no monitors found", style="dim")
    x0 = min(d["rect"][0] for d in present)
    y0 = min(d["rect"][1] for d in present)
    x1 = max(d["rect"][2] for d in present)
    y1 = max(d["rect"][3] for d in present)
    sx = min((width - 1) / max(1, x1 - x0), (max_rows - 1) / max(1, (y1 - y0) * 0.45))
    sy = sx * 0.45  # a character cell is about twice as tall as wide
    width = round((x1 - x0) * sx) + 1
    height = max(5, round((y1 - y0) * sy) + 1)
    grid = [[" "] * width for _ in range(height)]
    styles = [[""] * width for _ in range(height)]
    for d in present:
        l = round((d["rect"][0] - x0) * sx)
        r = min(width - 1, max(l + 8, round((d["rect"][2] - x0) * sx) - 1))
        t = round((d["rect"][1] - y0) * sy)
        b = min(height - 1, max(t + 4, round((d["rect"][3] - y0) * sy) - 1))
        st = "bold" if d["n"] == main_n else "dim"
        for x in range(l, r + 1):
            for y in (t, b):
                grid[y][x], styles[y][x] = "─", st
        for y in range(t, b + 1):
            for x in (l, r):
                grid[y][x], styles[y][x] = "│", st
        for (y, x), ch in {(t, l): "┌", (t, r): "┐", (b, l): "└", (b, r): "┘"}.items():
            grid[y][x], styles[y][x] = ch, st
        label = [f"{d['n']}  {names.get(d['n'], '')}".rstrip(), f"{d['w']}x{d['h']}"]
        if d["n"] == main_n:
            label.append("packs show here")
        mid = (t + b) // 2 - len(label) // 2
        for i, line in enumerate(label):
            y = mid + i
            if t < y < b:
                line = line[:max(0, r - l - 2)]
                x = l + 1 + max(0, (r - l - 1 - len(line)) // 2)
                for j, ch in enumerate(line):
                    grid[y][x + j], styles[y][x + j] = ch, "bold" if i == 0 else st
    out = Text()
    for y in range(height):
        for x in range(width):
            out.append(grid[y][x], style=styles[y][x])
        if y < height - 1:
            out.append("\n")
    return out


# ─── dialogs ─────────────────────────────────────────────────────────────────

class Prompt(ModalScreen[str | None]):
    """One-line question. Enter = answer, Esc = cancel."""

    BINDINGS = [Binding("escape", "cancel", "cancel")]

    def __init__(self, question: str, placeholder: str = "", value: str = "", default: str | None = None,
                 title: str = "livery"):
        super().__init__()
        self.question, self.placeholder, self.value, self.default, self.box_title = (
            question, placeholder, value, default, title)

    def compose(self) -> ComposeResult:
        with Vertical(id="box", classes="modal"):
            yield Label(self.question, id="q")
            yield Input(value=self.value, placeholder=self.placeholder)

    def on_mount(self) -> None:
        self.query_one("#box").border_title = self.box_title
        self.query_one(Input).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.dismiss(event.value.strip() or self.default)  # empty Enter = the default, if there is one

    def action_cancel(self) -> None:
        self.dismiss(None)


class Choice(ModalScreen[str | None]):
    """Pick one option from a list. Enter = pick, Esc = cancel."""

    BINDINGS = [Binding("escape", "cancel", "cancel")]

    def __init__(self, question: str, options: list[tuple[str, str]], title: str = "livery"):
        super().__init__()
        self.question, self.options, self.box_title = question, options, title

    def compose(self) -> ComposeResult:
        with Vertical(id="cbox", classes="modal"):
            yield Label(self.question, id="cq")
            yield OptionList(*[Option(label, id=oid) for oid, label in self.options])

    def on_mount(self) -> None:
        self.query_one("#cbox").border_title = self.box_title
        self.query_one(OptionList).focus()

    def on_option_list_option_selected(self, event) -> None:
        self.dismiss(event.option.id)

    def action_cancel(self) -> None:
        self.dismiss(None)


class AsciiPanel(ModalScreen[None]):
    """One pack's ASCII settings. Stays open: left/right changes the highlighted one, and the
    wallpaper follows at once when that pack is on screen."""

    BINDINGS = [Binding("escape,s,q", "close", "close"),
                Binding("left,minus", "step(-1)", "less", priority=True),
                Binding("right,plus,equals_sign,space", "step(1)", "more", priority=True)]

    def __init__(self, name: str, on_screen: bool):
        super().__init__()
        self.pack_name, self.on_screen = name, on_screen
        self.notes: list[str] = []     # for the board's log, once the panel closes
        self.mine: dict | None = None  # settings that are no look: going through the looks must not lose them

    def compose(self) -> ComposeResult:
        with Vertical(id="abox", classes="modal"):
            yield OptionList(*[Option("", id=r) for r in self.rows()], id="alist")
            yield Label("", id="awhat")
            yield Label("up/down: setting   left/right or Enter: change   Esc: close", id="akeys")

    def on_mount(self) -> None:
        self.query_one("#abox").border_title = f"{self.pack_name} in ASCII"
        self.query_one(OptionList).focus()
        self.query_one(OptionList).highlighted = 0
        self.show()

    def pack(self) -> dict:
        return livery.load_packs()["packs"][self.pack_name]

    def values(self, p: dict) -> dict:
        """Every setting as the page would get it, also while ASCII is off."""
        anim = p.get("anim")
        return livery.ascii_for({**p, "ascii": {**(p.get("ascii") or {}), "on": True}}, "anim" if anim else "image", anim or "")

    def rows(self) -> list[str]:
        if self.pack().get("anim"):  # an animation has characters and contrast of its own
            return [k for k in livery.ASCII_SETTINGS if k not in ("chars", "ground", "contrast", "backdrop", "effect", "speed")] + ["default"]
        return ["on", "look", *livery.ASCII_SETTINGS, "default"]

    def row(self) -> str:
        ol = self.query_one(OptionList)
        return ol.get_option_at_index(ol.highlighted or 0).id

    def show(self, error: str = "") -> None:
        p = self.pack()
        on, look, now = livery.ascii_on(p) or bool(p.get("anim")), livery.look_of(p.get("ascii")), self.values(p)
        if look is None:
            self.mine = {k: v for k, v in p["ascii"].items() if k != "on"}
        ol = self.query_one(OptionList)
        for r in self.rows():
            if r == "default":
                ol.replace_option_prompt(r, "every setting back to its default")
                continue
            value = ("on" if on else "off") if r == "on" else (look or "your own") if r == "look" else now[r]
            t = Text(f"{'ASCII' if r == 'on' else r:12}")
            t.append(f"< {value:g} >" if isinstance(value, float) else f"< {value} >", style="bold" if on or r == "on" else "dim")
            ol.replace_option_prompt(r, t)
        row = self.row()
        what = ("the pack's picture or video drawn in characters; off keeps the settings" if row == "on" else
                (livery.LOOKS[look][1] if look else "your own settings; they come round again after the ready-made looks") if row == "look" else
                "Enter: forget the changes" if row == "default" else livery.ASCII_SETTINGS[row][2])
        self.query_one("#awhat", Label).update(error or what + (
            "" if self.on_screen else "\n(this pack is not on screen now: switch to it to see the changes)"))

    def on_option_list_option_highlighted(self, _event) -> None:
        self.show()

    def on_option_list_option_selected(self, _event) -> None:
        if self.row() == "default":
            self.run_ascii("default")
        else:
            self.action_step(1)

    def action_step(self, by: int) -> None:
        row, p = self.row(), self.pack()
        if row == "on":
            self.run_ascii("off" if livery.ascii_on(p) else "on")
        elif row == "look":
            names = [*livery.LOOKS, *(["mine"] if self.mine is not None else [])]
            new = names[(names.index(livery.look_of(p.get("ascii")) or "mine") + by) % len(names)]
            self.run_ascii(*(["look=full", *(f"{k}={v}" for k, v in self.mine.items())] if new == "mine" else [f"look={new}"]))
        elif row != "default":
            now = self.values(p)[row]
            new = livery.ascii_step(row, now, by)
            if new != now:
                self.run_ascii(f"{row}={new}")

    def run_ascii(self, *args: str) -> None:
        out = run_captured(livery.cmd_ascii, [self.pack_name, *args])
        self.notes.append(out)
        self.show(out if out.startswith("error") else "")

    def action_close(self) -> None:
        self.dismiss(None)


HELP = """HOW LIVERY WORKS

A pack is one wallpaper plus six colors taken from it. Switching a pack changes the
wallpaper and recolors whatever follows the palette: Discord, Spotify, browsers, RGB, termwall.

TABS (number keys)
  1 packs     make packs (i picture, a Wallpaper Engine), switch (Enter), hotkeys (k)
  2 screens   your monitors as Windows places them. Left: a pack; right: what it shows on each
              monitor. Enter sets it, d sets what a monitor shows when a pack says nothing
  3 apps      Discord, Spotify, browsers and lights: Enter turns one on or off
  4 settings  engine, sound, hotkey slots, transitions, logon, port. Enter changes a row
  5 console   everything that happened: full errors and the listener's log

Each tab lists its keys at the bottom. ctrl+p searches every action by name.

THE LISTENER
Hotkeys, and picture or video wallpapers, need the listener: a small hidden program that
starts at logon. The packs tab says whether it runs. If not: press L.

WHEN SOMETHING GOES WRONG
Open the console (5). The same text is in state/board.log and state/listen.log in your
livery folder; send those with a bug report.

  L  start / restart the listener     M  wallpaper sound on/off     q  quit
"""


class HelpScreen(ModalScreen[None]):
    BINDINGS = [Binding("escape", "close", "close"), Binding("question_mark", "close", show=False)]

    def compose(self) -> ComposeResult:
        with Vertical(id="helpbox", classes="modal"):
            yield Static(Text(HELP))

    def on_mount(self) -> None:
        self.query_one("#helpbox").border_title = "help  ·  Esc closes"

    def action_close(self) -> None:
        self.dismiss(None)


# ─── tabs ────────────────────────────────────────────────────────────────────

class PacksPane(Vertical):
    BINDINGS = [
        Binding("enter", "app.apply", "switch"),
        Binding("i", "app.add_image", "new: picture"),
        Binding("a", "app.add_workshop", "new: WE"),
        Binding("k", "app.set_key", "hotkey"),
        Binding("p", "app.place", "screens"),
        Binding("e", "app.edit_color", "color"),
        Binding("c", "app.palette", "palette"),
        Binding("t", "app.transition", "transition", show=False),
        Binding("g", "app.pack_engine", "engine", show=False),
        Binding("b", "app.bake", "bake", show=False),
        Binding("o", "app.poster", "poster", show=False),
        Binding("s", "app.ascii", "ASCII"),
        Binding("n", "app.add_anim", "new: animation", show=False),
        Binding("w", "app.termwall_look", "termwall"),
        Binding("x", "app.remove", "delete"),
    ]

    def compose(self) -> ComposeResult:
        with Horizontal(id="main"):
            with Vertical(id="left"):
                with Vertical(id="slots", classes="panel"):
                    yield DataTable(id="keys", cursor_type="row", show_header=True)
                with Vertical(id="stashp", classes="panel"):
                    yield DataTable(id="stash", cursor_type="row", show_header=False)
                yield Static(id="state", classes="panel")
            with Vertical(id="right"):
                with Vertical(id="card", classes="panel"):
                    yield Static(id="thumb")
                    yield Static(id="cardbody")


class ScreensPane(Vertical):
    BINDINGS = [
        Binding("enter", "app.screen_set", "set for this pack"),
        Binding("x", "app.screen_clear", "back to default"),
        Binding("d", "app.screen_default", "monitor default"),
        Binding("n", "app.screen_name", "name"),
        Binding("m", "app.screen_main", "make main"),
        Binding("f", "app.screen_forget", "forget name", show=False),
        Binding("i", "app.screen_identify", "identify"),
    ]

    def compose(self) -> ComposeResult:
        yield Static(id="scrmap", classes="panel")
        with Horizontal(id="scrrow"):
            with Vertical(id="scrpackp", classes="panel"):
                yield OptionList(id="scrpacks")
            with Vertical(id="scrtablep", classes="panel"):
                yield DataTable(id="scrtable", cursor_type="row")
                yield Static(id="scrnote")


class AppsPane(Vertical):
    BINDINGS = [
        Binding("enter", "app.app_toggle", "on / off"),
        Binding("plus,equals_sign", "app.app_more", "more color"),
        Binding("minus", "app.app_less", "less color"),
        Binding("w", "app.led_wled", "WLED address"),
        Binding("r", "app.led_role", "light's color"),
    ]

    def compose(self) -> ComposeResult:
        with Vertical(id="appsp", classes="panel"):
            yield DataTable(id="apptable", cursor_type="row")
        with Vertical(id="ledsp", classes="panel"):
            yield DataTable(id="ledtable", cursor_type="row")
        yield Static(id="appnote")


class SettingsPane(Vertical):
    BINDINGS = [Binding("enter", "app.setting_edit", "change")]

    def compose(self) -> ComposeResult:
        with Vertical(id="setp", classes="panel"):
            yield DataTable(id="settable", cursor_type="row")
        yield Static(id="setnote")


class ConsolePane(Vertical):
    BINDINGS = [Binding("c", "app.console_where", "where the logs are")]

    def compose(self) -> ComposeResult:
        with Vertical(id="conbp", classes="panel"):
            yield RichLog(id="conboard", markup=False, wrap=True)
        with Vertical(id="conlp", classes="panel"):
            yield RichLog(id="conlisten", markup=False, wrap=True)


# Everything the board can do, for the search (ctrl+p): (action, label).
ACTIONS = [
    ("apply", "Switch to the selected pack"),
    ("add_image", "New pack from a picture or video"),
    ("add_workshop", "New pack from a Wallpaper Engine wallpaper"),
    ("add_anim", "New pack from an ASCII animation (tree, rain, spin)"),
    ("ascii", "ASCII: this pack's picture drawn in characters, and how"),
    ("set_key", "Give the pack a hotkey (or put it in the stash)"),
    ("place", "What the pack shows on each monitor"),
    ("edit_color", "Change one color of the palette"),
    ("palette", "Recompute the palette (all screens / main / what's on screen)"),
    ("transition", "How this pack fades in"),
    ("pack_engine", "This pack's own engine (e.g. a WE scene live in WE)"),
    ("bake", "Bake a WE scene into a loop / play it live again"),
    ("poster", "Re-grab a WE scene's poster frame"),
    ("remove", "Delete the pack for good"),
    ("termwall_look", "termwall's look for this pack: layout, bars, logo and its colors, visualizer"),
    ("screen_default", "What a monitor shows when a pack says nothing (e.g. termwall)"),
    ("screen_name", "Name a monitor"),
    ("screen_main", "Which monitor shows the packs"),
    ("screen_identify", "Show each monitor's number on it"),
    ("engine", "Wallpaper engine: Windows / Lively / Wallpaper Engine"),
    ("hotkeys", "Hotkey slots: preset, add, remove, change"),
    ("auto", "Schedule, shuffle, the pack at logon"),
    ("mute", "Wallpaper sound on / off"),
    ("listener", "Start or restart the listener (hotkeys, picture switching)"),
    ("help", "Help: how livery works"),
    ("tab('packs')", "Tab: packs"), ("tab('screens')", "Tab: screens"), ("tab('apps')", "Tab: apps"),
    ("tab('settings')", "Tab: settings"), ("tab('console')", "Tab: console"),
    ("quit", "Quit"),
]


class LiveryCommands(Provider):
    """The command palette: every action, found by typing any part of its description."""

    async def discover(self) -> Hits:
        for action, label in ACTIONS:
            yield Hit(1, Text(label), self._runner(action))

    async def search(self, query: str) -> Hits:
        matcher = self.matcher(query)
        for action, label in ACTIONS:
            score = matcher.match(f"{label} {action.replace('_', ' ')}")
            if score > 0:
                yield Hit(score, matcher.highlight(label), self._runner(action))

    def _runner(self, action: str):
        return lambda: self.app.run_action(action)


class LiveryApp(App):
    TITLE = "livery"
    COMMANDS = {LiveryCommands}
    COMMAND_PALETTE_BINDING = "ctrl+p"
    CSS = """
    Screen { layout: vertical; }
    #top { height: 2; padding: 1 2 0 2; background: $panel; color: $foreground; }
    TabbedContent { height: 1fr; }
    TabbedContent ContentSwitcher { height: 1fr; }
    TabPane { padding: 0 1; height: 1fr; }
    Tabs { background: $panel; }
    PacksPane, ScreensPane, AppsPane, SettingsPane, ConsolePane { height: 1fr; }
    #main { height: 1fr; padding: 1 0 0 0; }
    #left { width: 1fr; min-width: 44; margin: 0 1 0 0; }
    #right { width: 46%; min-width: 50; }
    .panel { border: round $foreground 30%; background: $surface; padding: 0 1; }
    .panel:focus-within { border: round $accent; }
    .panel { border-title-color: $foreground 70%; border-title-style: bold; }
    .panel:focus-within { border-title-color: $accent; }
    #slots { height: auto; max-height: 60%; }
    #stashp { height: 1fr; min-height: 5; margin: 1 0 0 0; }
    DataTable { height: auto; background: $surface; }
    DataTable > .datatable--cursor { background: $accent 30%; color: $foreground; text-style: bold; }
    DataTable > .datatable--header { background: $surface; color: $foreground 60%; text-style: none; }
    #card { height: auto; }
    #thumb { height: auto; min-height: 8; content-align: center middle; color: $foreground 50%; }
    #cardbody { padding: 1 0 0 0; }
    #state { height: auto; margin: 1 0 0 0; }
    #scrmap { height: auto; margin: 1 0 0 0; padding: 1 2; content-align: center middle; }
    #scrrow { height: 1fr; margin: 1 0 0 0; }
    #scrpackp { width: 30; margin: 0 1 0 0; }
    #scrpacks { height: 1fr; background: $surface; border: none; }
    #scrtablep { width: 1fr; }
    #scrnote, #appnote, #setnote { height: auto; color: $foreground 60%; padding: 1 1 0 1; }
    #appsp { height: auto; margin: 1 0 0 0; }
    #ledsp { height: auto; margin: 1 0 0 0; }
    #setp { height: auto; margin: 1 0 0 0; }
    #conbp { height: 2fr; margin: 1 0 0 0; }
    #conlp { height: 1fr; margin: 1 0 0 0; }
    #conboard, #conlisten { background: $surface; }
    #log { height: 7; margin: 0 1 0 1; border: round $foreground 20%; background: $surface; }
    .modal { width: 84; height: auto; max-height: 80%; border: round $accent; background: $panel; padding: 1 2; }
    .modal { border-title-color: $accent; border-title-style: bold; }
    Prompt, Choice, AsciiPanel { align: center middle; }
    #q, #cq { margin-bottom: 1; }
    #alist { margin-bottom: 1; }
    #awhat { width: 100%; height: 3; }
    #akeys { color: $secondary; }
    .modal OptionList { height: auto; max-height: 24; background: $panel; border: none; }
    .footer-key--key { color: $accent; text-style: bold; }
    CommandPalette SearchIcon { display: none; }  /* no emoji anywhere */
    HelpScreen { align: center middle; }
    #helpbox { width: 104; max-width: 100%; }
    """
    BINDINGS = [
        Binding("1", "tab('packs')", "packs", show=False),
        Binding("2", "tab('screens')", "screens", show=False),
        Binding("3", "tab('apps')", "apps", show=False),
        Binding("4", "tab('settings')", "settings", show=False),
        Binding("5,l", "tab('console')", "console", show=False),
        Binding("question_mark", "help", "help"),
        Binding("L", "listener", "listener", show=False),
        Binding("M", "mute", "sound", show=False),
        Binding("r", "refresh", "refresh", show=False),
        Binding("q", "quit", "quit"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.history: list[str] = []
        self._listener = "free"
        self._pack_sel: str | None = None  # the pack picked on the packs tab (also the screens tab's)
        self._listen_pos = 0

    def compose(self) -> ComposeResult:
        yield Static(id="top")
        with TabbedContent(id="tabs", initial="packs"):
            with TabPane("1 packs", id="packs"):
                yield PacksPane()
            with TabPane("2 screens", id="screens"):
                yield ScreensPane()
            with TabPane("3 apps", id="apps"):
                yield AppsPane()
            with TabPane("4 settings", id="settings"):
                yield SettingsPane()
            with TabPane("5 console", id="console"):
                yield ConsolePane()
        yield RichLog(id="log", markup=False, wrap=True)
        yield Footer()

    def on_mount(self) -> None:
        titles = {"#slots": "packs", "#stashp": "stash — no hotkey", "#card": "pack", "#state": "livery",
                  "#log": "log", "#scrmap": "monitors, as Windows places them", "#scrpackp": "pack",
                  "#scrtablep": "what this pack shows", "#appsp": "apps in the pack's colors",
                  "#ledsp": "lights", "#setp": "settings", "#conbp": "board — everything it did",
                  "#conlp": "listener — state/listen.log"}
        for sel, title in titles.items():
            self.query_one(sel).border_title = title
        for tid in ("#keys", "#stash"):
            self.query_one(tid, DataTable).add_columns("key", "pack", "kind", "palette", "")
        self.query_one("#scrtable", DataTable).add_columns("screen", "monitor", "size", "where", "this pack shows",
                                                           "")
        self.query_one("#apptable", DataTable).add_columns("app", "", "color", "status")
        self.query_one("#ledtable", DataTable).add_columns("light", "", "shows", "")
        self.query_one("#settable", DataTable).add_columns("setting", "now", "")
        self._themed = None
        self._thumb_for = None
        self.refresh_all()
        self.query_one("#keys", DataTable).focus()
        self.set_interval(1.0, self.follow_current)
        self.set_interval(5.0, self.refresh_status)
        self.set_interval(1.0, self.tail_listener)
        self.tail_listener(first=True)
        try:
            n = len(self.packs()["packs"])
        except Exception:
            n = -1
        if n == 0:
            self.log_line("No packs yet. Press i to make one from a picture, a for a Wallpaper Engine "
                          "wallpaper. ? explains everything.")
        else:
            self.log_line("tabs: 1 packs · 2 screens · 3 apps · 4 settings · 5 console   ? help · ctrl+p search")
        if self._listener == "free":
            self.log_line("error: the listener is not running — hotkeys are off and pictures won't change. Press L.")
        elif self._listener == "other":
            self.log_line(f"error: port {livery.LIVERY_PORT} answers, but not as a livery listener (another "
                          f"program, or an older livery). Press L to fix it.")

    # ─── data ─────────────────────────────────────────────────────────────

    def packs(self) -> dict:
        return livery.load_packs()

    def current_pack(self) -> str | None:
        try:
            return json.loads(livery.CURRENT.read_text(encoding="utf-8")).get("pack")
        except (OSError, ValueError):
            return None

    def selected(self) -> str | None:
        """The row picked on the packs tab (a pack name, or FREE+slot for an empty slot)."""
        focused = self.focused
        table = focused if isinstance(focused, DataTable) and focused.id in ("keys", "stash") else None
        if table is None:
            return self._pack_sel
        if table.row_count == 0:
            return None
        try:
            return table.coordinate_to_cell_key(table.cursor_coordinate).row_key.value
        except Exception:
            return None

    def selected_pack(self) -> str | None:
        name = self.selected()
        return None if not name or name.startswith(FREE) else name

    def active_tab(self) -> str:
        return self.query_one("#tabs", TabbedContent).active

    def follow_current(self) -> None:
        """Hotkeys switch packs behind the board's back: follow them (theme, marks)."""
        cur = self.current_pack()
        if cur != self._themed:
            self.refresh_all()

    def apply_theme(self, cur: str | None, data: dict) -> None:
        if not cur or cur not in data["packs"] or cur == self._themed:
            return
        th = pack_theme(cur, data["packs"][cur]["theme"])
        self.register_theme(th)
        self.theme = th.name
        self._themed = cur

    def refresh_all(self) -> None:
        try:
            data = self.packs()
        except Exception as e:
            self.log_line(f"error: packs.json: {e}")
            return
        cur = self.current_pack()
        self.apply_theme(cur, data)
        keys = self.query_one("#keys", DataTable)
        stash = self.query_one("#stash", DataTable)
        keep = {t: t.cursor_row for t in (keys, stash)}
        keys.clear()
        stash.clear()
        by_key = {livery.canonical(p["key"]): (n, p) for n, p in data["packs"].items() if p.get("key")}
        for k in livery.hotkeys(data):
            if k in by_key:
                n, p = by_key[k]
                keys.add_row(*self.row(k, n, p, cur), key=n)
            else:
                keys.add_row(Text(k, style="dim"), Text("free", style="dim italic"), "", "", "", key=f"{FREE}{k}")
        stashed = [(n, p) for n, p in data["packs"].items() if not p.get("key")]
        for n, p in stashed:
            stash.add_row(*self.row("", n, p, cur), key=n)
        for t, row in keep.items():
            if t.row_count:
                t.move_cursor(row=min(row, t.row_count - 1))
        self.query_one("#stashp").border_title = f"stash — no hotkey ({len(stashed)})"
        top = Text()
        top.append(" livery ", style="bold reverse")
        top.append("   now ", style="dim")
        top.append(cur or "—", style="bold")
        top.append("   engine ", style="dim")
        top.append(livery.engine_of(data))
        top.append("   sound ", style="dim")
        top.append("off" if data.get("mute") else "on")
        top.append("   ·   1-5 tabs   ? help   ctrl+p search", style="dim italic")
        self.query_one("#top", Static).update(top)
        if self._pack_sel is None or self._pack_sel not in data["packs"]:
            self._pack_sel = self.selected() if self.focused in (keys, stash) else (cur or next(iter(data["packs"]), None))
        self.show_detail()
        self.refresh_status()
        tab = self.active_tab()
        if tab == "screens":
            self.refresh_screens()
        elif tab == "apps":
            self.refresh_apps()
        elif tab == "settings":
            self.refresh_settings()

    def row(self, key: str, name: str, p: dict, cur: str | None):
        mark = Text("● now", style="bold") if name == cur else (
            Text("file missing", style="italic") if livery.source_missing(p) else Text(""))
        kind = livery.pack_kind(p)
        return (Text(key, style="bold"), Text(name, style="bold" if name == cur else ""),
                Text(KIND_LABELS.get(kind, kind), style="dim"), palette_strip(p["theme"]), mark)

    def show_detail(self) -> None:
        name = self.selected_pack()
        body = self.query_one("#cardbody", Static)
        data = self.packs()
        card = self.query_one("#card")
        if not name or name not in data["packs"]:
            card.border_title = "free slot"
            self.query_one("#thumb", Static).update(Text("\n\n\n\n\n[i] a picture  ·  [a] a Wallpaper Engine wallpaper",
                                                         justify="center"))
            self._thumb_for = None
            body.update("")
            return
        p = data["packs"][name]
        card.border_title = name
        t = Text()
        kind = KIND_NAMES.get(livery.pack_kind(p), livery.pack_kind(p))
        engine = p.get("engine") or livery.engine_of(data)
        t.append(f"{p.get('key') or 'stash'}", style="bold")
        t.append(f"  ·  {kind}  ·  engine {engine}{' (own)' if p.get('engine') else ''}\n\n", style="dim")
        for k in SWATCH_KEYS:
            t.append_text(swatch(p["theme"][k], 7))
            t.append(" ")
        t.append("\n")
        for k in SWATCH_KEYS:
            t.append(f"{k[:7]:8}", style="dim")
        t.append("\n")
        from liverylib.screens import pack_screens, shown
        own = set(p.get("screens") or {}) | ({"main"} if livery.pack_source(p) else set())
        lines = []
        for sname, entry in pack_screens(p, data).items():
            what = shown(entry)
            if what:
                lines.append((sname, what, sname not in own))
        if lines:
            t.append("\n")
            for sname, (kind_, path), default in lines:
                t.append(f"{sname:8}", style="bold")
                t.append(f" {kind_:9} {os.path.basename(path)}")
                t.append("  (screen default)\n" if default else "\n", style="dim italic")
            t.append("p: change what it shows on each monitor", style="dim italic")
        if look := livery.ascii_text(p):
            t.append("\nascii   ", style="bold")
            t.append(look)
            t.append("  (s)", style="dim italic")
        body.update(t)
        w, h = self.thumb_size()
        if self._thumb_for != (name, w):
            self._thumb_for = (name, w)
            self.query_one("#thumb", Static).update(Text("\n" * (h // 4) + "loading the preview...", justify="center"))
            self.load_thumb((name, w), p, w, h)

    def thumb_size(self) -> tuple[int, int]:
        """(columns, rows) of the preview: the card's width, at 16:9 — a character cell is about
        twice as tall as wide, so rows = columns * 9/32."""
        w = self.query_one("#card").content_region.width
        if w < 20:
            return THUMB_W, THUMB_H // 2
        w = min(w, 120)
        return w, max(1, round(w * 9 / 32))

    def on_resize(self, _event) -> None:
        self.call_after_refresh(self.show_detail)

    @work(thread=True, exclusive=True, group="thumb")
    def load_thumb(self, name, pack: dict, w: int, h: int) -> None:
        from liverylib import thumbs
        try:
            px = thumbs.pixels(pack, w * 2, h * 2, aspect=16 / 9)  # 2x2 pixels per character
        except Exception:
            px = None
        art = thumbs.quadrants(px, w * 2, h * 2) if px else Text(
            "\n\n\n\n\n\n\n" + (livery.ANIMATIONS.get(pack.get("anim")) or "no preview for this kind of wallpaper"), justify="center")
        self.call_from_thread(self._show_thumb, name, art)

    def _show_thumb(self, name: str, art) -> None:
        if self._thumb_for == name:
            self.query_one("#thumb", Static).update(art)

    def refresh_status(self) -> None:
        def dot(t: Text, ok, label: str, note: str = "") -> None:
            t.append(" ● " if ok else " ○ ", style="bold" if ok else "bold red")
            t.append(label, style="" if ok else "bold")
            t.append(f"  {note}\n" if note else "\n", style="dim" if ok else "")

        try:
            data = self.packs()
        except Exception:
            return
        t = Text()
        state = listener_state()
        self._listener = state
        dot(t, state == "livery", "listener", {
            "livery": f":{livery.LIVERY_PORT}",
            "free": "NOT RUNNING: hotkeys off, pictures won't change. Press L",
            "other": f"port {livery.LIVERY_PORT} is used by another program. Press L"}[state])
        leds = data.get("leds", [])
        if "openrgb" in leds:
            dot(t, port_open(6742), "OpenRGB", ":6742" if port_open(6742) else "not answering: start its SDK server")
        if "wled" in leds and (data.get("wled") or {}).get("host"):
            dot(t, port_open(80, data["wled"]["host"]), "WLED", data["wled"]["host"])
        try:
            tw = livery.termwall_dir()
            if livery.has_termwall(tw):
                dot(t, port_open(9002), "termwall", ":9002" if port_open(9002) else "its API is not running")
        except Exception:
            pass
        apps = data.get("apps", [])
        t.append("\n apps   ", style="dim")
        t.append((", ".join(apps) or "none") + "   (tab 3)\n")
        self.query_one("#state", Static).update(t)

    # ─── screens tab ──────────────────────────────────────────────────────

    def scr_pack(self) -> str | None:
        ol = self.query_one("#scrpacks", OptionList)
        if ol.highlighted is None or ol.option_count == 0:
            return None
        return ol.get_option_at_index(ol.highlighted).id

    def scr_screen(self) -> str | None:
        t = self.query_one("#scrtable", DataTable)
        if t.row_count == 0:
            return None
        try:
            return t.coordinate_to_cell_key(t.cursor_coordinate).row_key.value
        except Exception:
            return None

    def refresh_screens(self) -> None:
        from liverylib.screens import displays, main_display, pack_screens, positions, screen_map, shown
        data = self.packs()
        present = displays()
        smap = screen_map(data, present)
        by_n = {s["n"]: name for name, s in smap.items()}
        main_n = main_display(data)
        named = {n: (name if not name.startswith("display") else "") for n, name in by_n.items()}
        self.query_one("#scrmap", Static).update(layout_map(present, named, main_n,
                                                            width=min(90, max(40, self.size.width - 12))))
        ol = self.query_one("#scrpacks", OptionList)
        want = self.scr_pack() or self._pack_sel or self.current_pack()
        names = list(data["packs"])
        ol.clear_options()
        cur = self.current_pack()
        ol.add_options([Option(Text(f"{n}{'  ● now' if n == cur else ''}"), id=n) for n in names])
        if names:
            ol.highlighted = names.index(want) if want in names else 0
        self.fill_screen_table(data, present, smap)

    def fill_screen_table(self, data=None, present=None, smap=None) -> None:
        from liverylib.screens import displays, pack_screens, positions, screen_map, shown
        data = data or self.packs()
        present = present if present is not None else displays()
        smap = smap or screen_map(data, present)
        pos = positions(present)
        dims = {d["n"]: d for d in present}
        table = self.query_one("#scrtable", DataTable)
        keep = table.cursor_row
        table.clear()
        name = self.scr_pack()
        p = data["packs"].get(name) if name else None
        entries = pack_screens(p, data) if p else {}
        own = set((p or {}).get("screens") or {}) | ({"main"} if p and livery.pack_source(p) else set())
        for sname, s in smap.items():
            d = dims.get(s["n"])
            what = shown(entries.get(sname, {})) if p else None
            if what:
                show = Text(f"{what[0]}  {os.path.basename(what[1])}")
                src = Text("pack's own" if sname in own else "monitor default", style="dim italic")
            else:
                show, src = Text("nothing — left as it is", style="dim"), Text("")
            table.add_row(Text(sname, style="bold" if sname == "main" else ""), str(s["n"]),
                          f"{d['w']}x{d['h']}" if d else "not connected", pos.get(s["n"], "") if d else "",
                          show, src, key=sname)
        if table.row_count:
            table.move_cursor(row=min(keep, table.row_count - 1))
        self.query_one("#scrtablep").border_title = f"what {name} shows" if name else "what the pack shows"
        self.query_one("#scrnote", Static).update(Text(
            "Enter: set what this pack shows on the monitor   x: back to the monitor's default\n"
            "d: the monitor's default (shown by every pack that says nothing, e.g. termwall)\n"
            "Tab moves between the pack list and the monitors. A change shows on the next switch."))

    def on_option_list_option_highlighted(self, event) -> None:
        if event.option_list.id == "scrpacks":
            self.fill_screen_table()

    def ask_content(self, question: str, then, default_label: str | None = None) -> None:
        """What goes on a monitor: a guided choice, then the one thing it needs. then(spec)
        gets a string for resolve_content, or None for "the default" / "nothing"."""
        opts = [("file", "a picture or a video file"),
                ("workshop", "a Wallpaper Engine wallpaper (Workshop id or Steam link)"),
                ("html", "a web page (.html file)"),
                ("anim", "an ASCII animation: " + ", ".join(livery.ANIMATIONS))]
        try:
            if (livery.termwall_dir() / "index.html").exists():
                opts.append(("termwall", "termwall: live system stats in the pack's colors"))
        except Exception:
            pass
        if default_label:
            opts.append(("none", default_label))

        def picked(v):
            if v is None:
                return
            if v == "termwall":
                then("termwall")
            elif v == "none":
                then(None)
            elif v == "anim":
                self.push_screen(Choice("Which animation?", list(livery.ANIMATIONS.items())), lambda a: a and then(f"anim:{a}"))
            elif v == "file":
                self.push_screen(Prompt("Path to the picture or video (Explorer: right-click, Copy as path):",
                                        r"C:\Users\me\Pictures\wall.png"), lambda s: s and checked_file(s))
            elif v == "workshop":
                self.push_screen(Prompt("Workshop id (the number in the wallpaper's Steam link) or the link:",
                                        "3401768495"), lambda s: s and checked_workshop(s))
            else:
                self.push_screen(Prompt("Path to the .html file:", r"C:\path\to\index.html"),
                                 lambda s: s and checked_html(s))

        def checked_file(s):
            f = livery.Path(s.strip().strip('"').strip("'"))
            if not f.is_file():
                self.log_line(f"error: no such file: {f}")
            elif f.suffix.lower() not in livery.IMAGE_EXTS + livery.VIDEO_EXTS:
                self.log_line(f"error: {f.name} is not a picture or video ({', '.join(livery.IMAGE_EXTS + livery.VIDEO_EXTS)})")
            elif f.suffix.lower() in livery.VIDEO_EXTS and not livery.ffmpeg_ok() and f.suffix.lower() != ".webm":
                self.log_line("error: this video needs converting and that needs ffmpeg — run install.ps1 -Ffmpeg")
            else:
                then(str(f))

        def checked_workshop(s):
            s = s.strip()
            if "id=" in s:
                s = s.split("id=", 1)[1].split("&", 1)[0]
            if not s.isdigit() and not livery.Path(s).is_dir():
                self.log_line(f"error: {s!r} is not a Workshop id (the number in the wallpaper's Steam link)")
            else:
                then(s)

        def checked_html(s):
            f = livery.Path(s.strip().strip('"').strip("'"))
            if not f.is_file() or f.suffix.lower() not in (".html", ".htm"):
                self.log_line(f"error: not an .html file: {f}")
            else:
                then(str(f))

        self.push_screen(Choice(question, opts), picked)

    def action_screen_set(self) -> None:
        name, screen = self.scr_pack(), self.scr_screen()
        if not name or not screen:
            self.log_line("pick a pack on the left and a monitor on the right")
            return
        self.ask_content(f"What should {name} show on {screen}?",
                         lambda spec: self.run_job(f"{name} on {screen}", livery.place, name, screen, spec),
                         None if screen == "main" else "the monitor's default (or nothing, without one)")

    def action_screen_clear(self) -> None:
        name, screen = self.scr_pack(), self.scr_screen()
        if name and screen and screen != "main":
            self.run_job(f"{name} on {screen}: default", livery.place, name, screen, None)
        elif screen == "main":
            self.log_line("the main monitor always shows the pack's own wallpaper — Enter gives it another one")

    def action_screen_default(self) -> None:
        screen = self.scr_screen()
        if not screen:
            return
        if screen == "main":
            self.log_line("the main monitor shows each pack's own wallpaper — defaults are for the other monitors")
            return
        self.ask_content(f"What should {screen} show whenever a pack says nothing?",
                         lambda spec: self.run_job(f"default for {screen}", livery.screen_default, screen, spec),
                         "nothing (leave it as it is)")

    def action_screen_name(self) -> None:
        screen = self.scr_screen()
        if not screen:
            return
        from liverylib.screens import displays, screen_map
        n = screen_map(self.packs(), displays())[screen]["n"]
        if screen == "main":
            self.log_line("the main monitor keeps the name main")
            return

        def got(nm):
            if not nm:
                return
            nm = nm.strip()
            if nm == "main" or not nm.replace("-", "").replace("_", "").isalnum():
                self.log_line("error: a monitor name uses letters, digits, - and _ (and isn't 'main')")
                return
            self.quick(livery.cmd_screens, ["name", nm, str(n)])
        self.push_screen(Prompt(f"Name for monitor {n} (e.g. side, left, top):", "side"), got)

    def action_screen_main(self) -> None:
        screen = self.scr_screen()
        if not screen:
            return
        from liverylib.screens import displays, screen_map
        n = screen_map(self.packs(), displays())[screen]["n"]
        if screen == "main":
            self.log_line(f"monitor {n} already shows the packs")
            return

        def ok(v):
            if v != "yes":
                return
            if not screen.startswith("display"):
                self.quick(livery.forget_screen, screen)
            self.quick(livery.set_main_screen, n)
        self.push_screen(Choice(f"Show the packs on monitor {n} from now on?",
                                [("yes", f"yes, monitor {n} becomes the main one"), ("no", "no")]), ok)

    def action_screen_forget(self) -> None:
        screen = self.scr_screen()
        if screen and screen != "main" and not screen.startswith("display"):
            self.quick(livery.forget_screen, screen)

    def action_screen_identify(self) -> None:
        self.run_job("identify monitors", livery.cmd_screens, ["identify"])

    # ─── apps tab ─────────────────────────────────────────────────────────

    def refresh_apps(self) -> None:
        from liverylib.apps import app_names, intensity, load_plugin
        data = self.packs()
        on = set(data.get("apps", []))
        table = self.query_one("#apptable", DataTable)
        keep = table.cursor_row
        table.clear()
        for a in app_names():
            ready, note = True, ""
            try:
                mod = load_plugin(a)
                if hasattr(mod, "status"):
                    ready, note = mod.status(data)
            except Exception as e:
                ready, note = False, f"error: {e}"
            table.add_row(Text(a, style="bold" if a in on else ""),
                          Text("● on" if a in on else "○ off", style="bold" if a in on else "dim"),
                          f"{intensity(data, a)}%", Text(note, style="" if ready else "bold red"), key=a)
        if table.row_count:
            table.move_cursor(row=min(keep, table.row_count - 1))
        leds = data.get("leds", [])
        roles = data.get("led_roles") or {}
        lt = self.query_one("#ledtable", DataTable)
        keep = lt.cursor_row
        lt.clear()
        notes = {"openrgb": "RAM, motherboard, fans — needs OpenRGB's SDK server",
                 "wled": f"LED strip at {(data.get('wled') or {}).get('host') or '(no address — press w)'}"}
        for n in dict.fromkeys(list(livery.led_names()) + leds):
            lt.add_row(Text(n, style="bold" if n in leds else ""),
                       Text("● on" if n in leds else "○ off", style="bold" if n in leds else "dim"),
                       roles.get(n, "accent"), Text(notes.get(n, "plugin"), style="dim"), key=n)
        if lt.row_count:
            lt.move_cursor(row=min(keep, lt.row_count - 1))
        self.query_one("#appnote", Static).update(Text(
            "Enter turns the selected app or light on/off.  + / - : how much of the accent an app takes.\n"
            "Discord needs Vencord, Spotify needs Spicetify (install.ps1 offers both)."))

    def _apps_row(self) -> tuple[str | None, str | None]:
        f = self.focused
        if not isinstance(f, DataTable) or f.id not in ("apptable", "ledtable") or f.row_count == 0:
            return None, None
        return f.id, f.coordinate_to_cell_key(f.cursor_coordinate).row_key.value

    def action_app_toggle(self) -> None:
        which, name = self._apps_row()
        if not name:
            return
        data = self.packs()
        if which == "apptable":
            on = name in data.get("apps", [])
            self.run_job(f"apps {'off' if on else 'on'} {name}", livery.cmd_apps, ["off" if on else "on", name])
        else:
            on = name in data.get("leds", [])
            if name == "wled" and not on and not (data.get("wled") or {}).get("host"):
                self.action_led_wled()
                return
            self.quick(livery.cmd_leds, ["off" if on else "on", name])

    def _app_step(self, step: int) -> None:
        which, name = self._apps_row()
        if which != "apptable":
            return
        from liverylib.apps import intensity
        n = max(0, min(100, intensity(self.packs(), name) + step))
        self.run_job(f"{name} color {n}%", livery.cmd_apps, ["intensity", str(n), name])

    def action_app_more(self) -> None:
        self._app_step(5)

    def action_app_less(self) -> None:
        self._app_step(-5)

    def action_led_wled(self) -> None:
        host = (self.packs().get("wled") or {}).get("host") or ""
        self.push_screen(Prompt("WLED strip's address (shown in the WLED app), optionally brightness 1-255:",
                                "192.168.1.50 50", host),
                         lambda s: s and self.quick(livery.cmd_leds, ["wled", *s.split()[:2]]))

    def action_led_role(self) -> None:
        which, name = self._apps_row()
        if which != "ledtable":
            self.log_line("pick a light first (the lower table)")
            return
        self.push_screen(Choice(f"Which palette color does {name} show?", [(r, r) for r in livery.LED_ROLES]),
                         lambda r: r and self.quick(livery.cmd_leds, ["role", name, r]))

    # ─── settings tab ─────────────────────────────────────────────────────

    def settings_rows(self, data: dict) -> list[tuple[str, str, str, str]]:
        a = data.get("auto") or {}
        t = data.get("transition") or {}
        boot = data.get("boot", "last")
        sched = ", ".join(f"{e['at']} {e['pack']}" for e in a.get("schedule", [])) or "none"
        shuffle = f"every {a['shuffle']['every']} min" if a.get("shuffle") else "off"
        tw = livery.termwall_dir()
        return [
            ("engine", "Wallpaper engine", livery.engine_of(data), "who shows the wallpapers"),
            ("mute", "Wallpaper sound", "off" if data.get("mute") else "on", "Wallpaper Engine / Lively sound"),
            ("hotkeys", "Hotkey slots", f"{len(livery.hotkeys(data))}: {', '.join(livery.hotkeys(data)[:3])}…",
             "preset, add, remove, change"),
            ("transition", "Transition", f"{t.get('style', 'fade')} {t.get('ms', 350)} ms",
             "how a picture fades in (packs can override)"),
            ("auto", "At logon / schedule / shuffle", f"logon: {boot} · schedule: {sched} · shuffle: {shuffle}", ""),
            ("termwall", "termwall folder", (str(tw) if (tw / "index.html").exists() else "not found")
             + ("" if livery.termwall_linked() else " (off: livery doesn't color it)"),
             "Enter: a folder, auto, or off"),
            ("termwall_look", "termwall look", self.common_look(tw), "for packs without their own (w on a pack)"),
            ("termwall_style", "termwall settings", self.termwall_settings_text(tw),
             "hide, clock, date, prompt, private, font, scale, effects"),
            ("settings_file", "Settings file", "settings.toml", "Enter: open it (every setting, its choices in comments)"),
            ("termwall_file", "termwall's settings file", "termwall.toml", "Enter: open it"),
            ("port", "Listener port", str(livery.LIVERY_PORT), "change only when another program needs it"),
            ("listener", "Listener", {"livery": "running", "free": "NOT RUNNING", "other": "port taken"}[self._listener],
             "Enter starts / restarts it"),
            ("folder", "Your livery folder", str(livery.HOME), "packs.json, state/, logs"),
            ("version", "Version", self.version_text(), "Enter: update from a newer livery ZIP"),
        ]

    def refresh_settings(self) -> None:
        data = self.packs()
        table = self.query_one("#settable", DataTable)
        keep = table.cursor_row
        table.clear()
        for key, label, value, hint in self.settings_rows(data):
            table.add_row(Text(label, style="bold"), value, Text(hint, style="dim"), key=key)
        if table.row_count:
            table.move_cursor(row=min(keep, table.row_count - 1))
        self.query_one("#setnote", Static).update(Text(
            "Enter changes the selected setting. The first-run questions again: run `livery setup` in a terminal."))

    def action_setting_edit(self) -> None:
        t = self.query_one("#settable", DataTable)
        if t.row_count == 0:
            return
        key = t.coordinate_to_cell_key(t.cursor_coordinate).row_key.value
        if key == "engine":
            self.action_engine()
        elif key == "mute":
            self.action_mute()
        elif key == "hotkeys":
            self.action_hotkeys()
        elif key == "transition":
            self.push_screen(Choice("How pictures fade in (all packs):", [(s, s) for s in livery.TRANSITIONS]),
                             lambda st: st and self.push_screen(
                                 Prompt(f"{st}: how long, in ms (0-5000)? Enter = 350", "350", default="350"),
                                 lambda ms: ms and ms.isdigit() and self.quick(livery.set_transition, "all", st, int(ms))))
        elif key == "auto":
            self.action_auto()
        elif key == "termwall":
            self.push_screen(Prompt("termwall's folder (where index.html is), 'auto' to find it, or 'off' so livery leaves its colors alone:", "auto"),
                             lambda s: s and self.quick(livery.cmd_termwall, [s]))
        elif key == "termwall_look":
            self.ask_look("every pack without its own look", "all", rotate=True)
        elif key == "termwall_style":
            self.ask_termwall_setting()
        elif key == "port":
            self.push_screen(Prompt("Port number, or 'auto' for a free one:", "auto", "auto"),
                             lambda s: s and self.quick(livery.cmd_port, [s]))
        elif key == "settings_file":
            self.quick(livery.cmd_config, [])
        elif key == "termwall_file":
            self.quick(livery.cmd_config, ["termwall"])
        elif key == "listener":
            self.action_listener()
        elif key == "version":
            self.push_screen(Prompt("Path to the newer livery ZIP (Explorer: right-click, Copy as path):",
                                    r"C:\Users\me\Downloads\livery-0.3.0.zip"),
                             lambda s: s and self.run_job("update", livery_update, [s]))
        elif key == "folder":
            os.startfile(str(livery.HOME))  # Explorer

    # ─── console tab and the log ──────────────────────────────────────────

    def tail_listener(self, first: bool = False) -> None:
        f = livery.STATE / "listen.log"
        log = self.query_one("#conlisten", RichLog)
        try:
            size = f.stat().st_size
            if first:
                self._listen_pos = max(0, size - 20000)  # the last ~20 kB
            if size < self._listen_pos:
                self._listen_pos = 0  # a new log
            if size == self._listen_pos:
                return
            with open(f, "rb") as fh:
                fh.seek(self._listen_pos)
                chunk = fh.read().decode("utf-8", "replace")
                self._listen_pos = fh.tell()
        except OSError:
            if first:
                log.write(Text(f"no listener log yet ({f}) — the listener writes it when it runs hidden", style="dim"))
            return
        for line in chunk.splitlines():
            log.write(Text(line, style=line_style(line)))

    def action_console_where(self) -> None:
        self.log_line(f"logs: {BOARD_LOG}  and  {livery.STATE / 'listen.log'}")

    def log_line(self, text: str) -> None:
        """The log at the bottom shows each message's first lines; the console tab and
        state/board.log keep everything, tracebacks included."""
        if not text:
            return
        _to_file(text)
        self.history.append(text)
        del self.history[:-2000]
        lines = text.splitlines()
        con = self.query_one("#conboard", RichLog)
        for line in lines:
            con.write(Text(line, style=line_style(line)))
        if any(l.startswith("Traceback") for l in lines):
            cut = next(i for i, l in enumerate(lines) if l.startswith("Traceback"))
            lines = lines[:cut] + ["  (details: press 5 for the console)"]
        log = self.query_one("#log", RichLog)
        for line in lines:
            log.write(Text(line, style=line_style(line)))

    def report(self, where: str, e: BaseException) -> None:
        import traceback
        self.log_line(f"error in {where}: {type(e).__name__}: {e}\n" +
                      "".join(traceback.format_exception(type(e), e, e.__traceback__)))

    def push_screen(self, screen, callback=None, *args, **kwargs):
        """Every dialog's answer runs guarded: a bug in one action lands in the log, it never
        takes the board down."""
        if callback is not None:
            inner = callback

            def callback(value, _inner=inner):
                try:
                    return _inner(value)
                except Exception as e:
                    self.report(getattr(screen, "question", type(screen).__name__), e)
        return super().push_screen(screen, callback, *args, **kwargs)

    # ─── events ───────────────────────────────────────────────────────────

    def on_data_table_row_highlighted(self, event) -> None:
        if event.data_table.id in ("keys", "stash"):
            self._pack_sel = self.selected()
            self.show_detail()

    def on_data_table_row_selected(self, event) -> None:
        # DataTable keeps Enter for itself (select row), so a pane's "enter" binding never fires
        # while a table has focus — the selection event is the real Enter.
        tid = event.data_table.id
        if tid in ("keys", "stash"):
            self.action_apply()
        elif tid == "scrtable":
            self.action_screen_set()
        elif tid in ("apptable", "ledtable"):
            self.action_app_toggle()
        elif tid == "settable":
            self.action_setting_edit()

    def on_tabbed_content_tab_activated(self, _event) -> None:
        tab = self.active_tab()
        focus = {"packs": "#keys", "screens": "#scrtable", "apps": "#apptable", "settings": "#settable",
                 "console": "#conboard"}[tab]
        if tab == "screens":
            self.refresh_screens()
        elif tab == "apps":
            self.refresh_apps()
        elif tab == "settings":
            self.refresh_settings()
        self.call_after_refresh(self.query_one(focus).focus)

    def action_tab(self, name: str) -> None:
        self.query_one("#tabs", TabbedContent).active = name

    # ─── actions ──────────────────────────────────────────────────────────

    @work(thread=True, exclusive=True)
    def run_job(self, label: str, fn, *args) -> None:
        self.call_from_thread(self.log_line, f"> {label}")
        out = run_captured(fn, *args)
        self.call_from_thread(self.log_line, out)
        self.call_from_thread(self.refresh_all)

    def quick(self, fn, *args) -> None:
        """A fast command: run it now, show what it printed, redraw."""
        self.log_line(run_captured(fn, *args))
        self.refresh_all()

    def need_pack(self) -> str | None:
        name = self.selected_pack()
        if not name:
            self.log_line("pick a pack first (tab 1, arrows)")
        return name

    def action_apply(self) -> None:
        name = self.selected_pack()
        if not name:
            self.log_line("pick a pack first (arrows), then Enter")
            return
        state = listener_state()
        data = self.packs()
        p = data["packs"][name]
        page = livery.engine_of(data) != "windows" and p.get("engine") != "windows" and livery.page_media(p)
        if page and state == "other":
            self.log_line(f"error: port {livery.LIVERY_PORT} is used by another program, so the wallpaper page "
                          f"can't get the picture. Press L: it picks a free port and restarts the listener.")
        elif page and state == "free":
            self.log_line("warning: the listener is not running — the wallpaper page gets its picture from it. "
                          "Press L to start it, then switch again.")
        self.run_job(f"apply {name}", livery.apply, name)

    def action_refresh(self) -> None:
        self.refresh_all()

    def action_mute(self) -> None:
        on = not self.packs().get("mute")
        self.run_job(f"sound {'off' if on else 'on'}", livery.cmd_mute, ["on" if on else "off"])

    def action_listener(self) -> None:
        def go():
            import sys
            import time
            pids = livery.listener_pids()  # an older listener may hold the port (it has no /ping)
            for pid in pids:
                livery.subprocess.run(["taskkill", "/pid", str(pid), "/t", "/f"], capture_output=True,
                                      creationflags=0x08000000)
            if pids:
                print(f"stopped {len(pids)} running listener(s)")
                time.sleep(1.0)
            if livery.port_owner(livery.LIVERY_PORT) == "other":
                livery.cmd_port(["auto"])
                from liverylib import config
                port = config._port()
                for mod in list(sys.modules.values()):  # every `from .config import *` copy
                    if getattr(mod, "LIVERY_PORT", None) is not None and getattr(mod, "__name__", "").startswith(
                            ("liverylib", "livery", "integrations")):
                        mod.LIVERY_PORT = port
                print(f"new port {port}; Wallpaper Engine reloads the page on the next switch")
            print(livery.start_listener())
            for _ in range(20):
                time.sleep(0.5)
                if livery.port_owner(livery.LIVERY_PORT) == "livery":
                    print(f"listener answers on port {livery.LIVERY_PORT}")
                    return
            print(f"error: the listener did not come up — its log: {livery.STATE / 'listen.log'} (tab 5)")
        self.run_job("listener", go)

    def action_help(self) -> None:
        self.push_screen(HelpScreen())

    def action_set_key(self) -> None:
        name = self.need_pack()
        if not name:
            return
        slots = ", ".join(livery.hotkeys(self.packs()))

        def done(v):
            if v:
                self.quick(livery.set_key, name, v)
        self.push_screen(Prompt(f"Hotkey for {name} ({slots}, or 'none' = stash):", livery.hotkeys(self.packs())[0]),
                         done)

    def free_key_hint(self) -> str:
        name = self.selected() or ""
        return name.removeprefix(FREE) if name.startswith(FREE) else ""

    def ask_name(self, suggest: str, then) -> None:
        """A pack name: letters, digits, - and _; one that isn't taken."""
        clean = "".join(c for c in suggest.lower() if c.isalnum() or c in "-_")[:20]

        def got(n):
            if not n:
                return
            n = n.strip()
            if not n or any(not (c.isalnum() or c in "-_") for c in n):
                self.log_line(f"error: pack names use letters, digits, - and _ only (not {n!r})")
                return
            if n in self.packs()["packs"]:
                self.log_line(f"error: there already is a pack called {n} — pick another name")
                return
            then(n)
        self.push_screen(Prompt("Pack name (letters, digits, - and _):", clean or "rain", clean,
                                default=clean or None), got)

    def free_slots_hint(self) -> str:
        data = self.packs()
        used = {livery.canonical(p["key"]) for p in data["packs"].values() if p.get("key")}
        free = [k for k in livery.hotkeys(data) if k not in used]
        return ("free: " + ", ".join(free[:4])) if free else "all slots taken — the pack there goes to the stash"

    def action_add_workshop(self) -> None:
        key = self.free_key_hint()

        def got_id(item):
            if item is None:
                return
            item = item.strip().strip('"')
            if "id=" in item:  # a pasted Workshop link
                item = item.split("id=", 1)[1].split("&", 1)[0]
            if item and not item.isdigit() and not livery.Path(item).is_dir():
                self.log_line(f"error: {item!r} is not a Workshop id (the number in the wallpaper's Steam link)")
                return
            self.ask_name("", lambda n: got_name(n, item))

        def got_name(name, item):
            self.push_screen(Prompt(f"Hotkey ({self.free_slots_hint()}; empty = stash):", key or "", key,
                                    default="none"),
                             lambda k: k is not None and self.run_job(f"add {name}", livery.add, name, k, item or None))

        self.push_screen(Prompt("Workshop id or Steam link (empty = whatever is on the main monitor now):",
                                "3401768495"), lambda v: got_id(v or ""))

    def action_add_image(self) -> None:
        key = self.free_key_hint()

        def got_path(path):
            if not path:
                return
            path = path.strip().strip('"').strip("'")
            f = livery.Path(path)
            if not f.is_file():
                self.log_line(f"error: no such file: {path}  (in Explorer: right-click the file, Copy as path)")
                return
            if f.suffix.lower() not in livery.IMAGE_EXTS + livery.VIDEO_EXTS:
                self.log_line(f"error: {f.name} is not a picture or video "
                              f"({', '.join(livery.IMAGE_EXTS + livery.VIDEO_EXTS)})")
                return
            if f.suffix.lower() in livery.VIDEO_EXTS and not livery.ffmpeg_ok():
                self.log_line("error: videos need ffmpeg — run install.ps1 -Ffmpeg, then open the board again")
                return
            self.ask_name(f.stem, lambda n: got_name(n, path))

        def got_name(name, path):
            self.push_screen(Prompt(f"Hotkey ({self.free_slots_hint()}; empty = stash):", key or "", key,
                                    default="none"),
                             lambda k: k is not None and self.run_job(f"add {name}", livery.add_media, name,
                                                                      livery.Path(path), k))

        self.push_screen(Prompt("Path to the picture or video (PNG/JPG/MP4/WEBM; Explorer: right-click, Copy as path):",
                                r"C:\Users\me\Downloads\wallpaper.png"), got_path)

    def action_place(self) -> None:
        """p on the packs tab: the screens tab, with this pack picked."""
        name = self.selected_pack()
        if name:
            self._pack_sel = name
        self.action_tab("screens")

    def action_edit_color(self) -> None:
        name = self.need_pack()
        if not name:
            return

        def done(v):
            if not v or "=" not in v:
                if v:
                    self.log_line("error: write it as role=#rrggbb, e.g. accent=#b5f4e7")
                return
            k, val = (s.strip() for s in v.split("=", 1))
            self.quick(livery.set_color, name, k, val)
        self.push_screen(Prompt("Color to change (accent/secondary/bg/text/dim/faint/led = #rrggbb):",
                                "accent=#b5f4e7"), done)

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
        opts = [("all", "from every monitor the pack fills (weighted by monitor size)"),
                ("main", "from the main monitor only"),
                ("screen", "from what the main monitor really shows now — press Win+D after picking")]
        self.push_screen(Choice(f"Recompute the palette of {name}:", opts),
                         lambda v: v and self.run_job(f"palette {name} {v}", livery.cmd_palette, name, v))

    def action_transition(self) -> None:
        name = self.need_pack()
        if not name:
            return

        def got_style(style):
            if style:
                self.push_screen(Prompt(f"{style}: how long, in ms (0-5000)? Enter = 350", "350", default="350"),
                                 lambda ms: ms and ms.isdigit() and self.quick(livery.set_transition, name, style, int(ms)))
        self.push_screen(Choice(f"How {name} fades in:", [(s, s) for s in livery.TRANSITIONS]), got_style)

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

    def version_text(self) -> str:
        from liverylib.update import current_version
        return current_version()

    TERMWALL_SETTINGS = [
        ("hide", "what to hide", None),
        ("clock", "clock", [("24h", "24 hours"), ("12h", "12 hours, am/pm")]),
        ("seconds", "seconds under the clock", [("on", "on"), ("off", "off")]),
        ("date", "date", [("long", "monday 5 october"), ("short", "mon 5 oct"), ("iso", "2026-10-05"), ("none", "none")]),
        ("prompt", "the prompt's command", None),
        ("private", "private: no user, computer name or IP", [("off", "off"), ("on", "on")]),
        ("font", "font", [(f, f) for f in ("cascadia", "jetbrains", "fira", "iosevka", "consolas", "system")]),
        ("scale", "size", [("0.8", "0.8 (smaller, fits more)"), ("0.9", "0.9"), ("1.0", "1.0"), ("1.1", "1.1 (bigger)")]),
        ("effects", "effects", [("none", "none"), ("crt", "CRT: scanlines and a vignette"), ("glow", "glow"),
                                ("crt,glow", "CRT and glow"), ("crt,glow,curve,noise", "the whole tube: CRT, glow, curve, noise"),
                                ("flicker", "flicker"), ("roll", "roll: a band rolling down"),
                                ("chroma", "chroma: red/cyan fringes"), ("curve", "curve: rounded tube corners"),
                                ("noise", "noise: film grain")]),
        ("visualizer", "music (Wallpaper Engine)", [("off", "off"),
                                ("bars", "bars: a spectrum over the clock (fetch) or under the logo (logo)"),
                                ("pulse", "pulse: the logo beats with the bass (layout logo)"), ("both", "both")]),
        ("sound_bars", "spectrum bars in fetch", [(n, n) for n in ("4", "8", "12", "16", "24", "32")]),
        ("reset", "reset every setting", None),
    ]
    SECTIONS = ("prompt", "logo", "info", "clock", "cpu", "cores", "gpu", "memory", "disks", "network",
                "procs", "swatches", "music", "status", "sound")

    # termwall.toml lists every setting; only what differs from these is worth a row's space
    TERMWALL_DEFAULTS = {"layout": "fetch", "bars": "blocks", "rotate": 0, "clock": "24h", "seconds": True,
                         "date": "long", "hide": [], "prompt": "fastfetch --live", "private": False,
                         "font": "cascadia", "scale": 1.0, "effects": [], "visualizer": "off", "sound_bars": 16}

    def termwall_settings_text(self, tw) -> str:
        cur = livery.termwall_settings(tw)
        keys = [k for k, _, _ in self.TERMWALL_SETTINGS if k in cur and cur[k] != self.TERMWALL_DEFAULTS.get(k)]
        return ", ".join(f"{k} {','.join(cur[k]) if isinstance(cur[k], list) else cur[k]}" for k in keys) or "defaults"

    def ask_termwall_setting(self) -> None:
        """One of termwall's own settings: pick it, pick or type its value, termwall --style does the rest."""
        def run(*args):
            self.run_job("termwall " + " ".join(args), livery.cmd_termwall, ["style", *args])

        def picked(key):
            if not key:
                return
            if key == "reset":
                run("reset")
                return
            opts = dict((k, o) for k, _, o in self.TERMWALL_SETTINGS)[key]
            if key == "hide":
                self.push_screen(Prompt("Hide which, comma-separated ('none' shows all): " + ", ".join(self.SECTIONS),
                                        "gpu,procs"), lambda v: v and run("hide", v.replace(" ", "")))
            elif key == "prompt":
                self.push_screen(Prompt("The prompt's command (up to 60 characters; 'default' = fastfetch --live):",
                                        "fastfetch --live"), lambda v: v and run("prompt", v))
            else:
                self.push_screen(Choice(f"termwall: {key}", opts), lambda v: v and run(key, v))
        self.push_screen(Choice("termwall: which setting?", [(k, label) for k, label, _ in self.TERMWALL_SETTINGS]), picked)

    def common_look(self, tw) -> str:
        cur = livery.termwall_settings(tw)
        return " · ".join(f"{k} {cur[k]}" for k in ("layout", "bars", "rotate")
                          if k in cur and cur[k] != self.TERMWALL_DEFAULTS[k]) or "defaults"

    def ask_look(self, who: str, target: str, rotate: bool = False) -> None:
        """layout → bars → logo (→ rotation), each with "keep" — then one CLI call."""
        steps = [("layout", "Layout", [("fetch", "fetch: the fastfetch screen"), ("board", "board: boxes, like btop"),
                                       ("htop", "htop: meters and a big process table"),
                                       ("minimal", "minimal: the clock and one line"),
                                       ("portrait", "portrait: for a monitor on its side"),
                                       ("phone", "phone: big gauges, for a phone"),
                                       ("logo", "logo: the logo, as big as the screen"),
                                       ("custom", "custom: your own grid of blocks (termwall 3.1+)")]),
                 ("bars", "Bars", [(b, b) for b in livery.TERMWALL_LOOKS["bars"]]),
                 ("logo", "Logo", [("match", "match the wallpaper: the nearest distro's logo and colors"),
                                   ("auto", "this system's"), ("windows", "Windows"), ("arch", "Arch"),
                                   ("ubuntu", "Ubuntu"), ("fedora", "Fedora"), ("debian", "Debian"),
                                   ("nixos", "NixOS"), ("linuxmint", "Mint"), ("apple", "Apple"), ("tux", "Tux"),
                                   ("none", "none")]),
                 ("logo_colors", "Logo colors", [("own", "its own: fastfetch's (a rainbow apple)"),
                                                 ("palette", "the pack's palette"), ("auto", "termwall decides")]),
                 ("theme", "Rest of the screen", [("auto", "the pack's palette"), ("logo", "the logo's colors")]),
                 ("visualizer", "Music (layout logo, Wallpaper Engine)", [
                     ("off", "off"), ("bars", "a spectrum under the logo, in its colors"),
                     ("pulse", "the logo beats with the bass"), ("both", "both")])]
        if rotate:
            steps.append(("rotate", "Change the layout by itself", [("0", "never"), ("10", "every 10 minutes"),
                                                                    ("30", "every 30 minutes"), ("60", "every hour")]))
        got: list[str] = []

        def ask(i: int) -> None:
            if i == len(steps):
                if got:
                    self.quick(livery.cmd_termwall, ["look", target, *got])
                return
            key, title, opts = steps[i]

            def picked(v):
                if v is None:
                    return
                if v != "keep":
                    got.append(f"{key}={v}")
                if v == "custom" and key == "layout":
                    self.push_screen(Prompt("Rows of blocks, a row / apart (name:2 = twice as wide; empty = termwall's own grid): "
                                            + ", ".join(livery.TERMWALL_BLOCKS) + ", or your own [block.NAME]",
                                            "logo,info,clock / cpu:2,memory / procs", default="keep"),
                                     lambda b: b and (got.append(f"blocks={b}") if b != "keep" else None, ask(i + 1)))
                    return
                ask(i + 1)
            self.push_screen(Choice(f"termwall for {who} — {title}:", opts + [("keep", "keep as it is")]), picked)
        ask(0)

    def action_ascii(self) -> None:
        """This pack's picture as characters: a panel that stays open while you try things."""
        name = self.need_pack()
        if not name:
            return
        from liverylib.auto import current_pack
        from liverylib.screens import pack_screens, shown
        data = self.packs()
        from liverylib.config import engine_of
        p = data["packs"][name]
        we = (p.get("engine") or engine_of(data)) == "we"
        if not any(w and (w[0] in ("image", "video", "anim") or w[0] == "wallpaper" and we)
                   for w in map(shown, pack_screens(p, data).values())):
            self.log_line(f"{name} has no picture, video, animation or Wallpaper Engine scene that livery draws in characters")
            return
        panel = AsciiPanel(name, current_pack() == name)

        def closed(_) -> None:
            if panel.notes:  # the last line says what it looks like now
                self.log_line(f"> ascii {name}\n{panel.notes[-1]}")
                self.refresh_all()
        self.push_screen(panel, closed)

    def action_add_anim(self) -> None:
        def picked(a):
            if a:
                self.ask_name(a, lambda n: self.run_job(f"new pack {n}", livery.cmd_ascii,
                                                        ["new", n, a, *([k] if (k := self.free_key_hint()) else [])]))
        self.push_screen(Choice("Which animation?", [(n, f"{n}: {what}") for n, what in livery.ANIMATIONS.items()]), picked)

    def action_termwall_look(self) -> None:
        name = self.need_pack()
        if name:
            self.ask_look(name, name)

    def action_remove(self) -> None:
        name = self.need_pack()
        if not name:
            return

        def done(v):
            if v == name:
                self.quick(livery.remove, name)
            elif v is not None:
                self.log_line("not deleted (name didn't match)")
        self.push_screen(Prompt(f"Delete {name} FOR GOOD? Type its name to confirm "
                                f"(to stash it instead: k → none):"), done)


def _guarded(name: str, fn):
    import functools

    @functools.wraps(fn)
    def run(self, *a, **kw):
        try:
            return fn(self, *a, **kw)
        except Exception as e:  # a bug in one action or one redraw never closes the board
            self.report(name, e)
    return run


for _name, _fn in list(vars(LiveryApp).items()):
    if callable(_fn) and (_name.startswith(("action_", "refresh_", "on_data_table", "on_option_list",
                                            "on_tabbed_content")) or _name in (
            "show_detail", "follow_current", "on_resize", "quick", "fill_screen_table", "tail_listener")):
        setattr(LiveryApp, _name, _guarded(_name, _fn))


def main() -> None:
    LiveryApp().run()


if __name__ == "__main__":
    main()
