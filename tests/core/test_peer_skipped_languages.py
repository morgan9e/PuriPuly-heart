from __future__ import annotations

import asyncio
from dataclasses import replace

import pytest

from puripuly_heart.app.ports.settings_view import PeerSkippedLanguagesIntent
from puripuly_heart.app.services.settings.settings_application import (
    general_settings_snapshot,
    materialize_immediate_settings_intent,
)
from puripuly_heart.app.wiring.wiring_provider_runtime import (
    project_translation_runtime_settings_from_vnext,
)
from puripuly_heart.app.wiring.wiring_translation_runtime_configuration import (
    build_translation_runtime_config,
)
from puripuly_heart.config.settings_vnext import serialization
from puripuly_heart.config.settings_vnext.schema import AppSettingsVNext
from puripuly_heart.core.orchestrator.configuration import TranslationRuntimeConfig
from puripuly_heart.core.stt.backend import STTProviderTurnIdentity, STTProviderTurnUpdate
from puripuly_heart.domain.events import STTFinalEvent
from puripuly_heart.domain.models import FinalLanguageRun
from puripuly_heart.domain.readings import ReadingContext
from tests.core.test_peer_caption_lifecycle import idle, setup, transcript
from tests.helpers.translation_owners import owned_peer_speech_end
from tests.providers.test_soniox_bounded_delivery import engine_fixture, message, wait_until


async def _say(harness, order, *runs, reading_context=ReadingContext()):
    text = "".join(text for text, _ in runs)
    item = replace(
        transcript(text, order, final=True),
        final_language_runs=tuple(FinalLanguageRun(text, language) for text, language in runs),
        reading_context=reading_context,
    )
    await harness.peer_owner.handle_stt_event(STTFinalEvent(item.utterance_id, item))
    await idle(harness)


def _ui(harness):
    events = []
    while not harness.ui_events.empty():
        events.append(harness.ui_events.get_nowait())
    return events


@pytest.mark.asyncio
@pytest.mark.parametrize("cloud", [True, False], ids=["cloud", "local"])
async def test_skipped_language_is_neither_translated_nor_shown(cloud, monkeypatch):
    harness, backend, events, _clock = setup()
    if cloud:
        monkeypatch.setattr(type(harness.peer_owner), "_current_provider_id", lambda _: "soniox")
    harness.replace_configuration(peer_source_mode="auto", peer_skipped_languages=("ko", "zh-CN"))
    try:
        await harness.start()
        _ui(harness)
        await _say(harness, 1, ("안녕하세요.", "ko"))
        await _say(harness, 2, ("你好。", "zh"))
        assert backend.calls == []
        assert events == []
        assert _ui(harness) == []
        assert harness.peer_runtime.translation_history == []

        await _say(harness, 3, ("こんにちは。", "ja"))
        assert [request.text for request in backend.calls] == ["こんにちは。"]
        assert events
        await _say(harness, 4, ("unknown", ""))
        assert backend.calls[-1].text == "unknown"
    finally:
        await harness.stop()


@pytest.mark.asyncio
@pytest.mark.parametrize("cloud", [True, False], ids=["cloud", "local"])
async def test_only_the_skipped_part_of_mixed_speech_is_dropped(cloud, monkeypatch):
    harness, backend, _events, _clock = setup()
    if cloud:
        monkeypatch.setattr(type(harness.peer_owner), "_current_provider_id", lambda _: "soniox")
    harness.replace_configuration(peer_source_mode="auto", peer_skipped_languages=("ko",))
    try:
        await harness.start()
        await _say(harness, 1, ("안녕하세요. ", "ko"), ("How are you?", "en"))
        assert [request.text.strip() for request in backend.calls] == ["How are you?"]
    finally:
        await harness.stop()


@pytest.mark.asyncio
async def test_language_reported_only_for_the_whole_utterance_is_used():
    harness, backend, _events, _clock = setup()
    harness.replace_configuration(peer_source_mode="auto", peer_skipped_languages=("ko",))
    try:
        await harness.start()
        await _say(harness, 1, ("안녕", ""), reading_context=ReadingContext(detected_language="ko"))
        assert backend.calls == []
    finally:
        await harness.stop()


@pytest.mark.asyncio
async def test_live_preview_hides_the_skipped_language():
    harness, backend, events, clock = setup()
    harness.replace_configuration(peer_source_mode="auto", peer_skipped_languages=("ko",))
    try:
        await harness.start()
        item = transcript("", 1)
        owned = owned_peer_speech_end(item.utterance_id, speech_end_at=9)
        segment = replace(
            owned.segment, settings=replace(owned.segment.settings, provider_id="soniox")
        )
        identity = STTProviderTurnIdentity(segment.identity, "epoch", "turn", ("soniox",))

        async def hear(sequence, *runs):
            await harness.peer_owner.handle_provider_update(
                STTProviderTurnUpdate(
                    identity,
                    sequence,
                    "provisional",
                    "replace",
                    "".join(text for text, _ in runs),
                    final_language_runs=tuple(FinalLanguageRun(*run) for run in runs),
                    observed_at=clock.now(),
                )
            )
            clock.advance(5)
            await harness.peer_owner.cloud_captions.check_previews()
            await idle(harness)

        await hear(1, ("오늘 날씨가 정말 좋네요", "ko"))
        assert backend.calls == []
        assert events == []
        await hear(2, ("오늘 날씨가 정말 좋네요 ", "ko"), ("so let us go outside", "en"))
        await hear(3, ("오늘 날씨가 정말 좋네요 ", "ko"), ("so let us go outside", "en"))
        assert [request.text for request in backend.calls] == ["so let us go outside"]
    finally:
        await harness.stop()


def test_skipping_needs_automatic_detection():
    config = TranslationRuntimeConfig(peer_skipped_languages=("ko", "zh-TW"))
    assert not config.peer_language_is_skipped("ko")
    automatic = replace(config, peer_source_mode="auto")
    assert automatic.peer_language_is_skipped("ko-KR")
    assert automatic.peer_language_is_skipped("zh")
    assert not automatic.peer_language_is_skipped("en")
    assert not automatic.peer_language_is_skipped("")


def test_setting_round_trips_and_reaches_the_runtime():
    settings = AppSettingsVNext()
    assert settings.intent.languages.peer_skipped_languages == []
    old = serialization.to_dict(settings)
    old["intent"]["languages"].pop("peer_skipped_languages")
    assert serialization.from_dict(old).intent.languages.peer_skipped_languages == []

    updated = materialize_immediate_settings_intent(
        settings, PeerSkippedLanguagesIntent(("ko", "en"))
    )
    loaded = serialization.from_dict(serialization.to_dict(updated))
    assert loaded.intent.languages.peer_skipped_languages == ["ko", "en"]
    assert general_settings_snapshot(loaded).peer_skipped_languages == ("ko", "en")
    runtime = build_translation_runtime_config(
        project_translation_runtime_settings_from_vnext(loaded)
    )
    assert runtime.peer_skipped_languages == ("ko", "en")


@pytest.mark.asyncio
async def test_soniox_live_updates_carry_the_detected_language():
    received = []
    engine, sessions, sockets, _ledger, end = await engine_fixture(received.append)
    ending = asyncio.create_task(engine.handle_owned_vad_event(end))
    try:
        await wait_until(lambda: sessions[0]._event_projection.sealed)
        sockets[0].push(
            message(
                [
                    {"text": "안녕 ", "language": "ko", "is_final": True},
                    {"text": "hello ", "language": "en", "is_final": False},
                    {"text": "there", "language": "en", "is_final": False},
                ]
            )
        )
        await wait_until(
            lambda: any(getattr(event, "stability", "") == "provisional" for event in received)
        )
        update = next(event for event in received if event.stability == "provisional")
        assert [(run.text, run.language) for run in update.final_language_runs] == [
            ("안녕 ", "ko"),
            ("hello there", "en"),
        ]
    finally:
        ending.cancel()
        await asyncio.gather(ending, return_exceptions=True)
        await engine.close()
