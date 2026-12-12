from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QMenu,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from puripuly_heart.qt import icons
from puripuly_heart.qt.choices import language_name
from puripuly_heart.qt.theme import RADIUS_CARD, THEME


class Card(QFrame):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)


class IconButton(QAbstractButton):
    def __init__(
        self,
        icon: str,
        *,
        size: int = 40,
        icon_size: int = 18,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.icon_name = icon
        self.icon_size = icon_size
        self.selected = False
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sizeHint(self) -> QSize:
        return self.size()

    def enterEvent(self, event) -> None:
        self.update()

    def leaveEvent(self, event) -> None:
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        active = self.selected or self.underMouse()
        color = THEME.color("primary" if active else "secondary")
        s = self.icon_size
        rect = QRectF((self.width() - s) / 2, (self.height() - s) / 2, s, s)
        icons.paint(painter, self.icon_name, rect, color)


class PowerTile(QAbstractButton):
    OFF, ON, STARTING, WARNING = range(4)

    def __init__(self, label: str, icon: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.label = label
        self.icon_name = icon
        self.state = self.OFF
        self.detail = ""
        self._angle = 0
        self._spin = QTimer(self)
        self._spin.setInterval(16)
        self._spin.timeout.connect(self._step)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_state(self, state: int, detail: str = "") -> None:
        self.state = state
        self.detail = detail
        self.setToolTip(detail)
        if state == self.STARTING:
            self._spin.start()
        else:
            self._spin.stop()
        self.update()

    def _step(self) -> None:
        self._angle = (self._angle + 6) % 360
        self.update()

    def enterEvent(self, event) -> None:
        self.update()

    def leaveEvent(self, event) -> None:
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        hover = self.underMouse()
        if self.state == self.ON:
            background, foreground, label = THEME.active(), THEME.on_active(), THEME.on_active()
        elif self.state == self.WARNING:
            background, foreground, label = THEME.warning(), THEME.on_warning(), THEME.on_warning()
        elif self.state == self.STARTING:
            background = THEME.color("surface")
            foreground, label = THEME.color("secondary"), THEME.color("primary")
        else:
            background = THEME.color("translation_tonal")
            foreground = label = THEME.color("secondary")
        if hover:
            background = background.darker(104) if not THEME.dark else background.lighter(112)
        rect = QRectF(self.rect())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(background)
        painter.drawRoundedRect(rect, RADIUS_CARD, RADIUS_CARD)

        icon_size = 80.0
        font = THEME.font(32)
        metrics = QFontMetricsF(font)
        block = icon_size + 10 + metrics.height()
        top = (rect.height() - block) / 2
        icon_rect = QRectF((rect.width() - icon_size) / 2, top, icon_size, icon_size)
        if self.state == self.STARTING:
            pen = QPen(THEME.color("primary"), 6)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            arc = icon_rect.adjusted(14, 14, -14, -14)
            painter.drawArc(arc, -self._angle * 16, 270 * 16)
        else:
            icons.paint(painter, self.icon_name, icon_rect, foreground)
        painter.setFont(font)
        painter.setPen(label)
        text_rect = QRectF(0, top + icon_size + 10, rect.width(), metrics.height())
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, self.label)
        if self.detail and self.state != self.OFF:
            painter.setFont(THEME.font(13))
            muted = QColor(label)
            muted.setAlphaF(0.75)
            painter.setPen(muted)
            painter.drawText(
                QRectF(12, rect.height() - 40, rect.width() - 24, 24),
                Qt.AlignmentFlag.AlignCenter,
                self.detail,
            )


class FitLabel(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.source = ""
        self.message = ""
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_content(self, message: str, source: str = "") -> None:
        self.message = message
        self.source = source
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        area = QRectF(self.rect())
        flags = int(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap
        )
        source_height = 0.0
        if self.source:
            source_font = THEME.font(_fit(self.source, area.width(), area.height() * 0.3, 26, 14))
            painter.setFont(source_font)
            painter.setPen(THEME.color("display_source"))
            bounds = painter.boundingRect(area, flags, self.source)
            painter.drawText(area, flags, self.source)
            source_height = bounds.height() + 12
        rest = area.adjusted(0, source_height, 0, 0)
        size = _fit(self.message, rest.width(), rest.height(), 48, 16)
        painter.setFont(THEME.font(size))
        painter.setPen(THEME.color("neutral_dark"))
        painter.drawText(rest, flags, self.message)


def _fit(text: str, width: float, height: float, largest: int, smallest: int) -> int:
    flags = int(Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap)
    for size in range(largest, smallest - 1, -2):
        metrics = QFontMetricsF(THEME.font(size))
        bounds = metrics.boundingRect(QRectF(0, 0, width, 100000), flags, text)
        if bounds.height() <= height and bounds.width() <= width:
            return size
    return smallest


class DisplayCard(Card):
    submitted = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 32, 32, 24)
        layout.setSpacing(0)
        self.text = FitLabel()
        layout.addWidget(self.text, 1)
        divider = QFrame()
        divider.setFixedHeight(1)
        divider.setObjectName("Divider")
        self._divider = divider
        layout.addSpacing(16)
        layout.addWidget(divider)
        layout.addSpacing(18)
        self.input = QLineEdit()
        self.input.setProperty("role", "display-input")
        self.input.setPlaceholderText("You can also click here to type a message")
        self.input.returnPressed.connect(self._submit)
        layout.addWidget(self.input)
        THEME.changed.connect(self._restyle)
        self._restyle()

    def _restyle(self) -> None:
        divider = THEME.color("secondary")
        divider.setAlphaF(0.2)
        self._divider.setStyleSheet(f"background: {divider.name(QColor.NameFormat.HexArgb)};")
        hint = THEME.color("secondary").name()
        self.input.setStyleSheet(
            f"QLineEdit {{ color: {THEME.palette.neutral_dark}; }}"
            f"QLineEdit[text=''] {{ font-style: italic; }}"
        )
        pal = self.input.palette()
        pal.setColor(pal.ColorRole.PlaceholderText, QColor(hint))
        self.input.setPalette(pal)
        self.input.setFont(THEME.font(20, italic=True))
        self.text.update()

    def show_message(self, message: str, source: str = "") -> None:
        self.text.set_content(message, source)

    def _submit(self) -> None:
        text = self.input.text().strip()
        if text:
            self.submitted.emit(text)
            self.input.clear()


class LanguageSlot(QAbstractButton):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.code = ""
        self.placeholder = "—"
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setMinimumHeight(64)

    def set_code(self, code: str) -> None:
        self.code = code
        self.setToolTip(code)
        self.update()

    def enterEvent(self, event) -> None:
        self.update()

    def leaveEvent(self, event) -> None:
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        text = language_name(self.code) if self.code else self.placeholder
        rect = QRectF(self.rect())
        size = 46
        while size > 18 and QFontMetricsF(THEME.font(size)).horizontalAdvance(text) > rect.width():
            size -= 2
        painter.setFont(THEME.font(size))
        role = (
            "primary" if self.underMouse() else ("neutral_dark" if self.code else "display_source")
        )
        painter.setPen(THEME.color(role))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)


class GlyphLabel(QWidget):
    def __init__(self, icon: str, size: int, role: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.icon_name = icon
        self.icon_size = size
        self.role = role
        self.setFixedSize(size + 8, size + 8)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        icons.paint(
            painter,
            self.icon_name,
            QRectF(4, 4, self.icon_size, self.icon_size),
            THEME.color(self.role),
        )


class LanguageCard(Card):
    selected = Signal(str, str)

    ROWS = (
        ("mic", "source", "target"),
        ("listen", "peer_source", "peer_target"),
    )

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.codes: list[str] = []
        self.slots: dict[str, LanguageSlot] = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(36, 20, 36, 20)
        layout.setSpacing(20)
        for icon, source, target in self.ROWS:
            row = QHBoxLayout()
            row.setSpacing(10)
            row.addWidget(GlyphLabel(icon, 34, "display_source"))
            for index, key in enumerate((source, target)):
                slot = LanguageSlot()
                slot.clicked.connect(lambda _=False, k=key: self._pick(k))
                self.slots[key] = slot
                row.addWidget(slot, 1)
                if index == 0:
                    row.addWidget(GlyphLabel("arrow", 38, "secondary"))
            layout.addLayout(row, 1)

    def set_languages(self, values: dict[str, str]) -> None:
        for key, slot in self.slots.items():
            slot.set_code(values.get(key, ""))

    def _pick(self, key: str) -> None:
        slot = self.slots[key]
        menu = QMenu(self)
        if key.startswith("peer"):
            none = menu.addAction("(none)")
            none.setData("")
            none.setCheckable(True)
            none.setChecked(slot.code == "")
        current = None
        for code in self.codes:
            action = menu.addAction(language_name(code))
            action.setData(code)
            action.setCheckable(True)
            if code == slot.code:
                action.setChecked(True)
                current = action
        chosen = menu.exec(slot.mapToGlobal(slot.rect().center()), current)
        if chosen is not None and chosen.data() != slot.code:
            self.selected.emit(key, chosen.data())


class BottomNav(QWidget):
    changed = Signal(int)

    def __init__(self, names: list[str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(80)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 1, 0, 0)
        layout.setSpacing(0)
        self.buttons: list[IconButton] = []
        for index, name in enumerate(names):
            button = IconButton(name, size=80, icon_size=30)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            button.setMinimumWidth(80)
            button.setMaximumSize(10000, 80)
            button.clicked.connect(lambda _=False, i=index: self.select(i))
            self.buttons.append(button)
            layout.addWidget(button, 1)
        self.select(0, emit=False)

    def select(self, index: int, *, emit: bool = True) -> None:
        for i, button in enumerate(self.buttons):
            button.selected = i == index
            button.update()
        if emit:
            self.changed.emit(index)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), THEME.color("background"))
        painter.setPen(THEME.color("divider"))
        painter.drawLine(0, 0, self.width(), 0)
        for button in self.buttons[1:]:
            x = button.geometry().left()
            painter.drawLine(x, 1, x, self.height())


class TitleBar(QWidget):
    def __init__(self, window: QWidget, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._window = window
        self.setFixedHeight(48)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 4, 4, 0)
        layout.setSpacing(0)
        layout.addStretch(1)
        self.theme_button = IconButton("moon")
        self.theme_button.clicked.connect(lambda: THEME.set_dark(not THEME.dark))
        minimize = IconButton("minimize")
        minimize.clicked.connect(window.showMinimized)
        close = IconButton("close")
        close.clicked.connect(window.close)
        for button in (self.theme_button, minimize, close):
            layout.addWidget(button)
        THEME.changed.connect(self._sync)
        self._sync()

    def _sync(self) -> None:
        self.theme_button.icon_name = "sun" if THEME.dark else "moon"
        self.theme_button.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            handle = self._window.windowHandle()
            if handle is not None:
                handle.startSystemMove()


class Switch(QCheckBox):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(52, 32)

    def sizeHint(self) -> QSize:
        return QSize(52, 32)

    def hitButton(self, pos) -> bool:
        return self.rect().contains(pos)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        on = self.isChecked()
        track = QRectF(1, 1, 50, 30)
        painter.setPen(QPen(THEME.color("primary" if on else "surface_dim"), 2))
        painter.setBrush(THEME.color("primary") if on else THEME.field())
        painter.drawRoundedRect(track, 15, 15)
        radius = 10 if on else 7
        center = QPointF(36 if on else 16, 16)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(THEME.on_accent() if on else THEME.color("surface_dim"))
        painter.drawEllipse(center, radius, radius)
