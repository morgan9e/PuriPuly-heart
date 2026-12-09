from __future__ import annotations

import pytest

from puripuly_heart.app.ports.settings_view import TranslationContextSettingsIntent
from puripuly_heart.app.services.settings.settings_application import (
    general_settings_snapshot,
    materialize_immediate_settings_intent,
)
from puripuly_heart.app.wiring.wiring_provider_runtime import (
    project_translation_runtime_settings,
)
from puripuly_heart.app.wiring.wiring_translation_runtime_configuration import (
    build_translation_runtime_config,
)
from puripuly_heart.config.settings_vnext import serialization
from puripuly_heart.config.settings_vnext.schema import (
    AppSettingsVNext,
    IntegratedContextIntent,
)
from puripuly_heart.core.clock import FakeClock
from puripuly_heart.core.orchestrator.channel_runtime import ChannelRuntime
from puripuly_heart.core.orchestrator.context import ContextResolver
from puripuly_heart.core.translation_context_level import (
    DEFAULT_TRANSLATION_CONTEXT_LEVEL,
    TranslationContextLevel,
)


def _runtime_config(level: TranslationContextLevel):
    settings = materialize_immediate_settings_intent(
        AppSettingsVNext(),
        TranslationContextSettingsIntent(level),
    )
    return build_translation_runtime_config(project_translation_runtime_settings(settings))


def _context_texts(level: TranslationContextLevel, ages: list[float]) -> list[str]:
    now = 1000.0
    runtime = ChannelRuntime(channel="self")
    other = ChannelRuntime(channel="peer")
    for index, age in enumerate(ages):
        runtime.remember_context(
            f"line {index}",
            timestamp=now - age,
            source_language="en",
            target_language="ko",
        )
    resolver = ContextResolver(clock=FakeClock(now))
    entries = resolver.snapshot_integrated(
        runtime=runtime,
        other_runtime=other,
        source_language="en",
        other_source_language="en",
        configuration=_runtime_config(level),
    )
    return [entry.text for entry in entries]


def test_default_level_keeps_previous_limits() -> None:
    config = _runtime_config(DEFAULT_TRANSLATION_CONTEXT_LEVEL)

    assert DEFAULT_TRANSLATION_CONTEXT_LEVEL == "normal"
    assert config.integrated_context_time_window_s == 60.0
    assert config.integrated_context_max_entries == 4


@pytest.mark.parametrize(
    ("level", "expected"),
    [
        ("off", []),
        ("normal", ["line 5", "line 6", "line 7", "line 8"]),
        ("more", ["line 1", "line 2", "line 3", "line 4", "line 5", "line 6", "line 7", "line 8"]),
    ],
)
def test_level_controls_which_past_lines_are_sent(
    level: TranslationContextLevel, expected: list[str]
) -> None:
    ages = [150.0, 110.0, 100.0, 90.0, 80.0, 50.0, 40.0, 20.0, 5.0]

    assert _context_texts(level, ages) == expected


def test_level_round_trips_and_reaches_settings_view() -> None:
    settings = materialize_immediate_settings_intent(
        AppSettingsVNext(),
        TranslationContextSettingsIntent("more"),
    )

    restored = serialization.from_dict(serialization.to_dict(settings))

    assert restored.intent.integrated_context.level == "more"
    assert general_settings_snapshot(restored).translation_context_level == "more"


def test_missing_or_unknown_level_uses_default() -> None:
    data = serialization.to_dict(AppSettingsVNext())
    del data["intent"]["integrated_context"]["level"]

    restored = serialization.from_dict(data)

    assert restored.intent.integrated_context.level == DEFAULT_TRANSLATION_CONTEXT_LEVEL
    assert IntegratedContextIntent(level="lots").level == DEFAULT_TRANSLATION_CONTEXT_LEVEL
