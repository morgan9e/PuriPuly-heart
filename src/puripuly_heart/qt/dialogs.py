from __future__ import annotations

from collections import deque
from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from puripuly_heart.qt.kit import SliderField, button, muted
from puripuly_heart.qt.theme import THEME
from puripuly_heart.ui.i18n import t

CHANNEL_VAD_FIELDS = {"self": "self_vad.speech_threshold", "peer": "peer_vad.speech_threshold"}


class Dialog(QDialog):
    def __init__(self, title: str, parent: QWidget | None = None, width: int = 560) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(width)
        self.setObjectName("Root")
        self.setStyleSheet(THEME.stylesheet())
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(24, 20, 24, 20)
        self.column.setSpacing(12)
        heading = QLabel(title)
        heading.setFont(THEME.font(18))
        self.column.addWidget(heading)

    def actions(self, *widgets: QWidget) -> None:
        row = QHBoxLayout()
        row.addStretch(1)
        for widget in widgets:
            row.addWidget(widget)
        self.column.addLayout(row)


class LevelGraph(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(90)
        self.levels: deque[float] = deque(maxlen=120)
        self.speech: deque[float] = deque(maxlen=120)
        self.threshold: float | None = None

    def push(self, level: float, probability: float, threshold: float | None) -> None:
        self.levels.append(max(0.0, min(1.0, level)))
        self.speech.append(max(0.0, min(1.0, probability)))
        self.threshold = threshold
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(THEME.field())
        painter.drawRoundedRect(rect, 10, 10)
        if not self.levels:
            return
        step = rect.width() / max(1, self.levels.maxlen - 1)
        start = rect.right() - step * (len(self.levels) - 1)
        for series, color, width in (
            (self.levels, THEME.color("secondary"), 1.5),
            (self.speech, THEME.active(), 2.5),
        ):
            path = QPainterPath()
            for index, value in enumerate(series):
                point = QPointF(start + index * step, rect.bottom() - value * rect.height())
                path.moveTo(point) if index == 0 else path.lineTo(point)
            painter.setPen(QPen(color, width))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(path)
        if self.threshold is not None:
            y = rect.bottom() - self.threshold * rect.height()
            pen = QPen(THEME.warning(), 1.5, Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))


class AudioTestDialog(Dialog):
    def __init__(self, ctx, parent: QWidget | None = None) -> None:
        super().__init__(t("settings.audio_test"), parent, 640)
        self.ctx = ctx
        self.rows: dict[str, tuple[QLabel, QLabel, LevelGraph, SliderField]] = {}
        for channel in ("self", "peer"):
            frame = QFrame()
            frame.setObjectName("Card")
            grid = QGridLayout(frame)
            grid.setContentsMargins(16, 12, 16, 12)
            title = QLabel(t(f"audio_test.channel.{channel}"))
            title.setFont(THEME.font(15))
            state = QLabel(t("audio_test.state.pending"))
            device = muted(size=12)
            graph = LevelGraph()
            slider = SliderField(0.1, 1.0, 0.05)
            field = CHANNEL_VAD_FIELDS[channel]
            slider.committed.connect(lambda v, f=field: self.ctx.apply({f: v}))
            slider.set_value(self.ctx.value(field))
            grid.addWidget(title, 0, 0)
            grid.addWidget(state, 0, 1, Qt.AlignmentFlag.AlignRight)
            grid.addWidget(device, 1, 0, 1, 2)
            grid.addWidget(graph, 2, 0, 1, 2)
            grid.addWidget(QLabel(t("audio_test.threshold")), 3, 0)
            grid.addWidget(slider, 3, 1)
            self.column.addWidget(frame)
            self.rows[channel] = (state, device, graph, slider)
        self.actions(button(t("discord_auth.close"), "primary", self.accept))
        self.timer = QTimer(self)
        self.timer.setInterval(120)
        self.timer.timeout.connect(self._poll)
        self.ctx.submit("audio.test", {"enabled": True}, quiet=True, refresh=())
        self.timer.start()

    def _poll(self) -> None:
        self.ctx.query("app.status", done=self._show)

    def _show(self, status: Any, error: BaseException | None) -> None:
        if error is not None or not isinstance(status, dict):
            return
        channels = (status.get("audio_test") or {}).get("channels") or {}
        for channel, (state, device, graph, _slider) in self.rows.items():
            info = channels.get(channel) or {}
            name = info.get("state") or "pending"
            reason = info.get("failure_reason")
            if reason:
                state.setText(
                    t(
                        f"audio_test.error.{channel}_{reason}",
                        default=t(
                            f"audio_test.error.{reason}", default=t("audio_test.error.generic")
                        ),
                    )
                )
                state.setStyleSheet(f"color: {THEME.palette.error};")
            else:
                key = "speech" if info.get("speech_detected") else name
                key = {"ready": "listening", "off": "stopped", "stopping": "stopped"}.get(key, key)
                state.setText(t(f"audio_test.state.{key}", default=name))
                state.setStyleSheet("")
            details = info.get("device") or {}
            label = details.get("name") or details.get("label") or details.get("device_name")
            if details.get("process_name"):
                label = t("audio_test.device.process", name=details["process_name"])
            if details.get("default_fallback"):
                label = t("audio_test.device.default_fallback")
            device.setText(label or t("audio_test.device.unknown"))
            graph.push(
                float(info.get("meter_level") or 0.0),
                float(info.get("speech_probability") or 0.0),
                info.get("speech_threshold"),
            )

    def done(self, result: int) -> None:
        self.timer.stop()
        self.ctx.submit("audio.test", {"enabled": False}, quiet=True, refresh=())
        super().done(result)


def _size(size: Any) -> str:
    if not isinstance(size, (int, float)):
        return ""
    return f"{size / 1_000_000_000:.1f} GB" if size >= 1e9 else f"{size / 1_000_000:.0f} MB"


class ModelAssetsDialog(Dialog):
    def __init__(self, ctx, parent: QWidget | None = None) -> None:
        super().__init__(t("settings.model_assets"), parent, 720)
        self.ctx = ctx
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(16)
        self.grid.setVerticalSpacing(10)
        self.grid.setColumnStretch(0, 1)
        self.column.addLayout(self.grid)
        self._armed: str | None = None
        self.actions(button(t("discord_auth.close"), "primary", self.accept))
        ctx.models_changed.connect(self._render)
        self.timer = QTimer(self)
        self.timer.setInterval(700)
        self.timer.timeout.connect(ctx.refresh_models)
        self.timer.start()
        self._render()

    def _clear(self) -> None:
        while self.grid.count():
            item = self.grid.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()

    def _render(self) -> None:
        self._clear()
        assets = self.ctx.models.get("assets") or []
        row = 0
        for purpose in ("asr", "translation"):
            group = [a for a in assets if isinstance(a, dict) and a.get("purpose") == purpose]
            if not group:
                continue
            heading = QLabel(t(f"model_assets.group.{purpose}"))
            heading.setFont(THEME.font(15))
            self.grid.addWidget(heading, row, 0, 1, 3)
            row += 1
            for asset in group:
                self._asset_row(asset, row)
                row += 1

    def _asset_row(self, asset: dict, row: int) -> None:
        model_id = asset.get("model_id", "")
        status = asset.get("status") or "missing"
        info = QWidget()
        column = QVBoxLayout(info)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(2)
        column.addWidget(QLabel(asset.get("name") or model_id))
        description = t(f"model_assets.description.{_short_key(model_id)}", default="")
        column.addWidget(
            muted(
                " · ".join(p for p in (description, _size(asset.get("size_bytes"))) if p),
                wrap=False,
                size=12,
            )
        )
        failure = asset.get("failure_code")
        if failure:
            error = muted(t(f"model_assets.error.{failure}", default=failure), size=12)
            error.setStyleSheet(f"color: {THEME.palette.error};")
            column.addWidget(error)
        self.grid.addWidget(info, row, 0)
        percent = asset.get("progress_percent")
        state = t(
            f"model_assets.status.{status}",
            default=status,
            percent=int(percent) if isinstance(percent, (int, float)) else 0,
        )
        self.grid.addWidget(QLabel(state), row, 1)
        actions = QWidget()
        layout = QHBoxLayout(actions)
        layout.setContentsMargins(0, 0, 0, 0)
        if status in ("downloading", "importing"):
            layout.addWidget(
                button(
                    t("model_assets.action.cancel"),
                    "flat",
                    lambda: self.ctx.submit(
                        "models.cancel", {"model_id": model_id}, refresh=("models",)
                    ),
                )
            )
        elif status != "deleting":
            label = (
                "model_assets.action.redownload"
                if status == "installed"
                else "model_assets.action.download"
            )
            if status != "installed" or failure:
                layout.addWidget(
                    button(
                        t(label),
                        "primary",
                        lambda: self.ctx.submit(
                            "models.download", {"model_id": model_id}, refresh=("models",)
                        ),
                    )
                )
            if asset.get("importable"):
                layout.addWidget(
                    button(t("model_assets.action.import"), "", lambda: self._import(model_id))
                )
            if status in ("installed", "invalid"):
                armed = self._armed == model_id
                layout.addWidget(
                    button(
                        t(
                            "model_assets.action.delete_confirm"
                            if armed
                            else "model_assets.action.delete"
                        ),
                        "danger" if armed else "flat",
                        lambda: self._delete(model_id),
                    )
                )
        layout.addStretch(1)
        self.grid.addWidget(actions, row, 2)

    def _import(self, model_id: str) -> None:
        folder = QFileDialog.getExistingDirectory(self, t("model_assets.action.import"))
        if folder:
            self.ctx.submit(
                "models.import", {"model_id": model_id, "directory": folder}, refresh=("models",)
            )

    def _delete(self, model_id: str) -> None:
        if self._armed != model_id:
            self._armed = model_id
            self._render()
            return
        self._armed = None
        self.ctx.submit("models.delete", {"model_id": model_id}, refresh=("models",))

    def done(self, result: int) -> None:
        self.timer.stop()
        super().done(result)


def _short_key(model_id: str) -> str:
    for key in ("gigaam", "fun_asr_nano", "kanaria_ja", "cohere_nano", "cohere_gpu"):
        probe = {
            "gigaam": "gigaam",
            "fun_asr_nano": "fun-asr-nano",
            "kanaria_ja": "kanaria",
            "cohere_nano": "nano",
            "cohere_gpu": "cohere-transcribe-2.0-q6",
        }[key]
        if probe in model_id:
            return key
    return model_id


class SignInDialog(Dialog):
    TITLES = {
        "chatgpt": "settings.chatgpt_account.title",
        "openrouter": "settings.openrouter_authenticate",
        "discord": "settings.managed_key.title",
        "qq": "settings.managed_key.title",
    }
    BODIES = {
        "chatgpt": "chatgpt_auth.body",
        "openrouter": "settings.openrouter_authenticate",
        "discord": "discord_auth.body",
        "qq": "qq_auth.body",
    }
    WAITING = {
        "chatgpt": "chatgpt_auth.waiting_body",
        "openrouter": "chatgpt_auth.waiting_body",
        "discord": "discord_auth.waiting_body",
        "qq": "qq_auth.waiting_body",
    }
    SUCCESS = {
        "chatgpt": "chatgpt_auth.success",
        "openrouter": "openrouter.pkce.connected",
        "discord": "discord_auth.success",
        "qq": "qq_auth.success",
    }
    START = {
        "chatgpt": "chatgpt_auth.continue",
        "openrouter": "settings.openrouter_authenticate",
        "discord": "discord_auth.continue",
        "qq": "qq_auth.submit",
    }

    def __init__(self, ctx, provider: str, parent: QWidget | None = None) -> None:
        super().__init__(t(self.TITLES[provider]), parent)
        self.ctx, self.provider = ctx, provider
        self.url: str | None = None
        self.body = QLabel(t(self.BODIES[provider]))
        self.body.setWordWrap(True)
        self.column.addWidget(self.body)
        self.identity = self.credential = None
        if provider == "qq":
            self.identity = QLineEdit()
            self.identity.setPlaceholderText(t("qq_auth.qq_identity.label"))
            self.identity.setToolTip(t("qq_auth.qq_identity.helper"))
            self.credential = QLineEdit()
            self.credential.setEchoMode(QLineEdit.EchoMode.Password)
            self.credential.setPlaceholderText(t("qq_auth.credential.label"))
            self.credential.setToolTip(t("qq_auth.credential.helper"))
            self.column.addWidget(self.identity)
            self.column.addWidget(self.credential)
        self.start_button = button(t(self.START[provider]), "primary", self._start)
        self.reopen = button(t("settings.chatgpt_account.reopen"), "", self._open)
        self.reopen.hide()
        self.close_button = button(t("chatgpt_auth.close"), "flat", self.reject)
        self.actions(self.reopen, self.close_button, self.start_button)
        ctx.auth_event.connect(self._on_event)

    def _start(self) -> None:
        values: dict[str, Any] = {"provider": self.provider}
        if self.provider == "qq":
            identity = self.identity.text().strip()
            credential = self.credential.text().strip()
            if not identity or not credential:
                self._fail(t("qq_auth.error.invalid_input"))
                return
            values.update(qq_identity=identity, credential=credential)
            self.credential.clear()
        else:
            values["open_browser"] = True
        self.start_button.setEnabled(False)
        self.body.setText(t(self.WAITING[self.provider]))
        self.body.setStyleSheet("")
        self.ctx.submit(
            "auth.login",
            values,
            self._finished,
            quiet=True,
            refresh=("accounts", "settings", "status"),
        )

    def _on_event(self, event: dict) -> None:
        if event.get("provider") == self.provider and event.get("authorization_url"):
            self.url = event["authorization_url"]
            self.reopen.show()

    def _open(self) -> None:
        url = self.url or (self.ctx.auth.get("challenge") or {}).get("authorization_url")
        if url:
            QDesktopServices.openUrl(QUrl(url))

    def _finished(self, receipt: Any, error: BaseException | None) -> None:
        self.start_button.setEnabled(True)
        self.reopen.hide()
        if error is None and receipt.get("status") in ("applied", "noop", "degraded"):
            self.body.setText(t(self.SUCCESS[self.provider]))
            self.body.setStyleSheet(f"color: {THEME.palette.success};")
            self.start_button.hide()
            self.close_button.setText(t("discord_auth.close"))
            return
        reason = ""
        if error is None:
            reason = str(
                receipt.get("failure_kind")
                or receipt.get("reason")
                or (receipt.get("error") or {}).get("code")
                or ""
            )
        prefix = {"chatgpt": "chatgpt_auth", "discord": "discord_auth", "qq": "qq_auth"}.get(
            self.provider
        )
        text = t(f"{prefix}.error.{reason}", default="") if prefix and reason else ""
        if not text:
            text = (
                t("openrouter.pkce.failed")
                if self.provider == "openrouter"
                else t(f"{prefix}.error.retry", default=reason or t("error.unknown"))
            )
        self._fail(text)

    def _fail(self, text: str) -> None:
        self.body.setText(text)
        self.body.setStyleSheet(f"color: {THEME.palette.error};")


class ConsentDialog(Dialog):
    def __init__(self, ctx, parent: QWidget | None = None) -> None:
        super().__init__(t("dashboard.peer_label"), parent)
        terms = ctx.consent.get("terms") or t("peer_translation_eula.body")
        body = QLabel(terms)
        body.setWordWrap(True)
        self.column.addWidget(body)
        self.actions(
            button(t("peer_translation_eula.cancel"), "flat", self.reject),
            button(t("peer_translation_eula.accept"), "primary", self.accept),
        )
