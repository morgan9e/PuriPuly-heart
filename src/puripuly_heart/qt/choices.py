from __future__ import annotations

from typing import Any

from puripuly_heart.core.language import SUPPORTED_LANGUAGES

FIELD_PATHS = {
    "audio.input_device": "audio.input_device",
    "audio.input_host_api": "audio.input_host_api",
    "audio.output_device": "desktop_audio.output_device",
    "chatbox.activation_notice.enabled": "osc.activation_notice_enabled",
    "chatbox.source.enabled": "osc.chatbox_include_source",
    "chatbox.source.format": "osc.chatbox_source_format",
    "clipboard.enabled": "clipboard.auto_translate_enabled",
    "locale": "ui.locale",
    "local_llm.base_url": "local_llm.base_url",
    "local_llm.model": "local_llm.model",
    "overlay.background_alpha": "overlay.desktop_flet.visual.background_alpha",
    "overlay.desktop_size": "overlay.desktop_flet.size_preset",
    "overlay.peer_original.enabled": "overlay.show_peer_original",
    "overlay.swap_caption_languages": "overlay.desktop_flet.swap_caption_languages",
    "overlay.target": "overlay.target",
    "overlay.translation.enabled": "overlay.show_translation",
    "overlay.vr_compatibility_mode": "overlay.vr_compatibility_mode",
    "peer_expected_languages": "languages.peer_expected_languages",
    "peer_skipped_languages": "languages.peer_skipped_languages",
    "restore_last_state.enabled": "ui.restore_last_state",
    "recordings.enabled": "ui.keep_recordings",
    "peer_stt.provider": "peer_stt.provider",
    "peer_vad.hangover_ms": "desktop_audio.vad_hangover_ms",
    "peer_vad.pre_roll_ms": "desktop_audio.vad_pre_roll_ms",
    "peer_vad.speech_threshold": "desktop_audio.vad_speech_threshold",
    "photo.delete_translated": "photo.delete_translated",
    "photo.enabled": "photo.enabled",
    "photo.base_url": "photo.base_url",
    "photo.model": "photo.model",
    "photo.coordinates": "photo.coordinates",
    "readings.japanese_furigana": "readings.japanese_furigana",
    "readings.korean_romanization": "readings.korean_romanization",
    "readings.mandarin_pinyin": "readings.mandarin_pinyin",
    "translation.self_voice_route": "translation.self_voice_route",
    "translation.peer_voice_route": "translation.peer_voice_route",
    "photo.route": "photo.route",
    "self_vad.speech_threshold": "stt.vad_speech_threshold",
    "stt.cloud_free_tier_providers": "stt.cloud_free_tier_providers",
    "stt.custom.endpoint": "stt.custom.endpoint",
    "stt.custom.model": "stt.custom.model",
    "stt.custom.realtime_profile": "stt.custom.realtime_profile",
    "stt.elevenlabs_scribe.enable_speaker_diarization": (
        "stt.elevenlabs_scribe.enable_speaker_diarization"
    ),
    "stt.gpu_device_id": "stt.gpu_device_id",
    "stt.provider": "stt.provider",
    "stt.soniox.enable_speaker_diarization": "stt.soniox.enable_speaker_diarization",
    "telemetry.enabled": "telemetry.enabled",
    "translation.connection": "translation.connection",
    "translation.gpu_device_id": "translation.gpu_device_id",
    "translation.http_extension_id": "translation.http_extension_id",
    "translation.model": "translation.model",
    "translation.qwen.region": "translation.qwen.region",
    "vrc_mic_intercept.enabled": "osc.vrc_mic_intercept",
    "translation.context_level": "integrated_context.level",
    "translation.qwen.beijing.api_host": "translation.qwen.beijing.api_host",
    "translation.qwen.singapore.api_host": "translation.qwen.singapore.api_host",
}

CONVERSATION_FIELDS = frozenset(
    {
        "languages",
        "stt.provider",
        "peer_stt.provider",
        "translation.model",
        "translation.connection",
    }
)
HIDDEN_FIELDS = frozenset(
    {
        "translation.connection_history",
        "translation.previous_llm_model",
        "custom_vocabulary",
        "prompts.value",
        "prompts.system_prompt_override",
        "local_llm.extra_body_json",
        "photo.extra_body_json",
        "stt.custom.extra_json",
        "translation.qwen.beijing.api_host",
        "translation.qwen.singapore.api_host",
    }
)

SECTIONS = (
    ("General", ("locale", "clipboard.", "telemetry.")),
    ("Audio", ("audio.",)),
    (
        "Recognition",
        ("stt.", "self_vad.", "peer_vad.", "peer_expected_languages", "peer_skipped_languages"),
    ),
    ("Translation", ("translation.", "local_llm.")),
    ("Chatbox and OSC", ("chatbox.", "vrc_mic_intercept.", "osc.")),
    ("Captions", ("overlay.",)),
    ("Photo", ("photo.",)),
)


def language_name(code: str) -> str:
    info = SUPPORTED_LANGUAGES.get(code)
    return info.name if info is not None else code


def language_label(code: str) -> str:
    info = SUPPORTED_LANGUAGES.get(code)
    return f"{info.name} ({code})" if info is not None else code


def intent_value(intent: dict, field: str) -> Any:
    if field == "osc.connection":
        osc = intent.get("osc") or {}
        return {
            "mode": osc.get("connection_mode"),
            "send_port": osc.get("send_port"),
            "receive_port": osc.get("receive_port"),
        }
    path = FIELD_PATHS.get(field)
    if path is None:
        return None
    value: Any = intent
    for part in path.split("."):
        if not isinstance(value, dict):
            return None
        value = value.get(part)
    return value


def resolve_choices(choices: dict, pointer: str | None) -> list[str]:
    if not pointer or not pointer.startswith("/choices/"):
        return []
    parts = pointer.removeprefix("/choices/").split("/")
    node: Any = choices.get("choices", {}).get(parts[0])
    for part in parts[1:]:
        node = node.get(part) if isinstance(node, dict) else None
    if not isinstance(node, list):
        return []
    values: list[str] = []
    for item in node:
        value = item.get("value") if isinstance(item, dict) else item
        if isinstance(value, str) and value not in values:
            values.append(value)
    return values


def section_for(field: str) -> str:
    for title, prefixes in SECTIONS:
        if any(field == prefix or field.startswith(prefix) for prefix in prefixes):
            return title
    return "Other"


LABELS = {
    "audio.input_device": "Microphone",
    "audio.input_host_api": "Audio driver",
    "audio.output_device": "Desktop audio device",
    "chatbox.activation_notice.enabled": "Activation notice in chatbox",
    "chatbox.source.enabled": "Include original text",
    "chatbox.source.format": "Chatbox format",
    "clipboard.enabled": "Translate copied text",
    "local_llm.base_url": "Local LLM address",
    "local_llm.model": "Local LLM model",
    "locale": "App language",
    "osc.connection": "OSC connection",
    "restore_last_state.enabled": "Restore last state on launch",
    "recordings.enabled": "Keep recent recordings",
    "overlay.background_alpha": "Caption background opacity",
    "overlay.desktop_size": "Desktop caption size",
    "overlay.peer_original.enabled": "Show their original speech",
    "overlay.swap_caption_languages": "Swap caption languages",
    "overlay.target": "Captions on",
    "overlay.translation.enabled": "Show translations",
    "overlay.vr_compatibility_mode": "VR compatibility mode",
    "peer_expected_languages": "Their expected languages",
    "peer_skipped_languages": "Skip these languages",
    "peer_vad.hangover_ms": "Their speech end delay (ms)",
    "peer_vad.pre_roll_ms": "Their speech pre-roll (ms)",
    "peer_vad.speech_threshold": "Their speech sensitivity",
    "photo.delete_translated": "Delete photos after translating",
    "photo.enabled": "Photo translation",
    "photo.route": "Photo translation route",
    "self_vad.speech_threshold": "Your speech sensitivity",
    "stt.cloud_free_tier_providers": "Free tier recognition",
    "stt.custom.endpoint": "Custom recognition address",
    "stt.custom.model": "Custom recognition model",
    "stt.custom.realtime_profile": "Custom realtime profile",
    "stt.elevenlabs_scribe.enable_speaker_diarization": "ElevenLabs speaker labels",
    "stt.gpu_device_id": "Recognition GPU",
    "stt.soniox.enable_speaker_diarization": "Soniox speaker labels",
    "telemetry.enabled": "Send anonymous usage data",
    "translation.gpu_device_id": "Translation GPU",
    "translation.http_extension_id": "HTTP translation extension",
    "translation.qwen.region": "Qwen region",
    "vrc_mic_intercept.enabled": "Follow VRChat mic mute",
}


def field_label(field: str) -> str:
    if field in LABELS:
        return LABELS[field]
    words = field.replace("_", " ").replace(".", " · ")
    return words[:1].upper() + words[1:]
