from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QCloseEvent, QDesktopServices, QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from puripuly_heart.qt.bridge import ControlBridge, describe_error, receipt_message
from puripuly_heart.qt.dashboard import DashboardPage, LogPage
from puripuly_heart.qt.settings_page import SettingsPage
from puripuly_heart.qt.theme import THEME, WINDOW_HEIGHT, WINDOW_WIDTH
from puripuly_heart.qt.widgets import BottomNav, Card, PowerTile, TitleBar

ICONS_DIR = Path(__file__).resolve().parent.parent / "data" / "icons"
PROJECT_URL = "https://github.com/kapitalismho/PuriPuly-heart"
STATUS_TOPICS = frozenset({"capture", "session_state_changed", "operation"})
SUCCESS = frozenset({"applied", "noop"})
STARTING_STATES = frozenset({"starting", "connecting", "opening", "warming", "preparing"})
PEER_TERMS = (
    "Translating other people's speech sends their voice to the selected recognition "
    "and translation services. Make sure the people you talk with agree to this.\n\n"
    "Accept and turn on desktop audio translation?"
)


class AboutPage(QWidget):
    def __init__(self, bridge: ControlBridge, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Page")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 15, 16, 17)
        card = Card()
        column = QVBoxLayout(card)
        column.setContentsMargins(48, 48, 48, 48)
        column.setSpacing(14)
        column.addStretch(1)
        logo = QLabel()
        logo.setPixmap(
            QPixmap(str(ICONS_DIR / "icon.png")).scaled(
                112,
                112,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        column.addWidget(logo)
        from puripuly_heart import __version__

        title = QLabel("PuriPuly ❤️")
        title.setFont(THEME.font(36))
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        version = QLabel(f"Version {__version__} · native client (preview)")
        version.setProperty("role", "muted")
        version.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.host = QLabel("")
        self.host.setProperty("role", "muted")
        self.host.setAlignment(Qt.AlignmentFlag.AlignCenter)
        column.addWidget(title)
        column.addWidget(version)
        column.addWidget(self.host)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        for text, action in (
            ("Project page", lambda: QDesktopServices.openUrl(QUrl(PROJECT_URL))),
            ("Start or reconnect", bridge.request_launch),
        ):
            button = QPushButton(text)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(action)
            buttons.addWidget(button)
        buttons.addStretch(1)
        column.addSpacing(10)
        column.addLayout(buttons)
        column.addStretch(2)
        outer.addWidget(card)


class MainWindow(QWidget):
    def __init__(self, settings_path: Path) -> None:
        super().__init__()
        self.setObjectName("Root")
        self.setWindowTitle("PuriPuly ❤️")
        self.setWindowIcon(QIcon(str(ICONS_DIR / "icon.ico")))
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self.setFixedSize(WINDOW_WIDTH, WINDOW_HEIGHT)
        self.bridge = ControlBridge(settings_path, self)
        self.choices: dict = {}
        self.current: dict = {}

        self.dashboard = DashboardPage()
        self.log = LogPage()
        self.settings = SettingsPage(self._apply_setting, self._apply)
        self.about = AboutPage(self.bridge)
        self.pages = QStackedWidget()
        for page in (self.dashboard, self.log, self.settings, self.about):
            self.pages.addWidget(page)
        self.nav = BottomNav(["dashboard", "chat", "settings", "info"])
        self.nav.changed.connect(self.pages.setCurrentIndex)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(TitleBar(self))
        layout.addWidget(self.pages, 1)
        layout.addWidget(self.nav)

        self._status_timer = QTimer(self)
        self._status_timer.setSingleShot(True)
        self._status_timer.setInterval(200)
        self._status_timer.timeout.connect(self._refresh_status)
        self._settings_timer = QTimer(self)
        self._settings_timer.setSingleShot(True)
        self._settings_timer.setInterval(200)
        self._settings_timer.timeout.connect(self._refresh_settings)

        self.bridge.launching.connect(lambda: self._set_connection("Starting PuriPuly…"))
        self.bridge.attached.connect(self._on_attached)
        self.bridge.detached.connect(self._on_detached)
        self.bridge.event.connect(self._on_event)
        self.dashboard.toggle_requested.connect(self._toggle)
        self.dashboard.language_requested.connect(
            lambda key, code: self._apply("settings.apply", {"changes": {"languages": {key: code}}})
        )
        self.dashboard.text_submitted.connect(self._submit_text)
        self.log.text_submitted.connect(self._submit_text)
        self.log.turn_updated.connect(self._on_turn)
        THEME.changed.connect(self._restyle)
        self._restyle()
        self.bridge.start()

    def _restyle(self) -> None:
        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.setStyleSheet(THEME.stylesheet())
        for widget in self.findChildren(QWidget):
            widget.update()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.bridge.launched_by_client and self.bridge.record is not None:
            self.dashboard.set_status("Stopping PuriPuly…")
            QApplication.processEvents()
            future = self.bridge._schedule(self.bridge._submit("app.stop", {}, None))
            try:
                future.result(timeout=15)
            except Exception:
                pass
        self.bridge.close()
        super().closeEvent(event)

    def _set_connection(self, text: str) -> None:
        self.dashboard.set_status(text)
        self.about.host.setText(text)

    def _on_attached(self, status: dict) -> None:
        record = self.bridge.record
        owner = "started by this window" if self.bridge.launched_by_client else "attached"
        self.about.host.setText(f"App host {record.instance_id[:8] if record else '?'} · {owner}")
        self.dashboard.set_status("Ready")
        self.bridge.query("settings.choices", done=self._on_choices)
        self._show_status(status)
        self._refresh_status()

    def _on_detached(self, reason: str) -> None:
        self._set_connection(reason)
        for key in self.dashboard.tiles:
            self.dashboard.set_tile(key, PowerTile.OFF)

    def _on_choices(self, choices: Any, error: BaseException | None) -> None:
        if error is not None:
            self.dashboard.set_status(
                f"Could not load choices: {describe_error(error)}", notice=True
            )
            return
        self.choices = choices
        self.dashboard.update_choices(choices)
        self._refresh_settings()

    def _refresh_settings(self) -> None:
        self.bridge.query("settings.current", done=self._on_current)

    def _on_current(self, current: Any, error: BaseException | None) -> None:
        if error is not None:
            return
        self.current = current
        self.dashboard.update_settings(current)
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
            state = str(capture.get("state") or channel.get("provider_status") or "off")
            provider = channel.get("runtime_provider") or channel.get("selected_provider") or ""
            desired = bool(channel.get("desired_active"))
            effective = bool(channel.get("effective_active"))
            if desired and not effective:
                tile = PowerTile.WARNING if state in ("failed", "error") else PowerTile.STARTING
            else:
                tile = PowerTile.ON if desired else PowerTile.OFF
            self.dashboard.set_tile(key, tile, f"{provider} · {state}")
        enabled = bool(status.get("translation_enabled"))
        ready = bool(status.get("translation_runtime_ready"))
        if enabled and not ready:
            tile = PowerTile.STARTING
        else:
            tile = PowerTile.ON if enabled else PowerTile.OFF
        self.dashboard.set_tile("translation", tile)

    def _show_overlay(self, status: dict) -> None:
        output = status.get("output") or {}
        enabled = bool(output.get("desired_enabled"))
        lifecycle = str(output.get("lifecycle") or ("on" if enabled else "off"))
        if enabled and lifecycle in STARTING_STATES:
            tile = PowerTile.STARTING
        else:
            tile = PowerTile.ON if enabled else PowerTile.OFF
        self.dashboard.set_tile("overlay", tile, f"{status.get('target')} · {lifecycle}")

    def _on_event(self, event: dict) -> None:
        topic = event.get("topic")
        if topic in ("transcript", "translation"):
            self.log.add_event(event)
        elif topic == "settings":
            self._settings_timer.start()
            self._status_timer.start()
        elif topic in STATUS_TOPICS:
            self._status_timer.start()
        elif topic == "error":
            error = event.get("error") or {}
            self.dashboard.set_status(f"Error: {error.get('code', 'unknown')}", notice=True)
        elif topic == "gap":
            self._refresh_status()
            self._refresh_settings()

    def _on_turn(self, utterance_id: str, channel: str, source: str, translation: Any) -> None:
        if channel == "self":
            self.dashboard.show_turn(utterance_id, source, translation)

    def _toggle(self, key: str, enabled: bool) -> None:
        if key in ("self", "peer"):
            self.dashboard.set_tile(key, PowerTile.STARTING if enabled else PowerTile.OFF)
            self._capture(key, enabled, accept_terms=False)
        elif key == "translation":
            self.dashboard.set_tile(key, PowerTile.STARTING if enabled else PowerTile.OFF)
            self._apply("translation.set", {"enabled": enabled})
        elif key == "overlay":
            self.dashboard.set_tile(key, PowerTile.STARTING if enabled else PowerTile.OFF)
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

    def _submit_text(self, text: str) -> None:
        self._apply("text.submit", {"text": text}, quiet=True)

    def _apply(self, name: str, values: dict, *, quiet: bool = False) -> None:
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
            self.dashboard.set_status(f"{name} failed: {describe_error(error)}", notice=True)
            self._settings_timer.start()
            return
        if receipt.get("status") not in SUCCESS:
            self.dashboard.set_status(f"{name}: {receipt_message(receipt)}", notice=True)
            self._settings_timer.start()


def run(settings_path: Path) -> int:
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("com.salee.PuriPulyHeart.Qt")
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("PuriPuly Heart")
    app.setStyle("Fusion")
    THEME.load(app)
    window = MainWindow(settings_path)
    window.show()
    return app.exec()
