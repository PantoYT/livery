"""Small previews of a pack's wallpaper for the board: a few thousand pixels drawn with
half-block characters (▀ — the top pixel is the text color, the bottom one the background),
so a terminal shows the actual picture in its real colors.

Where the pixels come from: an image pack's image; a video pack's frame (ffmpeg); a WE scene's
poster (the frame livery grabbed) or the Workshop preview; a web wallpaper's preview. Cached
in state/thumbs by source file + size, so the board only pays once per wallpaper.
"""

from __future__ import annotations

import base64
import hashlib
import os
import subprocess
from pathlib import Path

from .config import *  # noqa: F401,F403

THUMBS = STATE / "thumbs"
CREATE_NO_WINDOW = 0x08000000

# System.Drawing: crop the source to the target aspect (centered, like a wallpaper "fill"),
# scale with bicubic filtering, hand the RGB bytes back as base64.
_PS = r"""
Add-Type -AssemblyName System.Drawing
$img = [System.Drawing.Image]::FromFile($env:LIVERY_IMG)
$w = [int]$env:LIVERY_W; $h = [int]$env:LIVERY_H
$bmp = New-Object System.Drawing.Bitmap $w, $h
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.InterpolationMode = 'HighQualityBicubic'
$sr = $img.Width / $img.Height; $tr = [double]$env:LIVERY_AR
if ($sr -gt $tr) { $cw = [int]($img.Height * $tr); $src = New-Object System.Drawing.Rectangle ([int](($img.Width - $cw) / 2)), 0, $cw, $img.Height }
else { $ch = [int]($img.Width / $tr); $src = New-Object System.Drawing.Rectangle 0, ([int](($img.Height - $ch) / 2)), $img.Width, $ch }
$g.DrawImage($img, (New-Object System.Drawing.Rectangle 0, 0, $w, $h), $src, [System.Drawing.GraphicsUnit]::Pixel)
$out = New-Object byte[] ($w * $h * 3); $i = 0
for ($y = 0; $y -lt $h; $y++) { for ($x = 0; $x -lt $w; $x++) {
  $c = $bmp.GetPixel($x, $y); $out[$i] = $c.R; $out[$i + 1] = $c.G; $out[$i + 2] = $c.B; $i += 3 } }
$g.Dispose(); $bmp.Dispose(); $img.Dispose()
[Convert]::ToBase64String($out)
"""


def source_picture(pack: dict) -> Path | None:
    """A still picture that stands for the pack's main wallpaper, or None."""
    img = pack.get("image")
    if img and Path(img).is_file():
        return Path(img)
    vid = pack.get("video")
    if vid and Path(vid).is_file():
        frame = THUMBS / f"frame-{hashlib.sha1(vid.encode()).hexdigest()[:12]}.png"
        if not frame.exists():
            try:
                THUMBS.mkdir(parents=True, exist_ok=True)
                subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", "1", "-i", vid,
                                "-frames:v", "1", str(frame)], capture_output=True, timeout=60,
                               creationflags=CREATE_NO_WINDOW)
            except (OSError, subprocess.SubprocessError):
                pass
        if frame.exists():
            return frame
    wall = pack.get("wallpaper") or pack.get("web")
    if wall:
        from .switch import poster_path
        if pack.get("wallpaper") and poster_path(pack["wallpaper"]).exists():
            return poster_path(pack["wallpaper"])
        prev = next((p for p in sorted(Path(wall).parent.glob("preview.*"))
                     if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".gif")), None)
        if prev:
            return prev
    return None


def pixels(pack: dict, w: int, h: int, aspect: float | None = None) -> list[tuple[int, int, int]] | None:
    """w×h RGB pixels of the pack's wallpaper (cached), or None when there's no picture. The
    source is cropped to `aspect` (default w/h) — quadrant characters have tall pixels, so
    their grid is sampled at a different shape than the picture it shows."""
    src = source_picture(pack)
    if src is None:
        return None
    ar = aspect or w / h
    key = hashlib.sha1(f"{os.path.normcase(str(src))}|{src.stat().st_mtime_ns}|{w}x{h}|{ar:.4f}".encode()).hexdigest()[:16]
    cache = THUMBS / f"{key}.rgb"
    if cache.exists():
        raw = cache.read_bytes()
    else:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", _PS], capture_output=True, text=True,
                           env={**os.environ, "LIVERY_IMG": str(src), "LIVERY_W": str(w), "LIVERY_H": str(h),
                                "LIVERY_AR": f"{ar:.6f}"},
                           timeout=60, creationflags=CREATE_NO_WINDOW)
        if r.returncode != 0 or not r.stdout.strip():
            return None
        raw = base64.b64decode(r.stdout.strip())
        THUMBS.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(raw)
    if len(raw) != w * h * 3:
        return None
    return [tuple(raw[i:i + 3]) for i in range(0, len(raw), 3)]


# Quadrant block for each 2×2 mask: bit 8 top-left, 4 top-right, 2 bottom-left, 1 bottom-right.
QUADRANTS = " ▗▖▄▝▐▞▟▘▚▌▙▀▜▛█"


def quadrants(px: list[tuple[int, int, int]], w: int, h: int):
    """Rich Text, h/2 lines of w/2 characters: every character shows 2×2 pixels — twice the
    pixels of half blocks. A character has only two colors (text and background), so each
    2×2 block is split around its two most different pixels and both groups averaged."""
    from rich.text import Text

    def dist(a, b):
        return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2

    def mean(group):
        n = len(group)
        return tuple(sum(c[i] for c in group) // n for i in range(3))

    t = Text()
    for y in range(0, h - 1, 2):
        for x in range(0, w - 1, 2):
            q = [px[y * w + x], px[y * w + x + 1], px[(y + 1) * w + x], px[(y + 1) * w + x + 1]]
            a, b = max(((i, j) for i in range(4) for j in range(i + 1, 4)), key=lambda ij: dist(q[ij[0]], q[ij[1]]))
            mask, fg, bg = 0, [], []
            for k, c in enumerate(q):
                if dist(c, q[a]) <= dist(c, q[b]):
                    mask |= 8 >> k
                    fg.append(c)
                else:
                    bg.append(c)
            f = mean(fg)
            g = mean(bg) if bg else f
            t.append(QUADRANTS[mask], style=f"#{f[0]:02x}{f[1]:02x}{f[2]:02x} on #{g[0]:02x}{g[1]:02x}{g[2]:02x}")
        if y + 2 < h:
            t.append("\n")
    return t


def half_blocks(px: list[tuple[int, int, int]], w: int, h: int):
    """Rich Text, h/2 lines: each character is two pixels stacked (▀ fg = top, bg = bottom)."""
    from rich.text import Text
    t = Text()
    for y in range(0, h - 1, 2):
        for x in range(w):
            top, bot = px[y * w + x], px[(y + 1) * w + x]
            t.append("▀", style=f"#{top[0]:02x}{top[1]:02x}{top[2]:02x} on #{bot[0]:02x}{bot[1]:02x}{bot[2]:02x}")
        if y + 2 < h:
            t.append("\n")
    return t
