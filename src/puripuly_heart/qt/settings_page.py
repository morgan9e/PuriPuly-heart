from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from puripuly_heart.qt.choices import (
    CONVERSATION_FIELDS,
    HIDDEN_FIELDS,
    SECTIONS,
    field_label,
    intent_value,
    language_label,
    resolve_choices,
    section_for,
)
from puripuly_heart.qt.widgets import Switch

Apply = Callable[[str, Any], None]
Submit = Callable[[str, dict], None]


class SettingsPage(QScrollArea):
    def __init__(self, apply: Apply, submit: Submit, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._apply = apply
        self._submit = submit
        self.engines: EnginesBox | None = None
        self._signature: tuple | None = None
        self._setters: dict[str, Callable[[Any], None]] = {}
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._placeholder = QLabel("Waiting for PuriPuly…")
        self._placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setWidget(self._placeholder)

    def update_model(self, choices: dict, current: dict) -> None:
        fields = [
            field
            for field in choices.get("fields", [])
            if field not in CONVERSATION_FIELDS and field not in HIDDEN_FIELDS
        ]
        signature = (tuple(fields), json.dumps(choices.get("choices"), sort_keys=True))
        if signature != self._signature:
            self._build(fields, choices)
            self._signature = signature
        intent = (current.get("settings") or {}).get("intent") or {}
        if self.engines is not None:
            self.engines.update_settings(intent)
        for field, setter in self._setters.items():
            setter(intent_value(intent, field))

    def _build(self, fields: list[str], choices: dict) -> None:
        self._setters.clear()
        container = QWidget()
        column = QVBoxLayout(container)
        column.setContentsMargins(16, 15, 12, 17)
        column.setSpacing(12)
        self.engines = EnginesBox(self._submit)
        self.engines.update_choices(choices)
        column.addWidget(self.engines)
        schemas = choices.get("field_schemas", {})
        grouped: dict[str, list[str]] = {}
        for field in sorted(fields):
            grouped.setdefault(section_for(field), []).append(field)
        order = [title for title, _ in SECTIONS] + ["Other"]
        for title in order:
            members = grouped.get(title)
            if not members:
                continue
            box = QGroupBox(title)
            form = _form(box)
            for field in members:
                editor = self._editor(field, schemas.get(field) or {}, choices)
                if editor is not None:
                    label = QLabel(field_label(field))
                    label.setToolTip(field)
                    form.addRow(label, editor)
            column.addWidget(box)
        column.addStretch(1)
        self.setWidget(container)

    def _editor(self, field: str, schema: dict, choices: dict) -> QWidget | None:
        kind = schema.get("type")
        if field == "osc.connection":
            return self._osc_editor(field, choices)
        if kind == "boolean":
            box = Switch()
            box.toggled.connect(lambda checked: self._apply(field, checked))
            self._setters[field] = lambda value: _quiet(box, box.setChecked, bool(value))
            return box
        if kind == "string" and schema.get("choices"):
            combo = QComboBox()
            combo.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
            combo.setMinimumContentsLength(24)
            for value in resolve_choices(choices, schema["choices"]):
                combo.addItem(value, value)
            combo.activated.connect(lambda _index: self._apply(field, combo.currentData()))
            self._setters[field] = lambda value: _select(combo, value)
            return combo
        if kind == "string":
            line = QLineEdit()
            if schema.get("free_form") is False:
                line.setPlaceholderText("value")
            line.editingFinished.connect(
                lambda: line.isModified() and self._apply(field, line.text())
            )
            self._setters[field] = lambda value: _set_text(line, value)
            return line
        if kind in ("number", "integer"):
            spin: QSpinBox | QDoubleSpinBox
            if kind == "integer":
                spin = QSpinBox()
                spin.setRange(int(schema.get("minimum", 0)), int(schema.get("maximum", 100000)))
            else:
                spin = QDoubleSpinBox()
                spin.setDecimals(2)
                spin.setSingleStep(0.05)
                spin.setRange(float(schema.get("minimum", 0)), float(schema.get("maximum", 1e6)))
            spin.setKeyboardTracking(False)
            spin.valueChanged.connect(lambda value: self._apply(field, value))
            self._setters[field] = lambda value: (
                value is not None and _quiet(spin, spin.setValue, value)
            )
            return spin
        if kind == "array<string>":
            line = QLineEdit()
            options = resolve_choices(choices, schema.get("items"))
            line.setPlaceholderText(", ".join(options) if options else "comma separated")
            line.editingFinished.connect(
                lambda: line.isModified()
                and self._apply(field, [p.strip() for p in line.text().split(",") if p.strip()])
            )
            self._setters[field] = lambda value: _set_text(
                line, ", ".join(value) if isinstance(value, list) else ""
            )
            return line
        return None

    def _osc_editor(self, field: str, choices: dict) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        mode = QComboBox()
        for value in choices.get("osc_modes", []):
            mode.addItem(value, value)
        send = QSpinBox()
        receive = QSpinBox()
        for spin in (send, receive):
            spin.setRange(1, 65535)
        apply = QPushButton("Apply")
        layout.addWidget(QLabel("Mode"))
        layout.addWidget(mode)
        layout.addWidget(QLabel("Send"))
        layout.addWidget(send)
        layout.addWidget(QLabel("Receive"))
        layout.addWidget(receive)
        layout.addWidget(apply)
        apply.clicked.connect(
            lambda: self._apply(
                field,
                {
                    "mode": mode.currentData(),
                    "send_port": send.value(),
                    "receive_port": receive.value(),
                },
            )
        )

        def set_value(value: Any) -> None:
            if not isinstance(value, dict):
                return
            _select(mode, value.get("mode"))
            if isinstance(value.get("send_port"), int):
                send.setValue(value["send_port"])
            if isinstance(value.get("receive_port"), int):
                receive.setValue(value["receive_port"])

        self._setters[field] = set_value
        return row


def _quiet(widget: QWidget, setter: Callable[[Any], None], value: Any) -> None:
    widget.blockSignals(True)
    try:
        setter(value)
    finally:
        widget.blockSignals(False)


def _select(combo: QComboBox, value: Any) -> None:
    index = combo.findData(value)
    if index < 0 and isinstance(value, str) and value:
        combo.addItem(value, value)
        index = combo.count() - 1
    _quiet(combo, combo.setCurrentIndex, index)


def _set_text(line: QLineEdit, value: Any) -> None:
    if line.hasFocus():
        return
    text = "" if value is None or value == "<redacted>" else str(value)
    _quiet(line, line.setText, text)
    line.setModified(False)
    if value == "<redacted>":
        line.setPlaceholderText("saved (hidden)")


def _form(box: QGroupBox) -> QFormLayout:
    form = QFormLayout(box)
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
    form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    form.setHorizontalSpacing(24)
    form.setVerticalSpacing(10)
    return form


def _combo() -> QComboBox:
    combo = QComboBox()
    combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumContentsLength(24)
    return combo


def _fill(combo: QComboBox, items: list[tuple[str, str]]) -> None:
    current = combo.currentData()
    combo.blockSignals(True)
    combo.clear()
    for value, label in items:
        combo.addItem(label, value)
    index = combo.findData(current)
    if index >= 0:
        combo.setCurrentIndex(index)
    combo.blockSignals(False)


class EnginesBox(QGroupBox):
    def __init__(self, submit: Submit, parent: QWidget | None = None) -> None:
        super().__init__("Engines and languages", parent)
        self._submit = submit
        self._connections: dict[str, list[str]] = {}
        self._history: dict[str, str] = {}
        form = _form(self)
        self.self_stt = _combo()
        self.peer_stt = _combo()
        self.model = _combo()
        self.connection = _combo()
        self.secondary_target = _combo()
        form.addRow(QLabel("Recognition (you)"), self.self_stt)
        form.addRow(QLabel("Recognition (them)"), self.peer_stt)
        form.addRow(QLabel("Translation model"), self.model)
        form.addRow(QLabel("Connection"), self.connection)
        form.addRow(QLabel("Also translate to"), self.secondary_target)
        self.self_stt.activated.connect(
            lambda _i: submit(
                "provider.apply", {"channel": "self", "provider": self.self_stt.currentData()}
            )
        )
        self.peer_stt.activated.connect(
            lambda _i: submit(
                "provider.apply", {"channel": "peer", "provider": self.peer_stt.currentData()}
            )
        )
        self.model.activated.connect(lambda _i: self._model_changed())
        self.connection.activated.connect(lambda _i: self._apply_translation())
        self.secondary_target.activated.connect(
            lambda _i: submit(
                "settings.apply",
                {
                    "changes": {
                        "languages": {"secondary_target": self.secondary_target.currentData() or ""}
                    }
                },
            )
        )

    def update_choices(self, choices: dict) -> None:
        values = choices.get("choices", {})
        _fill(self.self_stt, [(p, p) for p in values.get("stt.provider") or []])
        _fill(self.peer_stt, [(p, p) for p in values.get("peer_stt.provider") or []])
        self._connections = values.get("translation.connection") or {}
        _fill(self.model, [(m, m) for m in self._connections])
        codes = (values.get("languages") or {}).get("codes") or []
        _fill(self.secondary_target, [("", "(none)")] + [(c, language_label(c)) for c in codes])

    def update_settings(self, intent: dict) -> None:
        _select(self.self_stt, (intent.get("stt") or {}).get("provider"))
        _select(self.peer_stt, (intent.get("peer_stt") or {}).get("provider"))
        translation = intent.get("translation") or {}
        self._history = dict(translation.get("connection_history") or {})
        _select(self.model, translation.get("model"))
        self._fill_connections(translation.get("connection"))
        languages = intent.get("languages") or {}
        _select(self.secondary_target, languages.get("secondary_target_language") or "")

    def _model_changed(self) -> None:
        self._fill_connections(self._history.get(self.model.currentData()))
        self._apply_translation()

    def _apply_translation(self) -> None:
        self._submit(
            "settings.apply",
            {
                "changes": {
                    "translation.model": self.model.currentData(),
                    "translation.connection": self.connection.currentData(),
                }
            },
        )

    def _fill_connections(self, preferred: Any) -> None:
        options = self._connections.get(self.model.currentData()) or []
        _fill(self.connection, [(c, c) for c in options])
        if preferred is not None:
            _select(self.connection, preferred)
        if self.connection.currentIndex() < 0 and options:
            self.connection.setCurrentIndex(0)
