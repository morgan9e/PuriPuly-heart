from __future__ import annotations

import wave
from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, QTimer, Signal


class ClipPlayer(QObject):
    changed = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.current = ""
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._finished)

    def play(self, key: str, paths: list[Path]) -> None:
        import sounddevice

        parts = []
        rate = 0
        for path in paths:
            with wave.open(str(path), "rb") as source:
                rate = source.getframerate()
                parts.append(np.frombuffer(source.readframes(source.getnframes()), dtype="<i2"))
        samples = np.concatenate(parts)
        sounddevice.play(samples, rate)
        self.current = key
        self._timer.start(round(samples.size * 1000 / rate) + 200)
        self.changed.emit(key)

    def stop(self) -> None:
        if not self.current:
            return
        import sounddevice

        sounddevice.stop()
        self._timer.stop()
        self._finished()

    def _finished(self) -> None:
        self.current = ""
        self.changed.emit("")
