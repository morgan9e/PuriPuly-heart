from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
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
    DisplayCard,
    IconButton,
    LanguageCard,
    PowerTile,
)

LANGUAGE_KEYS = {
    "source": "source_language",
    "target": "target_language",
    "peer_source": "peer_source_language",
    "peer_target": "peer_target_language",
}


class DashboardPage(QWidget):
    toggle_requested = Signal(str, bool)
    language_requested = Signal(str, str)
    text_submitted = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Page")
        grid = QGridLayout(self)
        grid.setContentsMargins(16, 15, 16, 17)
        grid.setSpacing(12)
        self.tiles = {
            "self": PowerTile("TALK", "mic"),
            "peer": PowerTile("LISTEN", "listen"),
            "translation": PowerTile("TRANS", "translate"),
            "overlay": PowerTile("CAPTIONS", "captions"),
        }
        for (row, column), key in zip(((0, 0), (0, 1), (1, 0), (1, 1)), self.tiles, strict=True):
            tile = self.tiles[key]
            tile.setMinimumWidth(200)
            tile.clicked.connect(lambda _=False, k=key: self._toggle(k))
            grid.addWidget(tile, row, column)
        self.display = DisplayCard()
        self.display.submitted.connect(self.text_submitted)
        self.languages = LanguageCard()
        self.languages.selected.connect(self.language_requested)
        grid.addWidget(self.display, 0, 2)
        grid.addWidget(self.languages, 1, 2)
        grid.setColumnStretch(0, 239)
        grid.setColumnStretch(1, 239)
        grid.setColumnStretch(2, 600)
        self._latest_self: str | None = None
        self._status = "Connecting…"
        self.display.show_message(self._status)

    def _toggle(self, key: str) -> None:
        tile = self.tiles[key]
        self.toggle_requested.emit(key, tile.state in (PowerTile.OFF, PowerTile.WARNING))

    def set_tile(self, key: str, state: int, detail: str = "") -> None:
        self.tiles[key].set_state(state, detail)

    def set_status(self, text: str, *, notice: bool = False) -> None:
        self._status = text
        if notice or self._latest_self is None:
            self.display.show_message(text)

    def update_choices(self, choices: dict) -> None:
        codes = (choices.get("choices", {}).get("languages") or {}).get("codes") or []
        self.languages.codes = list(codes)

    def update_settings(self, current: dict) -> None:
        intent = (current.get("settings") or {}).get("intent") or {}
        languages = intent.get("languages") or {}
        self.languages.set_languages(
            {key: languages.get(name) or "" for key, name in LANGUAGE_KEYS.items()}
        )

    def show_turn(self, utterance_id: str, source: str, translation: str | None) -> None:
        self._latest_self = utterance_id
        if translation:
            self.display.show_message(translation, source)
        else:
            self.display.show_message(source)


@dataclass
class Turn:
    channel: str
    time: str
    source: str = ""
    translations: dict[int, str] = field(default_factory=dict)


class TurnBubble(QFrame):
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
        layout.addWidget(self.meta)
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
