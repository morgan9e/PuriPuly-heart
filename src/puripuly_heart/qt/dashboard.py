from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from puripuly_heart.qt.theme import THEME
from puripuly_heart.qt.widgets import (
    Card,
    IconButton,
)


@dataclass
class Turn:
    channel: str
    time: str
    source: str = ""
    translations: dict[int, str] = field(default_factory=dict)


class TurnBubble(QFrame):
    play_clicked = Signal()

    def __init__(self, turn: Turn, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.turn = turn
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 14, 20, 16)
        layout.setSpacing(6)
        self.meta = QLabel()
        self.source = QLabel()
        self.translation = QLabel()
        for label in (self.source, self.translation):
            label.setWordWrap(True)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.play = IconButton("play", size=28, icon_size=18)
        self.play.clicked.connect(self.play_clicked)
        self.play.hide()
        header = QHBoxLayout()
        header.setSpacing(6)
        header.addWidget(self.meta)
        header.addWidget(self.play)
        header.addStretch(1)
        layout.addLayout(header)
        layout.addWidget(self.source)
        layout.addWidget(self.translation)
        self.restyle()
        self.refresh()

    def restyle(self) -> None:
        p = THEME.palette
        tonal = self.turn.channel == "peer"
        self.setStyleSheet(
            f"TurnBubble {{ background: {p.translation_tonal if tonal else p.surface};"
            " border-radius: 16px; }"
        )
        self.meta.setFont(THEME.font(12))
        self.meta.setStyleSheet(f"color: {p.secondary};")
        self.source.setFont(THEME.font(16))
        self.source.setStyleSheet(f"color: {p.display_source};")
        self.translation.setFont(THEME.font(22))
        self.translation.setStyleSheet(f"color: {p.neutral_dark};")

    def set_playing(self, playing: bool) -> None:
        self.play.icon_name = "stop" if playing else "play"
        self.play.update()

    def refresh(self) -> None:
        who = "You" if self.turn.channel == "self" else "Them"
        self.meta.setText(f"{who} · {self.turn.time}")
        self.source.setText(self.turn.source)
        text = "\n".join(t for _, t in sorted(self.turn.translations.items()))
        self.translation.setText(text)
        self.translation.setVisible(bool(text))


class LogPage(QWidget):
    text_submitted = Signal(str)
    turn_updated = Signal(str, str, str, object)
    bubble_added = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Page")
        self._bubbles: dict[str, TurnBubble] = {}
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 15, 16, 17)
        outer.setSpacing(12)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        holder = QWidget()
        holder.setObjectName("Page")
        self.column = QVBoxLayout(holder)
        self.column.setContentsMargins(0, 0, 8, 0)
        self.column.setSpacing(10)
        self.empty = QLabel("Conversation will appear here")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setProperty("role", "muted")
        self.empty.setFont(THEME.font(20, italic=True))
        self.column.addWidget(self.empty, 1)
        self.column.addStretch(0)
        self.scroll.setWidget(holder)
        outer.addWidget(self.scroll, 1)

        entry = Card()
        row = QHBoxLayout(entry)
        row.setContentsMargins(24, 10, 12, 10)
        self.input = QLineEdit()
        self.input.setProperty("role", "display-input")
        self.input.setPlaceholderText("Type a message to translate and send")
        self.input.returnPressed.connect(self._submit)
        send = IconButton("send", size=44, icon_size=24)
        send.clicked.connect(self._submit)
        row.addWidget(self.input, 1)
        row.addWidget(send)
        outer.addWidget(entry)
        THEME.changed.connect(self.restyle)
        self.restyle()

    def restyle(self) -> None:
        self.input.setFont(THEME.font(18))
        for bubble in self._bubbles.values():
            bubble.restyle()

    def add_event(self, event: dict) -> None:
        topic = event.get("topic")
        utterance_id = event.get("utterance_id")
        text = event.get("text")
        if topic not in ("transcript", "translation") or not utterance_id or not text:
            return
        bubble = self._bubbles.get(utterance_id)
        if bubble is None:
            self.empty.hide()
            turn = Turn(
                channel=event.get("channel") or "self",
                time=datetime.now().strftime("%H:%M:%S"),
            )
            bubble = TurnBubble(turn)
            self._bubbles[utterance_id] = bubble
            self.bubble_added.emit(utterance_id)
            self.column.insertWidget(self.column.count() - 1, bubble)
        turn = bubble.turn
        if topic == "transcript":
            turn.source = text
        else:
            turn.translations[int(event.get("target_index") or 0)] = text
        bubble.refresh()
        first = turn.translations.get(0) or next(iter(turn.translations.values()), None)
        self.turn_updated.emit(utterance_id, turn.channel, turn.source, first)
        QTimer.singleShot(
            30,
            lambda: self.scroll.verticalScrollBar().setValue(
                self.scroll.verticalScrollBar().maximum()
            ),
        )

    def _submit(self) -> None:
        text = self.input.text().strip()
        if text:
            self.text_submitted.emit(text)
            self.input.clear()
