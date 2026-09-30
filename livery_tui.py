"""livery board — the packs in the terminal (Textual). `livery` with no arguments opens it.

The board wears the current pack's palette, shows the wallpaper itself (half-block pixels),
and every action is close: m opens the menu (three columns, arrows and Enter), ctrl+p searches
all of them — type a few letters ("pal", "screen", "apps") and Enter. Everyday keys: enter apply · i new pack from a
picture · k hotkey · p put on a screen · q quit.

Everything goes through the same functions as the CLI (livery.py), so the board and the
hotkeys can never disagree. Slow things (Wallpaper Engine, palettes, previews) run in worker
threads; their output lands in the log at the bottom.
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
from textual.widgets import DataTable, Footer, Input, Label, RichLog, Static

import livery

SWATCH_KEYS = ("bg", "faint", "dim", "text", "secondary", "accent")
FREE = "__free__"
THUMB_W, THUMB_H = 56, 32  # pixels before the layout is known; then the card width decides
# every pack kind (config.pack_kind); anything new still shows, just by its raw name
KIND_LABELS = {"image": "img", "video": "vid", "baked": "bak", "scene": "we", "web": "web", "screens": "scr"}
KIND_NAMES = {"image": "image", "video": "video", "baked": "baked WE scene (loop)", "scene": "Wallpaper Engine scene",
              "screens": "other screens only", "web": "web wallpaper"}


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


def listener_running() -> bool | None:
    """True/False from the process list; None when that can't be read (no psutil): then the
    media server's port answers the question — only the listener runs it."""
    try:
        import psutil
    except ImportError:
        return port_open(livery.LIVERY_PORT)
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


def pack_theme(name: str, t: dict) -> Theme:
    """The board in the pack's colors — the same six roles termwall and the apps get."""
    from liverylib.apps import mix
    return Theme(name=f"livery-{name}", primary=t["accent"], secondary=t["secondary"], accent=t["accent"],
                 foreground=t["text"], background=t["bg"], surface=mix(t["bg"], t["faint"], 0.6),
                 panel=t["faint"], success=t["secondary"], warning=mix(t["accent"], "#e0b050", 0.5),
                 error="#e06070", dark=True)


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
        from textual.widgets import OptionList
        from textual.widgets.option_list import Option
        with Vertical(id="cbox", classes="modal"):
            yield Label(self.question, id="cq")
            yield OptionList(*[Option(label, id=oid) for oid, label in self.options])

    def on_mount(self) -> None:
        self.query_one("#cbox").border_title = self.box_title
        from textual.widgets import OptionList
        self.query_one(OptionList).focus()

    def on_option_list_option_selected(self, event) -> None:
        self.dismiss(event.option.id)

    def action_cancel(self) -> None:
        self.dismiss(None)


# Everything the board can do: (action, key, label). The command palette (ctrl+p) searches
# them all, the menu (m) groups them (MENU); the footer only shows the everyday keys.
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
SHORT = {"apply": "apply", "set_key": "hotkey", "add_image": "new pack", "place": "screens", "quit": "quit"}


# The menu (m): the same actions, grouped, with short names and the key on the same line.
MENU = [
    ("This pack", [("apply", "Apply"), ("set_key", "Hotkey"), ("place", "Put on a screen"),
                   ("edit_color", "Change a color"), ("palette", "Recompute palette"),
                   ("transition", "Transition"), ("pack_engine", "Engine for this pack"),
                   ("bake", "Bake / play live"), ("poster", "Re-grab poster"), ("remove", "Delete")]),
    ("New pack", [("add_image", "From a picture or video"), ("add_workshop", "From Wallpaper Engine")]),
    ("Setup", [("engine", "Wallpaper engine"), ("screens", "Monitors"), ("apps", "Apps"),
               ("hotkeys", "Hotkey slots"), ("auto", "Schedule and shuffle"), ("search", "Search everything"),
               ("quit", "Quit")]),
]
KEY_OF = {a: k for a, k, _ in ACTIONS} | {"search": "ctrl+p"}


class MenuScreen(ModalScreen[str | None]):
    """Three columns of actions. Up/down within a column, left/right between them, Enter runs."""

    BINDINGS = [Binding("escape", "cancel", "cancel"), Binding("left", "col(-1)", show=False),
                Binding("right", "col(1)", show=False)]

    def __init__(self, pack: str | None):
        super().__init__()
        self.pack = pack

    def compose(self) -> ComposeResult:
        from textual.widgets import OptionList
        from textual.widgets.option_list import Option
        with Horizontal(id="menu", classes="modal"):
            for title, items in MENU:
                with Vertical(classes="menucol"):
                    head = f"{title}: {self.pack}" if title == "This pack" and self.pack else title
                    yield Label(head, classes="menuhead")
                    opts = []
                    for action, label in items:
                        t = Text(f"{label:<26}")
                        t.append(KEY_OF.get(action, ""), style="bold")
                        opts.append(Option(t, id=action))
                    yield OptionList(*opts, classes="menulist")

    def on_mount(self) -> None:
        self.query_one("#menu").border_title = "livery"
        self.query(".menulist").first().focus()

    def action_col(self, step: int) -> None:
        lists = list(self.query(".menulist"))
        now = next((i for i, w in enumerate(lists) if w.has_focus), 0)
        lists[(now + step) % len(lists)].focus()

    def on_option_list_option_selected(self, event) -> None:
        self.dismiss(event.option.id)

    def action_cancel(self) -> None:
        self.dismiss(None)


class LiveryCommands(Provider):
    """The command palette: every action, found by typing any part of its description."""

    async def discover(self) -> Hits:
        for action, key, label in ACTIONS:
            yield Hit(1, Text(label), getattr(self.app, f"action_{action}"), help=f"key: {key}")

    async def search(self, query: str) -> Hits:
        matcher = self.matcher(query)
        for action, key, label in ACTIONS:
            score = matcher.match(f"{label} {action.replace('_', ' ')}")
            if score > 0:
                yield Hit(score, matcher.highlight(label), getattr(self.app, f"action_{action}"), help=f"key: {key}")


class LiveryApp(App):
    TITLE = "livery"
    COMMANDS = {LiveryCommands}
    COMMAND_PALETTE_BINDING = "ctrl+p"
    CSS = """
    Screen { layout: vertical; }
    #top { height: 3; padding: 1 2 0 2; background: $panel; color: $foreground; }
    #main { height: 1fr; padding: 1 1 0 1; }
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
    #log { height: 10; margin: 1 1 0 1; border: round $foreground 20%; background: $surface; }
    .modal { width: 80; height: auto; max-height: 80%; border: round $accent; background: $panel; padding: 1 2; }
    .modal { border-title-color: $accent; border-title-style: bold; }
    Prompt, Choice { align: center middle; }
    #q, #cq { margin-bottom: 1; }
    .modal OptionList { height: auto; max-height: 24; background: $panel; border: none; }
    .footer-key--key { color: $accent; text-style: bold; }
    CommandPalette SearchIcon { display: none; }  /* no emoji anywhere */
    MenuScreen { align: center middle; }
    #menu { width: auto; height: auto; padding: 1 1; }
    .menucol { width: 36; height: auto; margin: 0 1; }
    .menuhead { color: $accent; text-style: bold; margin: 0 0 1 1; }
    .menulist { height: auto; background: $panel; border: none; }
    .menulist:focus { background: $surface; }
    """
    BINDINGS = [Binding("m", "menu", "menu")] + [
        Binding(key, action, SHORT.get(action, label[:22]), show=action in EVERYDAY)
        for action, key, label in ACTIONS if key != "enter"
    ] + [Binding("enter", "apply", "apply")]

    def compose(self) -> ComposeResult:
        yield Static(id="top")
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
        yield RichLog(id="log", markup=False, wrap=True)
        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#slots").border_title = "packs"
        self.query_one("#stashp").border_title = "stash — no hotkey"
        self.query_one("#card").border_title = "pack"
        self.query_one("#state").border_title = "livery"
        self.query_one("#log").border_title = "log"
        for tid in ("#keys", "#stash"):
            t = self.query_one(tid, DataTable)
            t.add_columns("key", "pack", "kind", "palette", "")
        self._themed = None
        self._thumb_for = None
        self.refresh_all()
        self.query_one("#keys", DataTable).focus()
        self.set_interval(1.0, self.follow_current)
        self.set_interval(5.0, self.refresh_status)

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
            self.log_line(f"packs.json: {e}")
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
        top.append("   screens ", style="dim")
        top.append(", ".join(self.screen_names()))
        top.append("   ·   m = menu", style="dim italic")
        self.query_one("#top", Static).update(top)
        self.show_detail()
        self.refresh_status()

    def row(self, key: str, name: str, p: dict, cur: str | None):
        src = livery.pack_source(p)
        mark = Text("● now", style="bold") if name == cur else (
            Text("file missing", style="italic") if src and not os.path.exists(src) else Text(""))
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
            "\n\n\n\n\n\n\nno preview for this kind of wallpaper", justify="center")
        self.call_from_thread(self._show_thumb, name, art)

    def _show_thumb(self, name: str, art) -> None:
        if self._thumb_for == name:
            self.query_one("#thumb", Static).update(art)

    def refresh_status(self) -> None:
        def dot(t: Text, ok, label: str, note: str = "") -> None:
            t.append(" ● " if ok else " ○ ", style="bold" if ok else "dim")
            t.append(label, style="" if ok else "dim")
            t.append(f"  {note}\n" if note else "\n", style="dim")

        try:
            data = self.packs()
        except Exception:
            return
        t = Text()
        dot(t, listener_running(), "listener", f":{livery.LIVERY_PORT}" if listener_running() else "not running: livery listen")
        leds = data.get("leds", [])
        if "openrgb" in leds:
            dot(t, port_open(6742), "OpenRGB", ":6742")
        if "wled" in leds and (data.get("wled") or {}).get("host"):
            dot(t, port_open(80, data["wled"]["host"]), "WLED", data["wled"]["host"])
        for other in (x for x in leds if x not in ("openrgb", "wled")):
            dot(t, True, other, "plugin")
        try:
            tw = livery.termwall_dir()
            if (tw / "termwall_api.py").exists():
                dot(t, port_open(9002), "termwall", ":9002")
        except Exception:
            pass
        apps = data.get("apps", [])
        if apps:
            t.append("\n apps  ", style="dim")
            t.append(", ".join(apps) + "\n")
        self.query_one("#state", Static).update(t)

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
        self.call_from_thread(self.log_line, f"> {label}")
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
        def run(a):
            if a == "search":
                self.action_command_palette()
            elif a:
                getattr(self, f"action_{a}")()
        self.push_screen(MenuScreen(self.selected_pack()), run)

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
