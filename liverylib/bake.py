"""Recording a WE scene into a seamless video loop, and making any video playable by the page.

WE's page runs in its own Chromium (CEF) build, which plays VP9 but not H.264 (the page
reports this at start: "h264=no vp9=probably"). So every video the page gets is WebM/VP9.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from . import config
from .config import *  # noqa: F401,F403
from .page import *  # noqa: F401,F403
from .switch import *  # noqa: F401,F403

FPS = 60               # WE draws scenes at 60+; 30 looked choppy
PROBE = (32, 18)       # frame size for finding the loop point (enough to see breathing)
SEAM_FRAMES = 30       # 0.5 s crossfade over the cut: scenes rarely come back exactly, 0.2 s showed
MIN_LOOP = 4.0         # seconds; shorter "loops" are usually a pause between two motions
SEARCH_START = 2.0     # seconds at the start of the recording where the loop may begin
LOW_PRIORITY = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)  # VP9 is CPU-heavy


class BakeError(Exception):
    pass


def ffmpeg_ok() -> bool:
    try:
        return subprocess.run(["ffmpeg", "-hide_banner", "-version"], capture_output=True,
                              timeout=10).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def vp9_args(crf: int = 18) -> list[str]:
    """VP9 for the page (WE's CEF has no H.264). NVENC has no VP9 encoder, so this runs on the CPU.
    CRF 18: at 30 anime gradients at 1440p turned blocky; a loop file of ~30 MB is fine locally."""
    return ["-c:v", "libvpx-vp9", "-b:v", "0", "-crf", str(crf), "-deadline", "good", "-cpu-used", "4",
            "-row-mt", "1", "-tile-columns", "2", "-pix_fmt", "yuv420p", "-an"]


def to_webm(src: Path, dst: Path) -> Path:
    """Any video → WebM/VP9 the page can play. A .webm is copied as it is."""
    import shutil
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.suffix.lower() == ".webm":
        shutil.copyfile(src, dst)
        return dst
    tmp = dst.with_name(dst.stem + ".tmp.webm")
    print(f"  converting {src.name} to VP9 (the page can't play H.264)…")
    r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), *vp9_args(),
                        str(tmp)], capture_output=True, text=True, timeout=3600, creationflags=LOW_PRIORITY)
    if r.returncode != 0 or not tmp.exists():
        raise BakeError(f"VP9 conversion failed: {r.stderr.strip()[-300:]}")
    tmp.replace(dst)
    return dst


def wait_uncovered(rect, wait: float) -> bool:
    import time
    import winwall
    end = time.monotonic() + wait
    if not winwall.covering_windows(rect):
        return True
    print(f"something covers the main monitor — show the desktop (Win+D), waiting up to {wait:.0f} s…")
    while time.monotonic() < end:
        time.sleep(0.5)
        if not winwall.covering_windows(rect):
            return True
    return False


def capture_monitor(size: tuple[int, int]) -> int:
    """ffmpeg's gfxcapture (Windows.Graphics.Capture) numbers monitors its own way — find the
    one with the main monitor's size. (ddagrab loses access after one frame while WE draws,
    and WGC can't capture WE's child window directly — so the whole monitor is recorded.)"""
    want = size[0] * size[1] * 4
    for i in range(6):
        r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                            f"gfxcapture=monitor_idx={i}:capture_cursor=0", "-frames:v", "1",
                            "-vf", "hwdownload,format=bgra", "-f", "rawvideo", "-"],
                           capture_output=True, timeout=30)
        if not r.stdout and i > 0:
            break  # past the last monitor
        if len(r.stdout) == want:
            return i
    raise BakeError(f"no gfxcapture monitor is {size[0]}×{size[1]} (ffmpeg 8+ needed)")


def h264_encoder() -> list[str]:
    """For the intermediate recording only: NVENC when the GPU has it (fast), else libx264."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                        "color=black:s=256x144:d=0.1", "-c:v", "h264_nvenc", "-f", "null", "-"],
                       capture_output=True, timeout=30)
    if r.returncode == 0:
        return ["-c:v", "h264_nvenc", "-preset", "p7", "-rc", "vbr", "-cq", "14", "-b:v", "0"]
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "14"]


def probe_frames(video: Path, size: tuple[int, int] = PROBE) -> list[bytes]:
    """The recording as tiny grey frames at a constant FPS (the same timing the loop uses)."""
    w, h = size
    r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(video),
                        "-vf", f"fps={FPS},scale={w}:{h}:flags=area,format=gray", "-f", "rawvideo", "-"],
                       capture_output=True, timeout=600)
    n = w * h
    return [r.stdout[i:i + n] for i in range(0, len(r.stdout) - n + 1, n)]


def frame_diff(a: bytes, b: bytes) -> int:
    from operator import sub
    return sum(map(abs, map(sub, a, b)))


def find_loop(frames: list[bytes], min_len: int, search: int, tail: int = SEAM_FRAMES) -> tuple[int, int, float]:
    """The loop [i, j): frame j looks like frame i AND moves like it (j+1 ~ i+1), so the cut
    lands on the same phase of every animation — no ghosting. `tail` frames after j must
    exist for the seam crossfade. Returns (i, j, mean difference per pixel, 0–255)."""
    n = len(frames)
    best = (0, 0, float("inf"))
    for i in range(0, min(search, n - 1)):
        for j in range(i + min_len, n - 1 - tail):
            d = frame_diff(frames[i], frames[j]) + frame_diff(frames[i + 1], frames[j + 1])
            if d < best[2]:
                best = (i, j, d)
    if best[2] == float("inf"):
        raise BakeError(f"recording too short for a {min_len / FPS:.0f} s loop")
    i, j, d = best
    return i, j, d / (2 * len(frames[0]))


def loop_filter(i: int, j: int, fade: int = SEAM_FRAMES) -> str:
    """Frames [i, j) as a loop. The segment [i, j+fade) plays from i+fade and its last `fade`
    frames crossfade into [i, i+fade) — output length j-i frames, ending where it starts."""
    return (f"[0:v]fps={FPS},trim=start_frame={i}:end_frame={j + fade},setpts=PTS-STARTPTS,split[a][b];"
            f"[a]trim=start_frame={fade},setpts=PTS-STARTPTS[x];"
            f"[b]trim=end_frame={fade},setpts=PTS-STARTPTS[y];"
            f"[x][y]xfade=transition=fade:duration={fade / FPS:.4f}:offset={(j - i - fade) / FPS:.4f},"
            f"format=yuv420p[v]")


def main_rect() -> tuple[int, int, int, int]:
    import winwall
    dw = winwall.DesktopWallpaper()
    try:
        return max(dw.monitors(), key=lambda m: m["area"])["rect"]
    finally:
        dw.close()


def record(name: str, rect, seconds: float, still_on=None) -> Path:
    """Record the main monitor. Stops (BakeError) when a window covers it or, with
    `still_on`, when that check says the pack is no longer on screen."""
    import time
    import winwall
    size = (rect[2] - rect[0], rect[3] - rect[1])
    raw = STATE / f"bake-{name}.mp4"
    idx = capture_monitor(size)
    print(f"  recording {seconds:.0f} s of {name} ({size[0]}×{size[1]}, monitor {idx})…")
    rec = subprocess.Popen(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                            f"gfxcapture=monitor_idx={idx}:capture_cursor=0:max_framerate={FPS}",
                            "-t", f"{seconds:.3f}", "-vf", "hwdownload,format=bgra,format=yuv420p",
                            *h264_encoder(), str(raw)], stdin=subprocess.DEVNULL, stderr=subprocess.PIPE)
    why = None
    while rec.poll() is None:
        time.sleep(0.5)
        if blocking := winwall.covering_windows(rect):
            why = f"a window covered the monitor ({', '.join(blocking[:3])})"
        elif still_on and not still_on():
            why = "another pack was switched on"
        if why:
            rec.terminate()
            rec.wait(10)
            raw.unlink(missing_ok=True)
            raise BakeError(why)
    err = rec.stderr.read().decode(errors="replace").strip() if rec.stderr else ""
    if rec.returncode != 0 or not raw.exists():
        raise BakeError(f"recording failed: {err[-300:]}")
    return raw


def bake(name: str, seconds: float = 40.0, auto: bool = False) -> str:
    """Record a WE scene pack from the screen and turn it into a seamless WebM loop in the
    livery project's videos/ — the pack then switches like an image (crossfade, no WE reload).

    CLI mode opens the scene if needed and waits for the desktop; auto mode (the listener)
    only records a scene that is already on screen and uncovered, and gives up quietly.
    Loses what a video can't do: mouse parallax, audio reaction, clocks."""
    import time
    data = load_packs()
    p = data["packs"].get(name)
    if p is None:
        raise BakeError(f"no pack {name!r}")
    wall = p.get("wallpaper")
    if not wall:
        raise BakeError(f"{name} has no WE scene to bake")
    if seconds < MIN_LOOP + SEARCH_START + 2:
        raise BakeError(f"record at least {MIN_LOOP + SEARCH_START + 2:.0f} s")
    exe = we_exe()
    rect = main_rect()

    def scene_on() -> bool:
        try:
            on = same_path(we_current(exe.parent / "config.json").get(data["monitor"], ""), wall)
            cur = json.loads(config.CURRENT.read_text(encoding="utf-8")).get("pack")
            return on and cur == name
        except (OSError, ValueError, RuntimeError, KeyError):
            return False

    if not auto and not same_path(we_current(exe.parent / "config.json").get(data["monitor"], ""), wall):
        print("  opening the scene in WE…")
        cover(p)
        subprocess.run(we_command(exe, data["monitor"], wall), check=False, timeout=30)
        time.sleep(10)  # scene load + WE's own fade-in
    if not auto and not wait_uncovered(rect, 60):
        raise BakeError("the main monitor stayed covered — nothing recorded")
    time.sleep(1.0)
    raw = record(name, rect, seconds, still_on=scene_on if auto else None)
    try:
        frames = probe_frames(raw)
        if len(frames) < 0.8 * seconds * FPS:  # a broken capture must never replace the scene
            raise BakeError(f"the recording has {len(frames)} frames instead of ~{seconds * FPS:.0f}")
        i, j, score = find_loop(frames, int(MIN_LOOP * FPS), int(SEARCH_START * FPS))
        out = ensure_project().parent / "videos" / f"{name}.webm"
        tmp = out.with_name(f"{name}.tmp.webm")
        print(f"  loop {i / FPS:.2f}–{j / FPS:.2f} s ({(j - i) / FPS:.2f} s, seam difference {score:.1f}/255); "
              "encoding VP9…")
        r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(raw),
                            "-filter_complex", loop_filter(i, j), "-map", "[v]", *vp9_args(), str(tmp)],
                           capture_output=True, text=True, timeout=1800, creationflags=LOW_PRIORITY)
        if r.returncode != 0 or not tmp.exists():
            raise BakeError(f"making the loop failed: {r.stderr.strip()[-300:]}")
        tmp.replace(out)
    finally:
        raw.unlink(missing_ok=True)
    data = load_packs()  # re-read: the listener may have saved meanwhile
    old = data["packs"][name].get("video")
    data["packs"][name]["video"] = out.as_posix()
    save_json(PACKS, validate(data))
    if old and not same_path(old, out.as_posix()) and Path(old).parent == out.parent:
        Path(old).unlink(missing_ok=True)  # an earlier loop of this pack (e.g. the H.264 one)
    note = f"{name}: {(j - i) / FPS:.1f} s loop, {out.stat().st_size / 1e6:.1f} MB"
    if score > 12:
        note += " — the scene doesn't repeat cleanly (random motion?); expect a soft seam"
    if not auto:  # on screen now → move it into the livery project right away
        try:
            cur = json.loads(config.CURRENT.read_text(encoding="utf-8")).get("pack")
        except (OSError, ValueError):
            cur = None
        if cur == name:
            write_current(name, data["packs"][name])
            note += "\n  wallpaper: " + apply_wallpaper(data["monitor"], data["packs"][name])
    return note


def cmd_bake(name: str, seconds: float = 40.0) -> None:
    if not ffmpeg_ok():
        sys.exit("baking needs ffmpeg 8+ on PATH")
    try:
        print(bake(name, seconds))
    except BakeError as e:
        sys.exit(f"{name}: {e}")


def unbake(name: str) -> None:
    data = load_packs()
    p = data["packs"].get(name)
    if p is None or not (p.get("video") and p.get("wallpaper")):
        sys.exit(f"{name!r} is not a baked scene")
    video = p.pop("video")
    p["autobake"] = False  # the listener would bake it again otherwise
    save_json(PACKS, validate(data))
    print(f"{name}: WE plays the scene again (the loop stays at {video}; `livery bake {name}` re-bakes)")
