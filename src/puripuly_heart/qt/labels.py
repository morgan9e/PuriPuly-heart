from __future__ import annotations

from typing import Any

from puripuly_heart.ui.i18n import language_name, provider_label, t

HEADER = "\x00header"
LIVE_TRANSLATE = "gemini-4-live-translate"

STT_SECTIONS = (
    ("settings.stt.section.recommended_cloud", ("rolling_free", "soniox", "qwen_audio")),
    ("settings.stt.section.recommended_local", ("local_cpu_auto",)),
    ("settings.stt.section.cloud", ("deepgram", "gemini_transcribe", "elevenlabs_scribe")),
    ("settings.stt.section.gpu_inference", ("local_qwen_gpu", "local_cohere_gpu")),
    ("settings.stt.section.all_in_one", (LIVE_TRANSLATE,)),
    (
        "settings.stt.section.cpu_inference",
        ("local_cohere_nano", "local_gigaam", "local_fun_asr_nano", "local_kanaria_ja"),
    ),
    ("settings.stt.section.custom", ("custom", "custom_offline", "custom_realtime")),
)
MODEL_SECTIONS = (
    (
        "settings.translation_model.section.recommended_cloud",
        (
            "index_translate_35b",
            "gemma4_26b_31b",
            "deepseek_v4_flash_41",
            "gpt_6_luna",
        ),
    ),
    (
        "settings.translation_model.section.openrouter",
        ("claude_sonnet_55", "gpt_62_sol", "kimi_k3"),
    ),
    (
        "settings.translation_model.section.local",
        ("managed_gemma:cpu", "managed_gemma:gpu", "managed_gemma_26b"),
    ),
    ("settings.translation_model.section.all_in_one", (LIVE_TRANSLATE,)),
    ("settings.translation_model.section.user_settings", ("local_llm", "custom_http")),
    ("settings.translation_model.section.others", ("qwen38_flash",)),
)
CUSTOM_VOCABULARY_PROVIDERS = frozenset(
    {"rolling_free", "deepgram", "soniox", "gemini_transcribe", "qwen_audio", "elevenlabs_scribe"}
)
PEER_HINT_PROVIDERS = frozenset({"rolling_free", "soniox", "gemini_transcribe", "qwen_audio"})
PEER_SKIP_PROVIDERS = frozenset({"rolling_free", "soniox", "gemini_transcribe", "local_qwen_gpu"})
LOCAL_GPU_STT = frozenset({"local_qwen_gpu", "local_cohere_gpu"})
CUSTOM_STT = frozenset({"custom", "custom_offline", "custom_realtime"})
DIARIZATION_PROVIDERS = frozenset({"soniox", "elevenlabs_scribe"})


def stt_label(code: str) -> str:
    if code == LIVE_TRANSLATE:
        return t("settings.voice_translation.gemini-4-live-translate")
    return provider_label(code) if code else ""


def model_label(code: str) -> str:
    if code == LIVE_TRANSLATE:
        return t("settings.voice_translation.gemini-4-live-translate")
    if code == "managed_gemma:cpu":
        return t("provider.managed_gemma_cpu")
    if code == "managed_gemma:gpu":
        return t("provider.managed_gemma_gpu")
    return t(f"provider.{code}", default=code)


def description(key: str) -> str:
    value = t(key, default="")
    return "" if value == key else value


def stt_options(available: list[str]) -> list[tuple[Any, str, str]]:
    result: list[tuple[Any, str, str]] = []
    placed: set[str] = set()
    available = [*available, LIVE_TRANSLATE]
    for section, members in STT_SECTIONS:
        rows = [code for code in members if code in available]
        if not rows:
            continue
        result.append((HEADER, t(section), ""))
        for code in rows:
            result.append((code, stt_label(code), description(f"provider.{code}.description")))
            placed.add(code)
    for code in available:
        if code not in placed:
            result.append((code, stt_label(code), ""))
    return result


def model_options(available: list[str]) -> list[tuple[Any, str, str]]:
    result: list[tuple[Any, str, str]] = []
    expanded = set(available)
    if "managed_gemma" in expanded:
        expanded |= {"managed_gemma:cpu", "managed_gemma:gpu"}
    expanded.add(LIVE_TRANSLATE)
    for section, members in MODEL_SECTIONS:
        rows = [code for code in members if code in expanded]
        if not rows:
            continue
        result.append((HEADER, t(section), ""))
        for code in rows:
            key = code.replace(":", "_")
            result.append(
                (
                    code,
                    model_label(code),
                    description(f"settings.translation_model.{key}.description"),
                )
            )
    return result


def connection_label(code: str) -> str:
    return t(f"settings.translation_connection.{code}", default=code)


def language_label(code: str) -> str:
    return language_name(code) if code else t("dashboard.language.secondary_target.none")


def locale_label(code: str) -> str:
    return t(f"locale.{code}", default=code)
