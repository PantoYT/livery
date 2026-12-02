livery 0.6.0, the first public release. Experimental, Windows 10/11 only.

One keypress re-themes the whole desk. A pack is a wallpaper plus six colors taken from it;
switching a pack changes the wallpaper on every monitor and recolors what follows the palette:
Discord, Spotify, Vivaldi, Firefox, Chrome, RGB through OpenRGB, a WLED strip, termwall, and
your own devices through plugins. Every part is optional; with nothing but Windows and a few
pictures it already works.

## Install

Download `livery-setup-0.6.0.exe` below and run it. No admin rights, and it brings its own
Python. The file isn't signed, so SmartScreen may warn: More info, then Run anyway. The extras
(termwall, Vencord, Spicetify, ffmpeg, folder-icons) are off until you tick them. Then open a new
terminal and type `livery`.

## ASCII

- A pack's own picture or video drawn in characters, live: small ones in the picture's own colors,
  so from a distance it is simply the picture. `s` in the board, or `livery ascii PACK on`.
  Characters are picked by shape, so contours and faces stay readable; size, colors, glow and the
  character set are settings of the pack. Off until you turn it on.
- Three animations made of characters, not converted from a video: a Christmas tree in falling
  snow, rain over a city, a solid that turns and becomes another one
  (`livery ascii new xmas tree`).
- It needs Wallpaper Engine or Lively; with the `windows` engine you get the plain picture. A
  picture is drawn once and costs nothing after that, and animations stop under a window that
  covers the monitor.

## termwall 3

- Works with the compiled termwall 3.x, and its installer extra starts termwall right away.
- A pack can have its own termwall layout, also your own grid of blocks.

## Known limits

- ASCII has been tried on one PC: Wallpaper Engine on an NVIDIA card. Reports from Lively and
  from AMD or Intel graphics are welcome.
- The app integrations patch other programs (Vencord's CSS, Spicetify, Vivaldi's `window.html`,
  Chrome's preferences). An update of one of them can break its colors until livery catches up;
  turning the app off in livery puts the original back.
- `TESTING.md` walks through everything in order, if you want to try it and tell what broke:
  github.com/PantoYT/livery/issues
