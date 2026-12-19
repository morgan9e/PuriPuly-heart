from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from puripuly_heart.core.audio.recent_recordings import recordings_dir, recordings_for
from puripuly_heart.qt.context import AppContext
from puripuly_heart.qt.dashboard import LogPage
from puripuly_heart.qt.dialogs import Dialog
from puripuly_heart.qt.kit import Page, button, muted
from puripuly_heart.qt.playback import ClipPlayer
from puripuly_heart.qt.theme import THEME
from puripuly_heart.ui.i18n import t

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
PROJECT_URL = "https://github.com/kapitalismho/PuriPuly-heart"
DEVELOPER_URL = "https://x.com/kapitalismho"
INSPIRED_BY = (
    ("VRCT", "https://github.com/misyaguziya/VRCT"),
    ("mimiuchi", "https://github.com/naeruru/mimiuchi"),
    ("Yakutan", "https://github.com/febilly/Yakutan"),
)
SPECIAL_THANKS = (
    ("sui_32c", "https://x.com/SUI32C"),
    ("nagikokoro", "https://www.nagikokoro.best/"),
    ("motoka96", None),
    ("ykol", None),
    ("kascr", "https://github.com/kascr"),
    ("just_monika_v", None),
    ("fluvia", "https://vrchat.com/home/user/usr_250dc79b-edbe-4d1d-be71-c7f2cd207ea6"),
    ("han_chole", None),
    ("ea_pe", "https://discord.com/users/859837257917136918"),
    ("ephedrine", "https://x.com/NUN1EL"),
    ("eri", "https://x.com/39eri_vr"),
    ("fzcfweasdferttgg_png", "https://github.com/fzcfweasdferttgg-png"),
    ("welcius", "https://vrchat.com/home/user/usr_7d77c22e-bc62-472f-acf3-33a3ab71ec57"),
    ("nunu299", "https://x.com/nunu2991"),
    ("tsuyu_shiro", "https://www.instagram.com/moena1213?fqnt=MWNnMnJzemRsZ3o2MQ%3D%3D"),
    ("xxxxxshiro", "https://vrchat.com/home/user/usr_39788233-af01-47a4-92da-c5ee39b20e06"),
    ("koz39", "https://github.com/KOZ39"),
    ("cornerfish", "https://space.bilibili.com/15157346"),
    ("morgan9e", "https://github.com/morgan9e"),
)


def open_url(url: str) -> None:
    QDesktopServices.openUrl(QUrl(url))


def avatar(path: Path, size: int) -> QLabel:
    label = QLabel()
    pixmap = QPixmap(str(path))
    if not pixmap.isNull():
        label.setPixmap(
            pixmap.scaled(
                size,
                size,
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
        )
    label.setFixedSize(size, size)
    return label


class ConversationPage(LogPage):
    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.empty.setText(t("dashboard.ready"))
        self.input.setPlaceholderText(t("display.input_hint"))
        toolbar = QHBoxLayout()
        toolbar.addStretch(1)
        toolbar.addWidget(button("Clear", "flat", self.clear))
        toolbar.addWidget(button("Open log folder", "flat", self.open_logs))
        self.layout().insertLayout(0, toolbar)
        self.text_submitted.connect(
            lambda text: ctx.submit("text.submit", {"text": text}, quiet=True)
        )
        self._clips = recordings_dir(ctx.settings_path)
        self.player = ClipPlayer(self)
        self.player.changed.connect(self._show_playing)
        self.bubble_added.connect(self._watch_clip)
        ctx.settings_changed.connect(self._sync_clips)
        ctx.conversation.connect(self.add_event)

    def _watch_clip(self, utterance_id: str) -> None:
        bubble = self._bubbles[utterance_id]
        if bubble.turn.channel != "self":
            return
        bubble.play_clicked.connect(lambda: self._play(utterance_id))
        for delay in (300, 2000):
            QTimer.singleShot(delay, self, lambda: self._find_clip(utterance_id))

    def _find_clip(self, utterance_id: str) -> None:
        bubble = self._bubbles.get(utterance_id)
        if bubble is not None and not bubble.play.isVisibleTo(bubble):
            bubble.play.setVisible(bool(recordings_for(self._clips, utterance_id)))

    def _sync_clips(self) -> None:
        if self.ctx.value("recordings.enabled"):
            return
        self.player.stop()
        for bubble in self._bubbles.values():
            bubble.play.hide()

    def _show_playing(self, current: str) -> None:
        for key, bubble in self._bubbles.items():
            bubble.set_playing(key == current)

    def _play(self, utterance_id: str) -> None:
        playing = self.player.current == utterance_id
        self.player.stop()
        if playing:
            return
        paths = recordings_for(self._clips, utterance_id)
        if not paths:
            self._bubbles[utterance_id].play.hide()
            self.ctx.notice.emit("This recording is no longer saved", "error")
            return
        try:
            self.player.play(utterance_id, paths)
        except Exception as exc:
            self.ctx.notice.emit(f"Could not play the recording: {exc}", "error")

    def clear(self) -> None:
        self.player.stop()
        for bubble in self._bubbles.values():
            bubble.deleteLater()
        self._bubbles.clear()
        self.empty.show()

    def open_logs(self) -> None:
        from puripuly_heart.config.paths import user_config_dir

        folder = user_config_dir()
        folder.mkdir(parents=True, exist_ok=True)
        open_url(QUrl.fromLocalFile(str(folder)).toString())


class AboutPage(Page):
    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(ctx, parent)
        from puripuly_heart import __version__

        top = self.section()
        header = QHBoxLayout()
        header.setSpacing(20)
        header.addWidget(avatar(DATA_DIR / "icons" / "icon.png", 96))
        titles = QVBoxLayout()
        title = QLabel("PuriPuly Heart")
        title.setFont(THEME.font(32))
        titles.addWidget(title)
        titles.addWidget(muted(f"{t('about.version')} {__version__}  ·  Qt client"))
        self.host = muted()
        titles.addWidget(self.host)
        links = QHBoxLayout()
        links.addWidget(button("GitHub", "", lambda: open_url(PROJECT_URL)))
        links.addWidget(button("Start or reconnect", "", ctx.bridge.request_launch))
        links.addWidget(button(t("about.licenses"), "flat", self._licenses))
        links.addStretch(1)
        titles.addLayout(links)
        header.addLayout(titles, 1)
        top.column.addLayout(header)

        developer = self.section(t("about.developed_by"))
        row = QHBoxLayout()
        row.addWidget(avatar(DATA_DIR / "pictures" / "salee_pic.png", 64))
        name = QPushButton("salee")
        name.setProperty("kind", "flat")
        name.setCursor(Qt.CursorShape.PointingHandCursor)
        name.clicked.connect(lambda: open_url(DEVELOPER_URL))
        row.addWidget(name)
        row.addStretch(1)
        developer.column.addLayout(row)

        inspired = self.section(t("about.inspired_by"))
        row = QHBoxLayout()
        for label, url in INSPIRED_BY:
            row.addWidget(button(label, "", lambda u=url: open_url(u)))
        row.addStretch(1)
        inspired.column.addLayout(row)

        thanks = self.section(t("about.special_thanks"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        for index, (key, url) in enumerate(SPECIAL_THANKS):
            cell = QHBoxLayout()
            cell.addWidget(avatar(DATA_DIR / "pictures" / "special_thanks" / f"{key}.png", 36))
            name = t(f"about.special_thanks.name.{key}")
            if url:
                link = QPushButton(name)
                link.setProperty("kind", "flat")
                link.setCursor(Qt.CursorShape.PointingHandCursor)
                link.clicked.connect(lambda _=False, u=url: open_url(u))
                cell.addWidget(link)
            else:
                cell.addWidget(QLabel(name))
            cell.addStretch(1)
            holder = QWidget()
            holder.setLayout(cell)
            grid.addWidget(holder, index // 3, index % 3)
        thanks.column.addLayout(grid)
        self.finish()
        ctx.connection_changed.connect(self._host)

    def _host(self) -> None:
        record = self.ctx.bridge.record
        if self.ctx.connected and record is not None:
            owner = "started by this window" if self.ctx.bridge.launched_by_client else "attached"
            self.host.setText(f"App host {record.instance_id[:8]} · {owner}")
        else:
            self.host.setText(self.ctx.connection_text)

    def _licenses(self) -> None:
        dialog = Dialog(t("about.licenses"), self, 820)
        text = QPlainTextEdit()
        text.setReadOnly(True)
        try:
            text.setPlainText((DATA_DIR / "THIRD_PARTY_NOTICES.txt").read_text(encoding="utf-8"))
        except OSError as exc:
            text.setPlainText(str(exc))
        text.setMinimumHeight(520)
        dialog.column.addWidget(text)
        dialog.actions(button(t("discord_auth.close"), "primary", dialog.accept))
        dialog.exec()
