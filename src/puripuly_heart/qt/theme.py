from __future__ import annotations

import tempfile
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QGuiApplication

from puripuly_heart.ui.foundation.tokens import (
    FOUNDATION_DESIGN_TOKENS,
    WINDOWS_DARK_PALETTE,
    FoundationPaletteTokens,
)

FONTS_DIR = Path(__file__).resolve().parent.parent / "data" / "fonts"
FONT_FILES = (
    "NanumSquareRoundEB.ttf",
    "MPLUSRounded1c-Bold.ttf",
    "ResourceHanRoundedCN-Bold.ttf",
    "NotoSansCJK-Medium.ttc",
    "NotoSans-Medium.ttf",
    "NotoSansArabic-Medium.ttf",
    "NotoSansDevanagari-Medium.ttf",
    "NotoSansThai-Medium.ttf",
)
LIGHT = FOUNDATION_DESIGN_TOKENS.palette
DARK = WINDOWS_DARK_PALETTE
RADIUS_CARD = FOUNDATION_DESIGN_TOKENS.radius.card
RADIUS_CONTROL = FOUNDATION_DESIGN_TOKENS.radius.control
WINDOW_WIDTH = FOUNDATION_DESIGN_TOKENS.window.width
WINDOW_HEIGHT = FOUNDATION_DESIGN_TOKENS.window.height


class Theme(QObject):
    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.families: list[str] = []
        self.dark = False

    @property
    def palette(self) -> FoundationPaletteTokens:
        return DARK if self.dark else LIGHT

    def color(self, role: str) -> QColor:
        return QColor(getattr(self.palette, role))

    def on_accent(self) -> QColor:
        return QColor("#2A161C" if self.dark else "#FFFFFF")

    def active(self) -> QColor:
        return QColor(self.palette.primary_container if self.dark else self.palette.primary)

    def on_active(self) -> QColor:
        return QColor(self.palette.on_primary_container if self.dark else "#FFFFFF")

    def warning(self) -> QColor:
        return QColor("#4D3E72" if self.dark else self.palette.warning)

    def on_warning(self) -> QColor:
        return QColor("#E8DFFF" if self.dark else "#FFFFFF")

    def field(self) -> QColor:
        return QColor(self.palette.surface_tonal if self.dark else "#FFFFFF")

    def font(self, size: float, *, italic: bool = False) -> QFont:
        font = QFont()
        font.setFamilies(self.families)
        font.setPixelSize(max(1, round(size)))
        font.setItalic(italic)
        return font

    def load(self, app: QGuiApplication) -> None:
        for name in FONT_FILES:
            path = FONTS_DIR / name
            if not path.exists():
                continue
            font_id = QFontDatabase.addApplicationFont(str(path))
            for family in QFontDatabase.applicationFontFamilies(font_id):
                if family not in self.families:
                    self.families.append(family)
        self.families.append("Segoe UI")
        app.setFont(self.font(14))
        self.dark = app.styleHints().colorScheme() == Qt.ColorScheme.Dark

    def set_dark(self, dark: bool) -> None:
        if dark != self.dark:
            self.dark = dark
            self.changed.emit()

    def chevron(self) -> str:
        color = self.palette.secondary
        path = Path(tempfile.gettempdir()) / f"puripuly-qt-chevron-{color[1:]}.svg"
        if not path.exists():
            path.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
                f'<path fill="{color}" d="M7.41 8.59 12 13.17l4.59-4.58L18 10l-6 6-6-6z"/></svg>',
                encoding="utf-8",
            )
        return path.as_posix()

    def stylesheet(self) -> str:
        p = self.palette
        field = self.field().name()
        chevron = self.chevron()
        return f"""
QWidget#Root, QWidget#Page, QStackedWidget, QScrollArea, QScrollArea > QWidget > QWidget {{
    background: {p.background};
}}
QWidget {{ color: {p.on_background}; }}
QLabel {{ background: transparent; }}
QLabel[role="muted"] {{ color: {p.secondary}; }}
QLabel[role="title"] {{ color: {p.on_background}; font-size: 24px; }}
QFrame#Card, QGroupBox {{
    background: {p.surface};
    border: none;
    border-radius: {RADIUS_CARD}px;
}}
QGroupBox {{
    margin-top: 0px;
    padding: 44px 20px 16px 20px;
    font-size: 16px;
}}
QGroupBox::title {{
    subcontrol-origin: padding;
    subcontrol-position: top left;
    left: 20px;
    top: 16px;
    color: {p.secondary};
}}
QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox {{
    background: {field};
    border: 1px solid {p.divider};
    border-radius: {RADIUS_CONTROL}px;
    padding: 6px 12px;
    min-height: 22px;
    selection-background-color: {p.primary_container};
    selection-color: {p.on_primary_container};
}}
QComboBox:hover, QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover {{
    border-color: {p.secondary};
}}
QComboBox:focus, QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border: 2px solid {p.primary};
    padding: 5px 11px;
}}
QLineEdit[role="display-input"] {{
    background: transparent;
    border: none;
    padding: 0px;
    font-size: 20px;
}}
QComboBox::drop-down {{ border: none; width: 32px; }}
QComboBox::down-arrow {{ image: url("{chevron}"); width: 20px; height: 20px; }}
QComboBox QAbstractItemView {{
    background: {field};
    border: 1px solid {p.divider};
    border-radius: 8px;
    padding: 4px;
    outline: none;
}}
QComboBox QAbstractItemView::item {{ min-height: 28px; padding: 0px 8px; border-radius: 6px; }}
QComboBox QAbstractItemView::item:selected {{
    background: {p.primary_container};
    color: {p.on_primary_container};
}}
QSpinBox::up-button, QSpinBox::down-button,
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 0px; border: none; }}
QPushButton {{
    background: {p.primary_container};
    color: {p.on_primary_container};
    border: none;
    border-radius: {RADIUS_CONTROL}px;
    padding: 8px 18px;
}}
QPushButton:hover {{ background: {p.primary}; color: {self.on_accent().name()}; }}
QPushButton[kind="primary"] {{ background: {p.primary}; color: {self.on_accent().name()}; }}
QPushButton[kind="primary"]:hover {{ background: {p.on_primary_container}; }}
QPushButton[kind="primary"]:disabled, QPushButton:disabled {{ background: {p.surface_dim}; color: {p.secondary}; }}
QPushButton[kind="flat"] {{ background: transparent; color: {p.primary}; padding: 8px 10px; }}
QPushButton[kind="flat"]:hover {{ background: {p.primary_container}; color: {p.on_primary_container}; }}
QPushButton[kind="danger"] {{ background: {p.error}; color: {self.on_accent().name()}; }}
QPushButton[kind="round"] {{ padding: 6px 14px; min-width: 16px; }}
QPushButton[kind="segment"] {{ background: {field}; color: {p.on_background}; border: 1px solid {p.divider}; }}
QPushButton[kind="segment"]:hover {{ background: {p.primary_container}; color: {p.on_primary_container}; }}
QPushButton[kind="segment"]:checked {{ background: {p.primary}; color: {self.on_accent().name()}; border-color: {p.primary}; }}
QPushButton[kind="chip-close"] {{ background: transparent; color: {p.secondary}; padding: 0px 6px; }}
QPushButton[kind="chip-close"]:hover {{ color: {p.error}; background: transparent; }}
QFrame#Chip {{ background: {p.primary_container}; color: {p.on_primary_container}; border-radius: 14px; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 1px solid {p.secondary}; background: {field}; }}
QCheckBox::indicator:checked {{ background: {p.primary}; border-color: {p.primary}; }}
QSlider::groove:horizontal {{ height: 6px; border-radius: 3px; background: {p.surface_dim}; }}
QSlider::sub-page:horizontal {{ height: 6px; border-radius: 3px; background: {p.primary}; }}
QSlider::handle:horizontal {{ width: 18px; height: 18px; margin: -6px 0; border-radius: 9px; background: {p.primary}; }}
QProgressBar {{ background: {p.surface_dim}; border: none; border-radius: 5px; }}
QProgressBar::chunk {{ background: {p.primary}; border-radius: 5px; }}
QMenu {{
    background: {field};
    border: 1px solid {p.divider};
    border-radius: 10px;
    padding: 6px;
}}
QMenu::item {{ padding: 7px 28px 7px 14px; border-radius: 6px; }}
QMenu::item:selected {{ background: {p.primary_container}; color: {p.on_primary_container}; }}
QMenu::item:checked {{ color: {p.primary}; }}
QMenu::indicator {{ width: 0px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 4px 2px; }}
QScrollBar::handle:vertical {{ background: {p.surface_dim}; border-radius: 3px; min-height: 40px; }}
QScrollBar::handle:vertical:hover {{ background: {p.secondary}; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
    background: none; height: 0px; width: 0px;
}}
QToolTip {{
    background: {p.surface_tonal};
    color: {p.on_background};
    border: 1px solid {p.divider};
    padding: 4px 8px;
}}
QMessageBox {{ background: {p.background}; }}
"""


THEME = Theme()
