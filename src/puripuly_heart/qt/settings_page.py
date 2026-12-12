from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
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
    resolve_choices,
    section_for,
)

Apply = Callable[[str, Any], None]


class SettingsPage(QScrollArea):
    def __init__(self, apply: Apply, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._apply = apply
        self._signature: tuple | None = None
        self._setters: dict[str, Callable[[Any], None]] = {}
        self.setWidgetResizable(True)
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
        for field, setter in self._setters.items():
            setter(intent_value(intent, field))

    def _build(self, fields: list[str], choices: dict) -> None:
        self._setters.clear()
        container = QWidget()
        column = QVBoxLayout(container)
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
            form = QFormLayout(box)
            form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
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
            box = QCheckBox()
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
