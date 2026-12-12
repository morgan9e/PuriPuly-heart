from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from PySide6.QtCore import QTimer
from PySide6.QtGui import QAction, QCloseEvent, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QMainWindow,
    QMessageBox,
    QTabWidget,
)

from puripuly_heart.qt.bridge import ControlBridge, describe_error, receipt_message
from puripuly_heart.qt.conversation_page import ConversationPage
from puripuly_heart.qt.settings_page import SettingsPage

ICON_PATH = Path(__file__).resolve().parent.parent / "data" / "icons" / "icon.ico"
STATUS_TOPICS = frozenset({"capture", "session_state_changed", "operation"})
SUCCESS = frozenset({"applied", "noop"})
PEER_TERMS = (
    "Translating other people's speech sends their voice to the selected recognition "
    "and translation services. Make sure the people you talk with agree to this.\n\n"
    "Accept and turn on desktop audio translation?"
)


class MainWindow(QMainWindow):
    def __init__(self, settings_path: Path) -> None:
        super().__init__()
        self.setWindowTitle("PuriPuly ❤️")
        self.setWindowIcon(QIcon(str(ICON_PATH)))
        self.resize(960, 760)
        self.bridge = ControlBridge(settings_path, self)
        self.choices: dict = {}
        self.current: dict = {}

        self.conversation = ConversationPage()
        self.settings = SettingsPage(self._apply_setting)
        tabs = QTabWidget()
        tabs.addTab(self.conversation, "Conversation")
        tabs.addTab(self.settings, "Settings")
        self.setCentralWidget(tabs)
        self.connection_label = QLabel("Connecting…")
        self.statusBar().addPermanentWidget(self.connection_label)

        menu = self.menuBar().addMenu("&PuriPuly")
        reconnect = QAction("&Start or reconnect", self)
        reconnect.triggered.connect(self.bridge.request_launch)
        stop = QAction("S&top PuriPuly", self)
        stop.triggered.connect(self._stop_host)
        menu.addAction(reconnect)
        menu.addAction(stop)
        menu.addSeparator()
        quit_action = QAction("&Quit", self)
        quit_action.triggered.connect(self.close)
        menu.addAction(quit_action)

        self._status_timer = QTimer(self)
        self._status_timer.setSingleShot(True)
        self._status_timer.setInterval(250)
        self._status_timer.timeout.connect(self._refresh_status)
        self._settings_timer = QTimer(self)
        self._settings_timer.setSingleShot(True)
        self._settings_timer.setInterval(250)
        self._settings_timer.timeout.connect(self._refresh_settings)

        self.bridge.launching.connect(lambda: self._set_connection("Starting PuriPuly…"))
        self.bridge.attached.connect(self._on_attached)
        self.bridge.detached.connect(self._on_detached)
        self.bridge.event.connect(self._on_event)
        self.conversation.toggle_requested.connect(self._toggle)
        self.conversation.languages_requested.connect(
            lambda change: self._apply("settings.apply", {"changes": {"languages": change}})
        )
        self.conversation.stt_requested.connect(
            lambda channel, provider: self._apply(
                "provider.apply", {"channel": channel, "provider": provider}
            )
        )
        self.conversation.translation_requested.connect(
            lambda model, connection: self._apply(
                "settings.apply",
                {"changes": {"translation.model": model, "translation.connection": connection}},
            )
        )
        self.conversation.text_submitted.connect(
            lambda text: self._apply("text.submit", {"text": text}, quiet=True)
        )
        self.bridge.start()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.bridge.launched_by_client and self.bridge.record is not None:
            future = self.bridge._schedule(self.bridge._submit("app.stop", {}, None))
            try:
                future.result(timeout=15)
            except Exception:
                pass
        self.bridge.close()
        super().closeEvent(event)

    def _set_connection(self, text: str) -> None:
        self.connection_label.setText(text)

    def _on_attached(self, status: dict) -> None:
        record = self.bridge.record
        owner = "started here" if self.bridge.launched_by_client else "attached"
        self._set_connection(f"Connected ({owner}) · {record.instance_id[:8] if record else '?'}")
        self.bridge.query("settings.choices", done=self._on_choices)
        self._show_status(status)

    def _on_detached(self, reason: str) -> None:
        self._set_connection(f"Disconnected: {reason}")
        for key in self.conversation.toggles:
            self.conversation.set_toggle(key, False, "offline")

    def _on_choices(self, choices: Any, error: BaseException | None) -> None:
        if error is not None:
            self.statusBar().showMessage(f"Could not load choices: {describe_error(error)}")
            return
        self.choices = choices
        self.conversation.update_choices(choices)
        self._refresh_settings()

    def _refresh_settings(self) -> None:
        self.bridge.query("settings.current", done=self._on_current)

    def _on_current(self, current: Any, error: BaseException | None) -> None:
        if error is not None:
            return
        self.current = current
        self.conversation.update_settings(current)
        if self.choices:
            self.settings.update_model(self.choices, current)

    def _refresh_status(self) -> None:
        self.bridge.query("app.status", done=lambda s, e: e is None and self._show_status(s))
        self.bridge.query("overlay.status", done=lambda s, e: e is None and self._show_overlay(s))

    def _show_status(self, status: dict) -> None:
        channels = status.get("channels") or {}
        for key in ("self", "peer"):
            channel = channels.get(key) or {}
            capture = channel.get("capture") or {}
            state = capture.get("state") or channel.get("provider_status") or "off"
            provider = channel.get("runtime_provider") or channel.get("selected_provider") or ""
            self.conversation.set_toggle(
                key, bool(channel.get("desired_active")), f"{state}\n{provider}"
            )
        enabled = bool(status.get("translation_enabled"))
        ready = status.get("translation_runtime_ready")
        self.conversation.set_toggle(
            "translation", enabled, "ready" if ready else ("starting" if enabled else "off")
        )

    def _show_overlay(self, status: dict) -> None:
        output = status.get("output") or {}
        enabled = bool(output.get("desired_enabled"))
        lifecycle = output.get("lifecycle") or ("on" if enabled else "off")
        self.conversation.set_toggle("overlay", enabled, f"{lifecycle}\n{status.get('target')}")

    def _on_event(self, event: dict) -> None:
        topic = event.get("topic")
        if topic in ("transcript", "translation"):
            self.conversation.add_event(event)
        elif topic == "settings":
            self._settings_timer.start()
            self._status_timer.start()
        elif topic in STATUS_TOPICS:
            self._status_timer.start()
        elif topic == "error":
            error = event.get("error") or {}
            channel = event.get("channel") or event.get("source") or ""
            self.statusBar().showMessage(f"Error {channel}: {error.get('code')}", 10000)
        elif topic == "gap":
            self._refresh_status()
            self._refresh_settings()

    def _toggle(self, key: str, enabled: bool) -> None:
        if key in ("self", "peer"):
            self._capture(key, enabled, accept_terms=False)
        elif key == "translation":
            self._apply("translation.set", {"enabled": enabled})
        elif key == "overlay":
            self._apply("overlay.set", {"enabled": enabled})

    def _capture(self, channel: str, enabled: bool, *, accept_terms: bool) -> None:
        values: dict[str, Any] = {"channel": channel, "enabled": enabled}
        if accept_terms:
            values["accept_terms"] = True

        def done(receipt: Any, error: BaseException | None) -> None:
            if (
                error is None
                and receipt.get("status") == "action_required"
                and receipt.get("action") == "accept_peer_translation_terms"
            ):
                answer = QMessageBox.question(self, "Desktop audio translation", PEER_TERMS)
                if answer == QMessageBox.StandardButton.Yes:
                    self._capture(channel, enabled, accept_terms=True)
                    return
            self._report("capture.set", receipt, error)

        self.bridge.submit("capture.set", values, done)

    def _apply(self, name: str, values: dict, *, quiet: bool = False) -> None:
        self.statusBar().showMessage(f"{name}…")

        def done(receipt: Any, error: BaseException | None) -> None:
            self._report(name, receipt, error, quiet=quiet)

        self.bridge.submit(name, values, done)

    def _apply_setting(self, field: str, value: Any) -> None:
        self._apply("settings.apply", {"changes": {field: value}})

    def _report(
        self, name: str, receipt: Any, error: BaseException | None, *, quiet: bool = False
    ) -> None:
        self._status_timer.start()
        if error is not None:
            self.statusBar().showMessage(f"{name} failed: {describe_error(error)}", 10000)
            self._settings_timer.start()
            return
        status = receipt.get("status")
        message = f"{name}: {receipt_message(receipt)}"
        if status in SUCCESS and quiet:
            self.statusBar().clearMessage()
            return
        self.statusBar().showMessage(message, 6000)
        if status not in SUCCESS:
            self._settings_timer.start()

    def _stop_host(self) -> None:
        if self.bridge.record is None:
            return
        self.bridge.submit("app.stop", {}, lambda _r, _e: self._set_connection("Stopped"))


def run(settings_path: Path) -> int:
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("com.salee.PuriPulyHeart.Qt")
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("PuriPuly Heart")
    app.setStyle("Fusion")
    window = MainWindow(settings_path)
    window.show()
    return app.exec()
