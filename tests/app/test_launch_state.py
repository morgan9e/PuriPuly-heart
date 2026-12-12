from __future__ import annotations

import asyncio
from dataclasses import replace

import pytest

from puripuly_heart.app.ports.settings_view import RestoreLastStateSettingsIntent
from puripuly_heart.app.services.launch_state import LaunchStateOwner
from puripuly_heart.app.services.settings.settings_application import (
    general_settings_snapshot,
    materialize_immediate_settings_intent,
)
from puripuly_heart.app.services.settings.settings_mutation_legacy import (
    build_ui_prompt_clipboard_state_settings_path_patch,
)
from puripuly_heart.config.settings_vnext import serialization
from puripuly_heart.config.settings_vnext.schema import AppSettingsVNext, LastSessionState


def _settings(*, enabled: bool, saved: LastSessionState | None = None) -> AppSettingsVNext:
    settings = AppSettingsVNext()
    return replace(
        settings,
        intent=replace(settings.intent, ui=replace(settings.intent.ui, restore_last_state=enabled)),
        state=replace(settings.state, last_session=saved or LastSessionState()),
    )


class _Harness:
    def __init__(self, settings: AppSettingsVNext) -> None:
        self.settings = settings
        self.live = LastSessionState()
        self.persisted: list[LastSessionState] = []
        self.logs: list[str] = []
        self.owner = LaunchStateOwner(
            settings_provider=lambda: self.settings,
            live_state=lambda: self.live,
            persist_settings_state=self.persist,
            log=self.logs.append,
        )

    async def persist(self, base: AppSettingsVNext, committed: AppSettingsVNext) -> bool:
        assert build_ui_prompt_clipboard_state_settings_path_patch(base, committed)
        self.settings = replace(
            self.settings,
            state=replace(self.settings.state, last_session=committed.state.last_session),
        )
        self.persisted.append(committed.state.last_session)
        return True

    async def settle(self) -> None:
        for _ in range(5):
            await asyncio.sleep(0)
        task = self.owner._record_task
        if task is not None:
            await task


class _Control:
    def __init__(self, harness: _Harness, statuses: dict[tuple[str, str | None], str]) -> None:
        self.harness = harness
        self.statuses = statuses
        self.calls: list[tuple[str, dict]] = []
        self._results: dict[str, dict] = {}

    async def submit(self, command, arguments, *, request_id, expected_revision=None):
        self.calls.append((command, arguments))
        key = (command, arguments.get("channel"))
        status = self.statuses.get(key, "applied")
        if status == "applied":
            field = {
                ("translation.set", None): "translation",
                ("overlay.set", None): "overlay",
                ("capture.set", "self"): "self_capture",
                ("capture.set", "peer"): "peer_capture",
            }[key]
            self.harness.live = replace(self.harness.live, **{field: True})
        self.harness.owner.observe_toggle()
        self._results[request_id] = {"operation_id": request_id, "status": status}
        return {"operation_id": request_id, "status": "accepted"}

    async def wait(self, operation_id, timeout=None):
        return self._results[operation_id]


@pytest.mark.asyncio
async def test_toggle_changes_persist_only_when_tuple_changes_and_setting_is_on() -> None:
    harness = _Harness(_settings(enabled=True))
    await harness.owner.restore(_Control(harness, {}))

    harness.live = LastSessionState(self_capture=True, translation=True)
    harness.owner.observe_toggle()
    harness.owner.observe_toggle()
    await harness.settle()
    harness.owner.observe_toggle()
    await harness.settle()
    assert harness.persisted == [LastSessionState(self_capture=True, translation=True)]

    harness.settings = replace(
        harness.settings,
        intent=replace(
            harness.settings.intent,
            ui=replace(harness.settings.intent.ui, restore_last_state=False),
        ),
    )
    harness.owner.observe_settings()
    harness.live = LastSessionState(overlay=True)
    harness.owner.observe_toggle()
    await harness.settle()
    assert len(harness.persisted) == 1

    harness.settings = replace(
        harness.settings,
        intent=replace(
            harness.settings.intent,
            ui=replace(harness.settings.intent.ui, restore_last_state=True),
        ),
    )
    harness.owner.observe_settings()
    await harness.settle()
    assert harness.persisted[-1] == LastSessionState(overlay=True)
    await harness.owner.close()


@pytest.mark.asyncio
async def test_restore_runs_in_order_and_skips_action_required_without_recording() -> None:
    saved = LastSessionState(self_capture=True, peer_capture=True, translation=True, overlay=True)
    harness = _Harness(_settings(enabled=True, saved=saved))
    control = _Control(harness, {("capture.set", "peer"): "action_required"})

    outcomes = await harness.owner.restore(control)
    await harness.settle()

    assert [(command, arguments.get("channel")) for command, arguments in control.calls] == [
        ("translation.set", None),
        ("overlay.set", None),
        ("capture.set", "self"),
        ("capture.set", "peer"),
    ]
    assert all(arguments["enabled"] is True for _command, arguments in control.calls)
    assert outcomes == (
        ("translation", "applied"),
        ("overlay", "applied"),
        ("self_capture", "applied"),
        ("peer_capture", "action_required"),
    )
    assert any("peer_capture needs user action" in line for line in harness.logs)
    assert harness.persisted == []
    assert harness.settings.state.last_session == saved
    await harness.owner.close()


@pytest.mark.asyncio
async def test_restore_skipped_when_setting_off_and_only_enabled_items_are_restored() -> None:
    saved = LastSessionState(self_capture=True, translation=True)
    harness = _Harness(_settings(enabled=False, saved=saved))
    control = _Control(harness, {})
    assert await harness.owner.restore(control) == ()
    assert control.calls == []

    harness = _Harness(_settings(enabled=True, saved=saved))
    control = _Control(harness, {})
    await harness.owner.restore(control)
    assert [command for command, _arguments in control.calls] == [
        "translation.set",
        "capture.set",
    ]
    await harness.owner.close()


@pytest.mark.asyncio
async def test_toggles_before_restore_finish_are_recorded_after_restore() -> None:
    harness = _Harness(_settings(enabled=True))
    harness.live = LastSessionState(overlay=True)
    harness.owner.observe_toggle()
    await harness.settle()
    assert harness.persisted == []

    assert harness.owner.schedule_restore(_Control(harness, {}))
    await harness.owner._restore_task
    await harness.settle()
    assert harness.persisted == [LastSessionState(overlay=True)]
    await harness.owner.close()
    harness.owner.observe_toggle()
    assert harness.owner.schedule_restore(_Control(harness, {})) is False


def test_setting_and_last_session_round_trip() -> None:
    settings = materialize_immediate_settings_intent(
        _settings(enabled=False), RestoreLastStateSettingsIntent(True)
    )
    settings = replace(
        settings,
        state=replace(
            settings.state,
            last_session=LastSessionState(peer_capture=True, overlay=True),
        ),
    )
    assert general_settings_snapshot(settings).restore_last_state is True

    data = serialization.to_dict(settings)
    assert data["intent"]["ui"]["restore_last_state"] is True
    assert data["state"]["last_session"] == {
        "self_capture": False,
        "peer_capture": True,
        "translation": False,
        "overlay": True,
    }
    loaded = serialization.from_dict(data)
    assert loaded.intent.ui.restore_last_state is True
    assert loaded.state.last_session == LastSessionState(peer_capture=True, overlay=True)

    legacy = serialization.to_dict(AppSettingsVNext())
    legacy["intent"]["ui"].pop("restore_last_state")
    legacy["state"].pop("last_session")
    defaults = serialization.from_dict(legacy)
    assert defaults.intent.ui.restore_last_state is False
    assert defaults.state.last_session == LastSessionState()
