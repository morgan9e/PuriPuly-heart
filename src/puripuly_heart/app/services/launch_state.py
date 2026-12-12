from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from typing import Protocol
from uuid import uuid4

from puripuly_heart.config.settings_vnext.schema import AppSettingsVNext, LastSessionState
from puripuly_heart.core.lifecycle import LifecycleScope

LAUNCH_STATE_RESTORE_STEPS: tuple[tuple[str, str, Mapping[str, object]], ...] = (
    ("translation", "translation.set", {"enabled": True}),
    ("overlay", "overlay.set", {"enabled": True}),
    ("self_capture", "capture.set", {"channel": "self", "enabled": True}),
    ("peer_capture", "capture.set", {"channel": "peer", "enabled": True}),
)
LAUNCH_STATE_RESTORE_TIMEOUT_S = 120.0

_RESTORING: ContextVar[bool] = ContextVar("launch_state_restoring", default=False)


class LaunchStateControl(Protocol):
    async def submit(
        self,
        command: str,
        arguments: dict,
        *,
        request_id: str,
        expected_revision: int | None = None,
    ) -> dict: ...

    async def wait(self, operation_id: str, timeout: float | None = None) -> dict: ...


@dataclass(slots=True)
class LaunchStateOwner:
    settings_provider: Callable[[], AppSettingsVNext | None]
    live_state: Callable[[], LastSessionState | None]
    persist_settings_state: Callable[[AppSettingsVNext, AppSettingsVNext], Awaitable[bool]]
    log: Callable[[str], None]
    restore_timeout_s: float = LAUNCH_STATE_RESTORE_TIMEOUT_S
    _scope: LifecycleScope = field(
        init=False, default_factory=lambda: LifecycleScope("launch-state"), repr=False
    )
    _armed: bool = field(init=False, default=False)
    _closed: bool = field(init=False, default=False)
    _deferred: bool = field(init=False, default=False)
    _enabled_seen: bool = field(init=False, default=False)
    _record_requested: bool = field(init=False, default=False)
    _record_sequence: int = field(init=False, default=0)
    _record_task: asyncio.Task[None] | None = field(init=False, default=None, repr=False)
    _restore_task: asyncio.Task[object] | None = field(init=False, default=None, repr=False)

    def enabled(self) -> bool:
        settings = self.settings_provider()
        return bool(settings is not None and settings.intent.ui.restore_last_state)

    def observe_toggle(self) -> None:
        if self._closed or _RESTORING.get():
            return
        if not self._armed:
            self._deferred = True
            return
        if self.enabled():
            self._request_record()

    def observe_settings(self) -> None:
        if self._closed or _RESTORING.get() or not self._armed:
            return
        enabled = self.enabled()
        turned_on = enabled and not self._enabled_seen
        self._enabled_seen = enabled
        if turned_on:
            self._request_record()

    def schedule_restore(self, control: LaunchStateControl) -> bool:
        if self._closed or self._restore_task is not None:
            return False
        self._restore_task = self._scope.create_task(self.restore(control), name="restore")
        return True

    async def restore(self, control: LaunchStateControl) -> tuple[tuple[str, str], ...]:
        outcomes: list[tuple[str, str]] = []
        token = _RESTORING.set(True)
        try:
            settings = self.settings_provider()
            if settings is None or not settings.intent.ui.restore_last_state:
                return ()
            saved = settings.state.last_session
            for name, command, arguments in LAUNCH_STATE_RESTORE_STEPS:
                if self._closed:
                    break
                if not getattr(saved, name):
                    continue
                outcomes.append((name, await self._restore_step(control, name, command, arguments)))
            return tuple(outcomes)
        finally:
            _RESTORING.reset(token)
            self._arm()

    async def _restore_step(
        self,
        control: LaunchStateControl,
        name: str,
        command: str,
        arguments: Mapping[str, object],
    ) -> str:
        try:
            receipt = await control.submit(
                command,
                dict(arguments),
                request_id=f"launch-state-{name}-{uuid4().hex}",
            )
            receipt = await control.wait(receipt["operation_id"], timeout=self.restore_timeout_s)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self.log(f"[LaunchState] Restore skipped: {name} ({type(exc).__name__})")
            return "failed"
        status = str(receipt.get("status"))
        if status in {"applied", "degraded"}:
            self.log(f"[LaunchState] Restored {name} ({status})")
        elif status == "action_required":
            self.log(f"[LaunchState] Restore skipped: {name} needs user action")
        elif status in {"accepted", "running"}:
            self.log(f"[LaunchState] Restore still pending: {name}")
        else:
            self.log(f"[LaunchState] Restore skipped: {name} ({status})")
        return status

    def _arm(self) -> None:
        if self._armed:
            return
        self._armed = True
        self._enabled_seen = self.enabled()
        deferred = self._deferred
        self._deferred = False
        if deferred and self._enabled_seen and not self._closed:
            self._request_record()

    def _request_record(self) -> None:
        self._record_requested = True
        task = self._record_task
        if task is not None and not task.done():
            return
        self._record_sequence += 1
        try:
            self._record_task = self._scope.create_task(
                self._record_pending(), name=f"record-{self._record_sequence}"
            )
        except RuntimeError:
            self._record_requested = False

    async def _record_pending(self) -> None:
        while self._record_requested:
            self._record_requested = False
            await self.record()

    async def record(self) -> bool:
        settings = self.settings_provider()
        live = self.live_state()
        if settings is None or live is None or not settings.intent.ui.restore_last_state:
            return False
        if settings.state.last_session == live:
            return False
        updated = replace(settings, state=replace(settings.state, last_session=live))
        try:
            persisted = await self.persist_settings_state(settings, updated)
        except asyncio.CancelledError:
            raise
        except Exception:
            persisted = False
        if not persisted:
            self.log("[LaunchState] Failed to save last state")
        return bool(persisted)

    def stop_ingress(self) -> None:
        self._closed = True
        task = self._restore_task
        if task is not None and not task.done():
            task.cancel()

    async def close(self) -> None:
        self.stop_ingress()
        task = self._record_task
        if task is not None and not task.done():
            await asyncio.gather(task, return_exceptions=True)
        await self._scope.close()


__all__ = [
    "LAUNCH_STATE_RESTORE_STEPS",
    "LAUNCH_STATE_RESTORE_TIMEOUT_S",
    "LaunchStateControl",
    "LaunchStateOwner",
]
