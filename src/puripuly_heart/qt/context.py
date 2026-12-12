from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QTimer, Signal

from puripuly_heart.qt.bridge import ControlBridge, describe_error, receipt_message
from puripuly_heart.qt.choices import intent_value
from puripuly_heart.ui.i18n import set_locale, t

Done = Callable[[Any, BaseException | None], None]
SUCCESS = frozenset({"applied", "noop"})
STATUS_TOPICS = frozenset({"capture", "session_state_changed", "operation"})


class AppContext(QObject):
    connection_changed = Signal()
    choices_changed = Signal()
    settings_changed = Signal()
    status_changed = Signal()
    accounts_changed = Signal()
    models_changed = Signal()
    auth_event = Signal(dict)
    conversation = Signal(dict)
    notice = Signal(str, str)
    locale_changed = Signal()

    def __init__(self, settings_path: Path, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.settings_path = settings_path
        self.bridge = ControlBridge(settings_path, self)
        self.connected = False
        self.connection_text = t("display.connecting")
        self.choices: dict = {}
        self.current: dict = {}
        self.intent: dict = {}
        self.private_presence: dict = {}
        self.status: dict = {}
        self.overlay: dict = {}
        self.accounts: dict = {}
        self.auth: dict = {}
        self.secrets: dict = {}
        self.models: dict = {}
        self.gpu: dict = {}
        self.photo: dict = {}
        self.osc: dict = {}
        self.audio_target: dict = {}
        self.consent: dict = {}
        self.presets: dict = {}
        self._locale = set_locale((self.private().get("ui") or {}).get("locale") or "en")
        self.connection_text = t("display.connecting")
        self._timers: dict[str, QTimer] = {}
        for name, interval, handler in (
            ("settings", 150, self.refresh_settings),
            ("status", 150, self.refresh_status),
            ("accounts", 300, self.refresh_accounts),
            ("models", 300, self.refresh_models),
        ):
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.setInterval(interval)
            timer.timeout.connect(handler)
            self._timers[name] = timer
        self._poll = QTimer(self)
        self._poll.setInterval(2000)
        self._poll.timeout.connect(self.refresh_status)
        self._slow_poll = QTimer(self)
        self._slow_poll.setInterval(30000)
        self._slow_poll.timeout.connect(self.refresh_accounts)
        self.bridge.launching.connect(lambda: self._set_connection(False, t("display.connecting")))
        self.bridge.attached.connect(self._on_attached)
        self.bridge.detached.connect(lambda reason: self._set_connection(False, reason))
        self.bridge.event.connect(self._on_event)

    def start(self) -> None:
        self.bridge.start()

    def schedule(self, name: str) -> None:
        self._timers[name].start()

    def value(self, field: str) -> Any:
        return intent_value(self.intent, field)

    def section(self, *path: str) -> Any:
        node: Any = self.intent
        for part in path:
            node = node.get(part) if isinstance(node, dict) else None
        return node

    def choice_list(self, key: str) -> list:
        value = self.choices.get("choices", {}).get(key)
        return value if isinstance(value, list) else []

    def private(self) -> dict:
        try:
            data = json.loads(self.settings_path.read_text(encoding="utf-8"))
        except Exception:
            return {}
        intent = data.get("intent") if isinstance(data, dict) else None
        return intent if isinstance(intent, dict) else {}

    def query(self, name: str, values: dict | None = None, done: Done | None = None) -> None:
        self.bridge.query(name, values, done)

    def submit(
        self,
        name: str,
        values: dict,
        done: Done | None = None,
        *,
        quiet: bool = False,
        refresh: tuple[str, ...] = ("status",),
    ) -> None:
        def finish(receipt: Any, error: BaseException | None) -> None:
            for group in refresh:
                self.schedule(group)
            if not quiet:
                if error is not None:
                    self.notice.emit(describe_error(error), "error")
                elif receipt.get("status") not in SUCCESS and receipt.get("status") != (
                    "action_required"
                ):
                    self.notice.emit(f"{name}: {receipt_message(receipt)}", "error")
            if done is not None:
                done(receipt, error)

        self.bridge.submit(name, values, finish)

    def apply(self, changes: dict, done: Done | None = None) -> None:
        self.submit(
            "settings.apply",
            {"changes": changes},
            done,
            refresh=("settings", "status"),
        )

    def refresh_all(self) -> None:
        self.refresh_choices()
        self.refresh_status()
        self.refresh_accounts()
        self.refresh_models()

    def refresh_choices(self) -> None:
        def done(result: Any, error: BaseException | None) -> None:
            if error is None:
                self.choices = result
                self.choices_changed.emit()
            self.refresh_settings()

        self.query("settings.choices", done=done)

    def refresh_settings(self) -> None:
        def done(result: Any, error: BaseException | None) -> None:
            if error is not None:
                return
            self.current = result
            self.intent = (result.get("settings") or {}).get("intent") or {}
            self.private_presence = result.get("private_presence") or {}
            locale = self.value("locale") or "en"
            if set_locale(locale) != self._locale:
                self._locale = set_locale(locale)
                self.locale_changed.emit()
            self.settings_changed.emit()

        self.query("settings.current", done=done)
        self._fetch("audio.target", "audio_target", self.settings_changed)
        self._fetch("presets.inspect", "presets", self.settings_changed)

    def refresh_status(self) -> None:
        if not self.connected:
            return
        self._fetch("app.status", "status", self.status_changed)
        self._fetch("overlay.status", "overlay", self.status_changed)
        self._fetch("osc.status", "osc", self.status_changed)
        self._fetch("gpu.status", "gpu", self.status_changed)

    def refresh_accounts(self) -> None:
        if not self.connected:
            return
        self._fetch("accounts.status", "accounts", self.accounts_changed)
        self._fetch("auth.status", "auth", self.accounts_changed)
        self._fetch("secrets.presence", "secrets", self.accounts_changed)
        self._fetch("photo.status", "photo", self.accounts_changed)
        self._fetch("consent.peer_translation", "consent", self.accounts_changed)

    def refresh_models(self) -> None:
        if self.connected:
            self._fetch("models.status", "models", self.models_changed)

    def _fetch(self, query: str, attribute: str, signal: Signal) -> None:
        def done(result: Any, error: BaseException | None) -> None:
            if error is None and isinstance(result, dict):
                setattr(self, attribute, result)
                signal.emit()

        self.query(query, done=done)

    def _set_connection(self, connected: bool, text: str) -> None:
        self.connected = connected
        self.connection_text = text
        if connected:
            self._poll.start()
            self._slow_poll.start()
        else:
            self._poll.stop()
            self._slow_poll.stop()
        self.connection_changed.emit()

    def _on_attached(self, status: dict) -> None:
        self.status = status
        self._set_connection(True, t("display.connected"))
        self.refresh_all()
        self.submit("accounts.managed.refresh", {}, quiet=True, refresh=("accounts",))

    def _on_event(self, event: dict) -> None:
        topic = event.get("topic")
        if topic in ("transcript", "translation"):
            self.conversation.emit(event)
        elif topic == "settings":
            self.schedule("settings")
            self.schedule("status")
            self.schedule("accounts")
        elif topic in STATUS_TOPICS:
            self.schedule("status")
            if topic == "operation":
                self.schedule("models")
        elif topic == "auth":
            self.auth_event.emit(event)
            self.schedule("accounts")
        elif topic == "error":
            error = event.get("error") or {}
            code = error.get("code") or "unknown"
            self.notice.emit(t(f"error.{code}", default=code.replace("_", " ")), "error")
        elif topic == "gap":
            self.refresh_all()
