"""palette — a termwall palette computed from a wallpaper image.

    python palette.py IMAGE [--compare bg=#.. accent=#.. ...]   # proposed palette
    python palette.py selftest

Image: a Workshop wallpaper preview (preview.gif/jpg/png) or any picture. GIFs are sampled
over several frames, since an animated scene changes colors. Windows decodes the image
(System.Drawing through PowerShell) — no Python dependencies.

How: pixels → OKLab (distance ≈ what the eye sees) → k-means → roles:
  bg        the darkest large group, pushed down to terminal darkness, almost no hue
  accent    best chroma² × √share — a small but vivid spot (eyes) beats a big grey area,
            and a single noisy pixel wins nothing
  secondary a second vivid group with a different hue; without one — a darker accent
  text/dim/faint  from the background hue at fixed lightness
Finally contrast: accent and text are lightened until they read well on the background.
"""

from __future__ import annotations

import base64
import json
import math
import subprocess
import sys

# ─── OKLab ↔ sRGB (Björn Ottosson) ───────────────────────────────────────────

def _lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _gam(c: float) -> float:
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def rgb_to_oklab(rgb) -> tuple[float, float, float]:
    r, g, b = (_lin(v / 255) for v in rgb)
    l = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    return (0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
            1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
            0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s)


def _oklab_to_linear(L, a, b):
    l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3
    return (4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
            -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
            -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s)


def lch_to_hex(L: float, C: float, h: float) -> str:
    """OKLCh → hex; chroma is reduced until the color fits in sRGB."""
    L = min(max(L, 0.0), 1.0)
    for _ in range(40):
        lin = _oklab_to_linear(L, C * math.cos(h), C * math.sin(h))
        if all(-1e-4 <= v <= 1 + 1e-4 for v in lin):
            break
        C *= 0.9
    rgb = [round(min(max(_gam(min(max(v, 0.0), 1.0)), 0.0), 1.0) * 255) for v in lin]
    return "#{:02x}{:02x}{:02x}".format(*rgb)


def hex_to_lch(hx: str) -> tuple[float, float, float]:
    rgb = tuple(int(hx[i:i + 2], 16) for i in (1, 3, 5))
    L, a, b = rgb_to_oklab(rgb)
    return L, math.hypot(a, b), math.atan2(b, a)


def contrast(h1: str, h2: str) -> float:
    """WCAG 2.x contrast (1–21)."""
    def lum(hx):
        r, g, b = (_lin(int(hx[i:i + 2], 16) / 255) for i in (1, 3, 5))
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    a, b = sorted((lum(h1), lum(h2)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def delta(h1: str, h2: str) -> float:
    """Distance in OKLab ×100 (≈ ΔE: <2 indistinguishable, >10 clearly different)."""
    p = rgb_to_oklab(tuple(int(h1[i:i + 2], 16) for i in (1, 3, 5)))
    q = rgb_to_oklab(tuple(int(h2[i:i + 2], 16) for i in (1, 3, 5)))
    return 100 * math.dist(p, q)


# ─── pixels from an image ───────────────────────────────────────────────────

_PS = r"""
Add-Type -AssemblyName System.Drawing
$img = [System.Drawing.Image]::FromFile($env:LIVERY_IMG)
$n = 1
if ($img.FrameDimensionsList.Count -gt 0) {
  $fd = New-Object System.Drawing.Imaging.FrameDimension $img.FrameDimensionsList[0]
  $n = $img.GetFrameCount($fd)
}
$pick = [Math]::Min($n, 6)
$out = New-Object System.IO.MemoryStream
for ($k = 0; $k -lt $pick; $k++) {
  if ($n -gt 1) { $img.SelectActiveFrame($fd, [int]($k * $n / $pick)) | Out-Null }
  $bmp = New-Object System.Drawing.Bitmap 96, 96
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.InterpolationMode = 'HighQualityBilinear'
  $g.DrawImage($img, 0, 0, 96, 96)
  for ($y = 0; $y -lt 96; $y++) { for ($x = 0; $x -lt 96; $x++) {
    $c = $bmp.GetPixel($x, $y); $out.WriteByte($c.R); $out.WriteByte($c.G); $out.WriteByte($c.B) } }
  $g.Dispose(); $bmp.Dispose()
}
[Convert]::ToBase64String($out.ToArray())
"""


def load_pixels(path: str) -> list[tuple[int, int, int]]:
    import os
    env = {**os.environ, "LIVERY_IMG": str(path)}
    r = subprocess.run(["powershell", "-NoProfile", "-Command", _PS], capture_output=True,
                       text=True, env=env, timeout=120)
    if r.returncode != 0 or not r.stdout.strip():
        raise RuntimeError(f"could not read {path}: {r.stderr.strip()[:300]}")
    raw = base64.b64decode(r.stdout.strip())
    return [tuple(raw[i:i + 3]) for i in range(0, len(raw) - 2, 3)]


# ─── k-means ─────────────────────────────────────────────────────────────────

def kmeans(points, k: int = 10, iters: int = 25):
    """Deterministic k-means++ (no randomness: the next center is the farthest point)."""
    centers = [min(points, key=lambda p: p[0])]  # start from the darkest
    while len(centers) < k:
        centers.append(max(points, key=lambda p: min(math.dist(p, c) for c in centers)))
    for _ in range(iters):
        groups = [[] for _ in centers]
        for p in points:
            groups[min(range(len(centers)), key=lambda i: math.dist(p, centers[i]))].append(p)
        new = [tuple(sum(v) / len(g) for v in zip(*g)) if g else centers[i] for i, g in enumerate(groups)]
        if new == centers:
            break
        centers = new
    total = len(points)
    return [(c, len(g) / total) for c, g in zip(centers, groups) if g]


# ─── roles ───────────────────────────────────────────────────────────────────

def hue_gap(h1: float, h2: float) -> float:
    d = abs(h1 - h2) % (2 * math.pi)
    return min(d, 2 * math.pi - d)


def derive(pixels) -> dict:
    lab = [rgb_to_oklab(p) for p in pixels]
    clusters = []
    for (L, a, b), w in kmeans(lab):
        clusters.append({"L": L, "C": math.hypot(a, b), "h": math.atan2(b, a), "w": w})

    # background: the darkest group covering at least 5% (else the darkest overall)
    big = [c for c in clusters if c["w"] >= 0.05] or clusters
    base = min(big, key=lambda c: c["L"])
    bg_h = base["h"]
    bg_C = min(base["C"], 0.02)  # a terminal should be nearly neutral, with a slight tint

    # Colorful pixels are clustered SEPARATELY — otherwise small vivid spots (eyes on a
    # black-and-white drawing) vanish into grey groups. Share is relative to the whole image.
    chroma = [p for p in lab if math.hypot(p[1], p[2]) >= 0.04 and p[0] > 0.35]
    colorful = []
    if len(chroma) >= 0.0003 * len(lab):
        for (L, a, b), w in kmeans(chroma, k=max(1, min(6, len(chroma) // 20))):
            share = w * len(chroma) / len(lab)
            if share >= 0.0002:  # single noisy pixels drop out
                colorful.append({"L": L, "C": math.hypot(a, b), "h": math.atan2(b, a), "w": share})
    # accent: chroma² × √share — a vivid spot beats a big muted area
    colorful.sort(key=lambda c: c["C"] ** 2 * math.sqrt(c["w"]), reverse=True)
    if colorful:
        acc = colorful[0]
        acc_h, acc_C = acc["h"], max(acc["C"], 0.06)
        # a pale source (a washed-out anime still: C≈0.045) → a light terminal pastel; a saturated one (red,
        # magenta) → keep its chroma and lightness, within readability limits
        acc_L = 0.91 if acc["C"] < 0.08 else min(max(acc["L"], 0.72), 0.85)
    else:
        # no color in the image: the hue the greys lean towards (circular mean weighted by C × share)
        x = sum(c["C"] * c["w"] * math.cos(c["h"]) for c in clusters)
        y = sum(c["C"] * c["w"] * math.sin(c["h"]) for c in clusters)
        acc_h, acc_C, acc_L = math.atan2(y, x), 0.05, 0.91
    if bg_C < 0.004:  # background is practically grey — its "hue" is noise, use the accent's
        bg_h = acc_h

    # secondary: a different hue (≥ 35°), otherwise a darker accent
    others = [c for c in colorful[1:] if hue_gap(c["h"], acc_h) >= math.radians(35)]
    if others:
        sec_h, sec_C, sec_L = others[0]["h"], max(others[0]["C"], 0.05), 0.70
    else:
        sec_h, sec_C, sec_L = acc_h, acc_C * 0.55, 0.70

    theme = {
        "bg": lch_to_hex(0.205, bg_C, bg_h),
        "accent": lch_to_hex(acc_L, acc_C, acc_h),
        "secondary": lch_to_hex(sec_L, sec_C, sec_h),
        "text": lch_to_hex(0.69, min(bg_C + 0.012, 0.03), bg_h),
        "dim": lch_to_hex(0.43, min(bg_C + 0.01, 0.025), bg_h),
        "faint": lch_to_hex(0.265, bg_C, bg_h),
    }
    # readability: accent ≥ 6:1, secondary and text ≥ 4.5:1 on the background
    for key, need in (("accent", 6.0), ("secondary", 4.5), ("text", 4.5)):
        L, C, h = hex_to_lch(theme[key])
        while contrast(theme[key], theme["bg"]) < need and L < 0.98:
            L += 0.02
            theme[key] = lch_to_hex(L, C, h)
    return {"theme": theme, "clusters": sorted(clusters, key=lambda c: -c["w"]), "colorful": colorful}


# ─── CLI ─────────────────────────────────────────────────────────────────────

def selftest() -> int:
    ok = fail = 0

    def check(c, m):
        nonlocal ok, fail
        if c:
            ok += 1
        else:
            fail += 1
            print("  FAIL:", m)

    for hx in ("#171717", "#b5f4e7", "#7faca3", "#ff0000", "#0000ff", "#ffffff"):
        check(lch_to_hex(*hex_to_lch(hx)) == hx, f"OKLCh round trip: {hx}")
    check(abs(contrast("#000000", "#ffffff") - 21) < 0.01, "black/white contrast = 21")
    check(delta("#171717", "#171717") == 0, "delta of the same color = 0")
    check(lch_to_hex(0.9, 0.5, 2.0).startswith("#"), "out-of-gamut chroma is clipped")

    # synthetic image: 94% dark grey, 5% light grey, 1% green (eyes), 0.1% red (noise)
    px = [(24, 24, 26)] * 9400 + [(200, 200, 205)] * 490 + [(60, 220, 150)] * 100 + [(255, 0, 0)] * 10
    r = derive(px)
    t = r["theme"]
    _, _, h_acc = hex_to_lch(t["accent"])
    _, _, h_green = hex_to_lch("#3cdc96")
    check(hue_gap(h_acc, h_green) < math.radians(15), f"accent from the 1% green, not the 0.1% noise ({t['accent']})")
    check(hex_to_lch(t["bg"])[0] < 0.25, "dark background")
    check(contrast(t["accent"], t["bg"]) >= 7, "accent readable")
    check(contrast(t["text"], t["bg"]) >= 4.5, "text readable")
    gray = derive([(30, 30, 30)] * 500 + [(220, 220, 220)] * 500)
    check(all(v.startswith("#") and len(v) == 7 for v in gray["theme"].values()), "a colorless image still gives a palette")

    print(f"selftest: {ok}/{ok + fail} OK")
    return 0 if fail == 0 else 1


def main(argv) -> int:
    for s in (sys.stdout, sys.stderr):
        if s is not None and hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if argv[0] == "selftest":
        return selftest()
    r = derive(load_pixels(argv[0]))
    print("groups (share, lightness L, chroma C, color):")
    for c in r["clusters"]:
        print(f"  {c['w'] * 100:5.1f}%  L={c['L']:.2f}  C={c['C']:.3f}  {lch_to_hex(c['L'], c['C'], c['h'])}")
    print("colorful groups (accent candidates):")
    for c in r["colorful"]:
        print(f"  {c['w'] * 100:5.2f}%  L={c['L']:.2f}  C={c['C']:.3f}  {lch_to_hex(c['L'], c['C'], c['h'])}")
    ref = dict(a.split("=", 1) for a in argv[2:]) if len(argv) > 1 and argv[1] == "--compare" else {}
    print("\npalette:")
    for k, v in r["theme"].items():
        extra = ""
        if k in ref:
            extra = f"   reference {ref[k]}  delta {delta(v, ref[k]):4.1f}"
        print(f"  {k:10} {v}  contrast vs bg {contrast(v, r['theme']['bg']):4.1f}{extra}")
    print("\n" + json.dumps(r["theme"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
