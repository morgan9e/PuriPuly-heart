use serde::Deserialize;
use std::path::{Path, PathBuf};
use thiserror::Error;

pub const DASHBOARD_PROTOCOL_VERSION: u32 = 2;

#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DashboardManifest {
    pub protocol_version: u32,
    pub role: String,
    pub bridge_url: String,
    pub session_token: String,
    pub instance_id: String,
    pub generation: u64,
    #[serde(default)]
    pub thumbnail_path: Option<PathBuf>,
}

#[derive(Debug, Error, PartialEq, Eq)]
pub enum DashboardError {
    #[error("dashboard manifest invalid")]
    Manifest,
    #[error("dashboard bridge failed")]
    Bridge,
    #[error("dashboard authentication rejected")]
    Authentication,
    #[error("dashboard protocol invalid")]
    Protocol,
    #[error("dashboard OpenVR unavailable")]
    OpenVr,
    #[error("dashboard graphics failed")]
    Graphics,
    #[error("SteamVR is not running")]
    SteamVrUnavailable,
}

impl DashboardError {
    pub fn code(&self) -> &'static str {
        match self {
            Self::Manifest => "manifest_invalid",
            Self::Bridge => "bridge_failed",
            Self::Authentication => "authentication_rejected",
            Self::Protocol => "protocol_invalid",
            Self::OpenVr => "openvr_unavailable",
            Self::Graphics => "graphics_failed",
            Self::SteamVrUnavailable => "steamvr_unavailable",
        }
    }
}

impl DashboardManifest {
    pub fn load(path: &Path) -> Result<Self, DashboardError> {
        let bytes = std::fs::read(path).map_err(|_| DashboardError::Manifest)?;
        let manifest: Self =
            serde_json::from_slice(&bytes).map_err(|_| DashboardError::Manifest)?;
        manifest.validate()?;
        Ok(manifest)
    }

    pub fn validate(&self) -> Result<(), DashboardError> {
        let address = self
            .bridge_url
            .strip_prefix("ws://127.0.0.1:")
            .ok_or(DashboardError::Manifest)?;
        let port = address.strip_suffix('/').unwrap_or(address);
        if self.protocol_version != DASHBOARD_PROTOCOL_VERSION
            || self.role != "dashboard"
            || port.parse::<u16>().ok().filter(|port| *port != 0).is_none()
            || self.session_token.is_empty()
            || self.session_token.len() > 4096
            || !valid_instance_id(&self.instance_id)
            || self.generation == 0
            || self
                .thumbnail_path
                .as_ref()
                .is_some_and(|path| !path.is_absolute())
        {
            return Err(DashboardError::Manifest);
        }
        Ok(())
    }
}

fn valid_instance_id(value: &str) -> bool {
    value.len() == 36
        && value.bytes().enumerate().all(|(index, byte)| {
            if matches!(index, 8 | 13 | 18 | 23) {
                byte == b'-'
            } else {
                byte.is_ascii_hexdigit()
            }
        })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn manifest() -> DashboardManifest {
        DashboardManifest {
            protocol_version: DASHBOARD_PROTOCOL_VERSION,
            role: "dashboard".into(),
            bridge_url: "ws://127.0.0.1:41234".into(),
            session_token: "token".into(),
            instance_id: "0f8fad5b-d9cb-469f-a165-70867728950e".into(),
            generation: 1,
            thumbnail_path: None,
        }
    }

    #[test]
    fn accepts_loopback_manifest() {
        assert_eq!(manifest().validate(), Ok(()));
    }

    #[test]
    fn rejects_foreign_host_role_and_relative_thumbnail() {
        let mut value = manifest();
        value.bridge_url = "ws://10.0.0.2:41234".into();
        assert_eq!(value.validate(), Err(DashboardError::Manifest));
        let mut value = manifest();
        value.role = "photo".into();
        assert_eq!(value.validate(), Err(DashboardError::Manifest));
        let mut value = manifest();
        value.thumbnail_path = Some(PathBuf::from("icon.png"));
        assert_eq!(value.validate(), Err(DashboardError::Manifest));
    }

    #[test]
    fn rejects_unknown_fields() {
        let text = r#"{"protocol_version":2,"role":"dashboard","bridge_url":"ws://127.0.0.1:1","session_token":"t","instance_id":"0f8fad5b-d9cb-469f-a165-70867728950e","generation":1,"extra":true}"#;
        assert!(serde_json::from_str::<DashboardManifest>(text).is_err());
    }
}
