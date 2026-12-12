from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QMenu, QVBoxLayout, QWidget

from puripuly_heart.config.runtime_resolution import stt_supports_auto_language_detection
from puripuly_heart.qt import dialogs
from puripuly_heart.qt.context import AppContext
from puripuly_heart.qt.kit import button
from puripuly_heart.qt.theme import THEME
from puripuly_heart.qt.widgets import (
    Card,
    DisplayCard,
    GlyphLabel,
    IconButton,
    LanguageSlot,
    PowerTile,
)
from puripuly_heart.ui.i18n import language_name, t

STARTING_STATES = frozenset({"starting", "connecting", "opening", "warming", "preparing"})
STT_KEYS = {
    "deepgram": ("deepgram_api_key",),
    "soniox": ("soniox_api_key",),
    "gemini_transcribe": ("gemini_api_key",),
    "elevenlabs_scribe": ("elevenlabs_scribe_api_key",),
    "qwen_audio": ("alibaba_api_key_beijing", "alibaba_api_key_singapore"),
}
FREE_TIER_KEYS = {
    "deepgram": "deepgram_api_key",
    "gemini_transcribe": "gemini_api_key",
    "elevenlabs_scribe": "elevenlabs_scribe_api_key",
}
BYOK_KEYS = {
    "deepseek_v4_flash_41": ("deepseek_api_key",),
    "gpt_6_luna": ("openai_api_key",),
    "qwen38_flash": ("alibaba_api_key_beijing", "alibaba_api_key_singapore"),
}
GEMMA_NOTICES = {
    "checking": "dashboard.managed_gemma_notice.checking",
    "downloading": "dashboard.managed_gemma_notice.downloading",
    "preparing": "dashboard.managed_gemma_notice.preparing",
    "loading": "dashboard.managed_gemma_notice.preparing",
    "failed": "dashboard.managed_gemma_notice.failed",
    "cancelled": "dashboard.managed_gemma_notice.cancelled",
}
AUTO = "\x00auto"
NONE = ""


class Notice(Card):
    def __init__(self) -> None:
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 10, 12, 10)
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setFont(THEME.font(14))
        layout.addWidget(self.text, 1)
        self.buttons = QHBoxLayout()
        layout.addLayout(self.buttons)
        self.hide()

    def show_notices(self, notices: list[tuple[str, list[tuple[str, Callable[[], Any]]]]]) -> None:
        while self.buttons.count():
            item = self.buttons.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        if not notices:
            self.hide()
            return
        self.text.setText("\n".join(text for text, _ in notices))
        for _, actions in notices:
            for label, action in actions:
                self.buttons.addWidget(button(label, "", action))
        self.show()


class LanguageCard(Card):
    def __init__(self, ctx: AppContext) -> None:
        super().__init__()
        self.ctx = ctx
        self.slots: dict[str, LanguageSlot] = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 16, 20, 16)
        layout.setSpacing(12)
        for icon, sources, targets, swap in (
            ("mic", ("source", "secondary_source"), ("target", "secondary_target"), "self"),
            ("listen", ("peer_source",), ("peer_target",), "peer"),
        ):
            row = QHBoxLayout()
            row.setSpacing(6)
            row.addWidget(GlyphLabel(icon, 30, "display_source"))
            row.addLayout(self._column(sources), 1)
            row.addWidget(GlyphLabel("arrow", 32, "secondary"))
            row.addLayout(self._column(targets), 1)
            swapper = IconButton("swap", size=34, icon_size=22)
            swapper.setToolTip("Swap")
            swapper.clicked.connect(lambda _=False, k=swap: self.swap(k))
            row.addWidget(swapper)
            layout.addLayout(row, 1)

    def _column(self, keys: tuple[str, ...]) -> QVBoxLayout:
        column = QVBoxLayout()
        column.setSpacing(0)
        for index, key in enumerate(keys):
            slot = LanguageSlot()
            if index:
                slot.setMinimumHeight(28)
                slot.max_size = 22
                slot.placeholder = "+"
            slot.clicked.connect(lambda _=False, k=key: self._pick(k))
            self.slots[key] = slot
            column.addWidget(slot, 2 if index == 0 else 1)
        return column

    def languages(self) -> dict:
        return self.ctx.section("languages") or {}

    def code(self, key: str) -> str:
        return self.languages().get(f"{key}_language") or ""

    def sync(self) -> None:
        auto = self.languages().get("peer_source_mode") == "auto"
        for key, slot in self.slots.items():
            slot.set_code(self.code(key))
        if auto:
            slot = self.slots["peer_source"]
            slot.code = ""
            slot.placeholder = t("dashboard.peer_source.automatic")
            slot.update()
        else:
            self.slots["peer_source"].placeholder = "—"
        secondary = self.slots["secondary_source"]
        secondary.setVisible(bool(self.code("source")))

    def _codes(self, key: str) -> list[str]:
        languages = self.ctx.choices.get("choices", {}).get("languages") or {}
        if key == "secondary_source":
            return list(languages.get("secondary_source_codes") or [])
        return list(languages.get("codes") or [])

    def _pick(self, key: str) -> None:
        slot = self.slots[key]
        menu = QMenu(self)
        current = None

        def add(label: str, value: str, checked: bool) -> None:
            nonlocal current
            action = menu.addAction(label)
            action.setData(value)
            action.setCheckable(True)
            action.setChecked(checked)
            if checked:
                current = action

        auto = self.languages().get("peer_source_mode") == "auto"
        if key.startswith("secondary"):
            add(t("dashboard.language.secondary_target.none"), NONE, not slot.code)
        if key == "peer_source" and stt_supports_auto_language_detection(
            self.ctx.value("peer_stt.provider") or ""
        ):
            add(t("dashboard.peer_source.automatic"), AUTO, auto)
        recent_key = "recent_source_languages" if "source" in key else "recent_target_languages"
        recent = [c for c in self.languages().get(recent_key) or [] if c in self._codes(key)]
        if recent:
            menu.addSection(t("language_modal.recent"))
            for code in recent:
                add(
                    language_name(code),
                    code,
                    code == slot.code and not (key == "peer_source" and auto),
                )
            menu.addSection(t("language_modal.all_languages"))
        for code in self._codes(key):
            if code in recent:
                continue
            add(
                language_name(code), code, code == slot.code and not (key == "peer_source" and auto)
            )
        chosen = menu.exec(slot.mapToGlobal(slot.rect().center()), current)
        if chosen is None:
            return
        value = chosen.data()
        if value == AUTO:
            self.ctx.apply({"languages": {"peer_source_mode": "auto"}})
        elif key == "peer_source":
            self.ctx.apply({"languages": {"peer_source": value, "peer_source_mode": "manual"}})
        else:
            self.ctx.apply({"languages": {key: value}})

    def swap(self, row: str) -> None:
        if row == "self":
            source, target = self.code("source"), self.code("target")
            if source and target:
                self.ctx.apply({"languages": {"source": target, "target": source}})
        else:
            if self.languages().get("peer_source_mode") == "auto":
                return
            source, target = self.code("peer_source"), self.code("peer_target")
            if source and target:
                self.ctx.apply({"languages": {"peer_source": target, "peer_target": source}})


class HomePage(QWidget):
    open_settings = Signal()

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("Page")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 15, 16, 17)
        outer.setSpacing(12)
        self.notice = Notice()
        outer.addWidget(self.notice)
        grid = QGridLayout()
        grid.setSpacing(12)
        outer.addLayout(grid, 1)
        self.tiles = {
            "self": PowerTile(t("dashboard.stt_label"), "mic"),
            "peer": PowerTile(t("dashboard.peer_label"), "listen"),
            "translation": PowerTile(t("dashboard.trans_label"), "translate"),
            "overlay": PowerTile(t("dashboard.overlay_label"), "captions"),
        }
        for (row, column), key in zip(((0, 0), (0, 1), (1, 0), (1, 1)), self.tiles, strict=True):
            tile = self.tiles[key]
            tile.setMinimumWidth(200)
            tile.clicked.connect(lambda _=False, k=key: self._toggle(k))
            grid.addWidget(tile, row, column)
        self.display = DisplayCard()
        self.display.input.setPlaceholderText(t("display.input_hint"))
        self.display.submitted.connect(self.submit_text)
        self._typing = False
        self.display.input.textChanged.connect(self._typing_changed)
        self.languages = LanguageCard(ctx)
        grid.addWidget(self.display, 0, 2)
        grid.addWidget(self.languages, 1, 2)
        grid.setColumnStretch(0, 239)
        grid.setColumnStretch(1, 239)
        grid.setColumnStretch(2, 600)
        self._latest: str | None = None
        self._warnings: dict[str, str] = {}
        self.display.show_message(ctx.connection_text)
        ctx.connection_changed.connect(self._on_connection)
        ctx.settings_changed.connect(self.languages.sync)
        ctx.choices_changed.connect(self.languages.sync)
        for signal in (
            ctx.status_changed,
            ctx.settings_changed,
            ctx.accounts_changed,
            ctx.models_changed,
        ):
            signal.connect(self.refresh)

    def focusNextPrevChild(self, _next: bool) -> bool:
        self.languages.swap("self")
        return True

    def _typing_changed(self, text: str) -> None:
        typing = bool(text.strip())
        if typing != self._typing and self.ctx.connected:
            self._typing = typing
            self.ctx.submit("text.activity", {"has_text": typing}, quiet=True, refresh=())

    def submit_text(self, text: str) -> None:
        self._typing = False
        self.ctx.submit("text.submit", {"text": text}, quiet=True)

    def _on_connection(self) -> None:
        if not self.ctx.connected:
            for tile in self.tiles.values():
                tile.set_state(PowerTile.OFF)
        if self._latest is None or not self.ctx.connected:
            self.display.show_message(
                t("dashboard.ready") if self.ctx.connected else self.ctx.connection_text
            )

    def show_turn(self, utterance_id: str, source: str, translation: str | None) -> None:
        self._latest = utterance_id
        self.display.show_message(translation or source, source if translation else "")

    def _toggle(self, key: str) -> None:
        tile = self.tiles[key]
        enabled = tile.state in (PowerTile.OFF, PowerTile.WARNING)
        if key in self._warnings and tile.state == PowerTile.WARNING:
            self.ctx.notice.emit(self._warnings[key], "error")
            self.open_settings.emit()
            return
        tile.set_state(PowerTile.STARTING if enabled else PowerTile.OFF)
        if key in ("self", "peer"):
            self._capture(key, enabled, accept_terms=False)
        elif key == "translation":
            self.ctx.submit("translation.set", {"enabled": enabled}, self._translation_done)
        else:
            self.ctx.submit("overlay.set", {"enabled": enabled})

    def _translation_done(self, receipt: Any, error: BaseException | None) -> None:
        if error is None and receipt.get("status") == "action_required":
            kind = receipt.get("action")
            if kind in ("chatgpt", "discord", "qq", "openrouter"):
                dialogs.SignInDialog(self.ctx, kind, self).exec()

    def _capture(self, channel: str, enabled: bool, *, accept_terms: bool) -> None:
        values: dict[str, Any] = {"channel": channel, "enabled": enabled}
        if accept_terms:
            values["accept_terms"] = True

        def done(receipt: Any, error: BaseException | None) -> None:
            if error is not None or receipt.get("status") != "action_required":
                return
            if receipt.get("action") == "accept_peer_translation_terms":
                if dialogs.ConsentDialog(self.ctx, self).exec():
                    self._capture(channel, enabled, accept_terms=True)
            elif receipt.get("action") in (
                "select_available_capture_target",
                "select_available_audio_devices",
            ):
                self.ctx.notice.emit(receipt_text(receipt), "error")
                self.open_settings.emit()

        self.ctx.submit("capture.set", values, done)

    def _missing(self, names: tuple[str, ...]) -> bool:
        presence = self.ctx.secrets.get("effective_presence") or {}
        return bool(presence) and not any(presence.get(name) for name in names)

    def _compute_warnings(self) -> dict[str, str]:
        warnings: dict[str, str] = {}
        for channel, field in (("self", "stt.provider"), ("peer", "peer_stt.provider")):
            provider = self.ctx.value(field) or ""
            if provider == "rolling_free":
                members = self.ctx.value("stt.cloud_free_tier_providers") or []
                names = tuple(FREE_TIER_KEYS[m] for m in members if m in FREE_TIER_KEYS)
                if names and self._missing(names):
                    warnings[channel] = t("dashboard.warn_stt_key")
            elif provider in STT_KEYS and self._missing(STT_KEYS[provider]):
                warnings[channel] = t("dashboard.warn_stt_key")
        model = self.ctx.value("translation.model") or ""
        connection = self.ctx.value("translation.connection") or ""
        needed: tuple[str, ...] = ()
        if connection in ("openrouter", "openrouter_korea"):
            needed = ("openrouter_api_key",)
        elif connection == "official_byok":
            needed = BYOK_KEYS.get(model, ())
        if needed and self._missing(needed):
            warnings["translation"] = t("dashboard.warn_llm_key")
        return warnings

    def refresh(self) -> None:
        if not self.ctx.connected:
            return
        self._warnings = self._compute_warnings()
        status = self.ctx.status
        channels = status.get("channels") or {}
        for key in ("self", "peer"):
            channel = channels.get(key) or {}
            capture = channel.get("capture") or {}
            state = str(capture.get("state") or channel.get("provider_status") or "off")
            desired = bool(channel.get("desired_active"))
            effective = bool(channel.get("effective_active"))
            failed = state in ("failed", "error") or bool(channel.get("failure_reason"))
            if key in self._warnings and not effective:
                tile, detail = PowerTile.WARNING, self._warnings[key]
            elif desired and not effective:
                tile = PowerTile.WARNING if failed else PowerTile.STARTING
                detail = channel.get("failure_reason") or ""
            else:
                tile, detail = (PowerTile.ON if desired else PowerTile.OFF), ""
            self.tiles[key].set_state(tile, detail)
        enabled = bool(status.get("translation_enabled"))
        ready = bool(status.get("translation_runtime_ready"))
        if "translation" in self._warnings and not enabled:
            self.tiles["translation"].set_state(PowerTile.WARNING, self._warnings["translation"])
        elif enabled and not ready:
            self.tiles["translation"].set_state(PowerTile.STARTING)
        else:
            self.tiles["translation"].set_state(PowerTile.ON if enabled else PowerTile.OFF)
        output = self.ctx.overlay.get("output") or {}
        overlay_on = bool(output.get("desired_enabled"))
        lifecycle = str(output.get("lifecycle") or ("on" if overlay_on else "off"))
        if overlay_on and lifecycle == "failed":
            self.tiles["overlay"].set_state(PowerTile.WARNING)
        elif overlay_on and lifecycle in STARTING_STATES:
            self.tiles["overlay"].set_state(PowerTile.STARTING)
        else:
            self.tiles["overlay"].set_state(PowerTile.ON if overlay_on else PowerTile.OFF)
        self.notice.show_notices(self._notices(channels, output))

    def _notices(self, channels: dict, overlay: dict) -> list:
        notices: list = []
        ctx = self.ctx
        gpu_state = (ctx.gpu.get("state") or {}).get("ui_state")
        if gpu_state:
            text = t(f"dashboard.gpu_notice.{gpu_state}", default="", percent=0)
            if text:
                actions = []
                if gpu_state in ("discovery_failed", "unsupported", "unavailable_device"):
                    actions.append(
                        (
                            t("dashboard.gpu_action.rediscover"),
                            lambda: ctx.submit("gpu.discover", {}),
                        )
                    )
                elif gpu_state in ("not_installed", "invalid", "install_failed"):
                    actions.append(
                        (
                            t("model_assets.action.download"),
                            lambda: ctx.submit("models.install", {"backend": "gpu"}),
                        )
                    )
                elif gpu_state == "activation_failed":
                    actions.append(
                        (
                            t("dashboard.gpu_action.restart"),
                            lambda: ctx.submit("models.retry", {"backend": "gpu"}),
                        )
                    )
                notices.append((text, actions))
        gemma = ctx.models.get("gemma") or {}
        gemma_state = gemma.get("state")
        if gemma_state in GEMMA_NOTICES:
            percent = gemma.get("progress_percent")
            text = t(GEMMA_NOTICES[gemma_state], percent=int(percent or 0))
            actions = []
            if gemma_state in ("checking", "downloading", "preparing"):
                actions.append(
                    (t("model_assets.action.cancel"), lambda: ctx.submit("gemma.cancel", {}))
                )
            elif gemma_state in ("failed", "cancelled"):
                actions.append((t("qq_auth.retry"), lambda: ctx.submit("gemma.prepare", {})))
            notices.append((text, actions))
        for key in ("self", "peer"):
            channel = channels.get(key) or {}
            provider = channel.get("provider") or {}
            if (channel.get("runtime_provider") or "").startswith("local_") and provider.get(
                "phase"
            ) in ("loading", "starting", "preparing"):
                notices.append((t(f"dashboard.local_stt_notice_{key}_loading"), []))
        peer_capture = (channels.get("peer") or {}).get("capture") or {}
        if peer_capture.get("retry_available"):
            reason = peer_capture.get("target_reason") or peer_capture.get("failure_reason") or ""
            text = t(
                f"settings.peer_translation.warning.process_unavailable_{reason}",
                default=t("audio_test.error.target_unavailable"),
            )
            notices.append((text, [(t("qq_auth.retry"), lambda: ctx.submit("audio.retry", {}))]))
        osc = ctx.osc.get("output") or {}
        if osc.get("effective_mode") != "off" and (
            osc.get("discovery_observation") == "unavailable"
            or (osc.get("local_listener") or {}).get("status") == "unavailable"
        ):
            notices.append(
                (
                    t("dashboard.vrchat_osc_disabled"),
                    [(t("qq_auth.retry"), lambda: ctx.submit("osc.discovery.retry", {}))],
                )
            )
        if overlay.get("fallback_active"):
            notices.append((t("dashboard.overlay_session_fallback_desktop"), []))
        elif overlay.get("failure_reason") and overlay.get("desired_enabled"):
            reason = overlay["failure_reason"]
            notices.append(
                (
                    t(
                        f"settings.overlay.failure.{reason}",
                        default=t("settings.overlay.failure.unknown"),
                    ),
                    [
                        (
                            t("settings.overlay.desktop.recovery.action.retry"),
                            lambda: ctx.submit("overlay.set", {"enabled": True}),
                        )
                    ],
                )
            )
        return notices


def receipt_text(receipt: dict) -> str:
    action = receipt.get("action") or ""
    if action == "select_available_capture_target":
        return t("audio_test.error.target_unavailable")
    if action == "select_available_audio_devices":
        return t("audio_test.error.input_route_unavailable")
    return action.replace("_", " ")
