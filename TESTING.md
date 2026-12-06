# Testing livery

**livery** switches the desktop theme with one key: the wallpaper plus matching colors for
Discord, Spotify, the browser and RGB lighting. The palette is derived from the wallpaper.

Version 0.6, experimental: used daily on one PC and tested on two more. Expect bugs. Note
every point where you got stuck or had to guess.

## 1. Install (~5 min)

1. Download `livery-setup-0.6.0.exe` (from the release, or the file you were sent) and run it.
   SmartScreen may warn about an unsigned file: **More info -> Run anyway**. No admin rights
   are needed.
2. Tick the extras you want to try (all off by default): termwall, Vencord (Discord),
   Spicetify (Spotify), ffmpeg (video wallpapers), folder-icons (experimental, section 3b).
3. At the end a console window asks a few questions (`livery setup`):

| question | answer |
|---|---|
| Which monitor shows your wallpaper packs? | its number (Enter = the largest) |
| Engine | `we` if you have Wallpaper Engine (Enter if it was found) |
| Hotkey preset | Enter (`ctrl-alt` = Ctrl+Alt+1, 2, 3...) |
| termwall on a side monitor | `y` if you ticked termwall |
| Color your RGB with OpenRGB? | `y` only if you use OpenRGB (section 4) |
| A picture for your first pack | path to an image (right-click -> Copy as path) |

From the source code instead (a ZIP or a clone): in its folder, in PowerShell,
`powershell -ExecutionPolicy Bypass -File install.ps1` (it gets Python if missing and asks
`[y/N]` for each extra; add ` -Ffmpeg` for video wallpapers).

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

1. In a **new** terminal: `folder-icons apply C:\path\to\folder\with\projects`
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

## ASCII

New in 0.6 and so far tried on one PC only (Wallpaper Engine, NVIDIA), so this part helps the
most, above all with **Lively** or an **AMD or Intel** graphics card: say which you have.

On a picture pack press **`s`** in the board (or `livery ascii PACK on`) while that pack is on
screen. Check:
- the wallpaper fades to the same picture made of small characters; from a distance it still
  looks like the picture, up close the characters are sharp;
- `s`, then with the arrows size 8 and 22, and the looks `cutout` and `single`: the panel stays
  open and each change shows within a second;
- `livery ascii PACK chars=kana effect=fall`: streams of katakana run down over the picture, and
  watched for a minute no column runs the same stream again; with a window maximized over it the
  GPU use in Task Manager drops;
- switching to other packs and back is as fast as with plain pictures;
- `livery ascii new xmas tree` and switch to it: the tree turns, snow falls; with a window
  maximized over it the GPU use in Task Manager drops;
- `s`, off: the plain picture is back.

**A Wallpaper Engine scene in characters** (engine `we` only): `livery ascii PACK on` on a pack
whose wallpaper is a WE scene, then switch to it. Check:
- the scene moves in characters, at its own pace; the taskbar on that monitor stays where it is;
- a right-click on the desktop of that monitor opens the desktop menu (clicks go through);
- switching away from it: the characters keep moving for a moment, then hold still (never a grey
  or black screen) until the next picture fades in; once that pack has been on screen for half a
  minute with no window over it, switching to it from the scene goes straight into it;
- switching back to it: the old picture holds for about a second, then the moving characters fade
  in; no still of the plain scene, and no flash of characters over the windows, in between;
- while another pack is on, `livery-live.exe` is still in Task Manager (it waits hidden) and uses
  next to no CPU;
- with a window maximized over it the CPU use of `livery-live.exe` in Task Manager drops.

## 5. Report

- Every point where you **stopped or guessed**.
- **Full text** of every error (screenshot or copied text, complete), and the files
  `state\board.log` and `state\listen.log` from `%APPDATA%\livery`.
- What looked **good** / **bad** (flicker, wrong colors, slow transitions).
- Setup: number of monitors, keyboard, Wallpaper Engine yes/no.

## Uninstall

The installer: Windows Settings -> Apps -> livery -> Uninstall. From source, in the `livery`
folder in PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File install.ps1 -Uninstall -RemoveSettings
```

Both restore the apps' colors and remove the logon task and the PATH entry. Your packs stay in
`%APPDATA%\livery` unless you use `-RemoveSettings` (or delete that folder). The source install
leaves Python in place.
