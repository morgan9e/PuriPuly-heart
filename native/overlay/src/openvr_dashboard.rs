use std::ffi::{c_void, CString};
use std::path::Path;

use super::{
    map_overlay_error, missing_overlay_method, OpenVrError, OpenVrOutputAdapter,
    RuntimeStopReason, WindowsOpenVrSession, OPENVR_EVENT_DRIVER_REQUESTED_QUIT,
    OPENVR_EVENT_OVERLAY_HIDDEN, OPENVR_EVENT_OVERLAY_SHOWN, OPENVR_EVENT_PROCESS_QUIT,
    OPENVR_EVENT_QUIT,
};
use crate::dashboard::panel::DashboardInput;

const EVENT_MOUSE_MOVE: u32 = 300;
const EVENT_MOUSE_BUTTON_DOWN: u32 = 301;
const EVENT_MOUSE_BUTTON_UP: u32 = 302;
const MOUSE_BUTTON_LEFT: u32 = 1;
const OVERLAY_ERROR_UNKNOWN_OVERLAY: openvr_sys::EVROverlayError = 10;

pub struct OpenVrDashboard {
    session: WindowsOpenVrSession,
    main: openvr_sys::VROverlayHandle_t,
    mouse_height: f32,
}

pub struct DashboardOverlayOptions<'a> {
    pub key: &'a str,
    pub name: &'a str,
    pub width_meters: f32,
    pub mouse_size: [f32; 2],
    pub thumbnail_path: Option<&'a Path>,
}

impl OpenVrDashboard {
    pub fn new(options: &DashboardOverlayOptions<'_>) -> Result<Self, OpenVrError> {
        let session = WindowsOpenVrSession::new()?;
        let api = unsafe { &*session.overlay_api };
        let key =
            CString::new(options.key).map_err(|error| OpenVrError::Init(error.to_string()))?;
        let name =
            CString::new(options.name).map_err(|error| OpenVrError::Init(error.to_string()))?;
        let create = api
            .CreateDashboardOverlay
            .ok_or_else(missing_overlay_method("CreateDashboardOverlay"))?;
        let mut main = 0;
        let mut thumbnail = 0;
        let error = unsafe {
            create(
                key.as_ptr().cast_mut(),
                name.as_ptr().cast_mut(),
                &mut main,
                &mut thumbnail,
            )
        };
        map_overlay_error("dashboard_create", error)?;
        let dashboard = Self {
            session,
            main,
            mouse_height: options.mouse_size[1],
        };
        dashboard.configure(options, thumbnail)?;
        Ok(dashboard)
    }

    fn api(&self) -> &openvr_sys::VR_IVROverlay_FnTable {
        unsafe { &*self.session.overlay_api }
    }

    fn configure(
        &self,
        options: &DashboardOverlayOptions<'_>,
        thumbnail: openvr_sys::VROverlayHandle_t,
    ) -> Result<(), OpenVrError> {
        let api = self.api();
        let width = api
            .SetOverlayWidthInMeters
            .ok_or_else(missing_overlay_method("SetOverlayWidthInMeters"))?;
        map_overlay_error("dashboard_configure", unsafe {
            width(self.main, options.width_meters)
        })?;
        let input = api
            .SetOverlayInputMethod
            .ok_or_else(missing_overlay_method("SetOverlayInputMethod"))?;
        map_overlay_error("dashboard_configure", unsafe {
            input(self.main, openvr_sys::VROverlayInputMethod_Mouse)
        })?;
        let scale = api
            .SetOverlayMouseScale
            .ok_or_else(missing_overlay_method("SetOverlayMouseScale"))?;
        let mut size = openvr_sys::HmdVector2_t {
            v: options.mouse_size,
        };
        map_overlay_error("dashboard_configure", unsafe { scale(self.main, &mut size) })?;
        let flag = api
            .SetOverlayFlag
            .ok_or_else(missing_overlay_method("SetOverlayFlag"))?;
        map_overlay_error("dashboard_configure", unsafe {
            flag(self.main, openvr_sys::VROverlayFlags_IsPremultiplied, true)
        })?;
        if let Some(path) = options.thumbnail_path.and_then(|path| path.to_str()) {
            let from_file = api
                .SetOverlayFromFile
                .ok_or_else(missing_overlay_method("SetOverlayFromFile"))?;
            let path = CString::new(path).map_err(|error| OpenVrError::Init(error.to_string()))?;
            map_overlay_error("dashboard_thumbnail", unsafe {
                from_file(thumbnail, path.as_ptr().cast_mut())
            })?;
        }
        Ok(())
    }

    pub fn output_adapter(&self) -> OpenVrOutputAdapter {
        self.session.output_adapter.clone()
    }

    pub fn set_texture(&self, texture_handle: *mut c_void) -> Result<(), OpenVrError> {
        let method = self
            .api()
            .SetOverlayTexture
            .ok_or_else(missing_overlay_method("SetOverlayTexture"))?;
        let mut descriptor = openvr_sys::Texture_t {
            handle: texture_handle,
            eType: openvr_sys::ETextureType_TextureType_DirectX,
            eColorSpace: openvr_sys::EColorSpace_ColorSpace_Auto,
        };
        map_overlay_error("dashboard_submit", unsafe { method(self.main, &mut descriptor) })
    }

    pub fn exists(&self) -> bool {
        let Some(flags) = self.api().GetOverlayFlags else {
            return true;
        };
        let mut value = 0;
        let error = unsafe { flags(self.main, &mut value) };
        error != OVERLAY_ERROR_UNKNOWN_OVERLAY
    }

    pub fn poll(&self, max_events: usize) -> Vec<DashboardInput> {
        let mut inputs = Vec::new();
        let mut remaining = max_events;
        if let Some(poll) = self.api().PollNextOverlayEvent {
            while remaining > 0 {
                let mut event = unsafe { std::mem::zeroed::<openvr_sys::VREvent_t>() };
                let size = std::mem::size_of::<openvr_sys::VREvent_t>() as u32;
                if !unsafe { poll(self.main, &mut event, size) } {
                    break;
                }
                remaining -= 1;
                inputs.extend(self.translate(&event));
            }
        }
        if let Some(poll) = unsafe { &*self.session.system_api }.PollNextEvent {
            while remaining > 0 {
                let mut event = unsafe { std::mem::zeroed::<openvr_sys::VREvent_t>() };
                let size = std::mem::size_of::<openvr_sys::VREvent_t>() as u32;
                if !unsafe { poll(&mut event, size) } {
                    break;
                }
                remaining -= 1;
                if let Some(input) = self.translate(&event) {
                    if matches!(input, DashboardInput::Stop(_) | DashboardInput::Lost) {
                        inputs.push(input);
                    }
                }
            }
        }
        inputs
    }

    fn translate(&self, event: &openvr_sys::VREvent_t) -> Option<DashboardInput> {
        let pointer = || {
            let mouse = unsafe { event.data.mouse };
            (mouse.x, self.mouse_height - mouse.y, mouse.button)
        };
        match event.eventType {
            EVENT_MOUSE_MOVE => {
                let (x, y, _) = pointer();
                Some(DashboardInput::PointerMove { x, y })
            }
            EVENT_MOUSE_BUTTON_DOWN => match pointer() {
                (x, y, MOUSE_BUTTON_LEFT) => Some(DashboardInput::PointerDown { x, y }),
                _ => None,
            },
            EVENT_MOUSE_BUTTON_UP => match pointer() {
                (x, y, MOUSE_BUTTON_LEFT) => Some(DashboardInput::PointerUp { x, y }),
                _ => None,
            },
            OPENVR_EVENT_OVERLAY_SHOWN => Some(DashboardInput::Shown),
            OPENVR_EVENT_OVERLAY_HIDDEN => Some(DashboardInput::Hidden),
            OPENVR_EVENT_QUIT => Some(DashboardInput::Stop(RuntimeStopReason::RuntimeQuit)),
            OPENVR_EVENT_DRIVER_REQUESTED_QUIT => {
                Some(DashboardInput::Stop(RuntimeStopReason::DriverRequestedQuit))
            }
            OPENVR_EVENT_PROCESS_QUIT => {
                let process = unsafe { event.data.process };
                (process.pid != 0 && process.pid == std::process::id())
                    .then_some(DashboardInput::Lost)
            }
            _ => None,
        }
    }

    pub fn acknowledge_quit(&self) {
        if let Some(acknowledge) = unsafe { &*self.session.system_api }.AcknowledgeQuit_Exiting {
            unsafe { acknowledge() };
        }
    }
}

impl Drop for OpenVrDashboard {
    fn drop(&mut self) {
        if let Some(destroy) = self.api().DestroyOverlay {
            unsafe {
                destroy(self.main);
            }
        }
    }
}
