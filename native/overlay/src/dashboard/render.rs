use std::ffi::c_void;
use std::mem::ManuallyDrop;

use windows::core::{w, Interface};
use windows::Win32::Foundation::HMODULE;
use windows::Win32::Graphics::Direct2D::Common::{
    D2D1_ALPHA_MODE_PREMULTIPLIED, D2D1_COLOR_F, D2D1_PIXEL_FORMAT, D2D_RECT_F,
};
use windows::Win32::Graphics::Direct2D::{
    D2D1CreateFactory, ID2D1Bitmap1, ID2D1DeviceContext, ID2D1Factory1, ID2D1SolidColorBrush,
    D2D1_BITMAP_OPTIONS_CANNOT_DRAW, D2D1_BITMAP_OPTIONS_TARGET, D2D1_BITMAP_PROPERTIES1,
    D2D1_DEVICE_CONTEXT_OPTIONS_NONE, D2D1_DRAW_TEXT_OPTIONS_CLIP,
    D2D1_FACTORY_TYPE_SINGLE_THREADED, D2D1_ROUNDED_RECT, D2D1_TEXT_ANTIALIAS_MODE_GRAYSCALE,
};
use windows::Win32::Graphics::Direct3D::{
    D3D_DRIVER_TYPE_HARDWARE, D3D_DRIVER_TYPE_UNKNOWN, D3D_FEATURE_LEVEL_11_0,
    D3D_FEATURE_LEVEL_11_1,
};
use windows::Win32::Graphics::Direct3D11::{
    D3D11CreateDevice, ID3D11Device, ID3D11DeviceContext, ID3D11Texture2D,
    D3D11_BIND_RENDER_TARGET, D3D11_BIND_SHADER_RESOURCE, D3D11_CREATE_DEVICE_BGRA_SUPPORT,
    D3D11_SDK_VERSION, D3D11_TEXTURE2D_DESC, D3D11_USAGE_DEFAULT,
};
use windows::Win32::Graphics::DirectWrite::{
    DWriteCreateFactory, IDWriteFactory, IDWriteFontCollection, IDWriteTextFormat,
    DWRITE_FACTORY_TYPE_SHARED, DWRITE_FONT_STRETCH_NORMAL, DWRITE_FONT_STYLE_NORMAL,
    DWRITE_FONT_WEIGHT, DWRITE_FONT_WEIGHT_BOLD, DWRITE_FONT_WEIGHT_MEDIUM,
    DWRITE_FONT_WEIGHT_SEMI_BOLD, DWRITE_MEASURING_MODE_NATURAL, DWRITE_PARAGRAPH_ALIGNMENT_CENTER,
    DWRITE_TEXT_ALIGNMENT_CENTER, DWRITE_WORD_WRAPPING_WRAP,
};
use windows::Win32::Graphics::Dxgi::Common::{DXGI_FORMAT_B8G8R8A8_UNORM, DXGI_SAMPLE_DESC};
use windows::Win32::Graphics::Dxgi::{IDXGIDevice, IDXGISurface};

use super::manifest::DashboardError;
use super::panel::{
    back_rect, choice_rect, control_rect, language_arrow_rect, language_label_rect,
    language_slot_rect, notice_rect, picker_title_rect, title_rect, DashboardSnapshot,
    LocalPending, Page, PanelPointer, PanelRect, Target, LANGUAGE_ROW_CONTROLS,
    LANGUAGE_SLOT_IDS, PANEL_HEIGHT, PANEL_WIDTH,
};
use crate::openvr::OpenVrOutputAdapter;
use crate::presentation::AdapterIdentity;

const BACKGROUND: [u8; 3] = [20, 24, 33];
const CONTROL_ON: [u8; 3] = [255, 92, 138];
const CONTROL_OFF: [u8; 3] = [46, 52, 66];
const CONTROL_UNAVAILABLE: [u8; 3] = [34, 38, 48];
const TEXT: [u8; 3] = [244, 246, 250];
const TEXT_DIM: [u8; 3] = [150, 156, 170];
const NOTICE: [u8; 3] = [255, 214, 102];
const HOVER: [u8; 3] = [255, 255, 255];

const PENDING_ALPHA: f32 = 0.55;
const PRESSED_ALPHA: f32 = 0.75;

struct Formats {
    title: IDWriteTextFormat,
    label: IDWriteTextFormat,
    state: IDWriteTextFormat,
    notice: IDWriteTextFormat,
    row_label: IDWriteTextFormat,
    chip_title: IDWriteTextFormat,
    chip_value: IDWriteTextFormat,
    arrow: IDWriteTextFormat,
    choice: IDWriteTextFormat,
    button: IDWriteTextFormat,
}

struct Brushes {
    text: ID2D1SolidColorBrush,
    dim: ID2D1SolidColorBrush,
    notice: ID2D1SolidColorBrush,
    hover: ID2D1SolidColorBrush,
}

pub struct DashboardRenderer {
    _device: ID3D11Device,
    d3d: ID3D11DeviceContext,
    d2d: ID2D1DeviceContext,
    target: ID2D1Bitmap1,
    texture: ID3D11Texture2D,
    formats: Formats,
}

impl DashboardRenderer {
    pub fn new(output: &OpenVrOutputAdapter) -> Result<Self, DashboardError> {
        let graphics = |_| DashboardError::Graphics;
        let adapter = output.adapter();
        let mut device = None;
        let mut d3d = None;
        unsafe {
            D3D11CreateDevice(
                adapter,
                if adapter.is_some() {
                    D3D_DRIVER_TYPE_UNKNOWN
                } else {
                    D3D_DRIVER_TYPE_HARDWARE
                },
                HMODULE::default(),
                D3D11_CREATE_DEVICE_BGRA_SUPPORT,
                Some(&[D3D_FEATURE_LEVEL_11_1, D3D_FEATURE_LEVEL_11_0]),
                D3D11_SDK_VERSION,
                Some(&mut device),
                None,
                Some(&mut d3d),
            )
            .map_err(graphics)?;
        }
        let device = device.ok_or(DashboardError::Graphics)?;
        let d3d = d3d.ok_or(DashboardError::Graphics)?;
        let dxgi: IDXGIDevice = device.cast().map_err(graphics)?;
        let desc = unsafe { dxgi.GetAdapter().and_then(|adapter| adapter.GetDesc()) }
            .map_err(graphics)?;
        let identity = AdapterIdentity::DxgiLuid {
            high: desc.AdapterLuid.HighPart,
            low: desc.AdapterLuid.LowPart,
        };
        if output.identity() != identity {
            return Err(DashboardError::Graphics);
        }
        let factory: ID2D1Factory1 =
            unsafe { D2D1CreateFactory(D2D1_FACTORY_TYPE_SINGLE_THREADED, None) }
                .map_err(graphics)?;
        let d2d = unsafe {
            factory
                .CreateDevice(&dxgi)
                .and_then(|device| device.CreateDeviceContext(D2D1_DEVICE_CONTEXT_OPTIONS_NONE))
        }
        .map_err(graphics)?;
        unsafe { d2d.SetTextAntialiasMode(D2D1_TEXT_ANTIALIAS_MODE_GRAYSCALE) };
        let texture = bgra_texture(&device, PANEL_WIDTH, PANEL_HEIGHT)?;
        let target = bitmap_target(&d2d, &texture)?;
        let write: IDWriteFactory =
            unsafe { DWriteCreateFactory(DWRITE_FACTORY_TYPE_SHARED) }.map_err(graphics)?;
        let formats = Formats {
            title: text_format(&write, DWRITE_FONT_WEIGHT_SEMI_BOLD, 46.0)?,
            label: text_format(&write, DWRITE_FONT_WEIGHT_BOLD, 40.0)?,
            state: text_format(&write, DWRITE_FONT_WEIGHT_MEDIUM, 30.0)?,
            notice: text_format(&write, DWRITE_FONT_WEIGHT_MEDIUM, 26.0)?,
            row_label: aligned(text_format(&write, DWRITE_FONT_WEIGHT_BOLD, 32.0)?, false)?,
            chip_title: text_format(&write, DWRITE_FONT_WEIGHT_MEDIUM, 20.0)?,
            chip_value: text_format(&write, DWRITE_FONT_WEIGHT_SEMI_BOLD, 30.0)?,
            arrow: aligned(text_format(&write, DWRITE_FONT_WEIGHT_BOLD, 34.0)?, true)?,
            choice: aligned(text_format(&write, DWRITE_FONT_WEIGHT_MEDIUM, 24.0)?, true)?,
            button: aligned(text_format(&write, DWRITE_FONT_WEIGHT_SEMI_BOLD, 30.0)?, true)?,
        };
        Ok(Self {
            _device: device,
            d3d,
            d2d,
            target,
            texture,
            formats,
        })
    }

    pub fn render(
        &self,
        snapshot: &DashboardSnapshot,
        pointer: &PanelPointer,
    ) -> Result<*mut c_void, DashboardError> {
        let brushes = Brushes {
            text: self.brush(TEXT, 1.0)?,
            dim: self.brush(TEXT_DIM, 1.0)?,
            notice: self.brush(NOTICE, 1.0)?,
            hover: self.brush(HOVER, 0.9)?,
        };
        unsafe {
            self.d2d.SetTarget(&self.target);
            self.d2d.BeginDraw();
            self.d2d.Clear(Some(&color(BACKGROUND, 1.0)));
        }
        let drawn = match pointer.page {
            Page::Main => self.draw_main(snapshot, pointer, &brushes),
            Page::Picker(slot) => self.draw_picker(snapshot, pointer, slot, &brushes),
        };
        unsafe {
            let ended = self.d2d.EndDraw(None, None);
            drawn?;
            ended.map_err(|_| DashboardError::Graphics)?;
            self.d3d.Flush();
        }
        Ok(self.texture.as_raw())
    }

    fn draw_main(
        &self,
        snapshot: &DashboardSnapshot,
        pointer: &PanelPointer,
        brushes: &Brushes,
    ) -> Result<(), DashboardError> {
        self.draw_text(&snapshot.title, &self.formats.title, title_rect(), &brushes.text);
        for (index, control) in snapshot.controls.iter().enumerate() {
            let rect = control_rect(index);
            let (on, pending) = pointer.control_view(snapshot, index);
            let target = Target::Control(index);
            let fill_alpha = alpha(pending, pointer.pressed == Some(target));
            let fill = if !control.available {
                self.brush(CONTROL_UNAVAILABLE, 1.0)?
            } else {
                self.brush(if on { CONTROL_ON } else { CONTROL_OFF }, fill_alpha)?
            };
            let outlined = pointer.hover == Some(target) && control.available && !pending;
            self.card(rect, 28.0, &fill, outlined.then_some((&brushes.hover, 5.0)));
            let inset = |top: f32, bottom: f32| PanelRect {
                left: rect.left + 32.0,
                top: rect.top + top,
                right: rect.right - 24.0,
                bottom: rect.top + bottom,
            };
            let label_brush = if control.available {
                &brushes.text
            } else {
                &brushes.dim
            };
            let local = matches!(
                pointer.local,
                Some(LocalPending::Control { index: local, .. }) if local == index
            );
            let state_label = if local { "…" } else { control.state_label.as_str() };
            self.draw_text(&control.label, &self.formats.label, inset(22.0, 78.0), label_brush);
            self.draw_text(state_label, &self.formats.state, inset(84.0, 132.0), label_brush);
        }
        if let Some(languages) = &snapshot.languages {
            for (row, control_id) in LANGUAGE_ROW_CONTROLS.iter().enumerate() {
                let label = snapshot
                    .control_index(control_id)
                    .map(|index| snapshot.controls[index].label.as_str())
                    .unwrap_or_default();
                self.draw_text(
                    label,
                    &self.formats.row_label,
                    language_label_rect(row),
                    &brushes.text,
                );
                self.draw_text(
                    "\u{2192}",
                    &self.formats.arrow,
                    language_arrow_rect(row),
                    &brushes.dim,
                );
            }
            for slot in 0..LANGUAGE_SLOT_IDS.len() {
                let (Some(current), Some((_, value, pending))) =
                    (languages.slot(slot), pointer.slot_view(languages, slot))
                else {
                    continue;
                };
                let rect = language_slot_rect(slot);
                let target = Target::Slot(slot);
                let fill = self.brush(CONTROL_OFF, alpha(pending, pointer.pressed == Some(target)))?;
                let outlined = pointer.hover == Some(target) && !pending;
                self.card(rect, 22.0, &fill, outlined.then_some((&brushes.hover, 4.0)));
                let inset = |top: f32, bottom: f32| PanelRect {
                    left: rect.left + 24.0,
                    top: rect.top + top,
                    right: rect.right - 16.0,
                    bottom: rect.top + bottom,
                };
                self.draw_text(
                    &current.title,
                    &self.formats.chip_title,
                    inset(12.0, 40.0),
                    &brushes.dim,
                );
                let value_brush = if pending { &brushes.dim } else { &brushes.text };
                self.draw_text(value, &self.formats.chip_value, inset(42.0, 88.0), value_brush);
            }
        }
        if let Some(message) = &snapshot.notice {
            self.draw_text(message, &self.formats.notice, notice_rect(), &brushes.notice);
        }
        Ok(())
    }

    fn draw_picker(
        &self,
        snapshot: &DashboardSnapshot,
        pointer: &PanelPointer,
        slot: usize,
        brushes: &Brushes,
    ) -> Result<(), DashboardError> {
        let Some(languages) = &snapshot.languages else {
            return Ok(());
        };
        let Some(current) = languages.slot(slot) else {
            return Ok(());
        };
        let row_label = LANGUAGE_ROW_CONTROLS
            .get(slot / 2)
            .and_then(|id| snapshot.control_index(id))
            .map(|index| snapshot.controls[index].label.as_str())
            .unwrap_or_default();
        self.draw_text(
            &format!("{row_label} \u{00b7} {}", current.title),
            &self.formats.row_label,
            picker_title_rect(),
            &brushes.text,
        );
        let back = self.brush(
            CONTROL_OFF,
            alpha(false, pointer.pressed == Some(Target::Back)),
        )?;
        let outlined = pointer.hover == Some(Target::Back);
        self.card(back_rect(), 22.0, &back, outlined.then_some((&brushes.hover, 4.0)));
        self.draw_text(
            &languages.back_label,
            &self.formats.button,
            back_rect(),
            &brushes.text,
        );
        for (index, (code, label)) in languages.choices(slot).into_iter().enumerate() {
            let rect = choice_rect(index);
            let target = Target::Choice(index);
            let selected = code == current.code;
            let fill = self.brush(
                if selected { CONTROL_ON } else { CONTROL_OFF },
                alpha(false, pointer.pressed == Some(target)),
            )?;
            let outlined = pointer.hover == Some(target);
            self.card(rect, 18.0, &fill, outlined.then_some((&brushes.hover, 4.0)));
            let inner = PanelRect {
                left: rect.left + 8.0,
                top: rect.top + 4.0,
                right: rect.right - 8.0,
                bottom: rect.bottom - 4.0,
            };
            self.draw_text(label, &self.formats.choice, inner, &brushes.text);
        }
        Ok(())
    }

    fn brush(&self, rgb: [u8; 3], alpha: f32) -> Result<ID2D1SolidColorBrush, DashboardError> {
        unsafe { self.d2d.CreateSolidColorBrush(&color(rgb, alpha), None) }
            .map_err(|_| DashboardError::Graphics)
    }

    fn card(
        &self,
        rect: PanelRect,
        radius: f32,
        fill: &ID2D1SolidColorBrush,
        outline: Option<(&ID2D1SolidColorBrush, f32)>,
    ) {
        let rounded = D2D1_ROUNDED_RECT {
            rect: d2d_rect(rect),
            radiusX: radius,
            radiusY: radius,
        };
        unsafe {
            self.d2d.FillRoundedRectangle(&rounded, fill);
            if let Some((brush, width)) = outline {
                self.d2d.DrawRoundedRectangle(&rounded, brush, width, None);
            }
        }
    }

    fn draw_text(
        &self,
        value: &str,
        format: &IDWriteTextFormat,
        rect: PanelRect,
        brush: &ID2D1SolidColorBrush,
    ) {
        let utf16: Vec<u16> = value.encode_utf16().collect();
        unsafe {
            self.d2d.DrawText(
                &utf16,
                format,
                &d2d_rect(rect),
                brush,
                D2D1_DRAW_TEXT_OPTIONS_CLIP,
                DWRITE_MEASURING_MODE_NATURAL,
            );
        }
    }
}

fn bgra_texture(
    device: &ID3D11Device,
    width: u32,
    height: u32,
) -> Result<ID3D11Texture2D, DashboardError> {
    let texture_desc = D3D11_TEXTURE2D_DESC {
        Width: width.max(1),
        Height: height.max(1),
        MipLevels: 1,
        ArraySize: 1,
        Format: DXGI_FORMAT_B8G8R8A8_UNORM,
        SampleDesc: DXGI_SAMPLE_DESC {
            Count: 1,
            Quality: 0,
        },
        Usage: D3D11_USAGE_DEFAULT,
        BindFlags: (D3D11_BIND_RENDER_TARGET.0 | D3D11_BIND_SHADER_RESOURCE.0) as u32,
        CPUAccessFlags: 0,
        MiscFlags: 0,
    };
    let mut texture = None;
    unsafe { device.CreateTexture2D(&texture_desc, None, Some(&mut texture)) }
        .map_err(|_| DashboardError::Graphics)?;
    texture.ok_or(DashboardError::Graphics)
}

fn bitmap_target(
    d2d: &ID2D1DeviceContext,
    texture: &ID3D11Texture2D,
) -> Result<ID2D1Bitmap1, DashboardError> {
    let surface: IDXGISurface = texture.cast().map_err(|_| DashboardError::Graphics)?;
    let properties = D2D1_BITMAP_PROPERTIES1 {
        pixelFormat: D2D1_PIXEL_FORMAT {
            format: DXGI_FORMAT_B8G8R8A8_UNORM,
            alphaMode: D2D1_ALPHA_MODE_PREMULTIPLIED,
        },
        dpiX: 96.0,
        dpiY: 96.0,
        bitmapOptions: D2D1_BITMAP_OPTIONS_TARGET | D2D1_BITMAP_OPTIONS_CANNOT_DRAW,
        colorContext: ManuallyDrop::new(None),
    };
    unsafe { d2d.CreateBitmapFromDxgiSurface(&surface, Some(&properties)) }
        .map_err(|_| DashboardError::Graphics)
}

fn text_format(
    factory: &IDWriteFactory,
    weight: DWRITE_FONT_WEIGHT,
    size: f32,
) -> Result<IDWriteTextFormat, DashboardError> {
    let format = unsafe {
        factory.CreateTextFormat(
            w!("Segoe UI"),
            None::<&IDWriteFontCollection>,
            weight,
            DWRITE_FONT_STYLE_NORMAL,
            DWRITE_FONT_STRETCH_NORMAL,
            size,
            w!("en-us"),
        )
    }
    .map_err(|_| DashboardError::Graphics)?;
    unsafe { format.SetWordWrapping(DWRITE_WORD_WRAPPING_WRAP) }
        .map_err(|_| DashboardError::Graphics)?;
    Ok(format)
}

fn aligned(
    format: IDWriteTextFormat,
    horizontal: bool,
) -> Result<IDWriteTextFormat, DashboardError> {
    unsafe {
        if horizontal {
            format
                .SetTextAlignment(DWRITE_TEXT_ALIGNMENT_CENTER)
                .map_err(|_| DashboardError::Graphics)?;
        }
        format
            .SetParagraphAlignment(DWRITE_PARAGRAPH_ALIGNMENT_CENTER)
            .map_err(|_| DashboardError::Graphics)?;
    }
    Ok(format)
}

fn alpha(pending: bool, pressed: bool) -> f32 {
    if pending {
        PENDING_ALPHA
    } else if pressed {
        PRESSED_ALPHA
    } else {
        1.0
    }
}

fn d2d_rect(rect: PanelRect) -> D2D_RECT_F {
    D2D_RECT_F {
        left: rect.left,
        top: rect.top,
        right: rect.right,
        bottom: rect.bottom,
    }
}

fn color(rgb: [u8; 3], alpha: f32) -> D2D1_COLOR_F {
    D2D1_COLOR_F {
        r: rgb[0] as f32 / 255.0,
        g: rgb[1] as f32 / 255.0,
        b: rgb[2] as f32 / 255.0,
        a: alpha,
    }
}
