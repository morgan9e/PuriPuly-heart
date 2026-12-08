use futures_util::{SinkExt, StreamExt};
use serde::Deserialize;
use serde_json::{json, Value};
use tokio::net::TcpStream;
use tokio_tungstenite::{
    connect_async_with_config,
    tungstenite::{protocol::WebSocketConfig, Message},
    MaybeTlsStream, WebSocketStream,
};

use super::manifest::{DashboardError, DashboardManifest, DASHBOARD_PROTOCOL_VERSION};
use super::panel::{DashboardRequest, DashboardSnapshot};

#[derive(Debug, Deserialize)]
#[serde(tag = "type", deny_unknown_fields)]
pub enum DashboardIncoming {
    #[serde(rename = "dashboard_snapshot")]
    Snapshot { snapshot: DashboardSnapshot },
    #[serde(rename = "shutdown")]
    Shutdown,
}

pub struct DashboardBridge {
    stream: WebSocketStream<MaybeTlsStream<TcpStream>>,
}

impl DashboardBridge {
    pub async fn connect(
        manifest: &DashboardManifest,
    ) -> Result<(Self, DashboardSnapshot), DashboardError> {
        let mut config = WebSocketConfig::default();
        config.max_message_size = Some(64 * 1024);
        config.max_frame_size = Some(64 * 1024);
        let (stream, _) = connect_async_with_config(&manifest.bridge_url, Some(config), false)
            .await
            .map_err(|_| DashboardError::Bridge)?;
        let mut bridge = Self { stream };
        bridge
            .send(json!({
                "type": "dashboard_auth",
                "protocol_version": DASHBOARD_PROTOCOL_VERSION,
                "role": "dashboard",
                "session_token": manifest.session_token,
                "instance_id": manifest.instance_id,
                "generation": manifest.generation,
            }))
            .await?;
        match bridge.next().await? {
            DashboardIncoming::Snapshot { snapshot } => Ok((bridge, snapshot)),
            DashboardIncoming::Shutdown => Err(DashboardError::Protocol),
        }
    }

    pub async fn send(&mut self, payload: Value) -> Result<(), DashboardError> {
        self.stream
            .send(Message::Text(payload.to_string().into()))
            .await
            .map_err(|_| DashboardError::Bridge)
    }

    pub async fn send_request(
        &mut self,
        request: &DashboardRequest,
        revision: u64,
    ) -> Result<(), DashboardError> {
        let payload = match request {
            DashboardRequest::Control { control, enabled } => json!({
                "type": "dashboard_set",
                "control": control,
                "enabled": enabled,
                "revision": revision,
            }),
            DashboardRequest::Language { slot, code } => json!({
                "type": "dashboard_language",
                "slot": slot,
                "code": code,
                "revision": revision,
            }),
        };
        self.send(payload).await
    }

    pub async fn next(&mut self) -> Result<DashboardIncoming, DashboardError> {
        loop {
            let message = self
                .stream
                .next()
                .await
                .ok_or(DashboardError::Bridge)?
                .map_err(|_| DashboardError::Bridge)?;
            match message {
                Message::Text(text) => {
                    let value: Value =
                        serde_json::from_str(&text).map_err(|_| DashboardError::Protocol)?;
                    if value.get("type").and_then(Value::as_str) == Some("auth_error") {
                        return Err(DashboardError::Authentication);
                    }
                    let incoming: DashboardIncoming =
                        serde_json::from_value(value).map_err(|_| DashboardError::Protocol)?;
                    if let DashboardIncoming::Snapshot { snapshot } = &incoming {
                        if !snapshot.is_valid() {
                            return Err(DashboardError::Protocol);
                        }
                    }
                    return Ok(incoming);
                }
                Message::Close(_) => return Err(DashboardError::Bridge),
                Message::Binary(_) => return Err(DashboardError::Protocol),
                Message::Ping(_) | Message::Pong(_) | Message::Frame(_) => continue,
            }
        }
    }

    pub async fn close(&mut self) {
        let _ = self.stream.close(None).await;
    }
}
