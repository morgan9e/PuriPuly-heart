from __future__ import annotations

from dataclasses import dataclass

LLM_PROVIDER_OPENROUTER = "openrouter"
LLM_PROVIDER_QWEN = "qwen"

OPENROUTER_CREDENTIAL_SOURCE_NONE = "none"
OPENROUTER_CREDENTIAL_SOURCE_MANAGED = "managed"
OPENROUTER_CREDENTIAL_SOURCE_BYOK = "byok"

OPENROUTER_MODEL_GEMMA_4_26B_A4B_IT = "google/gemma-4-26b-a4b-it"
OPENROUTER_MODEL_GEMMA_4_31B_IT = "google/gemma-4-31b-it"
OPENROUTER_MODEL_QWEN_35_FLASH_02_23 = "qwen/qwen3.5-flash-02-23"
OPENROUTER_MODEL_DEEPSEEK_V4_FLASH_41 = "deepseek/deepseek-v4.1-flash-1017"
OPENROUTER_MODEL_GPT_6_LUNA = "openai/gpt-6-luna"
OPENROUTER_MODEL_CLAUDE_SONNET_55 = "anthropic/claude-sonnet-5.5"
OPENROUTER_MODEL_GPT_62_SOL = "openai/gpt-6.2-sol"
OPENROUTER_MODEL_KIMI_K3 = "moonshotai/kimi-k3"

OPENROUTER_SELECTION_ALIAS_GEMMA4_MANAGED = "gemma4_managed"
OPENROUTER_SELECTION_ALIAS_GEMMA4_BYOK = "gemma4_byok"
OPENROUTER_SELECTION_ALIAS_GEMMA4_26B_31B_MANAGED = "gemma4_26b_31b_managed"
OPENROUTER_SELECTION_ALIAS_GEMMA4_26B_31B_BYOK = "gemma4_26b_31b_byok"
OPENROUTER_SELECTION_ALIAS_GEMMA4_31B_MANAGED = "gemma4_31b_managed"
OPENROUTER_SELECTION_ALIAS_GEMMA4_31B_BYOK = "gemma4_31b_byok"
OPENROUTER_SELECTION_ALIAS_QWEN35_FLASH_MANAGED = "qwen35_flash_managed"
OPENROUTER_SELECTION_ALIAS_QWEN35_FLASH_BYOK = "qwen35_flash_byok"
OPENROUTER_SELECTION_ALIAS_DEEPSEEK_V4_FLASH_41_MANAGED = "deepseek_v4_flash_41_managed"
OPENROUTER_SELECTION_ALIAS_DEEPSEEK_V4_FLASH_41_BYOK = "deepseek_v4_flash_41_byok"
OPENROUTER_SELECTION_ALIAS_GPT_6_LUNA_BYOK = "gpt_6_luna_byok"
OPENROUTER_SELECTION_ALIAS_CLAUDE_SONNET_55_BYOK = "claude_sonnet_55_byok"
OPENROUTER_SELECTION_ALIAS_GPT_62_SOL_BYOK = "gpt_62_sol_byok"
OPENROUTER_SELECTION_ALIAS_KIMI_K3_BYOK = "kimi_k3_byok"

LEGACY_OPENROUTER_SELECTION_ALIAS_NONE_GEMMA_4_26B_A4B_IT = (
    "openrouter:none:google/gemma-4-26b-a4b-it"
)
LEGACY_OPENROUTER_SELECTION_ALIAS_MANAGED_GEMMA_4_26B_A4B_IT = (
    "openrouter:managed:google/gemma-4-26b-a4b-it"
)
LEGACY_OPENROUTER_SELECTION_ALIAS_BYOK_GEMMA_4_26B_A4B_IT = (
    "openrouter:byok:google/gemma-4-26b-a4b-it"
)
LEGACY_OPENROUTER_SELECTION_ALIAS_NONE_QWEN_35_FLASH_02_23 = (
    "openrouter:none:qwen/qwen3.5-flash-02-23"
)
LEGACY_OPENROUTER_SELECTION_ALIAS_BYOK_QWEN_35_FLASH_02_23 = (
    "openrouter:byok:qwen/qwen3.5-flash-02-23"
)


@dataclass(frozen=True, slots=True)
class LLMSelectionProfile:
    alias: str
    provider: str
    qwen_model: str | None = None
    openrouter_model: str | None = None
    openrouter_models: tuple[str, ...] = ()
    openrouter_source: str = OPENROUTER_CREDENTIAL_SOURCE_NONE


@dataclass(frozen=True, slots=True)
class OpenRouterTranslationPreset:
    translation_model: str
    openrouter_model: str
    selection_alias: str
    reasoning_effort: str = "none"


OPENROUTER_TRANSLATION_PRESETS: tuple[OpenRouterTranslationPreset, ...] = (
    OpenRouterTranslationPreset(
        "claude_sonnet_55",
        OPENROUTER_MODEL_CLAUDE_SONNET_55,
        OPENROUTER_SELECTION_ALIAS_CLAUDE_SONNET_55_BYOK,
        reasoning_effort="minimal",
    ),
    OpenRouterTranslationPreset(
        "gpt_62_sol",
        OPENROUTER_MODEL_GPT_62_SOL,
        OPENROUTER_SELECTION_ALIAS_GPT_62_SOL_BYOK,
        reasoning_effort="minimal",
    ),
    OpenRouterTranslationPreset(
        "kimi_k3",
        OPENROUTER_MODEL_KIMI_K3,
        OPENROUTER_SELECTION_ALIAS_KIMI_K3_BYOK,
    ),
)
OPENROUTER_PRESET_BY_TRANSLATION_MODEL: dict[str, OpenRouterTranslationPreset] = {
    preset.translation_model: preset for preset in OPENROUTER_TRANSLATION_PRESETS
}
OPENROUTER_PRESET_BY_OPENROUTER_MODEL: dict[str, OpenRouterTranslationPreset] = {
    preset.openrouter_model: preset for preset in OPENROUTER_TRANSLATION_PRESETS
}


def openrouter_reasoning_effort(model: str) -> str:
    preset = OPENROUTER_PRESET_BY_OPENROUTER_MODEL.get(model)
    return preset.reasoning_effort if preset is not None else "none"


PROFILE_BY_ALIAS: dict[str, LLMSelectionProfile] = {
    OPENROUTER_SELECTION_ALIAS_GEMMA4_26B_31B_MANAGED: LLMSelectionProfile(
        alias=OPENROUTER_SELECTION_ALIAS_GEMMA4_26B_31B_MANAGED,
        provider=LLM_PROVIDER_OPENROUTER,
        openrouter_model=OPENROUTER_MODEL_GEMMA_4_26B_A4B_IT,
        openrouter_models=(
            OPENROUTER_MODEL_GEMMA_4_26B_A4B_IT,
            OPENROUTER_MODEL_GEMMA_4_31B_IT,
        ),
        openrouter_source=OPENROUTER_CREDENTIAL_SOURCE_MANAGED,
    ),
    OPENROUTER_SELECTION_ALIAS_GEMMA4_26B_31B_BYOK: LLMSelectionProfile(
        alias=OPENROUTER_SELECTION_ALIAS_GEMMA4_26B_31B_BYOK,
        provider=LLM_PROVIDER_OPENROUTER,
        openrouter_model=OPENROUTER_MODEL_GEMMA_4_26B_A4B_IT,
        openrouter_models=(
            OPENROUTER_MODEL_GEMMA_4_26B_A4B_IT,
            OPENROUTER_MODEL_GEMMA_4_31B_IT,
        ),
        openrouter_source=OPENROUTER_CREDENTIAL_SOURCE_BYOK,
    ),
    OPENROUTER_SELECTION_ALIAS_QWEN35_FLASH_MANAGED: LLMSelectionProfile(
        alias=OPENROUTER_SELECTION_ALIAS_QWEN35_FLASH_MANAGED,
        provider=LLM_PROVIDER_OPENROUTER,
        openrouter_model=OPENROUTER_MODEL_QWEN_35_FLASH_02_23,
        openrouter_source=OPENROUTER_CREDENTIAL_SOURCE_MANAGED,
    ),
    OPENROUTER_SELECTION_ALIAS_QWEN35_FLASH_BYOK: LLMSelectionProfile(
        alias=OPENROUTER_SELECTION_ALIAS_QWEN35_FLASH_BYOK,
        provider=LLM_PROVIDER_OPENROUTER,
        openrouter_model=OPENROUTER_MODEL_QWEN_35_FLASH_02_23,
        openrouter_source=OPENROUTER_CREDENTIAL_SOURCE_BYOK,
    ),
    OPENROUTER_SELECTION_ALIAS_DEEPSEEK_V4_FLASH_41_MANAGED: LLMSelectionProfile(
        alias=OPENROUTER_SELECTION_ALIAS_DEEPSEEK_V4_FLASH_41_MANAGED,
        provider=LLM_PROVIDER_OPENROUTER,
        openrouter_model=OPENROUTER_MODEL_DEEPSEEK_V4_FLASH_41,
        openrouter_source=OPENROUTER_CREDENTIAL_SOURCE_MANAGED,
    ),
    OPENROUTER_SELECTION_ALIAS_DEEPSEEK_V4_FLASH_41_BYOK: LLMSelectionProfile(
        alias=OPENROUTER_SELECTION_ALIAS_DEEPSEEK_V4_FLASH_41_BYOK,
        provider=LLM_PROVIDER_OPENROUTER,
        openrouter_model=OPENROUTER_MODEL_DEEPSEEK_V4_FLASH_41,
        openrouter_source=OPENROUTER_CREDENTIAL_SOURCE_BYOK,
    ),
    OPENROUTER_SELECTION_ALIAS_GPT_6_LUNA_BYOK: LLMSelectionProfile(
        alias=OPENROUTER_SELECTION_ALIAS_GPT_6_LUNA_BYOK,
        provider=LLM_PROVIDER_OPENROUTER,
        openrouter_model=OPENROUTER_MODEL_GPT_6_LUNA,
        openrouter_source=OPENROUTER_CREDENTIAL_SOURCE_BYOK,
    ),
    **{
        preset.selection_alias: LLMSelectionProfile(
            alias=preset.selection_alias,
            provider=LLM_PROVIDER_OPENROUTER,
            openrouter_model=preset.openrouter_model,
            openrouter_source=OPENROUTER_CREDENTIAL_SOURCE_BYOK,
        )
        for preset in OPENROUTER_TRANSLATION_PRESETS
    },
}


LEGACY_PROFILE_BY_ALIAS: dict[str, LLMSelectionProfile] = {
    OPENROUTER_SELECTION_ALIAS_GEMMA4_MANAGED: PROFILE_BY_ALIAS[
        OPENROUTER_SELECTION_ALIAS_GEMMA4_26B_31B_MANAGED
    ],
    OPENROUTER_SELECTION_ALIAS_GEMMA4_BYOK: PROFILE_BY_ALIAS[
        OPENROUTER_SELECTION_ALIAS_GEMMA4_26B_31B_BYOK
    ],
    OPENROUTER_SELECTION_ALIAS_GEMMA4_31B_MANAGED: PROFILE_BY_ALIAS[
        OPENROUTER_SELECTION_ALIAS_GEMMA4_26B_31B_MANAGED
    ],
    OPENROUTER_SELECTION_ALIAS_GEMMA4_31B_BYOK: PROFILE_BY_ALIAS[
        OPENROUTER_SELECTION_ALIAS_GEMMA4_26B_31B_BYOK
    ],
    LEGACY_OPENROUTER_SELECTION_ALIAS_NONE_GEMMA_4_26B_A4B_IT: LLMSelectionProfile(
        alias=LEGACY_OPENROUTER_SELECTION_ALIAS_NONE_GEMMA_4_26B_A4B_IT,
        provider=LLM_PROVIDER_OPENROUTER,
        openrouter_model=OPENROUTER_MODEL_GEMMA_4_26B_A4B_IT,
        openrouter_models=(
            OPENROUTER_MODEL_GEMMA_4_26B_A4B_IT,
            OPENROUTER_MODEL_GEMMA_4_31B_IT,
        ),
        openrouter_source=OPENROUTER_CREDENTIAL_SOURCE_NONE,
    ),
    LEGACY_OPENROUTER_SELECTION_ALIAS_MANAGED_GEMMA_4_26B_A4B_IT: PROFILE_BY_ALIAS[
        OPENROUTER_SELECTION_ALIAS_GEMMA4_26B_31B_MANAGED
    ],
    LEGACY_OPENROUTER_SELECTION_ALIAS_BYOK_GEMMA_4_26B_A4B_IT: PROFILE_BY_ALIAS[
        OPENROUTER_SELECTION_ALIAS_GEMMA4_26B_31B_BYOK
    ],
    LEGACY_OPENROUTER_SELECTION_ALIAS_NONE_QWEN_35_FLASH_02_23: LLMSelectionProfile(
        alias=LEGACY_OPENROUTER_SELECTION_ALIAS_NONE_QWEN_35_FLASH_02_23,
        provider=LLM_PROVIDER_OPENROUTER,
        openrouter_model=OPENROUTER_MODEL_QWEN_35_FLASH_02_23,
        openrouter_source=OPENROUTER_CREDENTIAL_SOURCE_NONE,
    ),
    LEGACY_OPENROUTER_SELECTION_ALIAS_BYOK_QWEN_35_FLASH_02_23: LLMSelectionProfile(
        alias=LEGACY_OPENROUTER_SELECTION_ALIAS_BYOK_QWEN_35_FLASH_02_23,
        provider=LLM_PROVIDER_OPENROUTER,
        openrouter_model=OPENROUTER_MODEL_QWEN_35_FLASH_02_23,
        openrouter_source=OPENROUTER_CREDENTIAL_SOURCE_BYOK,
    ),
}


OPENROUTER_MAIN_SELECTION_ALIASES: tuple[str, ...] = (
    OPENROUTER_SELECTION_ALIAS_GEMMA4_26B_31B_MANAGED,
    OPENROUTER_SELECTION_ALIAS_GEMMA4_26B_31B_BYOK,
    OPENROUTER_SELECTION_ALIAS_QWEN35_FLASH_MANAGED,
    OPENROUTER_SELECTION_ALIAS_DEEPSEEK_V4_FLASH_41_MANAGED,
    OPENROUTER_SELECTION_ALIAS_QWEN35_FLASH_BYOK,
    OPENROUTER_SELECTION_ALIAS_DEEPSEEK_V4_FLASH_41_BYOK,
    OPENROUTER_SELECTION_ALIAS_GPT_6_LUNA_BYOK,
    *(preset.selection_alias for preset in OPENROUTER_TRANSLATION_PRESETS),
)


def get_openrouter_llm_profile(alias: str) -> LLMSelectionProfile | None:
    profile = PROFILE_BY_ALIAS.get(alias)
    if profile is not None:
        return profile
    return LEGACY_PROFILE_BY_ALIAS.get(alias)


def profile_for_alias(alias: str) -> LLMSelectionProfile:
    profile = get_openrouter_llm_profile(alias)
    if profile is None:
        raise KeyError(alias)
    return profile


def openrouter_alias_for_fields(
    *,
    model: str,
    source: str,
    models: tuple[str, ...] = (),
) -> str | None:
    if source == OPENROUTER_CREDENTIAL_SOURCE_NONE:
        return None
    if models == (
        OPENROUTER_MODEL_GEMMA_4_26B_A4B_IT,
        OPENROUTER_MODEL_GEMMA_4_31B_IT,
    ):
        if source == OPENROUTER_CREDENTIAL_SOURCE_MANAGED:
            return OPENROUTER_SELECTION_ALIAS_GEMMA4_26B_31B_MANAGED
        return OPENROUTER_SELECTION_ALIAS_GEMMA4_26B_31B_BYOK
    if model == OPENROUTER_MODEL_GEMMA_4_31B_IT:
        if source == OPENROUTER_CREDENTIAL_SOURCE_MANAGED:
            return OPENROUTER_SELECTION_ALIAS_GEMMA4_26B_31B_MANAGED
        return OPENROUTER_SELECTION_ALIAS_GEMMA4_26B_31B_BYOK
    if model == OPENROUTER_MODEL_QWEN_35_FLASH_02_23:
        if source == OPENROUTER_CREDENTIAL_SOURCE_MANAGED:
            return OPENROUTER_SELECTION_ALIAS_QWEN35_FLASH_MANAGED
        return OPENROUTER_SELECTION_ALIAS_QWEN35_FLASH_BYOK
    if model == OPENROUTER_MODEL_DEEPSEEK_V4_FLASH_41:
        if source == OPENROUTER_CREDENTIAL_SOURCE_MANAGED:
            return OPENROUTER_SELECTION_ALIAS_DEEPSEEK_V4_FLASH_41_MANAGED
        return OPENROUTER_SELECTION_ALIAS_DEEPSEEK_V4_FLASH_41_BYOK
    if model == OPENROUTER_MODEL_GEMMA_4_26B_A4B_IT:
        if source == OPENROUTER_CREDENTIAL_SOURCE_MANAGED:
            return OPENROUTER_SELECTION_ALIAS_GEMMA4_26B_31B_MANAGED
        return OPENROUTER_SELECTION_ALIAS_GEMMA4_26B_31B_BYOK
    if model == OPENROUTER_MODEL_GPT_6_LUNA:
        return (
            OPENROUTER_SELECTION_ALIAS_GPT_6_LUNA_BYOK
            if source == OPENROUTER_CREDENTIAL_SOURCE_BYOK
            else None
        )
    preset = OPENROUTER_PRESET_BY_OPENROUTER_MODEL.get(model)
    if preset is not None:
        return preset.selection_alias if source == OPENROUTER_CREDENTIAL_SOURCE_BYOK else None
    return None


def get_openrouter_selection_alias_for_model_and_source(
    llm_model: str,
    selected_source: str,
) -> str | None:
    return openrouter_alias_for_fields(model=llm_model, source=selected_source)


LEGACY_OPENROUTER_MODEL_BY_VALUE: dict[str, str] = {
    "deepseek/deepseek-v4.1-flash": OPENROUTER_MODEL_DEEPSEEK_V4_FLASH_41,
}


def normalize_legacy_openrouter_model(value: object) -> object:
    if isinstance(value, str):
        stripped = value.strip()
        return LEGACY_OPENROUTER_MODEL_BY_VALUE.get(stripped, stripped)
    return value
