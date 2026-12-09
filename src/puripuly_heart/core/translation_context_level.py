from __future__ import annotations

from typing import Final, Literal, cast

TranslationContextLevel = Literal["off", "normal", "more"]
TRANSLATION_CONTEXT_LEVELS: Final[tuple[TranslationContextLevel, ...]] = ("off", "normal", "more")
DEFAULT_TRANSLATION_CONTEXT_LEVEL: Final[TranslationContextLevel] = "normal"

_CONTEXT_LIMITS: Final[dict[TranslationContextLevel, tuple[float, int]]] = {
    "off": (0.0, 4),
    "normal": (60.0, 4),
    "more": (120.0, 8),
}


def normalize_translation_context_level(value: object) -> TranslationContextLevel:
    if value in TRANSLATION_CONTEXT_LEVELS:
        return cast(TranslationContextLevel, value)
    return DEFAULT_TRANSLATION_CONTEXT_LEVEL


def translation_context_limits(value: object) -> tuple[float, int]:
    return _CONTEXT_LIMITS[normalize_translation_context_level(value)]
