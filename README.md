# livery

One keypress re-themes the whole desk. A **pack** is a wallpaper plus a six-color palette
computed from it; switching a pack changes the wallpaper on every monitor and recolors
whatever follows the palette:

| what | how |
|---|---|
| every monitor | a picture, a video, a web page or a Wallpaper Engine project, per monitor; pictures, videos and Wallpaper Engine scenes [in ASCII](#ascii) if you like |
| apps | Discord (Vencord), Spotify (Spicetify), Vivaldi, Firefox, Chrome: their own look, only the colors move |
| RGB in the case | [OpenRGB](https://openrgb.org/): RAM, motherboard, fans, cooler |
| LED strip | [WLED](https://kno.wled.ge/) |
| a stats wallpaper | [termwall](https://github.com/PantoYT/termwall) on a second monitor |
| folder icons (experimental) | [folder-icons](https://github.com/PantoYT/folder-icons): Explorer folder icons recolored to the pack |
| anything else | a plugin: one `.py` file that gets the palette ([Plugins](#plugins)) |

Every part is optional: livery with nothing but Windows and a few pictures already works.

![the board: packs](docs/board.png)

| monitors | apps and lights | a pack in [ASCII](#ascii) |
|---|---|---|
| ![the board: monitors](docs/screens.png) | ![the board: apps](docs/apps.png) | ![the board: ASCII settings](docs/ascii-panel.png) |

> **Experimental, early work in progress (v0.6).** Used daily on one Windows 11 PC and
> tested on two more (ASCII on one, with Wallpaper Engine and an NVIDIA card). Windows 10/11 only, and that is not likely to change (see
> [Roadmap](#roadmap)). The app integrations patch other programs (Vencord's CSS, Spicetify,
> Vivaldi's `window.html`, Chrome's preferences), so an update of one of them can break its
> colors until livery catches up; everything else keeps working.

## Install

**The installer** (Windows 10/11, no admin rights, nothing else to install): download
`livery-setup-X.Y.Z.exe` from [Releases](https://github.com/PantoYT/livery/releases) and run
it. Windows SmartScreen may warn about an unsigned file: **More info → Run anyway**.

- It brings its own Python, puts `livery` on your PATH and starts the hotkey listener at
  logon.
- Optional in the wizard: **termwall**, **Vencord** (lets livery color Discord),
  **Spicetify** (Spotify) and **ffmpeg** (video wallpapers), each through its own official
  installer, and the experimental **folder-icons** ([Folder icons](#folder-icons-experimental)).
- At the end it asks a few questions in a console window (`livery setup`): which monitor
  shows the packs, which wallpaper app you have, which hotkeys, and a picture for your first
  pack.

**From source**: clone or download the repo, then in that folder, in PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File install.ps1
```

It gets Python if you don't have it, installs `textual`, and asks the same questions, plus
`[y/N]` for each extra (`-Termwall`, `-Vencord`, `-Spicetify`, `-Ffmpeg`, `-Yes` answer for
you). `-FolderIcons` is the experimental one; `-Yes` leaves it out.

**Which wallpaper app**: none at all for plain pictures; [Lively](https://github.com/rocksdanister/lively)
(free) for videos and web pages; or [Wallpaper Engine](https://store.steampowered.com/app/431960/),
which also plays its own scenes. Setup finds them; if it can't, it asks for the path once.

**Update**: run a newer installer over the old one (packs stay), or `livery update FILE.zip`,
or `livery update` in a git clone (it pulls). **Uninstall**: Windows' Apps list, or
`install.ps1 -Uninstall` for a source install. Apps get their own colors back; your packs stay
in `%APPDATA%\livery` (`-RemoveSettings` deletes them too).

## Quick start

1. `livery` opens the board. Press **i** and give it a picture: that's your first pack, with
   a palette computed from the picture and a hotkey (Ctrl+Alt+1 by default).
2. Make two or three more, then switch with **Enter** in the board, or with the hotkeys from
   anywhere, board closed.
3. Tab **3 apps**: turn on the apps you want recolored. Tab **2 screens**: what each pack
   shows on your other monitors (or what a monitor shows whenever a pack says nothing,
   termwall for example).

**The board** has five tabs, switched with the number keys: **1 packs** (make, switch,
hotkeys, colors), **2 screens** (your monitors as Windows places them), **3 apps** (apps and
lights), **4 settings** and **5 console** (everything that happened, full errors, the
listener's log). Each tab lists its keys at the bottom; `ctrl+p` searches every action, `?`
explains it all.

Everything the board does is also a command (below), and the board calls the same code, so
the two never disagree.

**Where your setup lives**: `settings.toml`, `packs.json`, `state/` and `plugins/` go to
`LIVERY_HOME` if set, else next to the code if a `packs.json` is there (portable), else
`%APPDATA%\livery`.

**Settings by hand**: `livery config` opens `settings.toml`, the global settings (engine,
hotkeys, apps and their intensity, LEDs, WLED, mute, transitions, port, logon pack). Each one
has a comment with what it does and what it accepts; a setting that isn't set is a
commented-out line with its default, so removing the `#` sets it. Save, and the next key press
uses it (the port after `livery restart`). `livery check` names a line livery can't use. The
packs themselves, screens and the schedule stay in `packs.json`, which the board and the
commands manage. A `packs.json` from 0.3.0 or older moves its global settings into
`settings.toml` the first time this version reads it. `livery config termwall` opens termwall's
own `termwall.toml` the same way.

## Commands

```
livery                                  the board (TUI): tabs 1-5, ? help, ctrl+p search,
                                        L start/restart the listener
livery setup                            first run again: monitors, engine, hotkeys
livery list                             packs, hotkeys, stash
livery apply NAME [--dry-run]           switch
livery add NAME [KEY] [WORKSHOP_ID]     pack from a WE wallpaper (Workshop id, or what's on screen)
livery image NAME FILE [KEY]            pack from an image (fitted to the monitor) or a video
livery bake NAME [SECONDS]              record a WE scene into a seamless loop (no WE reloads)
livery unbake NAME                      let WE play the scene again
livery poster NAME                      re-grab a scene's poster (shown while WE loads)
livery ascii NAME on|off|look=...       the pack's picture, video or WE scene drawn in characters (see ASCII)
livery ascii new NAME tree|rain|spin    a pack that is an ASCII animation
livery transition NAME|all STYLE [MS]   fade, blur, zoom, slide or none
livery at [HH:MM PACK|off|clear]        daily schedule, e.g. livery at 07:30 sunset
livery shuffle [MIN [POOL]|off]         random pack now / every MIN minutes (keys, all, stash, a,b)
livery boot [last|random|PACK]          the pack at logon
livery engine [we|lively|windows]       who shows wallpapers (see Engines)
livery engine PACK we|lively|default    one pack's own engine
livery screens [name NAME N]            monitors, their names, every engine's number
livery place PACK SCREEN WHAT|none      what a pack shows on a monitor: a file, a Workshop id, anim:tree, termwall
livery key NAME KEY|none                move to a hotkey slot, or to the stash
livery color NAME accent=#rrggbb        fix one color (bg/faint/dim/text/secondary/accent, led)
livery remove NAME                      delete for good
livery apps [on|off NAME]               app plugins that follow the palette
livery apps intensity 0-100 [NAME]      how much accent goes into an app's tint
livery hotkeys [PRESET [N]]             list slots / N slots from ctrl-alt, ctrl-alt-numpad, fkeys
livery hotkeys add COMBO | remove N     as many slots as you like
livery hotkeys set N COMBO              any combo for slot N, e.g. ctrl+shift+f1
livery screens main N | default SCREEN WHAT|none   the main monitor / a monitor's default
livery leds [on|off NAME | wled HOST]   lights that follow the palette
livery termwall [FOLDER|auto|off]       where termwall lives; off = livery leaves its colors alone
livery termwall look PACK|all ...       its layout, bars, logo, blocks, for one pack or the rest
livery config [termwall]                open settings.toml (or termwall's termwall.toml) to edit
livery check                            which line of settings.toml / packs.json is wrong
livery mute [on|off]                    wallpaper sound in Wallpaper Engine / Lively
livery port [N|auto]                    the listener's local port (default 9003)
livery listen                           hotkey listener
livery restart | stop                   restart / stop this setup's listener
livery autostart on|off                 the listener at logon
livery version | update [FILE.zip]      version / update (keeps your packs)
livery selftest
```

**Hotkeys.** A list of slots, as long as you like (up to 36). Presets fill it:
`ctrl-alt` (Ctrl+Alt+1…9, 0 — any keyboard, the default), `ctrl-alt-numpad`, `fkeys`
(F13–F24 for keyboards with macro keys); any combo of Ctrl/Alt/Shift/Win + a key works per
slot. The listener picks up changes by itself. **The stash:** a pack without a slot isn't
deleted — taking its key, or removing its slot, just parks it; `livery key NAME KEY` brings
it back.

**Without a key.** `livery at 07:30 sunset` switches every day at that time; `livery shuffle
45` picks a random pack every 45 minutes; `livery boot random` shows a random pack at logon.

**Switching is fast** because nothing reloads that doesn't have to:
- images and videos share **one** WE project (`livery`) whose page crossfades to the new
  one, so switching between them never reloads Wallpaper Engine. A Workshop video becomes a
  video pack (converted to VP9; WE's page engine can't play H.264). A scene (`scene.pkg`)
  gets **baked**: 24 s of the main monitor are recorded with ffmpeg's `gfxcapture`, and the
  loop is cut where the animation really comes back to its start (picture and motion both
  match), with a 0.2 s seam. The listener bakes a new scene by itself the first time it
  sits uncovered on screen (`"autobake": false` turns that off). A baked scene loses mouse
  parallax, audio reaction and clocks;
- WE is called only when the wallpaper project changes, and a burst of key presses
  collapses into one call;
- before a WE reload the Windows wallpaper underneath is set to the pack's image, its
  poster (a frame of the scene) or its background color, so there is no flash of the old one;
- nothing is broadcast to Explorer (a Windows accent-color broadcast clogs it).

## Engines and screens

`engine` in settings.toml (`livery engine …`) picks who shows the wallpapers:

| engine | shows | notes |
|---|---|---|
| `windows` | images | Windows' own wallpaper, per monitor; nothing to install |
| `lively` | images, videos, web pages | [Lively](https://github.com/rocksdanister/lively), free. Its CLI refuses to import an HTML file, so livery writes its page into Lively's library as a folder and sets that folder. Lively's WebView2 also plays H.264 |
| `we` | all of that + WE's own projects | Wallpaper Engine, found through Steam (`LIVERY_WE_EXE` / `"we_exe"` override) |

A pack can pick its own engine: `livery engine frieren we` plays a WE **scene** live in
Wallpaper Engine while the rest runs on Lively. A scene is WE's own renderer (layers and
effects that each run at their own pace), so nothing else can play it and it rarely repeats
exactly; switching to or from a live scene costs one WE reload (hidden under a frame of the
scene). `livery bake` records a scene into a loop instead (60 fps, VP9 CRF 18, the loop cut
where picture and motion match) — instant switching, but a scene that never repeats shows a
seam; baking is automatic only when the engine can't play scenes (Lively) or `"autobake":
true`.

**Screens.** livery calls a monitor by its Windows display number (`livery screens` lists
them with the numbers each engine uses: WE counts from 0, Lively like Windows). Name them
(`"screens": {"main": 2, "side": 1}`) and put things on them per pack:

```json
"sunset": {"image": "C:/w/sunset.png",
           "screens": {"side": {"page": "C:/termwall/index.html"}, "display3": {"image": "C:/w/b.png"}}}
```

The top-level `image`/`video`/`wallpaper`/`page` is the main screen; a screen a pack doesn't
mention is left alone. Every screen with images or videos gets its own copy of livery's page,
so they all crossfade independently.

### Palette from the wallpaper (`palette.py`)

Pixels → OKLab → deterministic k-means; colorful pixels are clustered **separately**, so a
small vivid spot (eyes on a black-and-white drawing) isn't swallowed by grey. Accent =
chroma² × √share; background = the darkest large group pushed to terminal darkness;
contrast is enforced (accent ≥ 6:1, text ≥ 4.5:1). It's a proposal: `livery color` fixes any
single color.

```
python palette.py IMAGE --compare bg=#171717 accent=#b5f4e7   # proposal + diff vs reference
```

## ASCII

A pack's own picture or video can be drawn in characters, live, by livery's page (engines `we`
and `lively`; the `windows` engine shows the plain picture), and so can a Wallpaper Engine scene
while it plays ([below](#wallpaper-engine-scenes-in-characters)). Off until you ask for it:

```
livery ascii sunset on                  the picture as small characters in its own colors
livery ascii sunset size=8              smaller: from a distance it is simply the picture
livery ascii sunset look=single         one color, the pack's accent, on near black
livery ascii sunset chars=kana effect=fall   half-width katakana, streams of them running down
livery ascii sunset off                 the plain picture again; the settings stay
livery ascii                            every look, setting and animation, with what it takes
```

![a sunset in ASCII: the whole screen, and a corner of it three times as large](docs/ascii-picture.jpg)

In the board: `s` on a pack opens a panel that stays open: arrows pick a setting and change it, and
the wallpaper follows at once when the pack is on screen. Looks are
starting points (`full`, `cutout`: its own colors on near black without a flat background,
`single`); the settings are the characters (`classic`, `lines`, `braille`, `blocks`, `kana`,
`binary`), their size, where the color comes from, how much of it shows between them, contrast,
glow, scanlines, the background, and an effect: `fall` sends streams of characters down the
screen where the picture is empty and behind what is in it, fewer in a column the more of it the
picture fills (`speed` sets how fast). Every stream gets its own speed, length and start, so
no column repeats itself. Empty is a flat backdrop, or else a calm part: sky, a bare wall. A
picture with an effect is drawn
24 times a second, and not at all while a window covers its monitor; without one it is drawn once.
They are saved with the pack (`"ascii": {"size": 8}`). `kana` takes its katakana from MS Gothic
or Yu Gothic, else from whatever font Windows falls back to for them.

**How it picks characters.** Brightness alone turns a face into mush. Each character is compared
by shape: the picture is sampled at 12 points per cell, and the glyph whose own light is
distributed most like that wins, so `/`, `\`, `|` and `_` land on contours by themselves. In the
picture's own colors each cell is then balanced: the character is made brighter by what the gaps
around it take away, so the whole keeps the picture's brightness.

**Animations** are characters from the start, drawn by a small program and not converted from a
video: `livery ascii new xmas tree F18` makes a pack of one, `livery place PACK SCREEN anim:rain`
puts one on a monitor. `color=picture` (the default of `ascii new`) is the animation's own colors,
`color=palette` the pack's, `color=accent` one.

![the animations: tree, rain, spin](docs/ascii.jpg)

| name | what |
|---|---|
| `tree` | a Christmas tree turning in falling snow, with lights and presents |
| `rain` | rain over a city at night: windows, neon, cars, a wet street, now and then lightning |
| `spin` | a solid turning in space that becomes another one: a knot, a cube, a wavy sphere |

### Wallpaper Engine scenes in characters

With the `we` engine, `livery ascii PACK on` on a pack whose wallpaper is a WE scene draws the
scene in characters while it plays, every frame, with its motion and effects. Wallpaper Engine
plays the scene as always; `livery-live.exe` (comes with the installer) lays a window right above
it on that monitor, below every app window and the taskbar, and draws what WE draws there. It sees
the desktop window only, so no app windows and no mouse pointer get into the picture. Clicks go
through it to the desktop. The listener starts it the first time the scene comes on. Switching
away, the characters go on moving until WE drops the scene (a tenth of a second in) and hold their
last frame of it until the next picture is up, then fade into it. Once a pack has been on an
uncovered monitor for 20 seconds, the listener keeps a still of how livery's page shows it (in
`state\posters`, 1-2 MB each), and from then on a switch from the scene to that pack turns the
moving characters straight into it while WE loads the page underneath. The window then waits
hidden, its capture stopped, so the next switch back shows the characters in under a second. Switching to the scene, the old picture holds until the
characters are of the new scene, so the bare scene never shows in between.

- **From source** it needs Rust: `cargo build --release` in `live\`, or point `LIVERY_LIVE_EXE`
  at a build of your own. Without it the scene plays as it is, and the listener says so once.
- **Desktop icons** on that monitor are part of what WE's window holds, so they show up in
  characters too, and the real ones sit under the characters: still there to click, but blind.
  Keep the scene on a monitor without icons, or hide them (right-click the desktop, View).
- **Windows Insider builds** paint an "Evaluation copy" note in every monitor's corner. It is left
  out of the characters (`"live_mask": "auto"` in packs.json); `[x, y, w, h]` in the monitor's
  pixels leaves out a rectangle of your own, `false` nothing.
- A baked loop (`livery bake`) wins over the scene, unless the pack says `"engine": "we"`.
- When WE pauses its scene (an app maximized, depending on WE's own settings), the characters
  stop with it.

**What it costs.** A picture is drawn once, ahead of the switch, and then costs nothing. Measured
at 2560x1440 on an RTX 3060: a video takes about 1.4 ms per frame at 30 fps, an animation up to
3.3 ms at 24 fps, and nothing while a window covers the monitor. A WE scene in characters costs
about 40 % of one CPU core and 10 W more on the graphics card at 30 fps, on top of the scene.
While another pack is on, `livery-live.exe` waits hidden: next to no CPU, but it and its WebView2
hold about 0.5 GB of memory until the listener stops (`livery stop`).

## termwall

[termwall](https://github.com/PantoYT/termwall) is a live, fastfetch-style system-stats
wallpaper for a second monitor; livery writes the palette into its `theme.json` on every
switch and it recolors within a second.

**The easy way:** tick termwall in the installer, or answer `y` in `install.ps1` (`-Termwall`):
it installs termwall with its own installer (winget, else its latest GitHub release) and starts
its stats server, which from then on starts at logon; livery then makes it the default of your
second monitor. termwall 3 is one compiled program (`termwall.exe`, no Python); an older
termwall 2 still works, and the installer updates it.
By hand: install termwall, then `livery termwall on` (finds it) or `livery termwall
C:/path/to/termwall`, and `livery screens default SCREEN termwall` (or tab 2 in the board,
`d` on the monitor).

**Its look per pack:** termwall has eight layouts (fetch, board, minimal, htop, portrait,
phone, logo, custom), several clocks, bar styles and effects. `livery termwall look PACK
layout=minimal bars=dots` gives a pack its own; `livery termwall look all rotate=30` sets the
rest (here: a different layout every 30 minutes). In the board: `w` on a pack, or the settings
tab. `termwall settings` has every setting of termwall itself.

**Your own grid per pack** (termwall 3.1+): `livery termwall look PACK
blocks=logo,info,clock/cpu:2,memory/procs` is the layout `custom` with these rows of blocks
(`cpu:2` = twice as wide). Blocks: prompt, logo, info, clock, music, sound, swatches, cpu,
cores, gpu, memory, disks, network, procs, and your own `[block.NAME]` from `termwall.toml`.

**A distro to match the wallpaper:** `livery termwall look PACK logo=match` (or `all
logo=match` for every pack) shows the Linux distro whose colors sit nearest the wallpaper's:
its logo, and its two colors moved three quarters of the way toward the wallpaper's, on the pack's
own background. A blue wallpaper gets Arch, an orange one Ubuntu, a green one Mint or Void.
`logo=arch` (or any distro, `windows`, `tux`, `none`) picks one outright and keeps the pack's
colors. In the board: `w` on a pack → Logo.

**The logo's own colors and the music** (termwall 2.4+): `logo_colors=own` shows a logo in
its own colors (`logo=apple` is the rainbow apple), `theme=logo` puts the whole screen in the
logo's colors instead of the pack's palette, and `visualizer=bars|pulse|both` draws the music
playing on the PC (Wallpaper Engine only): a spectrum over the clock in `fetch` and under the
logo in `logo`, the logo beating with the bass in `logo`. For example
`livery termwall look PACK layout=logo logo=apple logo_colors=own visualizer=both`. In the
board: `w` on a pack; the settings tab has the visualizer for every pack and the number of
bars. If the bars stay flat, termwall's status line says why (`no audio from WE`, `silence`):
Wallpaper Engine listens to one output device (its settings → audio), which has to be the one
the music plays on.

## Apps

`livery apps on discord|spotify|vivaldi|firefox|chrome`; `off` puts the original back. Each app
keeps its default look; only colors move.
- **Discord** (needs [Vencord](https://vencord.dev/)): a marked block in `quickCss.css` sets
  Discord's own theme-mix variables, the mechanism behind its color themes. Live.
- **Spotify** (needs [Spicetify](https://spicetify.app/)): a small theme whose `theme.js`
  polls the palette and sets `--spice-*`. Live after one `spicetify apply`.
- **Vivaldi**: a CSS mod with Vivaldi's theme variables (derived the way Vivaldi derives
  them) plus a JS mod in `window.html` that swaps them live. Restart Vivaldi once; after a
  Vivaldi update the listener re-adds the JS mod.
- **Firefox**: a small extension polls the palette and calls `browser.theme.update()`, live,
  no restart. Install the Mozilla-signed `integrations/firefox/livery-firefox-0.1.0.xpi` (drag
  it onto a Firefox window), then `livery apps on firefox`. It finds livery's port by itself
  and sends nothing anywhere.
- **Chrome**: not live — Chrome has no theme API for extensions and ignores registry policies
  on home PCs. livery sets Chrome's own "Customize Chrome" color (`browser.theme.user_color2`
  in every profile's Preferences) to the accent while Chrome is closed; a switch while it runs
  is written the moment it closes. Shown at Chrome's next start. `off` restores your theme.

### Folder icons (experimental)

[folder-icons](https://github.com/PantoYT/folder-icons) gives project folders icons from VS Code
icon themes. livery's `folder_icons` plugin repaints those icons in each pack's colors on every
switch, in the background, so the switch never waits for it:

- **Outlines** take the pack's text color.
- **Motifs** move toward the accent, as far as `livery apps intensity N folder_icons` says (0 to 100).
- **Speed:** the first switch to a pack renders its icons (a few seconds), and later switches
  reuse them. Explorer windows that are already open may need F5.

1. Get folder-icons: tick it in the installer, or run `install.ps1 -FolderIcons`. It clones it
   to `%LOCALAPPDATA%\Programs\folder-icons` and gets Pillow, Node.js and git if they are
   missing (livery's own Python has no pip).
2. Tell it which folders to decorate, once: `folder-icons apply D:\Projects` (add `--deep 3`
   for `docs`, `src` and other subfolders).
3. Run `livery apps on folder_icons`.

`off` switches folder-icons back to the icon set you had before. `folder-icons undo D:\Projects`
removes the icons altogether. A copy somewhere else is found through
`"folder_icons": {"path": "...", "python": "..."}` in `packs.json` or `FOLDER_ICONS_HOME`.

## LEDs

`leds = ["openrgb", "wled"]` in `settings.toml`, any subset, plus LED plugins by name. They
run side by side and can never block a switch. Pastel screen accents look white on LEDs, so
the LED color is the same hue at full saturation (or a pack's own `"led"`). Per device the
color can come from another palette role: `led_roles = { wled = "secondary" }`.

**OpenRGB** (`orgb.py`, SDK protocol v3): **Static** mode on every device, which the hardware
keeps on its own (in Direct mode RAM goes dark without constant refreshes). Empty addressable
headers get a length. Single zones can get their own role and a channel-order fix for oddly
wired LEDs: `"openrgb_zones": {"DEVICE": {"ZONE": {"role": "secondary", "order": "brg"}}}`.
Enable the SDK server and run **one** OpenRGB: OpenRGB 1.0 can run as a Windows service, and
an extra GUI copy started at login fights it over the RAM. Turn off RGB control in vendor
apps too: whoever writes last wins.

**WLED** (`wled.py`): `"wled": {"host": "192.168.x.y", "bri": 50}`. Solid effect, the LED
color on every segment, an instant change (a fade between far-apart hues passes through a
third color). The listener keeps the WiFi link warm and turns the strip **off** on shutdown,
logoff and sleep (it has its own power supply), and back on at resume. Give the ESP a fixed
address outside your router's DHCP pool.

## Plugins

Anything livery doesn't ship is a plugin: one `.py` file in `LIVERY_HOME/plugins/` (yours,
never shipped) or in `integrations/` (shipped). The file name is the plugin's name.

```python
# an app: listed by `livery apps`, turned on with `livery apps on NAME`
def apply(theme, data): ...      # required: recolor now; theme = {"bg", "accent", ...}
def on(theme, data): ...         # optional: one-time install
def off(data): ...               # optional: put the app's own colors back
def tick(data): ...              # optional: every 10 minutes (re-add a mod after an update)
def payload(theme, data): ...    # optional: extra colors at /palette under the plugin's name

# an LED device: put its name into "leds"
def led(color, data): ...        # color = "#rrggbb", already pushed to LED saturation
def off(data): ...               # optional: lights out on shutdown, logoff and sleep
def ping(data): ...              # optional: every ~20 s, keep a WiFi device's link warm
```

An LED plugin with `off` and `ping` can take over a device that has its own power supply,
the way the built-in `wled` does, e.g. a plugin that animates a WLED strip into each new
color: list the plugin in `leds` instead of `wled`.

Plugins can import livery's helpers (`from liverylib.apps import mix, darken, write_in_place,
merge_block, intensity`). A plugin that fails never blocks a switch.

## Local servers

The media server (`127.0.0.1:9003`, or `port` in settings.toml) only answers requests that carry a random per-start token
(written next to the wallpaper page as `token.js`) and a loopback `Host` header; `/palette`
(colors only) is open to local app themes. A web page in a browser can't read your disk, so
it can't learn the token; the wallpaper reloads itself when the token changes.

## Pitfalls

- **Port 9003 taken** (Xdebug uses it by default): the wallpaper page then talks to the
  other program and image packs show for a moment, then vanish. `livery setup` and the
  board's `L` pick a free port; `livery port` tells you who holds it.
- Wallpaper Engine keeps its own **copy** of a project added with "Open from file"; livery
  writes its project straight into WE's `projects/myprojects`.
- WE's `-control getWallpaper` prints nothing (GUI app), so livery reads WE's `config.json`.
- If saving into `AppData` fails (seen on one PC where creating or renaming files there was
  refused), livery falls back to writing in place; if that fails too, set `LIVERY_HOME` to a
  folder outside `AppData`.

## What livery touches

Nothing goes to the internet: no accounts, no telemetry, no update checks unless you run
`livery update` (WLED and OpenRGB are talked to on your own network / PC). Its local server answers on `127.0.0.1` only ([Local servers](#local-servers)).
Outside its own folders it changes only what you turn on, and `off` / uninstall undoes it:

| turned on | what changes |
|---|---|
| Discord | a marked block in Vencord's `quickCss.css` (your CSS around it stays) |
| Spotify | a Spicetify theme `livery`; your previous theme is remembered and restored |
| Vivaldi | a CSS mod and a small JS mod in Vivaldi's `window.html` |
| Chrome | the "Customize Chrome" color in each profile's `Preferences`, while Chrome is closed |
| Wallpaper Engine | a project `livery` in WE's `projects/myprojects` |
| Lively | `livery-*` folders in Lively's library |
| termwall | its `theme.json` |
| folder icons | folder-icons' own `desktop.ini` files (its `undo` removes them); livery only switches its icon set |
| autostart | a Task Scheduler task "livery listener" (runs as you, at logon) |

## Roadmap

- winget: `winget install PantoYT.livery` (termwall is there already);
- `livery image` still makes a pack for the main monitor only (other monitors: tab 2 /
  `livery place`);
- **Linux: not planned.** livery's wallpapers live in Wallpaper Engine or Lively, and on Linux
  neither runs web wallpapers (linux-wallpaperengine crashes on them, upstream issue #628), so
  the core of livery has nothing to drive there. Linux desktops already have palette tools
  (pywal, wallust, Caelestia); termwall itself runs on Linux.

## License

GPL-3.0-or-later.
