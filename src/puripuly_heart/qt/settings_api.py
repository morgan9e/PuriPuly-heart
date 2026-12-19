from __future__ import annotations

import json
from typing import Any

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPlainTextEdit, QProgressBar, QWidget

from puripuly_heart.qt import dialogs
from puripuly_heart.qt.context import AppContext
from puripuly_heart.qt.kit import (
    CheckList,
    Page,
    TagEditor,
    TextField,
    button,
    fit_left,
    muted,
    quiet,
)
from puripuly_heart.qt.labels import (
    CUSTOM_STT,
    CUSTOM_VOCABULARY_PROVIDERS,
    DIARIZATION_PROVIDERS,
    LIVE_TRANSLATE,
    LOCAL_GPU_STT,
    PEER_HINT_PROVIDERS,
    PEER_SKIP_PROVIDERS,
    connection_label,
    language_label,
    model_options,
    stt_label,
    stt_options,
)
from puripuly_heart.ui.i18n import t

GUIDE_URL = "https://github.com/kapitalismho/PuriPuly-heart/blob/main/README.md"
CHATGPT_USAGE_URL = "https://chatgpt.com/settings/usage"
MAX_VOCABULARY = 100
SECRETS = (
    ("deepgram_api_key", "settings.deepgram_api_key"),
    ("elevenlabs_scribe_api_key", "settings.elevenlabs_scribe_api_key"),
    ("gemini_api_key", "settings.gemini_api_key"),
    ("soniox_api_key", "settings.soniox_api_key"),
    ("deepseek_api_key", "settings.deepseek_api_key"),
    ("openai_api_key", "settings.openai_api_key"),
    ("alibaba_api_key_beijing", "settings.alibaba_api_key_beijing"),
    ("alibaba_api_key_singapore", "settings.alibaba_api_key_singapore"),
    ("openrouter_api_key", "settings.openrouter_api_key"),
)


class ApiPage(Page):
    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(ctx, parent)
        self.rows: dict[str, list[QWidget]] = {}
        self.cards: dict[str, QWidget] = {}
        self._show_all_keys = False
        self._build_recognition()
        self._build_translation()
        self._build_gpu()
        self._build_local_llm()
        self._build_custom_stt()
        self._build_chatgpt()
        self._build_managed()
        self._build_vocabulary()
        self._build_peer_hints()
        self._build_peer_skips()
        self._build_keys()
        self._build_prompt()
        self.finish()

    def stt(self) -> str:
        return self.ctx.value("stt.provider") or ""

    def peer_stt(self) -> str:
        return self.ctx.value("peer_stt.provider") or ""

    def model(self) -> str:
        return self.ctx.value("translation.model") or ""

    def connection(self) -> str:
        return self.ctx.value("translation.connection") or ""

    def live(self, peer: bool = False) -> bool:
        field = "translation.peer_voice_route" if peer else "translation.self_voice_route"
        return self.ctx.value(field) == LIVE_TRANSLATE

    def _set_route(self, route: str, then=None) -> None:
        if self.live() == self.live(peer=True) == (route == LIVE_TRANSLATE):
            if then is not None:
                then()
            return
        self.ctx.apply(
            {"translation.self_voice_route": route, "translation.peer_voice_route": route},
            (lambda _r, e: e is None and then()) if then is not None else None,
        )

    def _pick_stt(self, channel: str, value: Any) -> None:
        if value == LIVE_TRANSLATE:
            self._set_route(LIVE_TRANSLATE)
            return
        self._set_route(
            "asr_llm",
            lambda: self.ctx.submit(
                "provider.apply", {"channel": channel, "provider": value}, refresh=("settings",)
            ),
        )

    def _build_recognition(self) -> None:
        card = self.section(t("settings.section.stt"))
        self_stt = self.choice(
            "stt.provider",
            lambda: stt_options(self.ctx.choice_list("stt.provider")),
            lambda v: self._pick_stt("self", v),
            lambda: LIVE_TRANSLATE if self.live() else self.stt(),
        )
        peer_stt = self.choice(
            "peer_stt.provider",
            lambda: stt_options(self.ctx.choice_list("peer_stt.provider")),
            lambda v: self._pick_stt("peer", v),
            lambda: LIVE_TRANSLATE if self.live(peer=True) else self.peer_stt(),
        )
        card.add(t("settings.description.stt.provider"), self_stt)
        card.add(t("settings.section.peer_stt"), peer_stt)
        self.free_tier = CheckList()
        self.free_tier.changed.connect(
            lambda values: values and self.ctx.apply({"stt.cloud_free_tier_providers": values})
        )
        self.free_tier_hint = muted(t("settings.cloud_free_tier.inactive"))
        free = QWidget()
        column = QHBoxLayout(free)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(self.free_tier, 1)
        column.addWidget(self.free_tier_hint)
        self.rows["free_tier"] = card.add(
            t("settings.cloud_free_tier"), free, t("settings.cloud_free_tier.modal_title")
        )
        self.diarization = self.switch(
            "stt.soniox.enable_speaker_diarization",
            lambda v: self.ctx.apply(
                {
                    "stt.soniox.enable_speaker_diarization": v,
                    "stt.elevenlabs_scribe.enable_speaker_diarization": v,
                }
            ),
        )
        self.diarization_hint = muted(t("settings.speaker_diarization.inactive"))
        holder = QWidget()
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.diarization)
        row.addWidget(self.diarization_hint, 1)
        card.add(t("settings.speaker_diarization"), holder)

        def sync() -> None:
            self.free_tier.set_options(
                [(code, stt_label(code)) for code in self._free_tier_choices()]
            )
            self.free_tier.set_values(self.ctx.value("stt.cloud_free_tier_providers") or [])
            active = "rolling_free" in (self.stt(), self.peer_stt())
            self.free_tier.setEnabled(active)
            self.free_tier_hint.setVisible(not active)
            capable = self.peer_stt() in DIARIZATION_PROVIDERS
            self.diarization.setEnabled(capable)
            self.diarization_hint.setVisible(not capable)
            key = (
                "stt.elevenlabs_scribe.enable_speaker_diarization"
                if self.peer_stt() == "elevenlabs_scribe"
                else "stt.soniox.enable_speaker_diarization"
            )
            quiet(self.diarization, self.diarization.setChecked, bool(self.ctx.value(key)))

        self.on_sync(sync)

    def _free_tier_choices(self) -> list[str]:
        values = self.ctx.choice_list("stt.cloud_free_tier_providers")
        return [v if isinstance(v, str) else v.get("value") for v in values] or [
            "elevenlabs_scribe",
            "gemini_transcribe",
            "deepgram",
        ]

    def _build_translation(self) -> None:
        card = self.section(t("settings.section.translation"))
        model = self.choice(
            "translation.model",
            lambda: model_options(self.ctx.choice_list("translation.model")),
            self._pick_model,
            self._model_value,
        )
        card.add(t("settings.description.translation.model"), model)
        connection = self.choice(
            "translation.connection",
            lambda: [
                (
                    c,
                    connection_label(c),
                    t(f"settings.translation_connection.{c}.description", default=""),
                )
                for c in (
                    self.ctx.choices.get("choices", {}).get("translation.connection") or {}
                ).get(self.model(), [])
            ],
        )
        self.rows["connection"] = card.add(t("settings.translation_connection"), connection)
        self.connection_title = self.rows["connection"][0].findChild(QLabel)
        extension = self.choice(
            "translation.http_extension_id",
            lambda: [("", t("settings.http_extension.none"))]
            + [
                (e, e)
                for e in (self.ctx.choices.get("extensions") or {}).get("translation_http_ids", [])
            ],
            value=lambda: self.ctx.value("translation.http_extension_id") or "",
        )
        open_folder = button(t("settings.http_extension.open"), "flat", self._open_extensions)
        holder = QWidget()
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(extension, 1)
        row.addWidget(open_folder)
        self.rows["extension"] = card.add(t("settings.http_extension.title"), holder)

    def _model_value(self) -> str:
        if self.live():
            return LIVE_TRANSLATE
        model = self.model()
        if model == "managed_gemma":
            return f"managed_gemma:{self.connection() or 'cpu'}"
        return model

    def _pick_model(self, value: Any) -> None:
        if not isinstance(value, str):
            return
        if value == LIVE_TRANSLATE:
            self._set_route(LIVE_TRANSLATE)
            return
        if self.live():
            self._set_route("asr_llm", lambda: self._pick_model(value))
            return
        if value.startswith("managed_gemma:"):
            self.ctx.apply(
                {
                    "translation.model": "managed_gemma",
                    "translation.connection": value.split(":")[1],
                }
            )
        else:
            self.ctx.apply({"translation.model": value})

    def _open_extensions(self) -> None:
        from puripuly_heart.config.paths import default_http_extensions_dir

        folder = default_http_extensions_dir()
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _gpu_options(self, key: str) -> list[tuple[Any, str]]:
        options = []
        for item in self.ctx.choice_list(key):
            if not isinstance(item, dict):
                continue
            value = item.get("value")
            if value == "auto":
                options.append((value, t("settings.gpu_device.auto")))
                continue
            label = item.get("display_name") or value
            if not item.get("available", True):
                label = t("settings.gpu_device.unavailable", device=label)
            options.append((value, label))
        return options

    def _build_gpu(self) -> None:
        card = self.section(t("settings.model_assets"))
        self.cards["gpu"] = card
        asr = self.choice("stt.gpu_device_id", lambda: self._gpu_options("stt.gpu_device_id"))
        llm = self.choice(
            "translation.gpu_device_id", lambda: self._gpu_options("translation.gpu_device_id")
        )
        for widget in (asr, llm):
            original = widget.showPopup

            def show(original=original) -> None:
                self.ctx.submit("gpu.discover", {}, quiet=True, refresh=("settings",))
                original()

            widget.showPopup = show
        self.rows["asr_gpu"] = card.add(t("settings.gpu_device.asr"), asr)
        self.rows["llm_gpu"] = card.add(t("settings.gpu_device.llm"), llm)
        card.add(
            t("settings.model_assets"),
            fit_left(
                button(
                    t("settings.model_assets.action"),
                    on_click=lambda: dialogs.ModelAssetsDialog(self.ctx, self).exec(),
                )
            ),
        )

    def _build_local_llm(self) -> None:
        card = self.section(t("settings.local_llm.connection"))
        self.cards["local_llm"] = card
        card.add(
            t("settings.local_llm.base_url"),
            self.text("local_llm.base_url", "http://127.0.0.1:11434/v1"),
        )
        card.add(t("settings.local_llm.model"), self.text("local_llm.model", "llama3.1:8b"))
        card.add(t("settings.local_llm.api_key"), self.secret("local_llm_api_key"))
        extra = self._json_field(
            "local_llm.extra_body_json",
            lambda: self.ctx.section("local_llm", "extra_body"),
            t("settings.local_llm.extra_body.must_be_object"),
        )
        card.add(
            t("settings.local_llm.extra_body"),
            extra,
            t("settings.local_llm.extra_body.description"),
        )

    def _json_field(self, field: str, current, error_text: str) -> TextField:
        widget = TextField('{"reasoning_effort": "none"}')

        def commit(text: str) -> None:
            text = text.strip() or "{}"
            try:
                parsed = json.loads(text)
            except ValueError:
                self.ctx.notice.emit(t("settings.local_llm.extra_body.invalid_json"), "error")
                return
            if not isinstance(parsed, dict):
                self.ctx.notice.emit(error_text, "error")
                return
            self.ctx.apply({field: json.dumps(parsed, ensure_ascii=False)})

        widget.committed.connect(commit)

        def sync() -> None:
            value = current()
            if isinstance(value, dict):
                widget.set_value(json.dumps(value, ensure_ascii=False))
            elif value == "<redacted>":
                widget.setPlaceholderText(t("settings.presentation.local_only"))

        self.on_sync(sync)
        return widget

    def _build_custom_stt(self) -> None:
        card = self.section(t("settings.custom_stt.title"))
        self.cards["custom_stt"] = card
        profile = self.segmented(
            "stt.custom.realtime_profile",
            [
                ("legacy", t("settings.custom_stt.realtime_profile.legacy")),
                ("official", t("settings.custom_stt.realtime_profile.official")),
            ],
        )
        self.rows["realtime_profile"] = card.add(
            t("settings.custom_stt.realtime_profile"),
            fit_left(profile),
            t("settings.description.stt.custom.realtime_profile"),
        )
        card.add(t("settings.custom_stt.endpoint"), self.text("stt.custom.endpoint"))
        card.add(t("settings.custom_stt.model"), self.text("stt.custom.model"))
        card.add(
            t("settings.custom_stt.extra"),
            self._json_field(
                "stt.custom.extra_json",
                lambda: self.ctx.section("stt", "custom", "extra"),
                t("settings.custom_stt.extra.must_be_object"),
            ),
        )
        card.add(t("settings.custom_stt.api_key"), self.secret("custom_stt_api_key"))

    def _build_chatgpt(self) -> None:
        card = self.section(t("settings.chatgpt_account.title"))
        self.cards["chatgpt"] = card
        self.chatgpt_status = muted()
        card.add_full(self.chatgpt_status)
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        self.chatgpt_connect = button(
            t("settings.chatgpt_account.connect"),
            "primary",
            lambda: dialogs.SignInDialog(self.ctx, "chatgpt", self).exec(),
        )
        self.chatgpt_reopen = button(t("settings.chatgpt_account.reopen"), "", self._reopen)
        usage = button(
            t("settings.chatgpt_account.manage_usage"),
            "flat",
            lambda: QDesktopServices.openUrl(QUrl(CHATGPT_USAGE_URL)),
        )
        self.chatgpt_out = button(
            t("settings.chatgpt_account.sign_out"),
            "flat",
            lambda: self.ctx.submit(
                "auth.logout", {"provider": "chatgpt"}, refresh=("accounts", "status")
            ),
        )
        for widget in (self.chatgpt_connect, self.chatgpt_reopen, usage, self.chatgpt_out):
            layout.addWidget(widget)
        layout.addStretch(1)
        card.add_full(row)

        def sync() -> None:
            account = self.ctx.accounts.get("chatgpt") or {}
            signed_in = bool(account.get("signed_in"))
            progress = bool(account.get("in_progress"))
            self.chatgpt_status.setText(
                t("settings.chatgpt_account.connected")
                if signed_in
                else (
                    t("settings.chatgpt_account.in_progress")
                    if progress
                    else t("settings.presentation.account.signed_out")
                )
            )
            self.chatgpt_connect.setVisible(not signed_in and not progress)
            self.chatgpt_reopen.setVisible(progress)
            self.chatgpt_out.setVisible(signed_in)

        self.on_sync(sync)

    def _reopen(self) -> None:
        challenge = self.ctx.auth.get("challenge") or {}
        url = challenge.get("authorization_url")
        if url:
            QDesktopServices.openUrl(QUrl(url))

    def _build_managed(self) -> None:
        card = self.section(t("settings.managed_key.title"))
        self.cards["managed"] = card
        self.managed_bar = QProgressBar()
        self.managed_bar.setRange(0, 100)
        self.managed_bar.setTextVisible(False)
        self.managed_bar.setFixedHeight(10)
        self.managed_text = muted()
        card.add_full(self.managed_bar)
        card.add_full(self.managed_text)
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        self.managed_verify = button("", "primary", self._verify_managed)
        refresh = button(
            "↻",
            "round",
            lambda: self.ctx.submit(
                "accounts.managed.refresh", {}, quiet=True, refresh=("accounts",)
            ),
        )
        layout.addWidget(self.managed_verify)
        layout.addWidget(refresh)
        layout.addStretch(1)
        card.add_full(row)

        def sync() -> None:
            managed = self.ctx.accounts.get("managed") or {}
            budget = managed.get("budget") or {}
            remaining = budget.get("remaining_percent")
            if isinstance(remaining, (int, float)):
                self.managed_bar.setValue(int(remaining))
                text = t("settings.managed_trial_usage.remaining", percent=int(remaining))
            else:
                self.managed_bar.setValue(0)
                text = t("settings.managed_trial_usage.remaining_placeholder")
            provider = managed.get("provider") or ""
            trial = managed.get("trial") or ""
            self.managed_text.setText(
                " · ".join(
                    part for part in (text, provider.upper(), trial.replace("_", " ")) if part
                )
            )
            kind = self.ctx.auth.get("prompt_kind") or (
                "qq" if self.connection() == "managed_china" else "discord"
            )
            self.managed_verify.setText(
                t("qq_auth.submit") if kind == "qq" else t("discord_auth.continue")
            )
            self.managed_verify.setProperty("prompt_kind", kind)
            self.managed_verify.setVisible(not managed.get("credential_present"))

        self.on_sync(sync)

    def _verify_managed(self) -> None:
        kind = self.managed_verify.property("prompt_kind") or "discord"
        dialogs.SignInDialog(self.ctx, kind, self).exec()

    def _build_vocabulary(self) -> None:
        card = self.section(
            t("settings.section.custom_vocabulary"), t("settings.description.custom_vocabulary")
        )
        self.cards["vocabulary"] = card
        self.vocabulary = TagEditor("+", limit=MAX_VOCABULARY)
        self.vocabulary.changed.connect(self._save_vocabulary)
        card.add_full(self.vocabulary)
        self.on_sync(lambda: self.vocabulary.set_values(self._vocabulary_terms()))

    def _source_language(self) -> str:
        return (self.ctx.section("languages") or {}).get("source_language") or "en"

    def _vocabulary_terms(self) -> list[str]:
        terms = (self.ctx.private().get("stt") or {}).get("custom_terms") or {}
        values = terms.get(self._source_language()) if isinstance(terms, dict) else None
        return list(values) if isinstance(values, list) else []

    def _save_vocabulary(self, values: list[str]) -> None:
        if len(values) > MAX_VOCABULARY:
            self.ctx.notice.emit(
                t("snackbar.custom_vocabulary_limit", max_terms=MAX_VOCABULARY), "error"
            )
            return
        self.ctx.apply(
            {"custom_vocabulary": {"source_language": self._source_language(), "terms": values}}
        )

    def _build_peer_hints(self) -> None:
        card = self.section(
            t("settings.peer_auto_languages.title"),
            t("dashboard.peer_source.automatic.description"),
        )
        self.cards["peer_hints"] = card
        editor = TagEditor(
            t("settings.peer_auto_languages.add"),
            options=lambda: [
                (code, language_label(code))
                for code in self.ctx.choice_list("peer_expected_languages")
            ],
            label=language_label,
        )
        editor.changed.connect(lambda values: self.ctx.apply({"peer_expected_languages": values}))
        card.add_full(editor)
        self.on_sync(lambda: editor.set_values(self.ctx.value("peer_expected_languages") or []))

    def _build_peer_skips(self) -> None:
        card = self.section(
            t("settings.peer_skipped_languages.title"),
            t("settings.description.peer_skipped_languages"),
        )
        self.cards["peer_skips"] = card
        editor = TagEditor(
            t("settings.peer_auto_languages.add"),
            options=lambda: [
                (code, language_label(code))
                for code in self.ctx.choice_list("peer_skipped_languages")
            ],
            label=language_label,
        )
        editor.changed.connect(lambda values: self.ctx.apply({"peer_skipped_languages": values}))
        card.add_full(editor)
        self.on_sync(lambda: editor.set_values(self.ctx.value("peer_skipped_languages") or []))

    def _build_keys(self) -> None:
        card = self.section(t("settings.section.api_keys"))
        header = QWidget()
        layout = QHBoxLayout(header)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(
            button(
                t("settings.api_keys_guide"),
                "flat",
                lambda: QDesktopServices.openUrl(QUrl(GUIDE_URL)),
            )
        )
        self.show_all = button("Show all keys", "flat", self._toggle_all)
        layout.addWidget(self.show_all)
        layout.addStretch(1)
        card.add_full(header)
        for name, key in SECRETS:
            self.rows[name] = card.add(t(key), self.secret(name))
        region = self.segmented(
            "translation.qwen.region",
            [
                ("beijing", t("region.beijing", default="Beijing")),
                ("singapore", t("region.singapore", default="Singapore")),
            ],
        )
        self.rows["qwen_region"] = card.add(t("settings.qwen_region"), fit_left(region))
        for region_name in ("beijing", "singapore"):
            field = f"translation.qwen.{region_name}.api_host"
            self.rows[f"qwen_host_{region_name}"] = card.add(
                f"{t('settings.qwen_api_host')} ({region_name.title()})",
                self.text(field, "workspace host"),
            )
        self.openrouter_auth = button(
            t("settings.openrouter_authenticate"),
            "primary",
            lambda: dialogs.SignInDialog(self.ctx, "openrouter", self).exec(),
        )
        self.rows["openrouter_auth"] = card.add_full(fit_left(self.openrouter_auth))

    def _toggle_all(self) -> None:
        self._show_all_keys = not self._show_all_keys
        self.show_all.setText("Show relevant keys" if self._show_all_keys else "Show all keys")
        self.refresh()

    def _build_prompt(self) -> None:
        card = self.section(
            t("settings.section.persona"), t("settings.description.prompts.system_prompt_override")
        )
        self.prompt = QPlainTextEdit()
        self.prompt.setMinimumHeight(160)
        card.add_full(self.prompt)
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(button("Save", "primary", self._save_prompt))
        layout.addWidget(button(t("settings.reset_prompt"), "flat", self._reset_prompt))
        layout.addStretch(1)
        card.add_full(row)
        self._prompt_loaded: str | None = None
        self.on_sync(self._load_prompt)

    def _load_prompt(self) -> None:
        stored = (self.ctx.private().get("prompts") or {}).get("system_prompt_override") or ""
        if stored != self._prompt_loaded and not self.prompt.hasFocus():
            self._prompt_loaded = stored
            self.prompt.setPlainText(stored)

    def _save_prompt(self) -> None:
        self.ctx.apply({"prompts.system_prompt_override": self.prompt.toPlainText()})

    def _reset_prompt(self) -> None:
        self.prompt.clear()
        self.ctx.apply({"prompts.system_prompt_override": ""})

    def refresh(self) -> None:
        stt, peer, model, connection = self.stt(), self.peer_stt(), self.model(), self.connection()
        providers = {stt, peer}
        visible = lambda key, on: [w.setVisible(on) for w in self.rows.get(key, [])]  # noqa: E731
        visible("connection", model not in ("managed_gemma", "custom_http"))
        visible("extension", model == "custom_http")
        gpu_stt = bool(providers & LOCAL_GPU_STT)
        gpu_llm = model in ("managed_gemma_26b",) or (
            model == "managed_gemma" and connection == "gpu"
        )
        visible("asr_gpu", gpu_stt)
        visible("llm_gpu", gpu_llm)
        self.cards["local_llm"].setVisible(model == "local_llm")
        self.cards["custom_stt"].setVisible(bool(providers & CUSTOM_STT))
        visible("realtime_profile", "custom_realtime" in providers)
        self.cards["chatgpt"].setVisible(connection == "chatgpt")
        self.cards["managed"].setVisible(connection in ("managed", "managed_china"))
        self.cards["vocabulary"].setVisible(
            stt in CUSTOM_VOCABULARY_PROVIDERS or stt == "local_kanaria_ja"
        )
        self.cards["peer_hints"].setVisible(peer in PEER_HINT_PROVIDERS)
        self.cards["peer_skips"].setVisible(peer in PEER_SKIP_PROVIDERS)
        free = (
            set(self.ctx.value("stt.cloud_free_tier_providers") or [])
            if "rolling_free" in providers
            else set()
        )
        live = self.live() or self.live(peer=True)
        self.connection_title.setText(
            t(
                "settings.voice_translation.keyboard_connection"
                if self.live()
                else "settings.translation_connection"
            )
        )
        relevant = {
            "deepgram_api_key": "deepgram" in providers or "deepgram" in free,
            "gemini_api_key": live
            or "gemini_transcribe" in providers
            or "gemini_transcribe" in free,
            "elevenlabs_scribe_api_key": "elevenlabs_scribe" in providers
            or "elevenlabs_scribe" in free,
            "soniox_api_key": "soniox" in providers,
            "deepseek_api_key": model == "deepseek_v4_flash_41" and connection == "official_byok",
            "openai_api_key": model == "gpt_6_luna" and connection == "official_byok",
            "alibaba_api_key_beijing": "qwen_audio" in providers or model == "qwen38_flash",
            "alibaba_api_key_singapore": "qwen_audio" in providers or model == "qwen38_flash",
            "openrouter_api_key": connection in ("openrouter", "openrouter_korea"),
        }
        qwen = relevant["alibaba_api_key_beijing"]
        relevant["qwen_region"] = qwen
        region = self.ctx.value("translation.qwen.region") or "beijing"
        relevant["qwen_host_beijing"] = qwen and region == "beijing"
        relevant["qwen_host_singapore"] = qwen and region == "singapore"
        relevant["openrouter_auth"] = relevant["openrouter_api_key"]
        for key, on in relevant.items():
            visible(key, on or self._show_all_keys)
