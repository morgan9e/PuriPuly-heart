from __future__ import annotations

import faulthandler
import logging
import os
import sys
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtCore import QSettings, QtMsgType, qInstallMessageHandler

from puripuly_heart.config.paths import user_config_dir

CLOSE_TO_TRAY = "tray"
CLOSE_QUITS = "quit"
LOG = logging.getLogger("puripuly.qt")
_fault_file = None


def client_dir() -> Path:
    path = user_config_dir()
    path.mkdir(parents=True, exist_ok=True)
    return path


class ClientPrefs:
    def __init__(self) -> None:
        self._store = QSettings(str(client_dir() / "qt-client.ini"), QSettings.Format.IniFormat)

    @property
    def close_action(self) -> str:
        value = self._store.value("window/close_action", CLOSE_TO_TRAY)
        return value if value in (CLOSE_TO_TRAY, CLOSE_QUITS) else CLOSE_TO_TRAY

    @close_action.setter
    def close_action(self, value: str) -> None:
        self._store.setValue("window/close_action", value)
        self._store.sync()

    @property
    def tray_hint_shown(self) -> bool:
        return str(self._store.value("window/tray_hint_shown", "false")).lower() == "true"

    @tray_hint_shown.setter
    def tray_hint_shown(self, value: bool) -> None:
        self._store.setValue("window/tray_hint_shown", "true" if value else "false")
        self._store.sync()


PREFS: ClientPrefs | None = None


def prefs() -> ClientPrefs:
    global PREFS
    if PREFS is None:
        PREFS = ClientPrefs()
    return PREFS


def setup_logging() -> Path:
    global _fault_file
    logs = client_dir() / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    path = logs / "qt-client.log"
    handler = RotatingFileHandler(path, maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    LOG.addHandler(handler)
    LOG.setLevel(logging.INFO)
    LOG.propagate = False
    _fault_file = open(logs / "qt-client-crash.log", "a", encoding="utf-8")  # noqa: SIM115
    faulthandler.enable(_fault_file)

    def excepthook(kind, value, tb) -> None:
        LOG.error("unhandled exception\n%s", "".join(traceback.format_exception(kind, value, tb)))

    def qt_messages(mode, _context, message: str) -> None:
        if "precise timer" in message or "propagateSizeHints" in message:
            return
        level = logging.WARNING if mode != QtMsgType.QtFatalMsg else logging.CRITICAL
        LOG.log(level, "qt: %s", message)

    sys.excepthook = excepthook
    qInstallMessageHandler(qt_messages)
    LOG.info("client start pid=%s", os.getpid())
    return path
