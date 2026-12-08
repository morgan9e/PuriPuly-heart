from __future__ import annotations

import asyncio
import sys
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

from puripuly_heart.app.ports.osc_control import LANGUAGE_ID_BY_CODE
from puripuly_heart.core.audio.windows_process_table import list_windows_processes
from puripuly_heart.core.dashboard.bridge import DashboardBridge
from puripuly_heart.core.dashboard.process import DashboardSupervisor
from puripuly_heart.core.language import SUPPORTED_LANGUAGES
from puripuly_heart.core.lifecycle import LifecycleScope

_CONTROL_LABEL_KEYS = (
    ("talk", "dashboard.stt_label"),
    ("translate", "dashboard.trans_label"),
    ("listen", "dashboard.peer_label"),
    ("captions", "dashboard.overlay_label"),
)
_CONTROL_PARAMETERS = {
    "talk": "PuriPuly_Talk",
    "translate": "PuriPuly_Trans",
    "listen": "PuriPuly_Listen",
    "captions": "PuriPuly_Captions",
}
_LANGUAGE_SLOTS = (
    ("self_source", "steamvr_dashboard.language.self_source", "PuriPuly_SelfSrcLang"),
    ("self_target", "steamvr_dashboard.language.self_target", "PuriPuly_SelfDstLang"),
    ("peer_source", "steamvr_dashboard.language.peer_source", "PuriPuly_PeerSrcLang"),
    ("peer_target", "steamvr_dashboard.language.peer_target", "PuriPuly_PeerDstLang"),
)
_LANGUAGE_PARAMETERS = {slot: parameter for slot, _key, parameter in _LANGUAGE_SLOTS}
_FIRST_LANGUAGES = ("en", "ko", "ja", "zh-CN", "zh-TW", "ru")
LANGUAGE_CHOICES = _FIRST_LANGUAGES + tuple(
    code for code in SUPPORTED_LANGUAGES if code not in _FIRST_LANGUAGES
)
AUTO_LANGUAGE = "auto"


async def steamvr_process_running() -> bool:
    if sys.platform != "win32":
        return False
    try:
        processes = await asyncio.to_thread(list_windows_processes)
    except OSError, AttributeError:
        return False
    return any(process.image_name.casefold() == "vrserver.exe" for process in processes)


@dataclass(frozen=True, slots=True)
class DashboardControlState:
    talk: bool
    translate: bool
    listen: bool
    captions: bool
    peer_terms_accepted: bool
    locale: str
    self_source: str = "ko"
    self_target: str = "en"
    peer_source: str = "en"
    peer_target: str = "ko"
    peer_auto: bool = False

    def language(self, slot: str) -> str:
        if slot == "peer_source" and self.peer_auto:
            return AUTO_LANGUAGE
        return getattr(self, slot)


Translate = Callable[[str, str], str]
Dispatch = Callable[[str, bool | int], Awaitable[bool]]


def build_dashboard_snapshot(
    state: DashboardControlState,
    revision: int,
    translate: Translate,
    pending: dict[str, bool | str] | None = None,
) -> dict:
    pending = pending or {}

    def text(key: str) -> str:
        return translate(state.locale, key)

    def language_label(code: str) -> str:
        if code == AUTO_LANGUAGE:
            return text("dashboard.peer_source.automatic")
        return text(f"language.{code}")

    controls = []
    for control, label_key in _CONTROL_LABEL_KEYS:
        waiting = control in pending
        on = bool(pending[control]) if waiting else bool(getattr(state, control))
        available = control != "listen" or state.peer_terms_accepted or on
        state_label = text("steamvr_dashboard.on" if on else "steamvr_dashboard.off")
        controls.append(
            {
                "id": control,
                "label": text(label_key),
                "state_label": f"{state_label}…" if waiting else state_label,
                "on": on,
                "available": available,
                "pending": waiting,
            }
        )
    slots = []
    for slot, title_key, _parameter in _LANGUAGE_SLOTS:
        key = f"language:{slot}"
        code = str(pending.get(key, state.language(slot)))
        slots.append(
            {
                "id": slot,
                "title": text(title_key),
                "code": code,
                "label": language_label(code),
                "pending": key in pending,
            }
        )
    return {
        "revision": revision,
        "title": text("app.title"),
        "controls": controls,
        "notice": (
            None if state.peer_terms_accepted else text("steamvr_dashboard.peer_terms_required")
        ),
        "languages": {
            "slots": slots,
            "options": [{"code": code, "label": language_label(code)} for code in LANGUAGE_CHOICES],
            "auto_label": language_label(AUTO_LANGUAGE),
            "back_label": text("steamvr_dashboard.back"),
        },
    }


class SteamVrDashboardOwner:
    def __init__(
        self,
        *,
        state_provider: Callable[[], DashboardControlState | None],
        dispatch: Dispatch,
        steamvr_running: Callable[[], Awaitable[bool]],
        thumbnail_path: Callable[[], Path | None],
        diagnostic: Callable[[str, dict], None],
        translate: Translate,
        supervisor_factory: Callable[..., DashboardSupervisor] = DashboardSupervisor,
        refresh_interval: float = 0.25,
        enabled: bool = sys.platform == "win32",
    ) -> None:
        self._state_provider = state_provider
        self._dispatch = dispatch
        self._diagnostic = diagnostic
        self._translate = translate
        self._refresh_interval = refresh_interval
        self._enabled = enabled
        self._scope = LifecycleScope("SteamVrDashboardOwner")
        self._pending: dict[str, bool | str] = {}
        self._revision = 0
        self._published: dict | None = None
        self._closed = False
        self._refresh_task: asyncio.Task | None = None
        self.bridge = DashboardBridge(control=self._on_control, language=self._on_language)
        self.supervisor = supervisor_factory(
            bridge=self.bridge,
            steamvr_running=steamvr_running,
            diagnostic=diagnostic,
            thumbnail_path=thumbnail_path,
        )

    async def start(self) -> None:
        if not self._enabled or self._closed or self._refresh_task is not None:
            return
        self.notify_state_changed()
        await self.supervisor.start()
        self._refresh_task = self._scope.create_task(self._refresh(), name="refresh")

    def notify_state_changed(self) -> None:
        if self._closed:
            return
        try:
            state = self._state_provider()
        except Exception as exc:
            self._diagnostic("state_unavailable", {"error_type": type(exc).__name__})
            return
        if state is None:
            return
        content = build_dashboard_snapshot(state, 0, self._translate, self._pending)
        if self._published is not None and content == {**self._published, "revision": 0}:
            return
        self._revision += 1
        self._published = {**content, "revision": self._revision}
        self.bridge.publish(self._published)

    async def _refresh(self) -> None:
        while not self._closed:
            await asyncio.sleep(self._refresh_interval)
            if self.bridge.connected:
                self.notify_state_changed()

    def _on_control(self, control: str, enabled: bool) -> None:
        if self._closed or control not in _CONTROL_PARAMETERS or control in self._pending:
            return
        self._pending[control] = enabled
        self.notify_state_changed()
        self._scope.create_task(self._apply(control, enabled), name=f"control-{control}")

    def _on_language(self, slot: str, code: str) -> None:
        key = f"language:{slot}"
        if self._closed or slot not in _LANGUAGE_PARAMETERS or key in self._pending:
            return
        if code not in LANGUAGE_ID_BY_CODE and not (
            slot == "peer_source" and code == AUTO_LANGUAGE
        ):
            self._diagnostic("language_refused", {"slot": slot, "reason": "unknown"})
            return
        self._pending[key] = code
        self.notify_state_changed()
        self._scope.create_task(self._apply_language(slot, code), name=f"language-{slot}")

    async def _apply(self, control: str, enabled: bool) -> None:
        try:
            state = self._state_provider()
            if control == "listen" and enabled and state is not None:
                if not state.peer_terms_accepted:
                    self._diagnostic("control_refused", {"control": control, "reason": "terms"})
                    return
            applied = await self._dispatch(_CONTROL_PARAMETERS[control], enabled)
            self._diagnostic(
                "control_applied" if applied else "control_rejected",
                {"control": control, "enabled": enabled},
            )
        except Exception as exc:
            self._diagnostic(
                "control_failed",
                {"control": control, "error_type": type(exc).__name__},
            )
        finally:
            self._pending.pop(control, None)
            self.notify_state_changed()

    async def _apply_language(self, slot: str, code: str) -> None:
        if slot != "peer_source":
            steps = [(_LANGUAGE_PARAMETERS[slot], code)]
        elif code == AUTO_LANGUAGE:
            steps = [("PuriPuly_PeerAuto", True)]
        else:
            steps = [("PuriPuly_PeerSrcLang", code), ("PuriPuly_PeerAuto", False)]
        try:
            for parameter, value in steps:
                state = self._state_provider()
                if state is not None and _language_step_satisfied(state, parameter, value):
                    continue
                payload = value if isinstance(value, bool) else LANGUAGE_ID_BY_CODE[value]
                if not await self._dispatch(parameter, payload):
                    self._diagnostic("language_rejected", {"slot": slot, "parameter": parameter})
                    return
            self._diagnostic("language_applied", {"slot": slot, "code": code})
        except Exception as exc:
            self._diagnostic(
                "language_failed",
                {"slot": slot, "error_type": type(exc).__name__},
            )
        finally:
            self._pending.pop(f"language:{slot}", None)
            self.notify_state_changed()

    async def close(self) -> None:
        self._closed = True
        try:
            await self.supervisor.close()
        finally:
            await self._scope.close()


def _language_step_satisfied(
    state: DashboardControlState, parameter: str, value: bool | str
) -> bool:
    if parameter == "PuriPuly_PeerAuto":
        return state.peer_auto is value
    if parameter == "PuriPuly_PeerSrcLang":
        return state.peer_source == value
    slot = next(slot for slot, name in _LANGUAGE_PARAMETERS.items() if name == parameter)
    return getattr(state, slot) == value
