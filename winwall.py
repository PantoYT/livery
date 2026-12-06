"""winwall — the Windows wallpaper on one monitor (IDesktopWallpaper via ctypes, no dependencies).

Why livery needs it: Wallpaper Engine briefly reveals the Windows wallpaper while reloading.
Before calling WE, the target pack's image or its background color goes underneath, so the
flash is no longer visible.

    python winwall.py list               # monitors: index, rectangle, current wallpaper
    python winwall.py set FILE [INDEX]   # largest monitor by default
    python winwall.py color #171717 [INDEX]
    python winwall.py covered            # windows covering the largest monitor

A WE pack can also have a poster: a full-quality frame of the live wallpaper (grab, below),
which goes underneath instead of a flat color.
"""

from __future__ import annotations

import ctypes
import struct
import sys
import uuid
from ctypes import wintypes
from pathlib import Path

CLSID_DesktopWallpaper = "C2CF3110-460E-4FC1-B9D0-8A1C0C9CC4BD"
IID_IDesktopWallpaper = "B92B56A9-8B55-4E14-9A89-0199BBB6F93B"
# vtable IDesktopWallpaper (shobjidl_core.h): 0-2 IUnknown, 3 SetWallpaper, 4 GetWallpaper,
# 5 GetMonitorDevicePathAt, 6 GetMonitorDevicePathCount, 7 GetMonitorRECT
SET_WALLPAPER, GET_WALLPAPER, PATH_AT, PATH_COUNT, GET_RECT = 3, 4, 5, 6, 7


class _GUID(ctypes.Structure):
    _fields_ = [("raw", ctypes.c_ubyte * 16)]


def _guid(s: str) -> _GUID:
    g = _GUID()
    ctypes.memmove(g.raw, uuid.UUID(s).bytes_le, 16)
    return g


class DesktopWallpaper:
    def __init__(self):
        self.ole32 = ctypes.OleDLL("ole32")
        try:
            self.ole32.CoInitializeEx(None, 0x2)  # COINIT_APARTMENTTHREADED
        except OSError:
            pass  # the thread already has another model — COM works anyway
        self.ptr = ctypes.c_void_p()
        self.ole32.CoCreateInstance(ctypes.byref(_guid(CLSID_DesktopWallpaper)), None, 0x17,
                                    ctypes.byref(_guid(IID_IDesktopWallpaper)), ctypes.byref(self.ptr))
        self.vtbl = ctypes.cast(self.ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]

    def _m(self, i, *argtypes, res=ctypes.HRESULT):
        return ctypes.WINFUNCTYPE(res, ctypes.c_void_p, *argtypes)(self.vtbl[i])

    def monitors(self) -> list[dict]:
        n = ctypes.c_uint()
        self._m(PATH_COUNT, ctypes.POINTER(ctypes.c_uint))(self.ptr, ctypes.byref(n))
        out = []
        for i in range(n.value):
            mid = wintypes.LPWSTR()
            self._m(PATH_AT, ctypes.c_uint, ctypes.POINTER(wintypes.LPWSTR))(self.ptr, i, ctypes.byref(mid))
            r = wintypes.RECT()
            self._m(GET_RECT, wintypes.LPCWSTR, ctypes.POINTER(wintypes.RECT))(self.ptr, mid.value, ctypes.byref(r))
            cur = wintypes.LPWSTR()
            try:
                self._m(GET_WALLPAPER, wintypes.LPCWSTR, ctypes.POINTER(wintypes.LPWSTR))(
                    self.ptr, mid.value, ctypes.byref(cur))
                wall = cur.value
            except OSError:
                wall = None
            out.append({"index": i, "id": mid.value, "rect": (r.left, r.top, r.right, r.bottom),
                        "area": (r.right - r.left) * (r.bottom - r.top), "wallpaper": wall})
            self.ole32.CoTaskMemFree(mid)
            if cur:
                self.ole32.CoTaskMemFree(cur)
        return out

    def set(self, path: str, index: int | None = None) -> dict:
        mons = self.monitors()
        mon = max(mons, key=lambda m: m["area"]) if index is None else mons[index]
        self._m(SET_WALLPAPER, wintypes.LPCWSTR, wintypes.LPCWSTR)(self.ptr, mon["id"], str(path))
        return mon

    def close(self):
        if self.ptr:
            ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(self.vtbl[2])(self.ptr)
            self.ptr = ctypes.c_void_p()


def solid_bmp(hex_color: str, path: Path) -> Path:
    """Solid-color 8×8 BMP (Windows stretches it over the whole monitor)."""
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    w = h = 8
    row = bytes((b, g, r)) * w  # 24 bit, 8×3 = 24 bytes — a multiple of 4, no padding
    pixels = row * h
    header = struct.pack("<2sIHHI", b"BM", 54 + len(pixels), 0, 0, 54)
    info = struct.pack("<IiiHHIIiiII", 40, w, h, 1, 24, 0, len(pixels), 2835, 2835, 0, 0)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header + info + pixels)
    return path


def _dpi_aware() -> None:
    """Physical pixels everywhere — IDesktopWallpaper reports monitor rects in them."""
    try:
        ctypes.windll.user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))  # per-monitor v2
    except (AttributeError, OSError):
        pass


# Desktop layers that are never "a window covering the wallpaper". The taskbar is always on
# top of the wallpaper anyway, so a poster that includes it looks the same once in place.
# liveryLive: livery-live, a WE scene drawn in characters right above the desktop (liverylib/live.py)
_DESKTOP_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "liveryLive"}


def covering_windows(rect: tuple[int, int, int, int]) -> list[str]:
    """Visible, non-minimized, non-cloaked top-level windows overlapping the rectangle
    (class names). Empty = the wallpaper on that monitor is fully in view."""
    _dpi_aware()
    user32 = ctypes.windll.user32
    dwm = ctypes.windll.dwmapi
    found: list[str] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            return True
        cloaked = ctypes.c_int()
        dwm.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), 4)  # DWMWA_CLOAKED
        if cloaked.value:
            return True
        cls = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, cls, 256)
        if cls.value in _DESKTOP_CLASSES:
            return True
        if user32.GetWindowLongW(hwnd, -20) & 0x20:  # WS_EX_TRANSPARENT: click-through overlay
            return True
        r = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        w = min(r.right, rect[2]) - max(r.left, rect[0])
        h = min(r.bottom, rect[3]) - max(r.top, rect[1])
        if w > 8 and h > 8:  # ignore hairline shadows and 1-px helper windows
            found.append(cls.value)
        return True

    user32.EnumWindows(each, 0)
    return found


_protos_done: list[bool] = []


def _gdi_protos() -> None:
    """Full prototypes for every GDI/user32 call this module makes, once per process. ctypes
    prototypes are process-wide: without them handles are 32-bit ints, and a 64-bit handle
    (common) fails with "int too long" — or worse, gets truncated."""
    if _protos_done:
        return
    u, g = ctypes.windll.user32, ctypes.windll.gdi32
    H, HDC, HGDI = wintypes.HANDLE, wintypes.HDC, wintypes.HGDIOBJ
    u.GetDC.restype, u.GetDC.argtypes = HDC, [wintypes.HWND]
    u.ReleaseDC.argtypes = [wintypes.HWND, HDC]
    g.CreateCompatibleDC.restype, g.CreateCompatibleDC.argtypes = HDC, [HDC]
    g.CreateCompatibleBitmap.restype, g.CreateCompatibleBitmap.argtypes = wintypes.HBITMAP, [HDC, ctypes.c_int, ctypes.c_int]
    g.SelectObject.restype, g.SelectObject.argtypes = HGDI, [HDC, HGDI]
    g.BitBlt.argtypes = [HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, HDC, ctypes.c_int, ctypes.c_int,
                         wintypes.DWORD]
    g.GetDIBits.argtypes = [HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p, ctypes.c_char_p,
                            wintypes.UINT]
    g.CreateDIBSection.restype = wintypes.HBITMAP
    g.CreateDIBSection.argtypes = [HDC, ctypes.c_char_p, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p), H,
                                   wintypes.DWORD]
    g.DeleteObject.argtypes = [HGDI]
    g.DeleteDC.argtypes = [HDC]
    i = ctypes.c_int
    g.GdiAlphaBlend.restype = wintypes.BOOL
    g.GdiAlphaBlend.argtypes = [HDC, i, i, i, i, HDC, i, i, i, i, wintypes.DWORD]
    u.InvalidateRect.argtypes = [wintypes.HWND, ctypes.c_void_p, wintypes.BOOL]
    _protos_done.append(True)


def grab(rect: tuple[int, int, int, int]) -> tuple[int, int, bytes]:
    """Screen pixels of a rectangle → (width, height, BGRA top-down)."""
    _dpi_aware()
    _gdi_protos()
    user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
    x, y, w, h = rect[0], rect[1], rect[2] - rect[0], rect[3] - rect[1]
    sdc = user32.GetDC(None)
    mdc = gdi32.CreateCompatibleDC(sdc)
    bmp = gdi32.CreateCompatibleBitmap(sdc, w, h)
    old = gdi32.SelectObject(mdc, bmp)
    try:
        if not gdi32.BitBlt(mdc, 0, 0, w, h, sdc, x, y, 0x00CC0020):  # SRCCOPY
            raise OSError("BitBlt failed")
        info = struct.pack("<IiiHHIIiiII", 40, w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        buf = ctypes.create_string_buffer(w * h * 4)
        if gdi32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.c_char_p(info), 0) != h:
            raise OSError("GetDIBits failed")
        return w, h, buf.raw
    finally:
        gdi32.SelectObject(mdc, old)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mdc)
        user32.ReleaseDC(None, sdc)


# ─── transition glass ────────────────────────────────────────────────────────
#
# Wallpaper Engine must reload to switch between a scene and anything else — that part can't
# be avoided. What can: seeing it. The glass is a still of the monitor laid INTO the wallpaper
# layer (a child of the window that holds WE's wallpaper windows, placed above them), so
# desktop icons and every app stay on top of it. WE reloads underneath; then the glass fades
# out and the new wallpaper appears through it — a crossfade instead of a cut.

def covered(rect: tuple[int, int, int, int], points: tuple[float, ...] = (0.2, 0.5, 0.8)) -> bool:
    """True when windows hide the wallpaper on that monitor at points spread over it, nine by default (a
    maximized app, say): then nobody sees a reload, and waiting to see the scene drawn would
    only hold up the next switch. The glass is click-through, so hit-testing goes past it."""
    _dpi_aware()
    user32 = ctypes.windll.user32
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    desktop = ("Progman", "WorkerW", "SHELLDLL_DefView", "SysListView32")
    l, t, r, b = rect
    for fx in points:
        for fy in points:
            hwnd = user32.WindowFromPoint(wintypes.POINT(int(l + (r - l) * fx), int(t + (b - t) * fy)))
            root = user32.GetAncestor(hwnd, 2) if hwnd else None  # GA_ROOT
            cls = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(root or hwnd, cls, 64)
            if not hwnd or cls.value in desktop or cls.value.startswith(("WPEDesktop", "liveryGlass", "liveryLive")):
                return False
    return True


def wallpaper_host(rect: tuple[int, int, int, int]) -> int | None:
    """The window holding WE's wallpaper window on that monitor (a WorkerW), or None."""
    _dpi_aware()
    user32 = ctypes.windll.user32
    user32.GetParent.restype = wintypes.HWND
    user32.GetParent.argtypes = [wintypes.HWND]
    found: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def child(hwnd, _):
        cls = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, cls, 64)
        if cls.value.startswith("WPEDesktop"):
            r = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(r))
            if min(r.right, rect[2]) - max(r.left, rect[0]) > 0 and min(r.bottom, rect[3]) - max(r.top, rect[1]) > 0:
                found.append(hwnd)
        return True

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def top(hwnd, _):
        user32.EnumChildWindows(hwnd, child, 0)
        return True

    user32.EnumWindows(top, 0)
    if not found:
        return None
    # The TOP-LEVEL window that carries WE's wallpaper (Progman on 24H2+, a WorkerW before).
    # The glass is an ordinary top-level window of ours placed right above it — never a child
    # of Explorer's window: a cross-process child ties both processes' input queues together,
    # and while WE rebuilt its windows that froze the listener (2026-09-30).
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    return user32.GetAncestor(found[0], 2)  # GA_ROOT


def hide_web_wallpaper(rect: tuple[int, int, int, int], wait: float = 0.3) -> int:
    """Hide WE's web wallpaper on that monitor (CEF's Chrome_WidgetWin_1 inside WE's
    WPEDesktopCEFWindow) right before WE replaces it with something else. Unloading a web
    wallpaper, WE detaches the CEF window first: for a few frames it is a top-level window at its
    old coordinates, now counted from the primary monitor's corner, so the old page flashed over
    every window there. Hidden first, it stays hidden. ShowWindowAsync: never waits on WE's
    thread. Returns how many windows went."""
    import time
    _dpi_aware()
    user32 = ctypes.windll.user32
    found: list[int] = []

    def overlaps(hwnd) -> bool:
        r = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        return min(r.right, rect[2]) - max(r.left, rect[0]) > 0 and min(r.bottom, rect[3]) - max(r.top, rect[1]) > 0

    def cls(hwnd) -> str:
        b = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, b, 64)
        return b.value

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def inner(hwnd, _):
        if cls(hwnd) == "Chrome_WidgetWin_1" and user32.IsWindowVisible(hwnd):
            found.append(hwnd)
        return True

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def child(hwnd, _):
        if cls(hwnd).startswith("WPEDesktopCEF") and overlaps(hwnd):
            user32.EnumChildWindows(hwnd, inner, 0)
        return True

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def top(hwnd, _):
        user32.EnumChildWindows(hwnd, child, 0)
        return True

    user32.EnumWindows(top, 0)
    for hwnd in found:
        user32.ShowWindowAsync(hwnd, 0)  # SW_HIDE
    end = time.monotonic() + wait
    while any(user32.IsWindowVisible(h) for h in found) and time.monotonic() < end:
        time.sleep(0.01)
    return len(found)


def place_low(hwnd, host, flags: int) -> bool:
    """Put hwnd right above host (the desktop window), below every app. SetWindowPos puts a
    window behind the one it is inserted after, so after the one right above host. A window of a
    process with more rights can't be ordered against (access denied), and after logon an elevated
    app's hidden helper window often sits right there: then after the next one up. False: no window
    to go after, only topmost ones are above host."""
    user32 = ctypes.windll.user32
    user32.GetWindow.restype = wintypes.HWND
    user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int, wintypes.UINT]
    above = user32.GetWindow(host, 3)  # GW_HWNDPREV
    for _ in range(256):
        if above == hwnd:  # there already: apply the flags (show it) where it is
            return bool(user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, flags | 0x0004))  # NOZORDER
        if not above or user32.GetWindowLongW(above, -20) & 0x8:  # WS_EX_TOPMOST
            return False
        if user32.SetWindowPos(hwnd, above, 0, 0, 0, 0, flags):
            return True
        above = user32.GetWindow(above, 3)
    return False


class Glass:
    """glass = Glass(rect); glass.open() → True if it is up; ...reload...; glass.fade(350).

    With a poster (a PNG of the new wallpaper, the monitor's size) the glass goes from the old
    picture to the poster right away (POSTER_MS) and later fades into the live scene, so a WE
    reload looks like an instant switch instead of the old wallpaper hanging on for seconds."""

    WM_APP_FADE = 0x8001
    WM_APP_POSTER = 0x8002
    POSTER_MS = 250

    def __init__(self, rect: tuple[int, int, int, int], poster=None, poster_ms: int | None = None):
        import threading
        self.rect = rect
        self.poster = poster
        self.poster_ms = self.POSTER_MS if poster_ms is None else max(1, int(poster_ms))
        self.hwnd = None
        self.ready = threading.Event()
        self.done = threading.Event()

    def open(self) -> bool:
        import threading
        host = wallpaper_host(self.rect)
        if not host:
            return False
        w, h, bgra = grab(self.rect)
        self.before = self._sig(bgra)
        art = None
        if self.poster:
            try:
                pw, ph, pb = read_png(Path(self.poster))
                art = pb if (pw, ph) == (w, h) else None  # another resolution: no poster, no stretching
            except (OSError, ValueError):
                art = None
        self.has_poster = art is not None
        threading.Thread(target=self._run, args=(host, w, h, bgra, art), daemon=True).start()
        up = self.ready.wait(3) and self.hwnd is not None
        if up and art is not None:
            ctypes.windll.user32.PostMessageW(self.hwnd, self.WM_APP_POSTER, self.poster_ms, 0)
        return up

    @staticmethod
    def _sig(bgra: bytes) -> bytes:
        return bytes(bgra[i] for i in range(0, len(bgra), 4099 * 4))  # ~1k samples

    def wait_changed(self, timeout: float = 3.0, min_diff: float = 6.0) -> float | None:
        """Watch UNDER the glass (it is excluded from capture) until the wallpaper there is
        clearly not the old one and not a flat loading frame; seconds waited, None on timeout."""
        import time
        t0 = time.monotonic()
        before = getattr(self, "before", b"")
        while time.monotonic() - t0 < timeout:
            _, _, px = grab(self.rect)
            s = self._sig(px)
            flat = max(s) - min(s) < 12 if s else True
            if not flat and before and sum(abs(a - b) for a, b in zip(s, before)) / len(s) > min_diff:
                return time.monotonic() - t0
            time.sleep(0.06)
        return None

    def fade(self, ms: int = 350) -> None:
        if self.hwnd:
            ctypes.windll.user32.PostMessageW(self.hwnd, self.WM_APP_FADE, max(0, int(ms)), 0)
            self.done.wait(ms / 1000 + 3)

    def _run(self, host: int, w: int, h: int, bgra: bytes, art: bytes | None = None) -> None:
        import time
        _dpi_aware()
        user32, gdi32, kernel32 = ctypes.windll.user32, ctypes.windll.gdi32, ctypes.windll.kernel32
        LRESULT = ctypes.c_ssize_t
        WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
        user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.DefWindowProcW.restype = LRESULT
        user32.CreateWindowExW.restype = wintypes.HWND
        user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                           ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND,
                                           wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
        _gdi_protos()

        class PAINTSTRUCT(ctypes.Structure):
            _fields_ = [("hdc", wintypes.HDC), ("fErase", wintypes.BOOL), ("rcPaint", wintypes.RECT),
                        ("fRestore", wintypes.BOOL), ("fIncUpdate", wintypes.BOOL), ("rgbReserved", ctypes.c_byte * 32)]

        class WNDCLASSW(ctypes.Structure):
            _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                        ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                        ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                        ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]

        mdc = gdi32.CreateCompatibleDC(None)
        info = struct.pack("<IiiHHIIiiII", 40, w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        bits = ctypes.c_void_p()
        hbmp = gdi32.CreateDIBSection(mdc, info, 0, ctypes.byref(bits), None, 0)
        ctypes.memmove(bits, bgra, len(bgra))
        old = gdi32.SelectObject(mdc, hbmp)
        fade = {"ms": 0, "t0": 0.0}
        blend = {"k": 0.0, "ms": 1, "t0": 0.0}  # how far the poster has come in over the old picture
        pdc = pbmp = pold = bdc = bbmp = bold = None
        if art is not None:
            pdc = gdi32.CreateCompatibleDC(None)
            pbits = ctypes.c_void_p()
            pbmp = gdi32.CreateDIBSection(pdc, info, 0, ctypes.byref(pbits), None, 0)
            ctypes.memmove(pbits, art, len(art))
            pold = gdi32.SelectObject(pdc, pbmp)
            # a frame of the crossfade is put together here and reaches the window in one blit:
            # drawn there in two steps (the still, then the poster over it), the half-drawn frame
            # (the old picture alone) showed now and then while other threads held Python
            bdc = gdi32.CreateCompatibleDC(None)
            bbits = ctypes.c_void_p()
            bbmp = gdi32.CreateDIBSection(bdc, info, 0, ctypes.byref(bbits), None, 0)
            bold = gdi32.SelectObject(bdc, bbmp)

        def proc(hwnd, msg, wparam, lparam):
            if msg == 0x000F:  # WM_PAINT
                ps = PAINTSTRUCT()
                dc = user32.BeginPaint(hwnd, ctypes.byref(ps))
                if pdc and blend["k"] >= 1:
                    gdi32.BitBlt(dc, 0, 0, w, h, pdc, 0, 0, 0x00CC0020)
                elif pdc and blend["k"] > 0:  # BLENDFUNCTION: AC_SRC_OVER, constant alpha
                    gdi32.BitBlt(bdc, 0, 0, w, h, mdc, 0, 0, 0x00CC0020)
                    gdi32.GdiAlphaBlend(bdc, 0, 0, w, h, pdc, 0, 0, w, h, int(255 * blend["k"]) << 16)
                    gdi32.BitBlt(dc, 0, 0, w, h, bdc, 0, 0, 0x00CC0020)
                else:
                    gdi32.BitBlt(dc, 0, 0, w, h, mdc, 0, 0, 0x00CC0020)
                user32.EndPaint(hwnd, ctypes.byref(ps))
                return 0
            if msg == self.WM_APP_POSTER:
                blend["ms"], blend["t0"] = max(1, int(wparam)), time.monotonic()
                user32.SetTimer(hwnd, 2, 15, None)
                return 0
            if msg == 0x0014:  # WM_ERASEBKGND: the bitmap covers everything
                return 1
            if msg == self.WM_APP_FADE:
                fade["ms"], fade["t0"] = int(wparam), time.monotonic()
                if fade["ms"] == 0:
                    user32.DestroyWindow(hwnd)
                else:
                    user32.SetTimer(hwnd, 1, 15, None)
                return 0
            if msg == 0x0113 and wparam == 2:  # the poster coming in
                blend["k"] = min(1.0, (time.monotonic() - blend["t0"]) * 1000 / blend["ms"])
                if blend["k"] >= 1:
                    user32.KillTimer(hwnd, 2)
                user32.InvalidateRect(hwnd, None, False)
                return 0
            if msg == 0x0113:  # WM_TIMER
                k = (time.monotonic() - fade["t0"]) * 1000 / fade["ms"]
                if k >= 1:
                    user32.KillTimer(hwnd, 1)
                    user32.DestroyWindow(hwnd)
                else:
                    user32.SetLayeredWindowAttributes(hwnd, 0, int(255 * (1 - k)), 2)  # LWA_ALPHA
                return 0
            if msg == 0x0002:  # WM_DESTROY
                user32.PostQuitMessage(0)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        cb = WNDPROC(proc)  # referenced until the loop ends
        hinst = kernel32.GetModuleHandleW(None)
        # A class of its own per glass: a shared class keeps the FIRST glass's window procedure,
        # which is gone once that glass closes — a second glass would call into freed memory.
        cls_name = f"liveryGlass{id(self)}"
        wc = WNDCLASSW(lpfnWndProc=cb, hInstance=hinst, lpszClassName=cls_name)
        user32.RegisterClassW(ctypes.byref(wc))
        WS_POPUP = 0x80000000
        # LAYERED | TRANSPARENT (click-through) | TOOLWINDOW (no taskbar button) | NOACTIVATE
        ex = 0x00080000 | 0x00000020 | 0x00000080 | 0x08000000
        hwnd = user32.CreateWindowExW(ex, cls_name, "livery glass", WS_POPUP, self.rect[0], self.rect[1],
                                      w, h, None, None, hinst, None)
        if hwnd:
            user32.SetLayeredWindowAttributes(hwnd, 0, 255, 2)
            # invisible to screen capture: livery's own grabs see what WE draws beneath it
            user32.SetWindowDisplayAffinity(wintypes.HWND(hwnd), 0x11)  # WDA_EXCLUDEFROMCAPTURE
            # Right above the desktop window that carries the wallpaper: every app stays on top.
            # Else at the bottom (behind the desktop, unseen), never above the apps.
            flags = 0x0001 | 0x0002 | 0x0010 | 0x0040  # NOSIZE|NOMOVE|NOACTIVATE|SHOWWINDOW
            if not place_low(hwnd, host, flags):
                user32.SetWindowPos(hwnd, wintypes.HWND(1), 0, 0, 0, 0, flags)  # HWND_BOTTOM
            user32.UpdateWindow(hwnd)
            self.hwnd = hwnd
        self.ready.set()
        if hwnd:
            msg = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        try:
            gdi32.SelectObject(mdc, old)
            gdi32.DeleteObject(hbmp)
            gdi32.DeleteDC(mdc)
            if pdc:
                gdi32.SelectObject(pdc, pold)
                gdi32.DeleteObject(pbmp)
                gdi32.DeleteDC(pdc)
                gdi32.SelectObject(bdc, bold)
                gdi32.DeleteObject(bbmp)
                gdi32.DeleteDC(bdc)
            user32.UnregisterClassW(cls_name, hinst)
        finally:
            self.hwnd = None
            self.done.set()


def read_png(path: Path) -> tuple[int, int, bytes]:
    """(w, h, BGRA) of an 8-bit RGB/RGBA PNG, standard library only. Any of PNG's five row
    filters; filters 1-4 are slow in pure Python, but write_png (the posters) uses none."""
    import zlib
    data = Path(path).read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    pos, idat, w, h, bpp = 8, [], 0, 0, 3
    while pos + 8 <= len(data):
        n, tag = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + n]
        if tag == b"IHDR":
            w, h, depth, ctype, _, _, interlace = struct.unpack(">IIBBBBB", body)
            if depth != 8 or ctype not in (2, 6) or interlace:
                raise ValueError("only 8-bit RGB/RGBA, not interlaced")
            bpp = 3 if ctype == 2 else 4
        elif tag == b"IDAT":
            idat.append(body)
        elif tag == b"IEND":
            break
        pos += 12 + n
    if not w:
        raise ValueError("no IHDR")
    raw = zlib.decompress(b"".join(idat))
    stride = w * bpp
    if len(raw) != h * (stride + 1):
        raise ValueError("truncated PNG")
    px = bytearray(h * stride)
    prev = bytearray(stride)
    for y in range(h):
        start = y * (stride + 1)
        f, row = raw[start], bytearray(raw[start + 1:start + 1 + stride])
        if f == 1:
            for i in range(bpp, stride):
                row[i] = (row[i] + row[i - bpp]) & 255
        elif f == 2:
            row = bytearray((a + b) & 255 for a, b in zip(row, prev))
        elif f == 3:
            for i in range(stride):
                row[i] = (row[i] + ((row[i - bpp] if i >= bpp else 0) + prev[i]) // 2) & 255
        elif f == 4:
            for i in range(stride):
                a, b, c = (row[i - bpp] if i >= bpp else 0), prev[i], (prev[i - bpp] if i >= bpp else 0)
                q = a + b - c
                pa, pb, pc = abs(q - a), abs(q - b), abs(q - c)
                row[i] = (row[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        elif f != 0:
            raise ValueError(f"bad PNG row filter {f}")
        px[y * stride:(y + 1) * stride] = row
        prev = row
    out = bytearray(w * h * 4)
    out[0::4], out[1::4], out[2::4] = px[2::bpp], px[1::bpp], px[0::bpp]
    out[3::4] = b"\xff" * (w * h)
    return w, h, bytes(out)


def write_png(path: Path, w: int, h: int, bgra: bytes) -> Path:
    """BGRA → 24-bit PNG, standard library only."""
    import zlib
    rgb = bytearray(w * h * 3)
    rgb[0::3], rgb[1::3], rgb[2::3] = bgra[2::4], bgra[1::4], bgra[0::4]
    stride = w * 3
    raw = b"".join(b"\x00" + bytes(rgb[i:i + stride]) for i in range(0, len(rgb), stride))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                    + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))
    tmp.replace(path)
    return path


def is_flat(bgra: bytes, step: int = 4099) -> bool:
    """A frame with (nearly) one color — WE still loading, paused, or showing the cover."""
    px = {bgra[i:i + 3] for i in range(0, len(bgra) - 3, step * 4)}
    return len(px) < 16


def main(argv) -> int:
    for s in (sys.stdout, sys.stderr):
        if s is not None and hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    dw = DesktopWallpaper()
    try:
        if not argv or argv[0] == "list":
            for m in dw.monitors():
                print(m["index"], m["rect"], m["wallpaper"])
        elif argv[0] == "set":
            m = dw.set(str(Path(argv[1]).resolve()), int(argv[2]) if len(argv) > 2 else None)
            print("set on", m["rect"])
        elif argv[0] == "covered":
            m = max(dw.monitors(), key=lambda m: m["area"])
            print(m["rect"], covering_windows(m["rect"]) or "clear")
        elif argv[0] == "color":
            p = solid_bmp(argv[1], Path(__file__).parent / "state" / f"solid-{argv[1].lstrip('#')}.bmp")
            m = dw.set(str(p), int(argv[2]) if len(argv) > 2 else None)
            print("set", argv[1], "on", m["rect"])
        else:
            print(__doc__)
            return 2
    finally:
        dw.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
