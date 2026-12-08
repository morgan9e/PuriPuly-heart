from __future__ import annotations

import asyncio
import json

import pytest
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

from puripuly_heart.core.dashboard.bridge import DashboardBridge, valid_dashboard_message


def _auth(manifest: dict, **overrides) -> str:
    message = {
        "type": "dashboard_auth",
        "protocol_version": manifest["protocol_version"],
        "role": "dashboard",
        "session_token": manifest["session_token"],
        "instance_id": manifest["instance_id"],
        "generation": manifest["generation"],
    }
    message.update(overrides)
    return json.dumps(message)


async def _started_bridge(controls: list) -> tuple[DashboardBridge, dict]:
    bridge = DashboardBridge(
        control=lambda control, enabled: controls.append((control, enabled)),
        language=lambda slot, code: controls.append((slot, code)),
    )
    await bridge.start()
    manifest = await bridge.activate(1)
    bridge.publish({"revision": 1, "title": "PuriPuly <3", "controls": [], "notice": None})
    return bridge, manifest


@pytest.mark.parametrize(
    ("message", "valid"),
    [
        ({"type": "dashboard_ready"}, True),
        ({"type": "dashboard_set", "control": "talk", "enabled": True, "revision": 3}, True),
        ({"type": "dashboard_set", "control": "chatbox", "enabled": True, "revision": 3}, False),
        ({"type": "dashboard_set", "control": "talk", "enabled": 1, "revision": 3}, False),
        ({"type": "dashboard_set", "control": "talk", "enabled": True, "revision": -1}, False),
        ({"type": "dashboard_ready", "extra": 1}, False),
        (
            {"type": "dashboard_language", "slot": "peer_source", "code": "auto", "revision": 3},
            True,
        ),
        ({"type": "dashboard_language", "slot": "peer_source", "code": "", "revision": 3}, False),
        ({"type": "dashboard_language", "slot": "chatbox", "code": "ko", "revision": 3}, False),
        ({"type": "dashboard_language", "slot": "self_source", "code": 7, "revision": 3}, False),
        ({"type": "dashboard_language", "slot": "self_source", "code": "ko"}, False),
        ({"type": "photo_pull"}, False),
    ],
)
def test_dashboard_messages_are_strictly_validated(message: dict, valid: bool) -> None:
    assert valid_dashboard_message(message) is valid


async def test_authenticated_child_gets_snapshots_and_forwards_controls() -> None:
    controls: list = []
    bridge, manifest = await _started_bridge(controls)
    try:
        async with connect(manifest["bridge_url"]) as client:
            await client.send(_auth(manifest))
            first = json.loads(await client.recv())
            assert first["type"] == "dashboard_snapshot"
            assert first["snapshot"]["revision"] == 1
            await client.send(json.dumps({"type": "dashboard_ready"}))
            await asyncio.wait_for(bridge.ready.wait(), 2)

            bridge.publish({"revision": 2, "title": "PuriPuly <3", "controls": [], "notice": "x"})
            second = json.loads(await asyncio.wait_for(client.recv(), 2))
            assert second["snapshot"]["revision"] == 2

            await client.send(
                json.dumps(
                    {"type": "dashboard_set", "control": "captions", "enabled": True, "revision": 2}
                )
            )
            for _ in range(50):
                if controls:
                    break
                await asyncio.sleep(0.01)
            assert controls == [("captions", True)]

            await client.send(
                json.dumps(
                    {
                        "type": "dashboard_language",
                        "slot": "peer_target",
                        "code": "ja",
                        "revision": 2,
                    }
                )
            )
            for _ in range(50):
                if len(controls) == 2:
                    break
                await asyncio.sleep(0.01)
            assert controls[1] == ("peer_target", "ja")

            bridge.request_shutdown()
            assert json.loads(await asyncio.wait_for(client.recv(), 2)) == {"type": "shutdown"}
    finally:
        await bridge.close()


async def test_wrong_token_is_rejected() -> None:
    bridge, manifest = await _started_bridge([])
    try:
        async with connect(manifest["bridge_url"]) as client:
            await client.send(_auth(manifest, session_token="wrong"))
            with pytest.raises(ConnectionClosed):
                await asyncio.wait_for(client.recv(), 2)
        assert not bridge.connected
    finally:
        await bridge.close()


async def test_invalid_control_message_closes_the_connection() -> None:
    controls: list = []
    bridge, manifest = await _started_bridge(controls)
    try:
        async with connect(manifest["bridge_url"]) as client:
            await client.send(_auth(manifest))
            await client.recv()
            await client.send(json.dumps({"type": "dashboard_set", "control": "everything"}))
            with pytest.raises(ConnectionClosed):
                await asyncio.wait_for(client.recv(), 2)
        await asyncio.wait_for(bridge.disconnected.wait(), 2)
        assert controls == []
    finally:
        await bridge.close()
