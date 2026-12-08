from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from puripuly_heart.app.ports.osc_control import LANGUAGE_ID_BY_CODE
from puripuly_heart.app.services.steamvr_dashboard import (
    DashboardControlState,
    SteamVrDashboardOwner,
    build_dashboard_snapshot,
)
from puripuly_heart.core.dashboard.bridge import DashboardBridge
from puripuly_heart.core.dashboard.process import DashboardSupervisor
from puripuly_heart.ui.i18n import t_for_locale


def _state(**overrides) -> DashboardControlState:
    values = {
        "talk": True,
        "translate": False,
        "listen": False,
        "captions": True,
        "peer_terms_accepted": True,
        "locale": "en",
    }
    values.update(overrides)
    return DashboardControlState(**values)


def test_snapshot_lists_four_controls_with_their_state() -> None:
    snapshot = build_dashboard_snapshot(_state(), 7, t_for_locale)

    assert snapshot["revision"] == 7
    assert snapshot["title"] == "PuriPuly <3"
    assert snapshot["notice"] is None
    assert [(c["id"], c["label"], c["on"], c["state_label"]) for c in snapshot["controls"]] == [
        ("talk", "TALK", True, "ON"),
        ("translate", "TRANS", False, "OFF"),
        ("listen", "LISTEN", False, "OFF"),
        ("captions", "CAPTIONS", True, "ON"),
    ]
    assert all(control["available"] for control in snapshot["controls"])


def test_listen_needs_desktop_consent_first() -> None:
    snapshot = build_dashboard_snapshot(
        _state(peer_terms_accepted=False, locale="ko"), 1, t_for_locale
    )

    listen = next(c for c in snapshot["controls"] if c["id"] == "listen")
    assert listen["available"] is False
    assert snapshot["notice"]
    assert "LISTEN" in snapshot["notice"]
    assert next(c for c in snapshot["controls"] if c["id"] == "talk")["state_label"] == "켜짐"


class _Dispatch:
    def __init__(self, *, applied: bool = True, gate: asyncio.Event | None = None) -> None:
        self.calls: list[tuple[str, bool | int]] = []
        self.applied = applied
        self.gate = gate

    async def __call__(self, parameter: str, value: bool | int) -> bool:
        self.calls.append((parameter, value))
        if self.gate is not None:
            await self.gate.wait()
        return self.applied


class _IdleSupervisor:
    def __init__(self, **_kwargs) -> None:
        self.closed = False

    async def start(self) -> None:
        return None

    async def close(self) -> None:
        self.closed = True


def _owner(state, dispatch: _Dispatch) -> SteamVrDashboardOwner:
    async def never_running() -> bool:
        return False

    provider = state if callable(state) else (lambda: state)
    return SteamVrDashboardOwner(
        state_provider=provider,
        dispatch=dispatch,
        steamvr_running=never_running,
        thumbnail_path=lambda: None,
        diagnostic=lambda stage, fields: None,
        translate=t_for_locale,
        supervisor_factory=_IdleSupervisor,
        enabled=True,
    )


@pytest.mark.parametrize(
    ("control", "parameter"),
    [
        ("talk", "PuriPuly_Talk"),
        ("translate", "PuriPuly_Trans"),
        ("listen", "PuriPuly_Listen"),
        ("captions", "PuriPuly_Captions"),
    ],
)
async def test_panel_clicks_go_through_the_vrchat_osc_controls(
    control: str, parameter: str
) -> None:
    dispatch = _Dispatch()
    owner = _owner(_state(), dispatch)
    try:
        await owner._apply(control, True)
    finally:
        await owner.close()

    assert dispatch.calls == [(parameter, True)]


async def test_listen_is_not_enabled_from_vr_without_consent() -> None:
    dispatch = _Dispatch()
    owner = _owner(_state(peer_terms_accepted=False), dispatch)
    try:
        await owner._apply("listen", True)
        await owner._apply("listen", False)
    finally:
        await owner.close()

    assert dispatch.calls == [("PuriPuly_Listen", False)]


async def test_click_shows_the_requested_state_until_the_app_finishes() -> None:
    gate = asyncio.Event()
    dispatch = _Dispatch(gate=gate)
    state = {"value": _state(captions=True)}
    owner = _owner(lambda: state["value"], dispatch)
    try:
        owner.notify_state_changed()
        owner._on_control("captions", False)
        captions = owner._published["controls"][3]
        assert (captions["on"], captions["pending"], captions["state_label"]) == (
            False,
            True,
            "OFF…",
        )
        owner._on_control("captions", True)
        await asyncio.sleep(0)
        assert dispatch.calls == [("PuriPuly_Captions", False)]

        state["value"] = _state(captions=False)
        gate.set()
        for _ in range(50):
            if not owner._published["controls"][3]["pending"]:
                break
            await asyncio.sleep(0.01)
        captions = owner._published["controls"][3]
        assert (captions["on"], captions["pending"], captions["state_label"]) == (
            False,
            False,
            "OFF",
        )
    finally:
        await owner.close()


def test_snapshot_lists_language_slots_and_choices() -> None:
    snapshot = build_dashboard_snapshot(
        _state(self_source="ko", self_target="en", peer_source="ja", peer_auto=True),
        1,
        t_for_locale,
    )

    languages = snapshot["languages"]
    assert [(s["id"], s["code"], s["label"]) for s in languages["slots"]] == [
        ("self_source", "ko", "Korean"),
        ("self_target", "en", "English"),
        ("peer_source", "auto", "Automatic detection"),
        ("peer_target", "ko", "Korean"),
    ]
    codes = [option["code"] for option in languages["options"]]
    assert codes[:3] == ["en", "ko", "ja"]
    assert sorted(codes) == sorted(LANGUAGE_ID_BY_CODE)
    assert languages["back_label"] == "Back"


@pytest.mark.parametrize(
    ("slot", "code", "overrides", "expected"),
    [
        ("self_target", "ja", {}, [("PuriPuly_SelfDstLang", 16)]),
        ("self_source", "ko", {}, []),
        (
            "peer_source",
            "zh-CN",
            {"peer_auto": True},
            [("PuriPuly_PeerSrcLang", 33), ("PuriPuly_PeerAuto", False)],
        ),
        ("peer_source", "en", {"peer_auto": True}, [("PuriPuly_PeerAuto", False)]),
        ("peer_source", "auto", {}, [("PuriPuly_PeerAuto", True)]),
        ("peer_target", "ru", {}, [("PuriPuly_PeerDstLang", 26)]),
    ],
)
async def test_language_choices_go_through_the_vrchat_osc_controls(
    slot: str, code: str, overrides: dict, expected: list
) -> None:
    dispatch = _Dispatch()
    owner = _owner(_state(**overrides), dispatch)
    try:
        await owner._apply_language(slot, code)
    finally:
        await owner.close()

    assert dispatch.calls == expected


async def test_unknown_language_or_auto_outside_listen_source_is_refused() -> None:
    dispatch = _Dispatch()
    owner = _owner(_state(), dispatch)
    try:
        owner._on_language("self_source", "auto")
        owner._on_language("peer_target", "xx")
        await asyncio.sleep(0)
    finally:
        await owner.close()

    assert dispatch.calls == []
    assert owner._pending == {}


async def test_snapshot_revision_only_moves_when_content_changes() -> None:
    state = {"value": _state()}
    owner = _owner(lambda: state["value"], _Dispatch())
    try:
        owner.notify_state_changed()
        owner.notify_state_changed()
        assert owner._published["revision"] == 1
        state["value"] = _state(captions=False)
        owner.notify_state_changed()
        assert owner._published["revision"] == 2
    finally:
        await owner.close()


class _FakeProcess:
    def __init__(self, bridge: DashboardBridge, exit_code: int, ready: bool) -> None:
        self.pid = 4242
        self.returncode: int | None = None
        self._exit = asyncio.get_running_loop().create_future()
        self._planned = exit_code
        if ready:
            bridge.ready.set()

    def finish(self) -> None:
        if not self._exit.done():
            self.returncode = self._planned
            self._exit.set_result(self._planned)

    async def wait_for_exit(self) -> int | None:
        return await self._exit

    async def terminate(self) -> None:
        self.finish()

    async def finish_readers(self) -> None:
        return None


class _FakeRunner:
    def __init__(self, bridge: DashboardBridge, *, exit_code: int, ready: bool = True) -> None:
        self.bridge = bridge
        self.exit_code = exit_code
        self.ready = ready
        self.spawned: list[_FakeProcess] = []
        self.manifests: list[dict] = []

    def prepare(self) -> Path:
        return Path("PuriPulyHeartOverlay.exe")

    async def spawn(self, executable, manifest_path, *, task_factory):
        process = _FakeProcess(self.bridge, self.exit_code, self.ready)
        self.spawned.append(process)
        asyncio.get_running_loop().call_later(0.05, process.finish)
        return process


async def test_supervisor_waits_for_steamvr_and_restarts_after_it_returns() -> None:
    bridge = DashboardBridge(control=lambda control, enabled: None)
    runner = _FakeRunner(bridge, exit_code=0)
    steamvr = {"running": False}
    events: list[str] = []

    async def running() -> bool:
        return steamvr["running"]

    supervisor = DashboardSupervisor(
        bridge=bridge,
        steamvr_running=running,
        diagnostic=lambda stage, fields: events.append(stage),
        thumbnail_path=lambda: Path("C:/icon.png"),
        runner=runner,
        poll_interval=0.01,
        steamvr_exit_timeout=5,
    )
    await supervisor.start()
    try:
        await asyncio.sleep(0.05)
        assert runner.spawned == []
        steamvr["running"] = True
        for _ in range(100):
            if "steamvr_stopped" in events:
                break
            await asyncio.sleep(0.01)
        assert events[:2] == ["process_started", "steamvr_stopped"]
        assert len(runner.spawned) == 1
        await asyncio.sleep(0.05)
        assert len(runner.spawned) == 1
        steamvr["running"] = False
        await asyncio.sleep(1.1)
        steamvr["running"] = True
        for _ in range(100):
            if len(runner.spawned) == 2:
                break
            await asyncio.sleep(0.01)
        assert len(runner.spawned) == 2
    finally:
        await supervisor.close()


async def test_supervisor_stops_retrying_after_repeated_failures() -> None:
    bridge = DashboardBridge(control=lambda control, enabled: None)
    runner = _FakeRunner(bridge, exit_code=1, ready=False)
    supervisor = DashboardSupervisor(
        bridge=bridge,
        steamvr_running=lambda: asyncio.sleep(0, result=True),
        diagnostic=lambda stage, fields: None,
        runner=runner,
        poll_interval=0.01,
        startup_timeout=0.2,
        failure_limit=2,
    )
    original_pause = supervisor._pause

    async def fast_pause(seconds: float) -> bool:
        return await original_pause(min(seconds, 0.01))

    supervisor._pause = fast_pause
    await supervisor.start()
    try:
        await asyncio.sleep(0.6)
        assert len(runner.spawned) == 2
        assert supervisor.failures == 2
    finally:
        await supervisor.close()
