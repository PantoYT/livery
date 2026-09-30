# Testing livery

**livery** re-themes the whole desk with one key: the wallpaper, and under it the colors of
Discord, Spotify, the browser and the RGB lighting. The palette is computed from the
wallpaper by itself.

This is an early version (v0.1), tried on two PCs so far. **Your job is to break it** and
write down where you got stuck. Every "I didn't know what to type" is livery's bug, not
yours.

## 1. Install (about 5 minutes)

1. Unpack the ZIP (right-click → Extract All).
2. Open the `livery` folder, click the address bar at the top, type `powershell`, Enter.
3. Paste this into the blue window and press Enter:

   ```powershell
   powershell -ExecutionPolicy Bypass -File install.ps1
   ```

   Want videos as wallpapers too? Add ` -Ffmpeg` at the end.

The installer gets Python if you don't have it and asks a few questions:

| question | what to answer |
|---|---|
| Which one shows your wallpaper packs? | the number of the monitor you want wallpapers on (Enter = the biggest) |
| Engine | you have Wallpaper Engine → `we` (Enter, if it found it by itself) |
| Hotkey preset | Enter (`ctrl-alt` = Ctrl+Alt+1, 2, 3…) |
| termwall | Enter (skip) |
| Color your RGB with OpenRGB? | `y` only if you have OpenRGB (see step 4) |
| A picture for your first pack | paste the path of some picture (right-click the file → Copy as path) |

## 2. The basics (the most important part to test)

Open a **new** terminal window and type `livery` — the board opens.

- **`m`** — the menu with everything livery can do. Start there.
- **`i`** — a new pack from a picture. Make 2–3 packs from different pictures.
- **`a`** — a new pack from a Wallpaper Engine wallpaper (the number from its Workshop link,
  or Enter = what's on screen now).
- **Enter** — switch to the selected pack.
- **Ctrl+Alt+1, 2, 3…** — switching by hotkey, without the board.

Check:
- does the wallpaper change smoothly;
- do the palette's colors match the wallpaper (if not: `m` → "Recompute the palette");
- do the hotkeys still work after a restart.

## 3. Discord and Spotify (if you like)

They need add-ons:
- **Discord** needs [Vencord](https://vencord.dev);
- **Spotify** needs [Spicetify](https://spicetify.app).

Then in the board: **`m` → "Apps in the pack's colors"**; Enter on an app turns it on or
off. Discord changes colors right away; Spotify restarts once, then changes live. Turning
it off gives the app its own colors back.

## 4. RGB through OpenRGB (if you want to play)

1. Get OpenRGB: [openrgb.org](https://openrgb.org). Run it **as administrator** the first
   time (only then does it see the RAM).
2. In OpenRGB: **Settings → SDK Server → Start server**. Ideally also tick "Start at login"
   and "Start server" — but run only **one** OpenRGB.
3. Turn off RGB control in your vendor's app (Armoury Crate, iCUE, Gigabyte Control Center…),
   or whoever writes last wins.
4. In a terminal: `livery setup`, answer `y` to the OpenRGB question.

Switch packs: RAM, motherboard and fans should take the palette's accent color.

## 5. What to send back

- Every place where you **stopped or had to guess**.
- The **full text** of every error — a screenshot or the copied text, all of it.
- What looked **good** and what looked **bad** (flicker, wrong colors, slow transitions).
- Your setup: how many monitors, which keyboard, whether you have Wallpaper Engine.

## Uninstall

In the `livery` folder, in PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File install.ps1 -Uninstall -RemoveSettings
```

The apps get their own colors back, the autostart and the PATH entry are removed. Python
stays.
