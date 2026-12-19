from __future__ import annotations

from dataclasses import dataclass

from puripuly_heart.core.translation_context_level import (
    DEFAULT_TRANSLATION_CONTEXT_LEVEL,
    TranslationContextLevel,
)


@dataclass(frozen=True, slots=True)
class TranslationRuntimeSettingsValues:
    source_language: str
    target_language: str
    self_target_languages: tuple[str, ...]
    peer_source_language: str
    peer_target_language: str
    peer_source_mode: str
    self_source_mode: str
    system_prompt: str
    chatbox_include_source: bool
    chatbox_source_format: str
    hangover_s: float
    peer_hangover_s: float
    low_latency_mode: bool
    low_latency_merge_gap_ms: int
    low_latency_spec_retry_max: int
    concurrency_limit: int
    self_direct_voice: bool = False
    peer_skipped_languages: tuple[str, ...] = ()
    context_level: TranslationContextLevel = DEFAULT_TRANSLATION_CONTEXT_LEVEL
