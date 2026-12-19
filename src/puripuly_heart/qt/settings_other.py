from __future__ import annotations

import json
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from puripuly_heart.app.ports.settings_view import READING_SETTINGS
from puripuly_heart.config.photo_server import PHOTO_COORDINATES
from puripuly_heart.core.chatbox_format import (
    DEFAULT_CHATBOX_CUSTOM_FORMAT,
    MAX_CHATBOX_SOURCE_FORMAT_CHARS,
    format_chatbox_source,
    valid_chatbox_source_format,
)
from puripuly_heart.core.photo.coordinates import inferred_coordinates
from puripuly_heart.qt import dialogs
from puripuly_heart.qt.client import CLOSE_QUITS, CLOSE_TO_TRAY, prefs
from puripuly_heart.qt.context import AppContext
from puripuly_heart.qt.kit import (
    Page,
    Segmented,
    SpinBox,
    Stepper,
    TextField,
    button,
    fit_left,
    muted,
    quiet,
)
from puripuly_heart.qt.labels import HEADER, locale_label
from puripuly_heart.qt.settings_api import ApiPage
from puripuly_heart.ui.i18n import t

DEFAULT_CHATBOX_FORMAT = "{original} ({translation})"
HOST_API_KEYS = {
    "MME": "windows_mme",
    "Windows WASAPI": "windows_wasapi",
    "Windows WASAPI (Compatibility Mode)": "windows_wasapi_compatibility",
    "Windows DirectSound": "windows_directsound",
}
CALIBRATION_DEFAULTS = {
    "anchor": "head_locked",
    "distance": 1.1,
    "offset_x": 0.0,
    "offset_y": -0.45,
    "text_scale": 1.0,
}


def row(*widgets: QWidget, stretch: bool = True) -> QWidget:
    holder = QWidget()
    layout = QHBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(8)
    for widget in widgets:
        layout.addWidget(widget)
    if stretch:
        layout.addStretch(1)
    return holder


def on_off() -> list[tuple[Any, str]]:
    return [(True, t("settings.option.on")), (False, t("settings.option.off"))]


class PhotoPage(Page):
    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(ctx, parent)
        card = self.section(
            t("settings.photo.enabled.title"), t("settings.description.photo.enabled")
        )
        card.add(t("settings.photo.enabled.title"), fit_left(self.switch("photo.enabled")))
        card.add(t("settings.photo.model.title"), self._model_label())
        card.add(
            t("settings.photo.route.title"),
            self.choice(
                "photo.route",
                lambda: [
                    (
                        route,
                        t(f"settings.photo.route.{route}"),
                        t(f"settings.photo.route.{route}.description", default=""),
                    )
                    for route in self.ctx.choice_list("photo.route")
                ],
            ),
        )
        self.remaining = muted()
        self.remaining_row = card.add(t("settings.photo.remaining.title"), self.remaining)
        self.key_rows = {
            "gemini": card.add(t("settings.gemini_api_key"), self.secret("gemini_api_key")),
            "openai": card.add(t("settings.openai_api_key"), self.secret("openai_api_key")),
        }
        card.add(
            t("settings.photo.delete_translated.title"),
            fit_left(self.switch("photo.delete_translated")),
            t("settings.description.photo.delete_translated"),
        )
        self._build_server()
        self.finish()

    def _build_server(self) -> None:
        card = self.section(t("settings.photo.route.custom"))
        self.server_card = card
        card.add(
            t("settings.local_llm.base_url"),
            self.text("photo.base_url", "http://127.0.0.1:11434/v1"),
        )
        card.add(t("settings.local_llm.model"), self.text("photo.model"))
        card.add(t("settings.local_llm.api_key"), self.secret("photo_api_key"))
        card.add(
            t("settings.photo.coordinates.title"),
            self.choice(
                "photo.coordinates",
                lambda: [
                    (mode, t(f"settings.photo.coordinates.{mode}")) for mode in PHOTO_COORDINATES
                ],
            ),
        )
        self.test = button(t("settings.photo.test"), "", self._test)
        self.test_hint = muted()
        self.test_row = card.add("", row(self.test, self.test_hint))
        extra = TextField('{"temperature": 0}')
        extra.committed.connect(self._save_extra_body)
        card.add(t("settings.local_llm.extra_body"), extra)

        def sync() -> None:
            body = self.ctx.section("photo", "extra_body")
            if isinstance(body, dict):
                extra.set_value(json.dumps(body, ensure_ascii=False) if body else "")

        self.on_sync(sync)
        self._testing = False

    def _save_extra_body(self, text: str) -> None:
        text = text.strip() or "{}"
        try:
            parsed = json.loads(text)
        except ValueError:
            parsed = None
        if not isinstance(parsed, dict):
            self.ctx.notice.emit(t("settings.photo.invalid_body"), "error")
            return
        self.ctx.apply({"photo.extra_body_json": json.dumps(parsed, ensure_ascii=False)})

    def _test(self) -> None:
        if self._testing:
            return
        self._testing = True
        self.refresh()

        def done(receipt: Any, error: BaseException | None) -> None:
            self._testing = False
            if error is not None or (receipt or {}).get("status") not in ("applied", "completed"):
                self.ctx.notice.emit(t("settings.photo.test_failed"), "error")
            self.ctx.schedule("status")
            self.refresh()

        self.ctx.submit("photo.test_coordinates", {}, done, quiet=True)

    def _model_label(self) -> QLabel:
        label = QLabel()
        self.model_label = label
        return label

    def refresh(self) -> None:
        route = self.ctx.value("photo.route") or "managed"
        self.model_label.setText(
            t(f"settings.photo.model.{route if route in ('gemini', 'custom') else 'luna'}")
        )
        for name, widgets in self.key_rows.items():
            for widget in widgets:
                widget.setVisible(route == name)
        for widget in self.remaining_row:
            widget.setVisible(route == "managed")
        self.server_card.setVisible(route == "custom")
        photo = self.ctx.photo
        if route == "custom":
            mode = self.ctx.value("photo.coordinates") or "auto"
            inferred = inferred_coordinates(self.ctx.value("photo.model") or "")
            effective = inferred or photo.get("coordinates")
            show_test = mode == "auto" and inferred is None
            for widget in self.test_row:
                widget.setVisible(show_test)
            self.test.setEnabled(not self._testing)
            self.test.setText(
                t("settings.photo.testing" if self._testing else "settings.photo.test")
            )
            self.test_hint.setText(
                t("settings.photo.tested") + f" · {t(f'settings.photo.coordinates.{effective}')}"
                if effective
                else t("settings.photo.test_hint")
            )
        remaining, allowance = photo.get("remaining"), photo.get("allowance")
        if isinstance(remaining, int) and isinstance(allowance, int):
            text = t("settings.photo.remaining.value", remaining=remaining, allowance=allowance)
            if photo.get("promotion"):
                text += f"  ·  {t('settings.photo.remaining.promotion')}"
        else:
            text = t("settings.managed_trial_usage.remaining_placeholder")
        self.remaining.setText(text if route == "managed" else "—")


class GeneralPage(Page):
    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(ctx, parent)
        self._build_ui()
        self._build_window()
        self._build_chatbox()
        self._build_osc()
        self._build_audio()
        self._build_vad()
        self._build_behaviour()
        self._build_presets()
        self.finish()

    def _build_ui(self) -> None:
        card = self.section(t("settings.section.ui"))
        card.add(
            t("settings.description.locale"),
            self.choice(
                "locale",
                lambda: [(code, locale_label(code)) for code in self.ctx.choice_list("locale")],
            ),
        )

    def _build_window(self) -> None:
        card = self.section("Window")
        close_action = Segmented(
            [
                (CLOSE_TO_TRAY, "Minimize to tray"),
                (CLOSE_QUITS, "Quit PuriPuly"),
            ]
        )
        close_action.set_value(prefs().close_action)

        def pick(value: str) -> None:
            prefs().close_action = value

        close_action.picked.connect(pick)
        card.add(
            "Close button",
            fit_left(close_action),
            "What the window's close button does. Quit from the tray icon either way.",
        )
        card.add(
            t("settings.restore_last_state.title"),
            fit_left(self.switch("restore_last_state.enabled")),
            t("settings.description.restore_last_state.enabled"),
        )

    def _build_chatbox(self) -> None:
        card = self.section(t("settings.chatbox_include_source"))
        self.chatbox_mode = Segmented(
            [
                ("off", t("settings.chatbox_source.off")),
                ("on", t("settings.chatbox_source.on")),
                ("custom", t("settings.chatbox_source.custom")),
            ]
        )
        self.chatbox_mode.picked.connect(self._pick_chatbox_mode)
        card.add(t("settings.chatbox_source.mode"), fit_left(self.chatbox_mode))
        self.chatbox_format = TextField(DEFAULT_CHATBOX_FORMAT)
        self.chatbox_format.setMaxLength(MAX_CHATBOX_SOURCE_FORMAT_CHARS)
        self.chatbox_format.committed.connect(self._save_chatbox_format)
        self.chatbox_format.textChanged.connect(lambda _t: self._preview())
        reset = button(t("settings.chatbox_source.reset"), "flat", self._reset_chatbox_format)
        self.format_rows = card.add(
            t("settings.chatbox_source.format"),
            row(self.chatbox_format, reset, stretch=False),
            t("settings.description.chatbox.source.format"),
        )
        self.preview = muted()
        self.preview_rows = card.add(t("settings.chatbox_source.preview"), self.preview)
        card.add(
            t("settings.activation_notice.title"),
            fit_left(self.switch("chatbox.activation_notice.enabled")),
            t("settings.description.chatbox.activation_notice.enabled"),
        )
        self.on_sync(self._sync_chatbox)

    def _chatbox_state(self) -> str:
        if not self.ctx.value("chatbox.source.enabled"):
            return "off"
        fmt = self.ctx.value("chatbox.source.format") or DEFAULT_CHATBOX_FORMAT
        return "on" if fmt == DEFAULT_CHATBOX_FORMAT else "custom"

    def _sync_chatbox(self) -> None:
        self.chatbox_mode.set_value(self._chatbox_state())
        self.chatbox_format.set_value(
            self.ctx.value("chatbox.source.format") or DEFAULT_CHATBOX_FORMAT
        )
        self._show_format()

    def _show_format(self) -> None:
        custom = self.chatbox_mode.value == "custom"
        for widget in self.format_rows:
            widget.setVisible(custom)
        for widget in self.preview_rows:
            widget.setVisible(self.chatbox_mode.value != "off")
        self._preview()

    def _preview(self) -> None:
        fmt = (
            self.chatbox_format.text()
            if self.chatbox_mode.value == "custom"
            else DEFAULT_CHATBOX_FORMAT
        )
        if valid_chatbox_source_format(fmt):
            text = format_chatbox_source(
                fmt,
                t("settings.chatbox_source.sample_original"),
                t("settings.chatbox_source.sample_translation"),
                (
                    t("settings.chatbox_source.sample_previous_original"),
                    t("settings.chatbox_source.sample_previous_translation"),
                ),
            )
        else:
            text = t("settings.chatbox_source.format_invalid")
        self.preview.setText(text)

    def _pick_chatbox_mode(self, mode: str) -> None:
        if mode == "off":
            self.ctx.apply({"chatbox.source.enabled": False})
        elif mode == "on":
            self.ctx.apply(
                {"chatbox.source.enabled": True, "chatbox.source.format": DEFAULT_CHATBOX_FORMAT}
            )
        else:
            custom = (
                self.ctx.section("osc", "chatbox_custom_format") or DEFAULT_CHATBOX_CUSTOM_FORMAT
            )
            self.chatbox_format.setText(custom)
            self.ctx.apply({"chatbox.source.enabled": True, "chatbox.source.format": custom})
        self._show_format()

    def _save_chatbox_format(self, text: str) -> None:
        text = text.strip()
        if len(text) > MAX_CHATBOX_SOURCE_FORMAT_CHARS:
            self.ctx.notice.emit(t("settings.chatbox_source.format_too_long"), "error")
            return
        if not valid_chatbox_source_format(text):
            self.ctx.notice.emit(t("settings.chatbox_source.format_invalid"), "error")
            return
        self.ctx.apply({"chatbox.source.enabled": True, "chatbox.source.format": text})

    def _reset_chatbox_format(self) -> None:
        self.chatbox_format.setText(DEFAULT_CHATBOX_FORMAT)
        self.chatbox_mode.set_value("on")
        self._pick_chatbox_mode("on")

    def _build_osc(self) -> None:
        card = self.section(
            t("settings.osc.connection.title"), t("settings.description.osc.connection")
        )
        self.osc_mode = Segmented(
            [
                ("automatic", t("settings.osc.mode.automatic")),
                ("manual", t("settings.osc.mode.manual")),
                ("off", t("settings.osc.mode.off")),
            ]
        )
        self.osc_mode.picked.connect(lambda mode: self._apply_osc(mode=mode))
        card.add(t("settings.osc.mode"), fit_left(self.osc_mode))
        self.send_port = SpinBox()
        self.receive_port = SpinBox()
        for widget, key in ((self.send_port, "send_port"), (self.receive_port, "receive_port")):
            widget.setRange(1, 65535)
            widget.setKeyboardTracking(False)
            widget.valueChanged.connect(lambda value, k=key: self._apply_osc(**{k: value}))
        self.port_rows = card.add(
            t("settings.osc.ports"),
            row(
                QLabel(t("settings.osc.send_port")),
                self.send_port,
                QLabel(t("settings.osc.receive_port")),
                self.receive_port,
            ),
        )
        self.effective_ports = muted()
        self.effective_rows = card.add("", self.effective_ports)
        self.on_sync(self._sync_osc)

    def _apply_osc(self, **changes: Any) -> None:
        current = self.ctx.value("osc.connection")
        current.update(changes)
        self.ctx.apply({"osc.connection": current})

    def _sync_osc(self) -> None:
        current = self.ctx.value("osc.connection")
        self.osc_mode.set_value(current.get("mode"))
        for widget, key in ((self.send_port, "send_port"), (self.receive_port, "receive_port")):
            if isinstance(current.get(key), int) and not widget.hasFocus():
                quiet(widget, widget.setValue, current[key])
        for widget in self.port_rows:
            widget.setVisible(current.get("mode") == "manual")
        output = self.ctx.osc.get("output") or {}
        send, receive = output.get("effective_send_port"), output.get("effective_receive_port")
        self.effective_ports.setText(
            f"{t('settings.osc.send_port')} {send}  ·  {t('settings.osc.receive_port')} {receive}"
            if send
            else ""
        )
        for widget in self.effective_rows:
            widget.setVisible(bool(send) and current.get("mode") != "off")

    def _host_api_options(self) -> list[tuple[Any, str]]:
        values = self.ctx.choice_list("audio.input_host_api") or (
            self.ctx.choices.get("audio") or {}
        ).get("host_apis", [])
        options = []
        for value in values:
            value = value.get("value") if isinstance(value, dict) else value
            key = HOST_API_KEYS.get(value)
            label = t(f"settings.audio_host_api.option.{key}") if key else value
            options.append((value, label or t("settings.default_option")))
        return options

    def _microphone_options(self) -> list[tuple[Any, str]]:
        host = self.ctx.value("audio.input_host_api") or ""
        base = host.replace(" (Compatibility Mode)", "")
        options: list[tuple[Any, str]] = [("", t("settings.default_option"))]
        for mic in (self.ctx.choices.get("audio") or {}).get("microphones", []):
            if not isinstance(mic, dict):
                continue
            if base and mic.get("host_api") != base:
                continue
            name = mic.get("name") or ""
            if name and all(name != value for value, _ in options):
                options.append((name, name))
        return options

    def _target_options(self) -> list[tuple[Any, str, str]]:
        options: list[tuple[Any, str, str]] = []
        section = None
        for item in self.ctx.audio_target.get("options") or []:
            if not isinstance(item, dict) or item.get("disabled"):
                continue
            if item.get("section") and item.get("section") != section:
                section = item["section"]
                options.append((HEADER, section, ""))
            options.append(
                (
                    item.get("value"),
                    item.get("label") or item.get("value"),
                    item.get("description") or "",
                )
            )
        return options

    def _build_audio(self) -> None:
        card = self.section(t("settings.section.microphone_audio"))
        card.add(
            t("settings.audio_host_api"),
            self.choice("audio.input_host_api", self._host_api_options),
            t("settings.description.audio.input_host_api"),
        )
        card.add(
            t("settings.description.audio.input_device"),
            self.choice("audio.input_device", self._microphone_options),
        )
        card.add(
            t("settings.recordings.title"),
            fit_left(self.switch("recordings.enabled")),
            t("settings.description.recordings.enabled"),
        )
        loopback = self.section(t("settings.section.loopback_audio"))
        target = self.choice(
            "audio.target",
            self._target_options,
            lambda value: self.ctx.submit(
                "audio.target.set", {"value": value}, refresh=("settings",)
            ),
            lambda: self.ctx.audio_target.get("selected"),
        )
        loopback.add(t("settings.description.audio.output_device"), target)
        self.target_effective = muted()
        loopback.add("", self.target_effective)
        loopback.add(
            t("settings.audio_test"),
            fit_left(
                button(
                    t("settings.audio_test.action"),
                    "primary",
                    lambda: dialogs.AudioTestDialog(self.ctx, self).exec(),
                )
            ),
        )
        self.on_sync(
            lambda: self.target_effective.setText(str(self.ctx.audio_target.get("effective") or ""))
        )

    def _build_vad(self) -> None:
        card = self.section(t("settings.section.self_vad_sensitivity"))
        card.add(
            t("settings.description.self_vad.speech_threshold"),
            self.slider("self_vad.speech_threshold", 0.1, 1.0, 0.05),
        )
        peer = self.section(t("settings.section.peer_vad_sensitivity"))
        peer.add(
            t("settings.description.peer_vad.speech_threshold"),
            self.slider("peer_vad.speech_threshold", 0.1, 1.0, 0.05),
        )
        peer.add(
            t("settings.presentation.peer_vad.hangover_ms"),
            self.integer("peer_vad.hangover_ms", 100, 3000, " ms"),
            t("settings.description.peer_vad.hangover_ms"),
        )
        peer.add(
            t("settings.presentation.peer_vad.pre_roll_ms"),
            self.integer("peer_vad.pre_roll_ms", 0, 2000, " ms"),
            t("settings.description.peer_vad.pre_roll_ms"),
        )

    def _build_behaviour(self) -> None:
        card = self.section(t("settings.translation_context.title"))
        card.add(
            t("settings.translation_context.title"),
            self.choice(
                "translation.context_level",
                lambda: [
                    (
                        level,
                        t(f"settings.translation_context.{level}"),
                        t(f"settings.translation_context.{level}_desc"),
                    )
                    for level in self.ctx.choice_list("translation.context_level")
                ],
            ),
        )
        self.context_hint = muted()
        card.add("", self.context_hint)
        self.on_sync(
            lambda: self.context_hint.setText(
                t(
                    f"settings.translation_context.{self.ctx.value('translation.context_level') or 'normal'}_desc"
                )
            )
        )
        card.add(
            t("settings.clipboard_auto_translate"),
            fit_left(self.switch("clipboard.enabled")),
            t("settings.description.clipboard.enabled"),
        )
        card.add(
            t("settings.vrc_mic_intercept"),
            fit_left(self.switch("vrc_mic_intercept.enabled")),
            t("settings.description.vrc_mic_intercept.enabled"),
        )
        card.add(
            t("settings.telemetry.title"),
            fit_left(self.switch("telemetry.enabled")),
            t("settings.description.telemetry.enabled"),
        )

    def _build_presets(self) -> None:
        card = self.section("Presets", "Save the current setup to a slot and switch between them.")
        self.preset_rows: list[tuple[QLabel, QWidget]] = []
        for slot in (1, 2, 3):
            name = QLabel()
            apply = button("Apply", "primary", lambda s=slot: self._apply_preset(s))
            save = button(
                "Save current",
                "",
                lambda s=slot: self.ctx.submit("presets.save", {"slot": s}, refresh=("settings",)),
            )
            rename = button("Rename", "flat", lambda s=slot: self._rename_preset(s))
            card.add(f"Slot {slot}", row(name, apply, save, rename))
            self.preset_rows.append((name, apply))
        self.on_sync(self._sync_presets)

    def _slot(self, slot: int) -> dict:
        for item in self.ctx.presets.get("slots") or []:
            if item.get("slot") == slot:
                return item
        return {}

    def _sync_presets(self) -> None:
        for index, (name, apply) in enumerate(self.preset_rows, start=1):
            info = self._slot(index)
            empty = info.get("state", "empty") == "empty"
            name.setText(info.get("alias") or ("Empty" if empty else f"Preset {index}"))
            name.setMinimumWidth(120)
            apply.setEnabled(not empty)

    def _apply_preset(self, slot: int) -> None:
        info = self._slot(slot)
        self.ctx.submit(
            "presets.apply",
            {"selector": slot, "slot_revision": info.get("slot_revision", 0)},
            refresh=("settings", "status"),
        )

    def _rename_preset(self, slot: int) -> None:
        alias, ok = QInputDialog.getText(
            self, "Rename preset", "Name", text=self._slot(slot).get("alias", "")
        )
        if ok and alias.strip():
            self.ctx.submit(
                "presets.rename", {"slot": slot, "alias": alias.strip()}, refresh=("settings",)
            )


class OverlayPage(Page):
    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(ctx, parent)
        self._calibrating = False
        self._build_failure()
        self._build_location()
        self._build_vr()
        self._build_desktop()
        self._build_readings()
        self.finish()

    def overlay_settings(self) -> dict:
        return self.ctx.overlay.get("settings") or {}

    def location(self) -> str:
        target = self.ctx.value("overlay.target") or "steamvr"
        if target == "steamvr" and self.ctx.value("overlay.vr_compatibility_mode"):
            return "steamvr-compat"
        return target

    def _build_failure(self) -> None:
        self.failure = self.section()
        self.failure_text = QLabel()
        self.failure_text.setWordWrap(True)
        self.failure.add_full(self.failure_text)
        self.failure.add_full(
            fit_left(
                button(
                    t("settings.overlay.desktop.recovery.action.retry"),
                    "primary",
                    lambda: self.ctx.submit("overlay.set", {"enabled": True}),
                )
            )
        )

    def _build_location(self) -> None:
        card = self.section(
            t("settings.overlay.caption_location"), t("settings.description.overlay.target")
        )
        self.location_picker = Segmented(
            [
                ("steamvr", t("settings.overlay.target.steamvr")),
                ("steamvr-compat", t("settings.overlay.target.steamvr_compatibility")),
                ("desktop", t("settings.overlay.target.desktop")),
            ]
        )
        self.location_picker.picked.connect(self._pick_location)
        card.add(t("settings.overlay.caption_location"), fit_left(self.location_picker))
        card.add(
            t("settings.overlay.show_translation"),
            fit_left(self.switch("overlay.translation.enabled")),
        )
        card.add(
            t("settings.overlay.show_peer_original"),
            fit_left(self.switch("overlay.peer_original.enabled")),
        )
        self.on_sync(lambda: self.location_picker.set_value(self.location()))

    def _pick_location(self, value: str) -> None:
        if value == "desktop":
            self.ctx.apply({"overlay.target": "desktop"})
        else:
            self.ctx.apply(
                {
                    "overlay.target": "steamvr",
                    "overlay.vr_compatibility_mode": value == "steamvr-compat",
                }
            )

    def _build_vr(self) -> None:
        card = self.section(t("settings.overlay.target.steamvr"))
        self.vr_card = card
        self.anchor = Segmented(
            [
                ("head_locked", t("settings.overlay.calibration.anchor.head_locked")),
                ("spatial_locked", t("settings.overlay.calibration.anchor.spatial_locked")),
            ]
        )
        self.anchor.picked.connect(lambda v: self._calibrate("anchor", v))
        card.add(t("settings.overlay.calibration.anchor"), fit_left(self.anchor))
        self.steppers: dict[str, Stepper] = {}
        for field, label in (
            ("distance", t("settings.overlay.calibration.distance")),
            ("offset_x", t("settings.overlay.calibration.offset_x")),
            ("offset_y", t("settings.overlay.calibration.offset_y")),
        ):
            stepper = Stepper()
            stepper.stepped.connect(lambda direction, f=field: self._step(f, direction))
            self.steppers[field] = stepper
            card.add(label, stepper)
        self.text_scale = Segmented(
            [
                (1.2, t("settings.overlay.calibration.text_scale.large")),
                (1.0, t("settings.overlay.calibration.text_scale.normal")),
                (0.8, t("settings.overlay.calibration.text_scale.small")),
            ]
        )
        self.text_scale.picked.connect(lambda v: self._calibrate("text_scale", v))
        card.add(t("settings.overlay.calibration.text_scale"), fit_left(self.text_scale))
        self.calibration_actions = row(
            button("Save position", "primary", lambda: self._finish_calibration("apply")),
            button("Discard", "flat", lambda: self._finish_calibration("cancel")),
        )
        card.add_full(self.calibration_actions)
        card.add(
            t("settings.overlay.position_reset.vr.title"),
            fit_left(button(t("settings.overlay.position_reset.action.vr"), "", self._reset_vr)),
        )
        self.on_sync(self._sync_vr)

    def calibration(self) -> dict:
        return dict(self.overlay_settings().get("calibration") or CALIBRATION_DEFAULTS)

    def _sync_vr(self) -> None:
        calibration = self.calibration()
        self.anchor.set_value(calibration.get("anchor"))
        for field, stepper in self.steppers.items():
            value = calibration.get(field)
            stepper.label.setText(f"{value:.2f}" if isinstance(value, (int, float)) else "—")
        self.text_scale.set_value(round(float(calibration.get("text_scale") or 1.0), 1))
        draft = bool((self.ctx.overlay.get("output") or {}).get("calibration_draft_active"))
        self._calibrating = draft or self._calibrating
        self.calibration_actions.setVisible(self._calibrating)

    def _calibrate(self, field: str, value: Any, then=None) -> None:
        def change(_r: Any = None, _e: BaseException | None = None) -> None:
            self.ctx.submit(
                "overlay.calibrate",
                {"action": "change", "field": field, "value": value},
                then,
                refresh=("status",),
            )

        if self._calibrating:
            change()
        else:
            self._calibrating = True
            self.calibration_actions.setVisible(True)
            self.ctx.submit(
                "overlay.calibrate", {"action": "begin"}, change, quiet=True, refresh=()
            )

    def _step(self, field: str, direction: int) -> None:
        value = float(self.calibration().get(field) or 0.0) + 0.05 * direction
        if field == "distance":
            value = min(2.0, max(0.5, value))
        self._calibrate(field, round(value, 2))

    def _finish_calibration(self, action: str) -> None:
        self._calibrating = False
        self.calibration_actions.setVisible(False)
        self.ctx.submit("overlay.calibrate", {"action": action}, refresh=("status",))

    def _reset_vr(self) -> None:
        fields = list(CALIBRATION_DEFAULTS.items())

        def next_field(_r: Any = None, _e: BaseException | None = None) -> None:
            if not fields:
                return
            field, value = fields.pop(0)
            self._calibrate(field, value, next_field)

        next_field()

    def _build_desktop(self) -> None:
        card = self.section(t("settings.overlay.target.desktop"))
        self.desktop_card = card
        card.add(
            t("settings.overlay.desktop.size.title"),
            self.choice(
                "overlay.desktop_size",
                lambda: [
                    (size, t(f"settings.overlay.desktop.size.option.{size}"))
                    for size in (self.ctx.choices.get("overlay") or {}).get("desktop_sizes", [])
                ],
                lambda value: self.ctx.submit(
                    "overlay.size", {"preset": value}, refresh=("settings", "status")
                ),
            ),
        )
        self.lock = Segmented(
            [
                (False, t("settings.overlay.desktop.lock.value.move")),
                (True, t("settings.overlay.desktop.lock.value.locked")),
            ]
        )
        self.lock.picked.connect(lambda v: self.ctx.submit("overlay.lock", {"locked": v}))
        card.add(t("settings.overlay.desktop.lock.title"), fit_left(self.lock))
        self.alpha = Stepper()
        self.alpha.stepped.connect(self._step_alpha)
        card.add(
            t("settings.overlay.desktop.background_alpha.title"),
            self.alpha,
            t("settings.description.overlay.background_alpha"),
        )
        card.add(
            t("settings.overlay.desktop.swap_caption_languages.title"),
            fit_left(self.switch("overlay.swap_caption_languages")),
        )
        card.add(
            t("settings.overlay.position_reset.desktop.title"),
            fit_left(
                button(
                    t("settings.overlay.position_reset.action.desktop"),
                    "",
                    lambda: self.ctx.submit("overlay.position.reset", {}),
                )
            ),
        )

        def sync() -> None:
            self.lock.set_value(bool(self.ctx.overlay.get("locked")))
            alpha = self.ctx.value("overlay.background_alpha")
            self.alpha.label.setText(
                f"{round(alpha * 100)}%" if isinstance(alpha, (int, float)) else "—"
            )

        self.on_sync(sync)

    def _build_readings(self) -> None:
        card = self.section(t("settings.readings"))
        for setting in READING_SETTINGS:
            card.add(
                t(f"settings.readings.{setting}"),
                fit_left(self.switch(f"readings.{setting}")),
            )

    def _step_alpha(self, direction: int) -> None:
        alpha = self.ctx.value("overlay.background_alpha")
        alpha = 0.6 if not isinstance(alpha, (int, float)) else alpha
        self.ctx.apply(
            {"overlay.background_alpha": round(min(1.0, max(0.0, alpha + 0.1 * direction)), 2)}
        )

    def refresh(self) -> None:
        desktop = self.location() == "desktop"
        self.vr_card.setVisible(not desktop)
        self.desktop_card.setVisible(desktop)
        output = self.ctx.overlay.get("output") or {}
        reason = output.get("failure_reason")
        failed = output.get("lifecycle") == "failed" or bool(reason)
        self.failure.setVisible(failed)
        if failed:
            detail = t(f"settings.overlay.failure.{reason}", default="") if reason else ""
            self.failure_text.setText(
                t(
                    "settings.overlay.status.failed_with_reason",
                    status=t("settings.overlay.status.failed"),
                    reason=detail or t("settings.overlay.failure.unknown"),
                )
            )


class SettingsPage(QWidget):
    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 8, 0, 0)
        column.setSpacing(0)
        self.tabs = Segmented(
            [
                (0, t("settings.subtab.api")),
                (1, t("settings.subtab.photo")),
                (2, t("settings.subtab.general")),
                (3, t("settings.subtab.overlay")),
            ]
        )
        bar = QWidget()
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(16, 0, 16, 10)
        layout.addWidget(self.tabs, 0, Qt.AlignmentFlag.AlignLeft)
        column.addWidget(bar)
        self.stack = QStackedWidget()
        for page in (ApiPage(ctx), PhotoPage(ctx), GeneralPage(ctx), OverlayPage(ctx)):
            page.body.setContentsMargins(16, 4, 12, 17)
            self.stack.addWidget(page)
        column.addWidget(self.stack, 1)
        self.tabs.picked.connect(self.stack.setCurrentIndex)
        self.tabs.set_value(0)
