from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from puripuly_heart.qt.choices import language_label

LANGUAGE_FIELDS = (
    ("source", "I speak", "source_language", False),
    ("target", "Translate to", "target_language", False),
    ("secondary_target", "Also translate to", "secondary_target_language", True),
    ("peer_source", "They speak", "peer_source_language", True),
    ("peer_target", "Show their speech in", "peer_target_language", True),
)
CHANNEL_COLORS = {"self": QColor("#3b82f6"), "peer": QColor("#d946ef")}


@dataclass
class Utterance:
    channel: str
    time: str
    source: str = ""
    translations: dict[int, str] = field(default_factory=dict)

    def render(self) -> str:
        who = "You" if self.channel == "self" else "Them"
        lines = [f"{who} · {self.time}", self.source]
        lines.extend(f"→ {text}" for _, text in sorted(self.translations.items()))
        return "\n".join(lines)


class ConversationPage(QWidget):
    toggle_requested = Signal(str, bool)
    languages_requested = Signal(dict)
    stt_requested = Signal(str, str)
    translation_requested = Signal(str, str)
    text_submitted = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._utterances: dict[str, tuple[Utterance, QListWidgetItem]] = {}
        self._connections: dict[str, list[str]] = {}
        self._history: dict[str, str] = {}
        layout = QVBoxLayout(self)

        toggles = QGroupBox("Conversation")
        grid = QGridLayout(toggles)
        self.toggles: dict[str, QPushButton] = {}
        self.states: dict[str, QLabel] = {}
        for column, (key, title) in enumerate(
            (
                ("self", "Microphone"),
                ("peer", "Desktop audio"),
                ("translation", "Translation"),
                ("overlay", "Captions"),
            )
        ):
            button = QPushButton(title)
            button.setCheckable(True)
            button.setMinimumHeight(44)
            button.clicked.connect(
                lambda checked, k=key: self.toggle_requested.emit(k, bool(checked))
            )
            state = QLabel("–")
            state.setAlignment(Qt.AlignmentFlag.AlignCenter)
            state.setWordWrap(True)
            state.setStyleSheet("color: palette(placeholder-text);")
            grid.addWidget(button, 0, column)
            grid.addWidget(state, 1, column)
            self.toggles[key] = button
            self.states[key] = state
        layout.addWidget(toggles)

        setup = QGroupBox("Languages and engines")
        form = QGridLayout(setup)
        self.language_boxes: dict[str, QComboBox] = {}
        for index, (key, title, _intent_key, optional) in enumerate(LANGUAGE_FIELDS):
            combo = QComboBox()
            combo.setProperty("optional", optional)
            combo.activated.connect(lambda _i, k=key: self._language_changed(k))
            form.addWidget(QLabel(title), index // 3 * 2, index % 3)
            form.addWidget(combo, index // 3 * 2 + 1, index % 3)
            self.language_boxes[key] = combo
        self.self_stt = QComboBox()
        self.peer_stt = QComboBox()
        self.model = QComboBox()
        self.connection = QComboBox()
        self.self_stt.activated.connect(
            lambda _i: self.stt_requested.emit("self", self.self_stt.currentData())
        )
        self.peer_stt.activated.connect(
            lambda _i: self.stt_requested.emit("peer", self.peer_stt.currentData())
        )
        self.model.activated.connect(lambda _i: self._model_changed())
        self.connection.activated.connect(lambda _i: self._translation_changed())
        for column, (title, widget) in enumerate(
            (
                ("Recognition (you)", self.self_stt),
                ("Recognition (them)", self.peer_stt),
                ("Translation model", self.model),
                ("Connection", self.connection),
            )
        ):
            form.addWidget(QLabel(title), 4, column)
            form.addWidget(widget, 5, column)
        layout.addWidget(setup)

        self.transcript = QListWidget()
        self.transcript.setWordWrap(True)
        self.transcript.setAlternatingRowColors(True)
        self.transcript.setSpacing(2)
        font = QFont(self.transcript.font())
        font.setPointSizeF(font.pointSizeF() * 1.1)
        self.transcript.setFont(font)
        layout.addWidget(self.transcript, 1)

        entry = QHBoxLayout()
        self.text = QLineEdit()
        self.text.setPlaceholderText("Type a message to translate and send…")
        send = QPushButton("Send")
        clear = QPushButton("Clear")
        self.text.returnPressed.connect(self._submit_text)
        send.clicked.connect(self._submit_text)
        clear.clicked.connect(self._clear)
        entry.addWidget(self.text, 1)
        entry.addWidget(send)
        entry.addWidget(clear)
        layout.addLayout(entry)

    def set_toggle(self, key: str, checked: bool, state: str) -> None:
        button = self.toggles[key]
        button.blockSignals(True)
        button.setChecked(checked)
        button.blockSignals(False)
        self.states[key].setText(state)

    def update_choices(self, choices: dict) -> None:
        codes = (choices.get("choices", {}).get("languages") or {}).get("codes") or []
        for key, combo in self.language_boxes.items():
            current = combo.currentData()
            _fill(
                combo,
                ([("", "(none)")] if combo.property("optional") else [])
                + [(code, language_label(code)) for code in codes],
                current,
            )
        stt = choices.get("choices", {})
        _fill(self.self_stt, [(p, p) for p in stt.get("stt.provider") or []], None)
        _fill(self.peer_stt, [(p, p) for p in stt.get("peer_stt.provider") or []], None)
        self._connections = choices.get("choices", {}).get("translation.connection") or {}
        _fill(self.model, [(m, m) for m in self._connections], None)

    def update_settings(self, current: dict) -> None:
        intent = (current.get("settings") or {}).get("intent") or {}
        languages = intent.get("languages") or {}
        for key, _title, intent_key, _optional in LANGUAGE_FIELDS:
            _choose(self.language_boxes[key], languages.get(intent_key) or "")
        _choose(self.self_stt, (intent.get("stt") or {}).get("provider"))
        _choose(self.peer_stt, (intent.get("peer_stt") or {}).get("provider"))
        translation = intent.get("translation") or {}
        self._history = dict(translation.get("connection_history") or {})
        _choose(self.model, translation.get("model"))
        self._fill_connections(translation.get("connection"))

    def add_event(self, event: dict) -> None:
        topic = event.get("topic")
        utterance_id = event.get("utterance_id")
        text = event.get("text")
        if topic not in ("transcript", "translation") or not utterance_id or not text:
            return
        entry = self._utterances.get(utterance_id)
        if entry is None:
            utterance = Utterance(
                channel=event.get("channel") or "self",
                time=datetime.now().strftime("%H:%M:%S"),
            )
            item = QListWidgetItem()
            item.setForeground(CHANNEL_COLORS.get(utterance.channel, QColor("#888")))
            self.transcript.addItem(item)
            entry = (utterance, item)
            self._utterances[utterance_id] = entry
        utterance, item = entry
        if topic == "transcript":
            utterance.source = text
        else:
            utterance.translations[int(event.get("target_index") or 0)] = text
        item.setText(utterance.render())
        self.transcript.scrollToBottom()

    def _clear(self) -> None:
        self.transcript.clear()
        self._utterances.clear()

    def _submit_text(self) -> None:
        text = self.text.text().strip()
        if text:
            self.text_submitted.emit(text)
            self.text.clear()

    def _language_changed(self, key: str) -> None:
        self.languages_requested.emit({key: self.language_boxes[key].currentData() or ""})

    def _model_changed(self) -> None:
        model = self.model.currentData()
        self._fill_connections(self._history.get(model))
        self._translation_changed()

    def _translation_changed(self) -> None:
        self.translation_requested.emit(self.model.currentData(), self.connection.currentData())

    def _fill_connections(self, preferred: Any) -> None:
        options = self._connections.get(self.model.currentData()) or []
        _fill(self.connection, [(c, c) for c in options], preferred)
        if self.connection.currentIndex() < 0 and options:
            self.connection.setCurrentIndex(0)


def _fill(combo: QComboBox, items: list[tuple[str, str]], selected: Any) -> None:
    combo.blockSignals(True)
    combo.clear()
    for value, label in items:
        combo.addItem(label, value)
    if selected is not None:
        index = combo.findData(selected)
        if index >= 0:
            combo.setCurrentIndex(index)
    combo.blockSignals(False)


def _choose(combo: QComboBox, value: Any) -> None:
    if value is None:
        return
    index = combo.findData(value)
    if index < 0:
        combo.addItem(str(value), value)
        index = combo.count() - 1
    combo.blockSignals(True)
    combo.setCurrentIndex(index)
    combo.blockSignals(False)
