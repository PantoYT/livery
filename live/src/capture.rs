//! Windows.Graphics.Capture of ONE window (the desktop, Progman), without the mouse pointer:
//! no taskbar, no other windows, no cursor in the frames. The monitor's part of each frame is
//! copied into a texture with mips, shrunk on the GPU (GenerateMips), read back at one mip level
//! and written into one of two shared buffers the page reads.

use std::sync::Mutex;
use windows::Foundation::TypedEventHandler;
use windows::Graphics::Capture::{Direct3D11CaptureFramePool, GraphicsCaptureItem, GraphicsCaptureSession};
use windows::Graphics::DirectX::Direct3D11::IDirect3DDevice;
use windows::Graphics::DirectX::DirectXPixelFormat;
use windows::Win32::Foundation::{HMODULE, HWND};
use windows::Win32::Graphics::Direct3D::D3D_DRIVER_TYPE_HARDWARE;
use windows::Win32::Graphics::Direct3D11::*;
use windows::Win32::Graphics::Dxgi::Common::{DXGI_FORMAT_B8G8R8A8_UNORM, DXGI_SAMPLE_DESC};
use windows::Win32::Graphics::Dxgi::IDXGIDevice;
use windows::Win32::System::WinRT::Direct3D11::{CreateDirect3D11DeviceFromDXGIDevice, IDirect3DDxgiInterfaceAccess};
use windows::Win32::System::WinRT::Graphics::Capture::IGraphicsCaptureItemInterop;
use windows::core::{IInspectable, Interface, Result};

/// A rectangle in the monitor's own pixels that gets the pixels mirrored from just above it
/// (the "Evaluation copy" watermark Explorer paints on the desktop).
#[derive(Clone, Copy)]
pub struct Mask {
    pub x: u32,
    pub y: u32,
    pub w: u32,
    pub h: u32,
}

struct Gpu {
    ctx: ID3D11DeviceContext,
    full: ID3D11Texture2D,
    srv: ID3D11ShaderResourceView,
    staging: ID3D11Texture2D,
}
// SAFETY: the context is only ever used from the frame pool's callback, one frame at a time
// (the Mutex), and the device is multithread protected.
unsafe impl Send for Gpu {}

pub struct Capture {
    _item: GraphicsCaptureItem,
    pool: Direct3D11CaptureFramePool,
    session: GraphicsCaptureSession,
}

/// Stopped at once when dropped: the frame pool's handler would otherwise keep it going.
impl Drop for Capture {
    fn drop(&mut self) {
        let _ = self.session.Close();
        let _ = self.pool.Close();
    }
}

pub struct Setup {
    pub window: HWND,
    /// The monitor's place inside the captured window, and its size.
    pub ox: u32,
    pub oy: u32,
    pub mw: u32,
    pub mh: u32,
    /// Mip level to read back: 0 = full size, 1 = half, ...
    pub lod: u32,
    pub mask: Option<Mask>,
    /// Two buffers of (mw >> lod) * (mh >> lod) * 4 bytes, BGRA.
    pub slots: [usize; 2],
    /// Called with (slot, sequence number) after a frame is in that slot.
    pub done: Box<dyn Fn(usize, u64) + Send + Sync>,
    /// Called when the captured window is gone (Explorer restarted).
    pub gone: Box<dyn Fn() + Send + Sync>,
}

pub fn size_at(mw: u32, mh: u32, lod: u32) -> (u32, u32) {
    ((mw >> lod).max(1), (mh >> lod).max(1))
}

pub fn start(s: Setup) -> Result<Capture> {
    unsafe {
        let mut device = None;
        let mut ctx = None;
        D3D11CreateDevice(
            None,
            D3D_DRIVER_TYPE_HARDWARE,
            HMODULE::default(),
            D3D11_CREATE_DEVICE_BGRA_SUPPORT,
            None,
            D3D11_SDK_VERSION,
            Some(&mut device),
            None,
            Some(&mut ctx),
        )?;
        let device: ID3D11Device = device.unwrap();
        let ctx: ID3D11DeviceContext = ctx.unwrap();
        if let Ok(mt) = device.cast::<ID3D11Multithread>() {
            let _ = mt.SetMultithreadProtected(true);
        }
        let dxgi: IDXGIDevice = device.cast()?;
        let inspectable: IInspectable = CreateDirect3D11DeviceFromDXGIDevice(&dxgi)?;
        let d3d: IDirect3DDevice = inspectable.cast()?;

        let interop = windows::core::factory::<GraphicsCaptureItem, IGraphicsCaptureItemInterop>()?;
        let item: GraphicsCaptureItem = interop.CreateForWindow(s.window)?;
        let size = item.Size()?;
        let pool = Direct3D11CaptureFramePool::CreateFreeThreaded(&d3d, DirectXPixelFormat::B8G8R8A8UIntNormalized, 2, size)?;
        let session = pool.CreateCaptureSession(&item)?;
        session.SetIsCursorCaptureEnabled(false)?;
        let _ = session.SetIsBorderRequired(false);

        let full_desc = D3D11_TEXTURE2D_DESC {
            Width: s.mw,
            Height: s.mh,
            MipLevels: s.lod + 1,
            ArraySize: 1,
            Format: DXGI_FORMAT_B8G8R8A8_UNORM,
            SampleDesc: DXGI_SAMPLE_DESC { Count: 1, Quality: 0 },
            Usage: D3D11_USAGE_DEFAULT,
            BindFlags: (D3D11_BIND_RENDER_TARGET.0 | D3D11_BIND_SHADER_RESOURCE.0) as u32,
            CPUAccessFlags: 0,
            MiscFlags: D3D11_RESOURCE_MISC_GENERATE_MIPS.0 as u32,
        };
        let mut full = None;
        device.CreateTexture2D(&full_desc, None, Some(&mut full))?;
        let full = full.unwrap();
        let mut srv = None;
        device.CreateShaderResourceView(&full, None, Some(&mut srv))?;
        let (sw, sh) = size_at(s.mw, s.mh, s.lod);
        let st_desc = D3D11_TEXTURE2D_DESC {
            Width: sw,
            Height: sh,
            MipLevels: 1,
            BindFlags: 0,
            Usage: D3D11_USAGE_STAGING,
            CPUAccessFlags: D3D11_CPU_ACCESS_READ.0 as u32,
            MiscFlags: 0,
            ..full_desc
        };
        let mut staging = None;
        device.CreateTexture2D(&st_desc, None, Some(&mut staging))?;
        let gpu = Mutex::new((Gpu { ctx, full, srv: srv.unwrap(), staging: staging.unwrap() }, 0u64));

        let gone = s.gone;
        item.Closed(&TypedEventHandler::new(move |_, _| {
            gone();
            Ok(())
        }))?;
        let (ox, oy, mw, mh, lod, mask, slots, done) = (s.ox, s.oy, s.mw, s.mh, s.lod, s.mask, s.slots, s.done);
        let p = pool.clone();
        pool.FrameArrived(&TypedEventHandler::new(move |_, _| {
            let frame = p.TryGetNextFrame()?;
            let tex: ID3D11Texture2D = frame.Surface()?.cast::<IDirect3DDxgiInterfaceAccess>()?.GetInterface()?;
            let mut g = gpu.lock().unwrap_or_else(|e| e.into_inner());
            let seq = g.1;
            g.1 += 1;
            let slot = (seq % 2) as usize;
            let gp = &g.0;
            let mut td = D3D11_TEXTURE2D_DESC::default();
            tex.GetDesc(&mut td);
            let b = D3D11_BOX {
                left: ox,
                top: oy,
                front: 0,
                right: (ox + mw).min(td.Width),
                bottom: (oy + mh).min(td.Height),
                back: 1,
            };
            if b.right <= b.left || b.bottom <= b.top {
                return Ok(());
            }
            gp.ctx.CopySubresourceRegion(&gp.full, 0, 0, 0, 0, &tex, 0, Some(&b));
            if lod > 0 {
                gp.ctx.GenerateMips(&gp.srv);
            }
            gp.ctx.CopySubresourceRegion(&gp.staging, 0, 0, 0, 0, &gp.full, lod, None);
            let mut m = D3D11_MAPPED_SUBRESOURCE::default();
            gp.ctx.Map(&gp.staging, 0, D3D11_MAP_READ, 0, Some(&mut m))?;
            let (sw, sh) = size_at(mw, mh, lod);
            let dst = slots[slot] as *mut u8;
            let row = (sw * 4) as usize;
            for y in 0..sh as usize {
                std::ptr::copy_nonoverlapping((m.pData as *const u8).add(y * m.RowPitch as usize), dst.add(y * row), row);
            }
            gp.ctx.Unmap(&gp.staging, 0);
            if let Some(k) = mask {
                // mirror the rows just above the mask into it, column range only
                let (x0, y0) = ((k.x >> lod) as usize, (k.y >> lod) as usize);
                let (x1, y1) = (((k.x + k.w) >> lod).min(sw) as usize, ((k.y + k.h) >> lod).min(sh) as usize);
                for y in y0..y1 {
                    let from = (2 * y0).saturating_sub(y + 1);
                    std::ptr::copy(dst.add(from * row + x0 * 4), dst.add(y * row + x0 * 4), (x1 - x0) * 4);
                }
            }
            drop(g);
            done(slot, seq);
            Ok(())
        }))?;
        session.StartCapture()?;
        Ok(Capture { _item: item, pool, session })
    }
}
