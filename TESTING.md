# Testing livery

**livery** switches the desktop theme with one key: the wallpaper plus matching colors for
Discord, Spotify, the browser and RGB lighting. The palette is derived from the wallpaper.

Version v0.1, tested on two PCs so far. Expect bugs. Note every point where you got stuck
or had to guess.

## 1. Install (~5 min)

1. Extract the ZIP.
2. In the `livery` folder, type `powershell` in the address bar and press Enter.
3. Run:

```powershell
   powershell -ExecutionPolicy Bypass -File install.ps1
```

   For video wallpapers, append ` -Ffmpeg`.

The installer installs Python if missing, then asks:

| question | answer |
|---|---|
| Which one shows your wallpaper packs? | monitor number for wallpapers (Enter = largest) |
| Engine | `we` if you have Wallpaper Engine (Enter if auto-detected) |
| Hotkey preset | Enter (`ctrl-alt` = Ctrl+Alt+1, 2, 3…) |
| termwall | Enter (skip) |
| Color your RGB with OpenRGB? | `y` only if you use OpenRGB (see section 4) |
| A picture for your first pack | path to an image (right-click → Copy as path) |
| termwall / Vencord / Spicetify `[y/N]` | `y` for whatever you want to try (Enter = skip) |
| folder-icons (experimental) `[y/N]` | `y` only if you want to try section 3b (it also installs Node.js and git) |

## 2. Basics (priority)

Open a **new** terminal and run `livery` to open the board.

- **`?`** — how it works. Tabs switch with **1–5**: packs, screens, apps, settings, console.
- **`i`** — new pack from an image. Create 2–3 from different images.
- **`a`** — new pack from a Wallpaper Engine wallpaper (Workshop ID, or Enter = current
  wallpaper).
- **Enter** — switch to the selected pack.
- **Ctrl+Alt+1, 2, 3…** — switch via hotkey.

Check:
- wallpaper transition is smooth;
- palette matches the wallpaper (if not: `c` on the pack);
- hotkeys work after a reboot.

## 3. Discord and Spotify (optional)

Requirements:
- **Discord:** [Vencord](https://vencord.dev)
- **Spotify:** [Spicetify](https://spicetify.app)

Board: tab **3 apps**, Enter toggles an app. Discord updates
immediately; Spotify restarts once, then updates live. Disabling restores the app's
default colors.

## 3b. Folder icons (experimental, optional)

Needs the folder-icons extra from the installer (or `install.ps1 -FolderIcons`).

1. In a **new** terminal: `folder-icons apply C:\path	oolder\with\projects`
   (any folder whose subfolders are projects; `folder-icons preview <folder>` first shows
   what it would do without changing anything).
2. `livery apps on folder_icons`, then switch packs a few times.

Check:
- the folders get icons, and after a pack switch (F5 in Explorer) they take the pack's colors;
- the first switch to a pack takes a few seconds, a second switch to the same pack is instant;
- `livery apps off folder_icons` puts the previous icons back;
- `folder-icons undo <folder>` removes every icon.

## 4. RGB via OpenRGB

1. Install [OpenRGB](https://openrgb.org). First launch **as administrator** (required for
   RAM detection).
2. **Settings → SDK Server → Start server**. Optionally enable "Start at login" and "Start
   server". Run only **one** OpenRGB instance.
3. Disable RGB control in vendor software (Armoury Crate, iCUE, Gigabyte Control Center…),
   otherwise the last writer wins.
4. Run `livery setup`, answer `y` to the OpenRGB question.

Expected: on pack switch, RAM, motherboard and fans take the palette's accent color.

## When something doesn't work

- The status panel on the left says whether the **listener** runs. Not running, or "port
  used by another program": press **`L`**.
- Tab **5 console** shows what actually happened. Copy errors from there.

## Several monitors

Tab **2 screens**: the monitors drawn as Windows places them. Pick a pack on the left, a
monitor on the right, Enter: picture, video, Workshop wallpaper, web page or termwall.
`d` sets what a monitor shows whenever a pack says nothing (termwall on the side monitor,
say). Check that each pack puts the right thing on each monitor after a switch.
- Wallpaper sound: **`M`** (or `livery mute on`).

## 5. Report

- Every point where you **stopped or guessed**.
- **Full text** of every error (screenshot or copied text, complete), and the files
  `state\board.log` and `state\listen.log` from `%APPDATA%\livery`.
- What looked **good** / **bad** (flicker, wrong colors, slow transitions).
- Setup: number of monitors, keyboard, Wallpaper Engine yes/no.

## Uninstall

In the `livery` folder, in PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File install.ps1 -Uninstall -RemoveSettings
```

Restores app colors, removes autostart and the PATH entry. Python is not removed.