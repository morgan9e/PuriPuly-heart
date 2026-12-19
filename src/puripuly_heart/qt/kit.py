from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from PySide6.QtCore import QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
    QWidgetItem,
)

from puripuly_heart.qt.context import AppContext
from puripuly_heart.qt.labels import HEADER
from puripuly_heart.qt.theme import THEME
from puripuly_heart.qt.widgets import Card, Switch
from puripuly_heart.ui.i18n import t

Options = Iterable[tuple[Any, str]]


def quiet(widget: QWidget, setter: Callable[..., Any], *args: Any) -> None:
    blocked = widget.blockSignals(True)
    try:
        setter(*args)
    finally:
        widget.blockSignals(blocked)


def button(text: str, kind: str = "", on_click: Callable[[], Any] | None = None) -> QPushButton:
    widget = QPushButton(text)
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    if kind:
        widget.setProperty("kind", kind)
    if on_click is not None:
        widget.clicked.connect(lambda _=False: on_click())
    return widget


def muted(text: str = "", *, wrap: bool = True, size: int = 13) -> QLabel:
    label = QLabel(text)
    label.setProperty("role", "muted")
    label.setWordWrap(wrap)
    label.setFont(THEME.font(size))
    return label


class FlowLayout(QLayout):
    def __init__(self, parent: QWidget | None = None, spacing: int = 8) -> None:
        super().__init__(parent)
        self._items: list = []
        self.setSpacing(spacing)
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int):
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int):
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._arrange(QRect(0, 0, width, 0), apply=False)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._arrange(rect, apply=True)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        return size

    def _arrange(self, rect: QRect, *, apply: bool) -> int:
        x, y, line = rect.x(), rect.y(), 0
        gap = self.spacing()
        for item in self._items:
            hint = item.sizeHint()
            if x + hint.width() > rect.right() and line > 0:
                x = rect.x()
                y += line + gap
                line = 0
            if apply:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + gap
            line = max(line, hint.height())
        return y + line - rect.y()

    def clear(self) -> None:
        while self._items:
            item = self._items.pop()
            if isinstance(item, QWidgetItem) and item.widget() is not None:
                item.widget().deleteLater()


class IgnoreWheel:
    def wheelEvent(self, event: QWheelEvent) -> None:
        event.ignore()


class SpinBox(IgnoreWheel, QSpinBox):
    pass


class Slider(IgnoreWheel, QSlider):
    pass


class ChoiceBox(IgnoreWheel, QComboBox):
    picked = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(22)
        self.activated.connect(lambda index: self.picked.emit(self.itemData(index)))

    def set_options(self, options: Options) -> None:
        options = [tuple(item) for item in options]
        if options == getattr(self, "_options", None):
            return
        self._options = options
        current = self.currentData()
        blocked = self.blockSignals(True)
        self.clear()
        for item in options:
            value, label = item[0], item[1]
            if value == HEADER:
                self.addItem(label)
                model_item = self.model().item(self.count() - 1)
                model_item.setEnabled(False)
                font = THEME.font(12)
                font.setBold(True)
                model_item.setFont(font)
                continue
            self.addItem(label, value)
            if len(item) > 2 and item[2]:
                self.setItemData(self.count() - 1, item[2], Qt.ItemDataRole.ToolTipRole)
        index = self.findData(current)
        if index >= 0:
            self.setCurrentIndex(index)
        self.blockSignals(blocked)

    def set_value(self, value: Any) -> None:
        index = self.findData(value)
        if index < 0 and value not in (None, ""):
            quiet(self, self.addItem, str(value), value)
            index = self.count() - 1
        quiet(self, self.setCurrentIndex, index)


class Segmented(QWidget):
    picked = Signal(object)

    def __init__(self, options: Options = (), parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(6)
        self._buttons: list[tuple[Any, QPushButton]] = []
        self.value: Any = None
        self.set_options(options)

    def set_options(self, options: Options) -> None:
        options = list(options)
        if [(v, b.text()) for v, b in self._buttons] == options:
            return
        for _, widget in self._buttons:
            widget.deleteLater()
        self._buttons = []
        for value, label in options:
            widget = button(label, "segment")
            widget.setCheckable(True)
            widget.clicked.connect(lambda _=False, v=value: self._pick(v))
            self._layout.addWidget(widget)
            self._buttons.append((value, widget))
        self.set_value(self.value)

    def _pick(self, value: Any) -> None:
        self.set_value(value)
        self.picked.emit(value)

    def set_value(self, value: Any) -> None:
        self.value = value
        for option, widget in self._buttons:
            widget.setChecked(option == value)


class SliderField(QWidget):
    committed = Signal(float)

    def __init__(
        self,
        minimum: float,
        maximum: float,
        step: float,
        fmt: str = "{:.2f}",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.minimum, self.step, self.fmt = minimum, step, fmt
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.slider = Slider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, round((maximum - minimum) / step))
        self.slider.setMinimumWidth(220)
        self.label = QLabel()
        self.label.setMinimumWidth(48)
        layout.addWidget(self.slider, 1)
        layout.addWidget(self.label)
        self.slider.valueChanged.connect(lambda _v: self._show())
        self.slider.sliderReleased.connect(self._commit)
        self.slider.actionTriggered.connect(
            lambda action: action != QSlider.SliderAction.SliderMove
            and QTimer.singleShot(0, self._commit)
        )

    def value(self) -> float:
        return round(self.minimum + self.slider.value() * self.step, 4)

    def set_value(self, value: Any) -> None:
        if isinstance(value, (int, float)) and not self.slider.isSliderDown():
            quiet(self.slider, self.slider.setValue, round((value - self.minimum) / self.step))
            self._show()

    def _show(self) -> None:
        self.label.setText(self.fmt.format(self.value()))

    def _commit(self) -> None:
        self.committed.emit(self.value())


class TextField(QLineEdit):
    committed = Signal(str)

    def __init__(self, placeholder: str = "", *, password: bool = False) -> None:
        super().__init__()
        self.setPlaceholderText(placeholder)
        if password:
            self.setEchoMode(QLineEdit.EchoMode.Password)
        self.editingFinished.connect(self._finish)

    def _finish(self) -> None:
        if self.isModified():
            self.setModified(False)
            self.committed.emit(self.text())

    def set_value(self, value: Any) -> None:
        if not self.hasFocus():
            quiet(self, self.setText, "" if value is None else str(value))
            self.setModified(False)


class Chip(QFrame):
    removed = Signal(str)

    def __init__(self, value: str, label: str) -> None:
        super().__init__()
        self.setObjectName("Chip")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 4, 6, 4)
        layout.setSpacing(4)
        layout.addWidget(QLabel(label))
        close = QPushButton("×")
        close.setProperty("kind", "chip-close")
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.clicked.connect(lambda: self.removed.emit(value))
        layout.addWidget(close)


class TagEditor(QWidget):
    changed = Signal(list)

    def __init__(
        self,
        placeholder: str = "",
        *,
        options: Callable[[], Options] | None = None,
        label: Callable[[str], str] = str,
        limit: int | None = None,
    ) -> None:
        super().__init__()
        self.values: list[str] = []
        self._options = options
        self._label = label
        self.limit = limit
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        holder = QWidget()
        self.flow = FlowLayout(holder)
        column.addWidget(holder)
        if options is None:
            self.entry: QWidget = TextField(placeholder)
            self.entry.returnPressed.connect(self._add_text)
        else:
            self.entry = ChoiceBox()
            self.entry.picked.connect(lambda value: value and self._add(str(value)))
            self.entry.setPlaceholderText(placeholder)
        column.addWidget(self.entry)

    def set_values(self, values: list[str]) -> None:
        if values == self.values and self.flow.count():
            return
        self.values = list(values)
        self.flow.clear()
        for value in self.values:
            chip = Chip(value, self._label(value))
            chip.removed.connect(self._remove)
            self.flow.addWidget(chip)
        if self._options is not None and isinstance(self.entry, ChoiceBox):
            items = [(v, label) for v, label in self._options() if v not in self.values]
            self.entry.set_options(items)
            quiet(self.entry, self.entry.setCurrentIndex, -1)
        self.updateGeometry()

    def _add_text(self) -> None:
        text = self.entry.text().strip()
        self.entry.clear()
        if text:
            self._add(text)

    def _add(self, value: str) -> None:
        if value in self.values:
            return
        if self.limit is not None and len(self.values) >= self.limit:
            return
        self.changed.emit([*self.values, value])

    def _remove(self, value: str) -> None:
        self.changed.emit([v for v in self.values if v != value])


class CheckList(QWidget):
    changed = Signal(list)

    def __init__(self) -> None:
        super().__init__()
        self.flow = FlowLayout(self)
        self._boxes: dict[str, QCheckBox] = {}

    def set_options(self, options: Options) -> None:
        options = list(options)
        if list(self._boxes) == [v for v, _ in options]:
            return
        self.flow.clear()
        self._boxes = {}
        for value, label in options:
            box = QCheckBox(label)
            box.setCursor(Qt.CursorShape.PointingHandCursor)
            box.toggled.connect(lambda _c: self.changed.emit(self.selected()))
            self.flow.addWidget(box)
            self._boxes[value] = box

    def selected(self) -> list[str]:
        return [value for value, box in self._boxes.items() if box.isChecked()]

    def set_values(self, values: Iterable[str]) -> None:
        values = set(values)
        for value, box in self._boxes.items():
            quiet(box, box.setChecked, value in values)


class Stepper(QWidget):
    stepped = Signal(int)

    def __init__(self, minus: str = "−", plus: str = "+") -> None:
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        down = button(minus, "round", lambda: self.stepped.emit(-1))
        self.label = QLabel()
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label.setMinimumWidth(64)
        up = button(plus, "round", lambda: self.stepped.emit(1))
        layout.addWidget(down)
        layout.addWidget(self.label)
        layout.addWidget(up)
        layout.addStretch(1)


class Section(Card):
    def __init__(self, title: str = "", description: str = "") -> None:
        super().__init__()
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(24, 18, 24, 20)
        self.column.setSpacing(10)
        if title:
            heading = QLabel(title)
            heading.setProperty("role", "section")
            heading.setFont(THEME.font(17))
            self.column.addWidget(heading)
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(24)
        self.grid.setVerticalSpacing(12)
        self.grid.setColumnStretch(1, 1)
        self.column.addLayout(self.grid)
        self._row = 0

    def add(self, label: str, widget: QWidget, description: str = "") -> list[QWidget]:
        text = QWidget()
        box = QVBoxLayout(text)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(2)
        title = QLabel(label)
        title.setFont(THEME.font(14))
        title.setWordWrap(True)
        box.addWidget(title)
        text.setFixedWidth(260)
        self.grid.addWidget(text, self._row, 0, Qt.AlignmentFlag.AlignVCenter)
        self.grid.addWidget(widget, self._row, 1, Qt.AlignmentFlag.AlignVCenter)
        self._row += 1
        return [text, widget]

    def add_full(self, widget: QWidget) -> list[QWidget]:
        self.grid.addWidget(widget, self._row, 0, 1, 2)
        self._row += 1
        return [widget]


def fit_left(widget: QWidget) -> QWidget:
    holder = QWidget()
    layout = QHBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(widget)
    layout.addStretch(1)
    return holder


class SecretField(QWidget):
    VERIFIABLE = frozenset(
        {
            "openrouter_api_key",
            "openai_api_key",
            "deepseek_api_key",
            "deepgram_api_key",
            "gemini_api_key",
            "elevenlabs_scribe_api_key",
            "soniox_api_key",
            "alibaba_api_key_beijing",
            "alibaba_api_key_singapore",
        }
    )

    def __init__(self, ctx: AppContext, name: str) -> None:
        super().__init__()
        self.ctx, self.name = ctx, name
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self.field = QLineEdit()
        self.field.setEchoMode(QLineEdit.EchoMode.Password)
        self.field.returnPressed.connect(self._save)
        self.field.editingFinished.connect(self._save)
        self.status = QLabel()
        self.status.setMinimumWidth(24)
        self.clear = button("×", "round", self._delete)
        self.clear.setToolTip("Remove")
        layout.addWidget(self.field, 1)
        layout.addWidget(self.status)
        layout.addWidget(self.clear)
        self._state = ""

    def sync(self) -> None:
        present = bool((self.ctx.secrets.get("presence") or {}).get(self.name))
        effective = bool((self.ctx.secrets.get("effective_presence") or {}).get(self.name))
        saved = t("settings.presentation.secret.saved")
        self.field.setPlaceholderText(
            f"••••••••  ({saved})" if present else ("(environment)" if effective else "")
        )
        self.clear.setVisible(present)
        if not self._state:
            self._set_state("saved" if present else "")

    def _set_state(self, state: str, message: str = "") -> None:
        self._state = state
        palette = THEME.palette
        symbol, color, tip = {
            "": ("", palette.secondary, t("api_key.status.idle")),
            "saved": ("●", palette.secondary, t("settings.presentation.secret.saved")),
            "verifying": ("…", palette.secondary, t("api_key.status.verifying")),
            "verified": ("✓", palette.success, t("api_key.status.success")),
            "failed": ("✕", palette.error, message or t("api_key.status.error")),
        }[state]
        self.status.setText(symbol)
        self.status.setStyleSheet(f"color: {color}; font-size: 18px;")
        self.status.setToolTip(tip)

    def _save(self) -> None:
        value = self.field.text().strip()
        if not value:
            return
        self.field.clear()
        self._set_state("verifying")

        def saved(receipt: Any, error: BaseException | None) -> None:
            if error is not None or receipt.get("status") not in ("applied", "noop"):
                self._set_state("failed")
                return
            if self.name not in self.VERIFIABLE:
                self._set_state("saved")
                return
            self.ctx.submit(
                "secrets.verify",
                {"name": self.name, "value": value},
                verified,
                quiet=True,
                refresh=("accounts",),
            )

        def verified(receipt: Any, error: BaseException | None) -> None:
            ok = error is None and receipt.get("verification") == "verified"
            reason = ""
            if error is None and not ok:
                reason = str(receipt.get("reason") or receipt.get("error", {}).get("code") or "")
            self._set_state("verified" if ok else "failed", reason)

        self.ctx.submit(
            "secrets.set", {"name": self.name, "value": value}, saved, refresh=("accounts",)
        )

    def _delete(self) -> None:
        self._state = ""
        self.ctx.submit("secrets.delete", {"name": self.name}, refresh=("accounts",))


class Page(QScrollArea):
    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        holder = QWidget()
        holder.setObjectName("Page")
        self.body = QVBoxLayout(holder)
        self.body.setContentsMargins(16, 15, 12, 17)
        self.body.setSpacing(12)
        self.setWidget(holder)
        self._syncs: list[Callable[[], None]] = []
        self._pending = QTimer(self)
        self._pending.setSingleShot(True)
        self._pending.setInterval(0)
        self._pending.timeout.connect(self.sync)
        for signal in (
            ctx.settings_changed,
            ctx.choices_changed,
            ctx.accounts_changed,
            ctx.status_changed,
            ctx.models_changed,
            ctx.connection_changed,
        ):
            signal.connect(self._pending.start)

    def finish(self) -> None:
        self.body.addStretch(1)
        self.sync()

    def section(self, title: str = "", description: str = "") -> Section:
        widget = Section(title, description)
        self.body.addWidget(widget)
        return widget

    def on_sync(self, callback: Callable[[], None]) -> None:
        self._syncs.append(callback)

    def sync(self) -> None:
        for callback in self._syncs:
            callback()
        self.refresh()

    def refresh(self) -> None:
        pass

    def switch(self, field: str, on_change: Callable[[bool], None] | None = None) -> Switch:
        widget = Switch()
        widget.toggled.connect(
            on_change if on_change is not None else (lambda v: self.ctx.apply({field: v}))
        )
        self.on_sync(lambda: quiet(widget, widget.setChecked, bool(self.ctx.value(field))))
        return widget

    def choice(
        self,
        field: str,
        options: Callable[[], Options],
        on_pick: Callable[[Any], None] | None = None,
        value: Callable[[], Any] | None = None,
    ) -> ChoiceBox:
        widget = ChoiceBox()
        widget.picked.connect(
            on_pick if on_pick is not None else (lambda v: self.ctx.apply({field: v}))
        )

        def sync() -> None:
            widget.set_options(options())
            widget.set_value(value() if value is not None else self.ctx.value(field))

        self.on_sync(sync)
        return widget

    def segmented(
        self,
        field: str,
        options: Options,
        on_pick: Callable[[Any], None] | None = None,
        value: Callable[[], Any] | None = None,
    ) -> Segmented:
        widget = Segmented(options)
        widget.picked.connect(
            on_pick if on_pick is not None else (lambda v: self.ctx.apply({field: v}))
        )
        self.on_sync(
            lambda: widget.set_value(value() if value is not None else self.ctx.value(field))
        )
        return widget

    def text(
        self,
        field: str,
        placeholder: str = "",
        value: Callable[[], Any] | None = None,
    ) -> TextField:
        widget = TextField(placeholder)
        widget.committed.connect(lambda v: self.ctx.apply({field: v.strip()}))
        self.on_sync(
            lambda: widget.set_value(value() if value is not None else self.ctx.value(field))
        )
        return widget

    def slider(self, field: str, minimum: float, maximum: float, step: float) -> SliderField:
        widget = SliderField(minimum, maximum, step)
        widget.committed.connect(lambda v: self.ctx.apply({field: v}))
        self.on_sync(lambda: widget.set_value(self.ctx.value(field)))
        return widget

    def integer(self, field: str, minimum: int, maximum: int, suffix: str = "") -> QSpinBox:
        widget = SpinBox()
        widget.setRange(minimum, maximum)
        widget.setSuffix(suffix)
        widget.setKeyboardTracking(False)
        widget.valueChanged.connect(lambda v: self.ctx.apply({field: v}))

        def sync() -> None:
            current = self.ctx.value(field)
            if isinstance(current, int) and not widget.hasFocus():
                quiet(widget, widget.setValue, current)

        self.on_sync(sync)
        return widget

    def secret(self, name: str) -> SecretField:
        widget = SecretField(self.ctx, name)
        self.on_sync(widget.sync)
        return widget


class Snackbar(QLabel):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFont(THEME.font(14))
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.hide()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def show_message(self, text: str, tone: str = "info") -> None:
        p = THEME.palette
        background = {"error": p.error, "success": p.success}.get(tone, p.on_background)
        self.setStyleSheet(
            f"background: {background}; color: {THEME.on_accent().name()};"
            " border-radius: 12px; padding: 10px 18px;"
        )
        self.setText(text)
        parent = self.parentWidget()
        width = min(720, parent.width() - 64)
        self.setFixedWidth(width)
        self.adjustSize()
        self.move((parent.width() - width) // 2, parent.height() - self.height() - 100)
        self.raise_()
        self.show()
        self._timer.start(5000 if tone == "error" else 3000)
