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
_DESKTOP_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}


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


class Glass:
    """glass = Glass(rect); glass.open() → True if it is up; ...reload...; glass.fade(350)."""

    WM_APP_FADE = 0x8001

    def __init__(self, rect: tuple[int, int, int, int]):
        import threading
        self.rect = rect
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
        threading.Thread(target=self._run, args=(host, w, h, bgra), daemon=True).start()
        return self.ready.wait(3) and self.hwnd is not None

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

    def _run(self, host: int, w: int, h: int, bgra: bytes) -> None:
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

        def proc(hwnd, msg, wparam, lparam):
            if msg == 0x000F:  # WM_PAINT
                ps = PAINTSTRUCT()
                dc = user32.BeginPaint(hwnd, ctypes.byref(ps))
                gdi32.BitBlt(dc, 0, 0, w, h, mdc, 0, 0, 0x00CC0020)
                user32.EndPaint(hwnd, ctypes.byref(ps))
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
            # SetWindowPos puts hwnd BEHIND insert_after, so insert after the window above host.
            user32.GetWindow.restype = wintypes.HWND
            user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
            above = user32.GetWindow(host, 3)  # GW_HWNDPREV
            user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                            ctypes.c_int, ctypes.c_int, wintypes.UINT]
            user32.SetWindowPos(hwnd, above or wintypes.HWND(1), 0, 0, 0, 0,
                                0x0001 | 0x0002 | 0x0010 | 0x0040)  # NOSIZE|NOMOVE|NOACTIVATE|SHOWWINDOW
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
            user32.UnregisterClassW(cls_name, hinst)
        finally:
            self.hwnd = None
            self.done.set()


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
