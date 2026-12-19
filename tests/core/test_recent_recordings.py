from __future__ import annotations

import asyncio
import wave
from dataclasses import replace
from pathlib import Path
from uuid import UUID, uuid4

import numpy as np
import pytest

from puripuly_heart.app.adapters.self_capture.self_capture_vad_sink import (
    SelfCaptureVadSinkAdapter,
)
from puripuly_heart.app.ports.settings_view import KeepRecordingsSettingsIntent
from puripuly_heart.app.services.settings.settings_application import (
    general_settings_snapshot,
    materialize_immediate_settings_intent,
)
from puripuly_heart.config.settings_vnext import serialization
from puripuly_heart.config.settings_vnext.schema import AppSettingsVNext
from puripuly_heart.core.audio.recent_recordings import RecentRecordings, recordings_for
from puripuly_heart.core.vad.gating import SpeechChunk, SpeechEnd, SpeechStart
from puripuly_heart.domain.events import STTFinalEvent, UIEventType
from puripuly_heart.domain.models import Transcript
from tests.core.test_self_translation_low_latency import (
    FakeClock,
    FakeLLMProvider,
    FakeOscQueue,
)
from tests.helpers.translation_owners import compose_translation_test_harness


def _events(utterance_id: UUID, level: float = 0.5) -> list[object]:
    chunk = np.full(512, level, dtype=np.float32)
    return [
        SpeechStart(utterance_id, pre_roll=chunk, chunk=chunk),
        SpeechChunk(utterance_id, chunk=chunk),
        SpeechEnd(utterance_id),
    ]


def _speak(recordings: RecentRecordings, utterance_id: UUID) -> None:
    for event in _events(utterance_id):
        recordings.observe(event)


def test_clip_contains_preroll_and_speech(tmp_path: Path) -> None:
    folder = tmp_path / "recordings"
    recordings = RecentRecordings(folder)
    recordings.apply(True)
    utterance_id = uuid4()
    _speak(recordings, utterance_id)
    recordings.close()

    (clip,) = recordings_for(folder, str(utterance_id))
    with wave.open(str(clip), "rb") as source:
        assert (source.getnchannels(), source.getsampwidth(), source.getframerate()) == (
            1,
            2,
            16000,
        )
        assert source.getnframes() == 512 * 3


def test_only_the_newest_clips_are_kept(tmp_path: Path) -> None:
    recordings = RecentRecordings(tmp_path / "recordings", limit=3)
    recordings.apply(True)
    ids = [uuid4() for _ in range(5)]
    for utterance_id in ids:
        _speak(recordings, utterance_id)
    recordings.close()

    found = [bool(recordings_for(recordings.directory, str(key))) for key in ids]
    assert found == [False, False, True, True, True]


def test_disabled_writes_nothing_and_turning_off_deletes_only_own_files(tmp_path: Path) -> None:
    folder = tmp_path / "recordings"
    recordings = RecentRecordings(folder)
    recordings.apply(False)
    _speak(recordings, uuid4())
    recordings.close()
    assert not folder.exists()

    recordings = RecentRecordings(folder)
    recordings.apply(True)
    _speak(recordings, uuid4())
    recordings.link(uuid4(), (uuid4(),))
    recordings.apply(True)
    recordings.close()
    assert len(list(folder.iterdir())) == 2
    (folder / "mine.wav").write_bytes(b"keep")

    recordings = RecentRecordings(folder)
    recordings.apply(False)
    recordings.close()
    assert [path.name for path in folder.iterdir()] == ["mine.wav"]


def test_links_survive_restart_and_follow_chains(tmp_path: Path) -> None:
    folder = tmp_path / "recordings"
    first, second, middle, line = (uuid4() for _ in range(4))
    recordings = RecentRecordings(folder)
    recordings.apply(True)
    _speak(recordings, first)
    _speak(recordings, second)
    recordings.link(middle, (first,))
    recordings.close()

    recordings = RecentRecordings(folder)
    recordings.apply(True)
    recordings.link(line, (middle, second))
    recordings.close()
    clips = recordings_for(folder, str(line))
    assert [path.stem.split("_", 1)[1] for path in clips] == [str(first), str(second)]


@pytest.mark.asyncio
async def test_recording_failures_do_not_stop_capture(tmp_path: Path) -> None:
    class Runtime:
        def __init__(self) -> None:
            self.events: list[object] = []

        async def handle_vad_event(self, event: object) -> None:
            self.events.append(event)

    blocked = tmp_path / "recordings"
    blocked.write_text("a file is in the way")
    recordings = RecentRecordings(blocked)
    recordings.apply(True)
    runtime = Runtime()
    sink = SelfCaptureVadSinkAdapter(runtime_provider=lambda: runtime, observer=recordings.observe)
    events = _events(uuid4())
    events[1] = replace(events[1], chunk=np.array(["broken"]))
    for event in events:
        await sink.handle_vad_event(event)
    recordings.close()
    assert runtime.events == events


@pytest.mark.asyncio
async def test_low_latency_line_finds_the_clips_it_was_made_from(tmp_path: Path) -> None:
    clock = FakeClock(initial_time=10.0)
    recordings = RecentRecordings(tmp_path / "recordings")
    recordings.apply(True)
    harness = compose_translation_test_harness(
        stt=None,
        llm=FakeLLMProvider(delay_s=0.0),
        osc=FakeOscQueue(),
        clock=clock,
        low_latency_mode=True,
        low_latency_finalize_wait_ms=0,
    )
    harness.self_owner.source_link_sink = recordings.link
    utterance_id = uuid4()
    line = None
    try:
        for event in _events(utterance_id):
            recordings.observe(event)
        transcript = Transcript(
            utterance_id=utterance_id, text="hello", is_final=True, created_at=clock.now()
        )
        await harness.dispatch_stt_event(
            STTFinalEvent(utterance_id=utterance_id, transcript=transcript)
        )
        await harness.self_owner.handle_vad_event(SpeechEnd(utterance_id))
        while line is None:
            event = await asyncio.wait_for(harness.ui_events.get(), timeout=3.0)
            if event.type == UIEventType.SELF_TURN_UPDATED:
                line = event.utterance_id
    finally:
        await harness.stop()
    recordings.close()

    assert line != utterance_id
    (clip,) = recordings_for(recordings.directory, str(line))
    assert clip.stem.endswith(str(utterance_id))


def test_setting_defaults_off_and_round_trips() -> None:
    settings = AppSettingsVNext()
    assert settings.intent.ui.keep_recordings is False
    legacy = serialization.to_dict(settings)
    legacy["intent"]["ui"].pop("keep_recordings")
    assert serialization.from_dict(legacy).intent.ui.keep_recordings is False

    enabled = materialize_immediate_settings_intent(settings, KeepRecordingsSettingsIntent(True))
    assert general_settings_snapshot(enabled).keep_recordings is True
    loaded = serialization.from_dict(serialization.to_dict(enabled))
    assert loaded.intent.ui.keep_recordings is True
