from __future__ import annotations

import hashlib
import os
import sys
import time
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QCloseEvent
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (
    QApplication,
    QMenu,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from puripuly_heart.core.control_instance import discover
from puripuly_heart.qt.client import CLOSE_TO_TRAY, LOG, prefs, setup_logging
from puripuly_heart.qt.context import AppContext
from puripuly_heart.qt.home import HomePage
from puripuly_heart.qt.icons import app_icon
from puripuly_heart.qt.kit import Snackbar
from puripuly_heart.qt.pages import AboutPage, ConversationPage
from puripuly_heart.qt.settings_other import SettingsPage
from puripuly_heart.qt.theme import THEME, WINDOW_HEIGHT, WINDOW_WIDTH
from puripuly_heart.qt.widgets import BottomNav, TitleBar
from puripuly_heart.ui.i18n import t

ICONS_DIR = Path(__file__).resolve().parent.parent / "data" / "icons"


class MainWindow(QWidget):
    def __init__(self, settings_path: Path) -> None:
        super().__init__()
        self.setObjectName("Root")
        self.setWindowTitle("PuriPuly Heart")
        self.setWindowIcon(app_icon())
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self.setFixedSize(WINDOW_WIDTH, WINDOW_HEIGHT)
        self.ctx = AppContext(settings_path, self)
        self.bridge = self.ctx.bridge
        self.layout_ = QVBoxLayout(self)
        self.layout_.setContentsMargins(0, 0, 0, 0)
        self.layout_.setSpacing(0)
        self.layout_.addWidget(TitleBar(self))
        self.pages = QStackedWidget()
        self.layout_.addWidget(self.pages, 1)
        self.nav = BottomNav(["dashboard", "chat", "settings", "info"])
        self.nav.changed.connect(self.pages.setCurrentIndex)
        self.layout_.addWidget(self.nav)
        self.snackbar = Snackbar(self)
        self.ctx.notice.connect(self.snackbar.show_message)
        self.ctx.locale_changed.connect(self._build_pages)
        THEME.changed.connect(self._restyle)
        self._quitting = False
        self.tray = self._build_tray()
        self.bridge.attached.connect(
            lambda _s: LOG.info(
                "attached host=%s launched_by_client=%s",
                self.bridge.record.instance_id[:8] if self.bridge.record else "?",
                self.bridge.launched_by_client,
            )
        )
        self.bridge.detached.connect(lambda reason: LOG.info("detached: %s", reason))
        self._build_pages()
        self._restyle()
        self.ctx.start()

    def _build_tray(self) -> QSystemTrayIcon | None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return None
        tray = QSystemTrayIcon(app_icon(), self)
        tray.setToolTip("PuriPuly Heart")
        menu = QMenu(self)
        open_action = QAction("Open PuriPuly", menu)
        open_action.triggered.connect(self.bring_to_front)
        quit_action = QAction("Quit PuriPuly", menu)
        quit_action.triggered.connect(self.quit)
        menu.addAction(open_action)
        menu.addSeparator()
        menu.addAction(quit_action)
        tray.setContextMenu(menu)
        tray.activated.connect(
            lambda reason: reason
            in (
                QSystemTrayIcon.ActivationReason.Trigger,
                QSystemTrayIcon.ActivationReason.DoubleClick,
            )
            and self.bring_to_front()
        )
        tray.show()
        return tray

    def bring_to_front(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def quit(self) -> None:
        self._quitting = True
        self.close()

    def _build_pages(self) -> None:
        index = self.pages.currentIndex()
        while self.pages.count():
            page = self.pages.widget(0)
            self.pages.removeWidget(page)
            page.deleteLater()
        self.home = HomePage(self.ctx)
        self.conversation = ConversationPage(self.ctx)
        self.settings = SettingsPage(self.ctx)
        self.about = AboutPage(self.ctx)
        for page in (self.home, self.conversation, self.settings, self.about):
            self.pages.addWidget(page)
        self.conversation.turn_updated.connect(self._on_turn)
        self.home.open_settings.connect(lambda: self.nav.select(2))
        self.pages.setCurrentIndex(max(0, index))
        if self.ctx.connected:
            self.ctx.refresh_all()

    def _on_turn(self, utterance_id: str, channel: str, source: str, translation) -> None:
        if channel == "self":
            self.home.show_turn(utterance_id, source, translation)

    def _restyle(self) -> None:
        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.setStyleSheet(THEME.stylesheet())
        for widget in self.findChildren(QWidget):
            widget.update()

    def _host_gone(self, instance_id: str) -> bool:
        deadline = time.monotonic() + 5
        while True:
            try:
                record = discover(self.ctx.settings_path)
            except Exception:
                return False
            if record is None or record.instance_id != instance_id:
                return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.2)

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._quitting and self.tray is not None and prefs().close_action == CLOSE_TO_TRAY:
            event.ignore()
            self.hide()
            LOG.info("window hidden to tray")
            if not prefs().tray_hint_shown:
                self.tray.showMessage(
                    "PuriPuly Heart",
                    "PuriPuly is still running in the tray. Right-click the icon to quit.",
                    app_icon(),
                    5000,
                )
                prefs().tray_hint_shown = True
            return
        LOG.info("quitting launched_by_client=%s", self.bridge.launched_by_client)
        if self.bridge.launched_by_client and self.bridge.record is not None:
            self.home.display.show_message(t("display.disconnected"))
            QApplication.processEvents()
            future = self.bridge._schedule(self.bridge._submit("app.stop", {}, None))
            instance_id = self.bridge.record.instance_id
            try:
                future.result(timeout=15)
                LOG.info("host stopped")
            except Exception as exc:
                if self._host_gone(instance_id):
                    LOG.info("host stopped")
                else:
                    LOG.warning("host stop failed: %r", exc)
        self.bridge.close()
        if self.tray is not None:
            self.tray.hide()
        super().closeEvent(event)
        QApplication.quit()


def _instance_name(settings_path: Path) -> str:
    key = str(Path(settings_path).resolve()).lower().encode("utf-8")
    user = os.environ.get("USERNAME", "user")
    return f"puripuly-heart-qt-{user}-{hashlib.sha1(key).hexdigest()[:12]}"


def _signal_running_instance(settings_path: Path) -> bool:
    socket = QLocalSocket()
    socket.connectToServer(_instance_name(settings_path))
    if not socket.waitForConnected(500):
        return False
    socket.write(b"show")
    socket.flush()
    socket.waitForBytesWritten(500)
    socket.disconnectFromServer()
    return True


def _listen_for_instances(window: MainWindow, settings_path: Path) -> QLocalServer:
    name = _instance_name(settings_path)
    server = QLocalServer(window)
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    if not server.listen(name):
        QLocalServer.removeServer(name)
        server.listen(name)

    def accept() -> None:
        while server.hasPendingConnections():
            connection = server.nextPendingConnection()
            connection.disconnected.connect(connection.deleteLater)
            LOG.info("second launch: showing existing window")
            window.bring_to_front()

    server.newConnection.connect(accept)
    return server


def run(settings_path: Path) -> int:
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("com.salee.PuriPulyHeart.Qt")
    log_path = setup_logging()
    app = QApplication.instance() or QApplication(sys.argv)
    if _signal_running_instance(settings_path):
        LOG.info("already running; asked the existing window to show")
        return 0
    app.setApplicationName("PuriPuly Heart")
    app.setQuitOnLastWindowClosed(False)
    LOG.info("log file %s", log_path)
    app.setStyle("Fusion")
    THEME.load(app)
    window = MainWindow(settings_path)
    window.instance_server = _listen_for_instances(window, settings_path)
    window.show()
    code = app.exec()
    LOG.info("client exit code=%s", code)
    return code
