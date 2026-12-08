use serde_json::json;
use std::path::Path;

use super::manifest::{DashboardError, DashboardManifest, DASHBOARD_PROTOCOL_VERSION};

pub const DASHBOARD_OVERLAY_KEY: &str = "com.salee.PuriPulyHeart.dashboard";
pub const DASHBOARD_WIDTH_METERS: f32 = 1.6;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Exit {
    Shutdown,
    SteamVrStopped(crate::openvr::RuntimeStopReason),
}

pub async fn run_cli(args: &[String]) -> i32 {
    if args.len() == 4 && args[3] == "--check-startup-contract" {
        println!(
            "{}",
            json!({
                "protocol_version": DASHBOARD_PROTOCOL_VERSION,
                "role": "dashboard",
                "app_version": env!("CARGO_PKG_VERSION"),
            })
        );
        return 0;
    }
    if args.len() != 5 || args[3] != "--config" {
        eprintln!("usage: PuriPulyHeartOverlay --role dashboard --config <manifest.json>");
        return 2;
    }
    let outcome = async {
        let manifest = DashboardManifest::load(Path::new(&args[4]))?;
        run(&manifest).await
    }
    .await;
    match outcome {
        Ok(Exit::Shutdown) => 0,
        Ok(Exit::SteamVrStopped(reason)) => {
            println!(
                "{}",
                json!({
                    "type": "dashboard_runtime_stop_requested",
                    "reason": reason,
                    "pid": std::process::id(),
                })
            );
            0
        }
        Err(error) => {
            eprintln!(
                "{}",
                json!({
                    "type": "dashboard_runtime_error",
                    "role": "dashboard",
                    "code": error.code(),
                    "pid": std::process::id(),
                })
            );
            1
        }
    }
}

#[cfg(not(windows))]
async fn run(_manifest: &DashboardManifest) -> Result<Exit, DashboardError> {
    Err(DashboardError::OpenVr)
}

#[cfg(windows)]
async fn run(manifest: &DashboardManifest) -> Result<Exit, DashboardError> {
    use std::time::{Duration, Instant};

    use super::bridge::{DashboardBridge, DashboardIncoming};
    use super::panel::{DashboardInput, PanelPointer, PANEL_HEIGHT, PANEL_WIDTH};
    use super::render::DashboardRenderer;
    use crate::openvr::{DashboardOverlayOptions, OpenVrDashboard};

    crate::openvr::perform_startup_preflight().map_err(|_| DashboardError::SteamVrUnavailable)?;
    let (mut bridge, mut snapshot) =
        tokio::time::timeout(Duration::from_secs(10), DashboardBridge::connect(manifest))
            .await
            .map_err(|_| DashboardError::Bridge)??;
    let dashboard = OpenVrDashboard::new(&DashboardOverlayOptions {
        key: DASHBOARD_OVERLAY_KEY,
        name: &snapshot.title,
        width_meters: DASHBOARD_WIDTH_METERS,
        mouse_size: [PANEL_WIDTH as f32, PANEL_HEIGHT as f32],
        thumbnail_path: manifest.thumbnail_path.as_deref(),
    })
    .map_err(|_| DashboardError::OpenVr)?;
    let renderer = DashboardRenderer::new(&dashboard.output_adapter())?;
    let mut next_liveness = Instant::now() + Duration::from_secs(1);
    let mut pointer = PanelPointer::default();
    let present = |snapshot: &super::panel::DashboardSnapshot,
                   pointer: &PanelPointer|
     -> Result<(), DashboardError> {
        let texture = renderer.render(snapshot, pointer)?;
        dashboard
            .set_texture(texture)
            .map_err(|_| DashboardError::OpenVr)
    };
    present(&snapshot, &pointer)?;
    bridge.send(json!({"type": "dashboard_ready"})).await?;
    println!(
        "{}",
        json!({
            "type": "dashboard_ready",
            "role": "dashboard",
            "instance_id": manifest.instance_id,
            "generation": manifest.generation,
            "pid": std::process::id(),
        })
    );
    let mut tick = tokio::time::interval(Duration::from_millis(20));
    tick.set_missed_tick_behavior(tokio::time::MissedTickBehavior::Skip);
    let exit = loop {
        tokio::select! {
            incoming = bridge.next() => match incoming? {
                DashboardIncoming::Snapshot { snapshot: next } => {
                    snapshot = next;
                    pointer.retain(&snapshot);
                    present(&snapshot, &pointer)?;
                }
                DashboardIncoming::Shutdown => break Exit::Shutdown,
            },
            _ = tick.tick() => {
                let mut redraw = false;
                let mut stop = None;
                for input in dashboard.poll(32) {
                    match input {
                        DashboardInput::Stop(reason) => {
                            stop = Some(reason);
                            break;
                        }
                        DashboardInput::Lost => return Err(DashboardError::OpenVr),
                        DashboardInput::Shown => redraw = true,
                        other => {
                            let outcome = pointer.handle(&snapshot, other);
                            redraw |= outcome.redraw;
                            if let Some(request) = outcome.request {
                                bridge.send_request(&request, snapshot.revision).await?;
                            }
                        }
                    }
                }
                if let Some(reason) = stop {
                    dashboard.acknowledge_quit();
                    break Exit::SteamVrStopped(reason);
                }
                if redraw {
                    present(&snapshot, &pointer)?;
                }
                if Instant::now() >= next_liveness {
                    next_liveness = Instant::now() + Duration::from_secs(1);
                    if !dashboard.exists() {
                        return Err(DashboardError::OpenVr);
                    }
                }
            }
        }
    };
    drop(renderer);
    drop(dashboard);
    if exit == Exit::Shutdown {
        bridge
            .send(json!({"type": "dashboard_shutdown_complete"}))
            .await?;
        println!(
            "{}",
            json!({
                "type": "dashboard_shutdown_complete",
                "role": "dashboard",
                "pid": std::process::id(),
            })
        );
    }
    bridge.close().await;
    Ok(exit)
}

