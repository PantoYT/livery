//! livery-live: a Wallpaper Engine scene drawn in characters while it plays.
//!
//! WE keeps playing the scene. This program puts a window right above it on one monitor (below
//! every app and the taskbar) with livery's live page in WebView2, and hands that page the desktop as WE draws it: a Windows.Graphics.Capture of the desktop
//! window (Progman: WE's wallpaper and the icons; no taskbar, no app windows, no mouse pointer),
//! shrunk on the GPU and passed in shared memory.
//!
//!     livery-live --rect X,Y,W,H --url URL [--lod N] [--mask X,Y,W,H] [--data DIR]
//!
//! The listener starts it for a screen whose pack shows a WE scene in characters; the page asks
//! it to quit when that screen shows something else or the listener is gone. The window stays
//! hidden until the page has drawn its first frame.
//!
//! Exit codes: 0 asked to quit, 1 no window or no WebView2, 2 bad arguments, 3 the displays
//! changed, 4 the desktop window went away (Explorer restarted), 5 the capture didn't start.

mod capture;

use std::num::NonZeroIsize;
use std::path::PathBuf;
use std::ptr::{null, null_mut};
use webview2_com::Microsoft::Web::WebView2::Win32::{
    COREWEBVIEW2_SHARED_BUFFER_ACCESS_READ_ONLY, ICoreWebView2_17, ICoreWebView2Environment12, ICoreWebView2SharedBuffer,
};
use windows::core::{HSTRING, Interface, PCWSTR};
use windows_sys::Win32::Foundation::*;
use windows_sys::Win32::Graphics::Gdi::*;
use windows_sys::Win32::System::LibraryLoader::GetModuleHandleW;
use windows_sys::Win32::UI::HiDpi::*;
use windows_sys::Win32::UI::WindowsAndMessaging::*;
use windows_sys::core::BOOL;
use wry::dpi::{PhysicalPosition, PhysicalSize};
use wry::raw_window_handle::{HandleError, HasWindowHandle, RawWindowHandle, Win32WindowHandle, WindowHandle};
use wry::{Rect, WebContext, WebViewBuilder, WebViewBuilderExtWindows, WebViewExtWindows};

const WM_APP_READY: u32 = WM_APP + 1; // the page wants frames: hand it the buffers (once), start the capture
const WM_APP_FRAME: u32 = WM_APP + 2; // a frame is in a buffer
const WM_APP_SHOWN: u32 = WM_APP + 3; // the page has drawn a frame to show: show the window
const WM_APP_QUIT: u32 = WM_APP + 4; // the page asks to quit (the listener is gone)
const WM_APP_GONE: u32 = WM_APP + 5; // the captured desktop window closed
const WM_APP_HIDE: u32 = WM_APP + 6; // this screen shows something else now: hide, stop the capture, wait

const USAGE: &str = "livery-live --rect X,Y,W,H --url URL [--lod N] [--mask X,Y,W,H] [--data DIR]";

struct Args {
    rect: [i32; 4],
    url: String,
    lod: u32,
    mask: Option<capture::Mask>,
    data: PathBuf,
}

fn four<T: std::str::FromStr>(v: &str, what: &str) -> Result<[T; 4], String> {
    let p: Vec<T> = v.split(',').map(|s| s.trim().parse()).collect::<Result<_, _>>().map_err(|_| format!("{what}: {v:?}"))?;
    p.try_into().map_err(|_| format!("{what} takes four numbers: {v:?}"))
}

fn parse(mut it: impl Iterator<Item = String>) -> Result<Args, String> {
    let (mut rect, mut url, mut lod, mut mask, mut data) = (None, None, 1, None, None);
    while let Some(a) = it.next() {
        let mut value = || it.next().ok_or(format!("{a} needs a value"));
        match a.as_str() {
            "--rect" => rect = Some(four::<i32>(&value()?, "--rect")?),
            "--url" => url = Some(value()?),
            "--lod" => lod = value()?.parse().map_err(|_| "--lod takes 0 to 4".to_string())?,
            "--mask" => {
                let [x, y, w, h] = four::<u32>(&value()?, "--mask")?;
                mask = Some(capture::Mask { x, y, w, h });
            }
            "--data" => data = Some(PathBuf::from(value()?)),
            _ => return Err(format!("unknown argument {a:?}")),
        }
    }
    let rect = rect.ok_or("--rect is missing")?;
    if rect[2] <= 0 || rect[3] <= 0 || lod > 4 {
        return Err("--rect needs a width and a height, --lod at most 4".into());
    }
    Ok(Args {
        rect,
        url: url.ok_or("--url is missing")?,
        lod,
        mask,
        data: data.unwrap_or_else(|| std::env::temp_dir().join("livery-live-webview2")),
    })
}

struct Handle(HWND);

impl HasWindowHandle for Handle {
    fn window_handle(&self) -> Result<WindowHandle<'_>, HandleError> {
        let raw = NonZeroIsize::new(self.0 as isize).ok_or(HandleError::Unavailable)?;
        Ok(unsafe { WindowHandle::borrow_raw(RawWindowHandle::Win32(Win32WindowHandle::new(raw))) })
    }
}

fn wide(s: &str) -> Vec<u16> {
    s.encode_utf16().chain(Some(0)).collect()
}

unsafe extern "system" fn proc(h: HWND, m: u32, w: WPARAM, l: LPARAM) -> LRESULT {
    match m {
        WM_DESTROY => {
            unsafe { PostQuitMessage(0) };
            0
        }
        // the rectangle is the monitor's: the listener starts this again where the monitor is now
        WM_DISPLAYCHANGE => {
            unsafe { PostQuitMessage(3) };
            0
        }
        WM_MOUSEACTIVATE => MA_NOACTIVATE as LRESULT,
        WM_ERASEBKGND => 1,
        _ => unsafe { DefWindowProcW(h, m, w, l) },
    }
}

struct Find {
    rect: RECT,
    found: HWND,
}

unsafe extern "system" fn child(h: HWND, l: LPARAM) -> BOOL {
    let f = unsafe { &mut *(l as *mut Find) };
    let mut buf = [0u16; 64];
    let n = unsafe { GetClassNameW(h, buf.as_mut_ptr(), 64) } as usize;
    if String::from_utf16_lossy(&buf[..n]).starts_with("WPEDesktop") {
        let mut r = RECT { left: 0, top: 0, right: 0, bottom: 0 };
        unsafe { GetWindowRect(h, &mut r) };
        if r.right.min(f.rect.right) > r.left.max(f.rect.left) && r.bottom.min(f.rect.bottom) > r.top.max(f.rect.top) {
            f.found = h;
        }
    }
    1
}

unsafe extern "system" fn top(h: HWND, l: LPARAM) -> BOOL {
    unsafe { EnumChildWindows(h, Some(child), l) };
    1
}

/// The desktop window: the top-level window that carries WE's wallpaper on that monitor
/// (Progman since Windows 11 24H2, a WorkerW before), else Progman.
fn desktop(rect: RECT) -> HWND {
    let mut f = Find { rect, found: null_mut() };
    unsafe { EnumWindows(Some(top), &mut f as *mut Find as LPARAM) };
    if f.found.is_null() {
        unsafe { FindWindowW(wide("Progman").as_ptr(), null()) }
    } else {
        unsafe { GetAncestor(f.found, GA_ROOT) }
    }
}

/// Put this window right above the desktop, below every app. SetWindowPos puts it behind the
/// window it is inserted after, so after the one right above the desktop. A window of a process
/// with more rights than this one can't be ordered against (access denied), and after logon an
/// elevated app's hidden helper window often sits right there (FanControl, a hardware monitor):
/// then after the next one up. Returns how many windows it went past, or None when there is no
/// window to go after: this one is there already, or only topmost windows are above the desktop.
unsafe fn place_low(me: HWND, desk: HWND, flags: u32) -> Option<usize> {
    let mut above = unsafe { GetWindow(desk, GW_HWNDPREV) };
    for passed in 0..256 {
        if above.is_null() || above == me || unsafe { GetWindowLongW(above, GWL_EXSTYLE) } as u32 & WS_EX_TOPMOST != 0 {
            return None;
        }
        if unsafe { SetWindowPos(me, above, 0, 0, 0, 0, flags) } != 0 {
            return Some(passed);
        }
        above = unsafe { GetWindow(above, GW_HWNDPREV) };
    }
    None
}

/// Keep this window the lowest one above the desktop. A taskbar that Explorer takes for covered
/// by a full-screen window loses "topmost" and is put right above the desktop, which would be
/// under this window; so whatever sits right above the desktop goes above this window.
unsafe fn keep_low(me: HWND, desk: HWND) {
    unsafe { place_low(me, desk, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE) };
}

/// Show this window where keep_low keeps it, in one step. Shown first and moved down after, it
/// was on top of every window for a moment: a flash of characters over livery's glass and the apps.
unsafe fn show_low(me: HWND, desk: HWND) {
    let flags = SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW;
    match unsafe { place_low(me, desk, flags) } {
        Some(0) => {}
        Some(n) => println!("shown above {n} window(s) of a process with more rights, right above the desktop"),
        None => unsafe {
            SetWindowPos(me, null_mut(), 0, 0, 0, 0, flags | SWP_NOZORDER);
        },
    }
}

fn main() {
    let a: Vec<String> = std::env::args().skip(1).collect();
    if a.first().is_some_and(|s| s == "--version") {
        println!("livery-live {}", env!("CARGO_PKG_VERSION"));
        return;
    }
    let args = match parse(a.into_iter()) {
        Ok(v) => v,
        Err(e) => {
            eprintln!("{e}\n{USAGE}");
            std::process::exit(2);
        }
    };
    std::process::exit(unsafe { run(args) });
}

unsafe fn run(args: Args) -> i32 {
    let [x, y, w, h] = args.rect;
    unsafe {
        SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
        let _ = windows::Win32::System::Com::CoInitializeEx(None, windows::Win32::System::Com::COINIT_APARTMENTTHREADED);
        let hinst = GetModuleHandleW(null());
        let cls = wide("liveryLive");
        let wc = WNDCLASSW {
            style: 0,
            lpfnWndProc: Some(proc),
            cbClsExtra: 0,
            cbWndExtra: 0,
            hInstance: hinst,
            hIcon: null_mut(),
            hCursor: LoadCursorW(null_mut(), IDC_ARROW),
            hbrBackground: GetStockObject(BLACK_BRUSH) as HBRUSH,
            lpszMenuName: null(),
            lpszClassName: cls.as_ptr(),
        };
        RegisterClassW(&wc);
        let title = wide("livery live");
        // not shown yet: the page shows it once its first frame is drawn. Layered and transparent:
        // clicks go through to the desktop under it (its icons, its menu), as through livery's glass.
        let hwnd = CreateWindowExW(
            WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
            cls.as_ptr(),
            title.as_ptr(),
            WS_POPUP,
            x,
            y,
            w,
            h,
            null_mut(),
            null_mut(),
            hinst,
            null(),
        );
        if hwnd.is_null() {
            eprintln!("no window: {}", std::io::Error::last_os_error());
            return 1;
        }
        // Not excluded from screen capture: the capture below is of the desktop window alone, which
        // never holds this one, while livery's glass over a switch, its posters and the user's own
        // screenshots must see the characters, not the scene under them.
        //
        // A window the size of the monitor looks like a full-screen game to Explorer, which then
        // drops that monitor's taskbar below it. This property, set before the window is shown,
        // tells the shell it is not one (ITaskbarList2::MarkFullscreenWindow, remarks).
        SetPropW(hwnd, wide("NonRudeHWND").as_ptr(), 1 as _);
        SetLayeredWindowAttributes(hwnd, 0, 255, LWA_ALPHA); // opaque: layered only for the clicks
        let desk = desktop(RECT { left: x, top: y, right: x + w, bottom: y + h });
        if desk.is_null() {
            eprintln!("no desktop window");
            return 4;
        }

        let mut ctx = WebContext::new(Some(args.data.clone()));
        let bounds = Rect { position: PhysicalPosition::new(0, 0).into(), size: PhysicalSize::new(w as u32, h as u32).into() };
        let me = hwnd as isize;
        let view = WebViewBuilder::new_with_web_context(&mut ctx)
            .with_url(&args.url)
            .with_bounds(bounds)
            .with_background_color((0, 0, 0, 255))
            .with_focused(false)
            .with_devtools(cfg!(debug_assertions))
            .with_additional_browser_args("--disable-features=msWebOOUI,msPdfOOUI,msSmartScreenProtection")
            .with_ipc_handler(move |req| {
                let m = match req.body().as_str() {
                    "ready" => WM_APP_READY,
                    "shown" => WM_APP_SHOWN,
                    "hide" => WM_APP_HIDE,
                    "quit" => WM_APP_QUIT,
                    _ => return,
                };
                PostMessageW(me as HWND, m, 0, 0);
            })
            .build_as_child(&Handle(hwnd));
        let view = match view {
            Ok(v) => v,
            Err(e) => {
                eprintln!("WebView2 failed: {e}");
                return 1;
            }
        };

        // where this monitor sits in the desktop window
        let mut dr = RECT { left: 0, top: 0, right: 0, bottom: 0 };
        GetWindowRect(desk, &mut dr);
        let (ox, oy) = ((x - dr.left).max(0) as u32, (y - dr.top).max(0) as u32);
        let (sw, sh) = capture::size_at(w as u32, h as u32, args.lod);
        println!(
            "{w}x{h} at {x},{y}; desktop window {}x{}, monitor at {ox},{oy}; frames {sw}x{sh}",
            dr.right - dr.left,
            dr.bottom - dr.top
        );

        let mut buffers: Vec<ICoreWebView2SharedBuffer> = Vec::new();
        let mut slots = [0usize; 2];
        let mut cap: Option<capture::Capture> = None;
        let mut shown = false;
        let mut code = 0;
        SetTimer(hwnd, 1, 500, None);
        let mut msg: MSG = std::mem::zeroed();
        while GetMessageW(&mut msg, null_mut(), 0, 0) > 0 {
            if msg.hwnd != hwnd {
                TranslateMessage(&msg);
                DispatchMessageW(&msg);
                continue;
            }
            match msg.message {
                WM_APP_FRAME => {
                    let json = HSTRING::from(format!("{{\"slot\":{},\"seq\":{}}}", msg.wParam, msg.lParam));
                    let _ = view.webview().PostWebMessageAsJson(PCWSTR(json.as_ptr()));
                }
                WM_APP_READY if cap.is_none() => {
                    let mut setup = || -> windows::core::Result<capture::Capture> {
                        // the buffers once: the page keeps them while the window waits hidden
                        if buffers.is_empty() {
                            let env: ICoreWebView2Environment12 = view.environment().cast()?;
                            let wv: ICoreWebView2_17 = view.webview().cast()?;
                            for (k, slot) in slots.iter_mut().enumerate() {
                                let b = env.CreateSharedBuffer((sw * sh * 4) as u64)?;
                                let mut p: *mut u8 = null_mut();
                                b.Buffer(&mut p)?;
                                *slot = p as usize;
                                let info = HSTRING::from(format!("{{\"slot\":{k},\"w\":{sw},\"h\":{sh}}}"));
                                wv.PostSharedBufferToScript(
                                    &b,
                                    COREWEBVIEW2_SHARED_BUFFER_ACCESS_READ_ONLY,
                                    PCWSTR(info.as_ptr()),
                                )?;
                                buffers.push(b);
                            }
                        }
                        capture::start(capture::Setup {
                            window: windows::Win32::Foundation::HWND(desk),
                            ox,
                            oy,
                            mw: w as u32,
                            mh: h as u32,
                            lod: args.lod,
                            mask: args.mask,
                            slots,
                            done: Box::new(move |slot, seq| {
                                PostMessageW(me as HWND, WM_APP_FRAME, slot, seq as isize);
                            }),
                            gone: Box::new(move || {
                                PostMessageW(me as HWND, WM_APP_GONE, 0, 0);
                            }),
                        })
                    };
                    match setup() {
                        Ok(c) => cap = Some(c),
                        Err(e) => {
                            eprintln!("the capture didn't start: {e}");
                            code = 5;
                            break;
                        }
                    }
                }
                WM_APP_SHOWN if !shown => {
                    shown = true;
                    show_low(hwnd, desk);
                }
                // Another pack on this screen: the window waits hidden, with its WebView2 warm, so
                // coming back to the scene takes a fraction of a second instead of two.
                WM_APP_HIDE => {
                    shown = false;
                    ShowWindow(hwnd, SW_HIDE);
                    cap = None;
                }
                WM_TIMER => {
                    if IsWindow(desk) == 0 {
                        code = 4;
                        break;
                    }
                    if shown && IsWindowVisible(hwnd) == 0 {
                        // shown, yet hidden: showing it failed, or something else hid it
                        println!("the window was hidden though the page shows it: shown again");
                        show_low(hwnd, desk);
                    } else if shown {
                        keep_low(hwnd, desk);
                    }
                }
                WM_APP_QUIT => break,
                WM_APP_GONE => {
                    code = 4;
                    break;
                }
                _ => {
                    TranslateMessage(&msg);
                    DispatchMessageW(&msg);
                }
            }
        }
        if msg.message == WM_QUIT {
            code = msg.wParam as i32;
        }
        drop(cap);
        ShowWindow(hwnd, SW_HIDE);
        code
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn args(s: &str) -> Result<Args, String> {
        parse(s.split_whitespace().map(String::from))
    }

    #[test]
    fn arguments() {
        let a = args("--rect -2560,-288,2560,1440 --url http://127.0.0.1:9003/live --mask 2204,1354,356,38").unwrap();
        assert_eq!(a.rect, [-2560, -288, 2560, 1440]);
        assert_eq!(a.lod, 1);
        assert!(a.mask.is_some_and(|m| (m.x, m.y, m.w, m.h) == (2204, 1354, 356, 38)));
        assert!(args("--url x").is_err(), "no rectangle");
        assert!(args("--rect 0,0,100 --url x").is_err(), "three numbers");
        assert!(args("--rect 0,0,0,100 --url x").is_err(), "no width");
        assert!(args("--rect 0,0,10,10 --url x --lod 9").is_err(), "lod too big");
        assert!(args("--rect 0,0,10,10 --url x --what").is_err(), "unknown argument");
        assert!(args("--rect 0,0,10,10 --url").is_err(), "a flag without its value");
    }

    #[test]
    fn sizes() {
        assert_eq!(capture::size_at(2560, 1440, 1), (1280, 720));
        assert_eq!(capture::size_at(1920, 1080, 0), (1920, 1080));
        assert_eq!(capture::size_at(3, 3, 4), (1, 1));
    }
}
