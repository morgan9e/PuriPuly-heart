from __future__ import annotations

import json
import logging
import os
import re
import wave
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from threading import Lock
from typing import Final
from uuid import UUID

import numpy as np

from puripuly_heart.core.audio.ownership import OwnedVadEvent
from puripuly_heart.core.vad.gating import SpeechChunk, SpeechEnd, SpeechStart

logger = logging.getLogger(__name__)

RECENT_RECORDINGS_LIMIT: Final = 100
RECORDING_SAMPLE_RATE_HZ: Final = 16000
_MAX_CLIP_SAMPLES: Final = 120 * RECORDING_SAMPLE_RATE_HZ
_MAX_OPEN_CLIPS: Final = 4
_MAX_LINKS: Final = 1000
_INDEX_NAME: Final = "index.json"
_CLIP_NAME: Final = re.compile(
    r"\d{8}-\d{6}-\d{6}_([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})\.wav"
)


def recordings_dir(settings_path: Path) -> Path:
    return Path(settings_path).parent / "recordings"


def _clips(directory: Path) -> list[Path]:
    try:
        return sorted(path for path in directory.iterdir() if _CLIP_NAME.fullmatch(path.name))
    except OSError:
        return []


def _load_links(directory: Path) -> dict[str, list[str]]:
    try:
        data = json.loads((directory / _INDEX_NAME).read_text(encoding="utf-8"))
    except OSError, ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    return {
        key: [item for item in value if isinstance(item, str)]
        for key, value in data.items()
        if isinstance(value, list)
    }


def _resolve(links: dict[str, list[str]], utterance_id: str) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    pending = [utterance_id]
    while pending:
        current = pending.pop(0)
        if current in seen:
            continue
        seen.add(current)
        result.append(current)
        pending[:0] = links.get(current, [])
    return result


def recordings_for(directory: Path, utterance_id: str) -> list[Path]:
    by_id = {path.stem.split("_", 1)[1]: path for path in _clips(directory)}
    if not by_id:
        return []
    return sorted(
        by_id[key] for key in _resolve(_load_links(directory), utterance_id) if key in by_id
    )


class RecentRecordings:
    def __init__(self, directory: Path, *, limit: int = RECENT_RECORDINGS_LIMIT) -> None:
        self.directory = directory
        self.limit = limit
        self._enabled = False
        self._applied: bool | None = None
        self._open: OrderedDict[UUID, list[np.ndarray]] = OrderedDict()
        self._links: OrderedDict[str, list[str]] = OrderedDict()
        self._links_loaded = False
        self._lock = Lock()
        self._writer = ThreadPoolExecutor(max_workers=1, thread_name_prefix="recent-recordings")

    def apply(self, enabled: bool) -> None:
        if enabled == self._applied:
            return
        self._applied = enabled
        self._enabled = enabled
        if not enabled:
            self._open.clear()
            self._submit(self._clear)

    def observe(self, event: object) -> None:
        if not self._enabled:
            return
        try:
            self._collect(event)
        except Exception as exc:
            logger.warning("[Recordings] capture failed: %s", type(exc).__name__)

    def _collect(self, event: object) -> None:
        if isinstance(event, OwnedVadEvent):
            event = event.event
        if isinstance(event, SpeechStart):
            self._open[event.utterance_id] = [_pcm16(event.pre_roll), _pcm16(event.chunk)]
            while len(self._open) > _MAX_OPEN_CLIPS:
                self._open.popitem(last=False)
        elif isinstance(event, SpeechChunk):
            parts = self._open.get(event.utterance_id)
            if parts is not None and sum(part.size for part in parts) < _MAX_CLIP_SAMPLES:
                parts.append(_pcm16(event.chunk))
        elif isinstance(event, SpeechEnd):
            parts = self._open.pop(event.utterance_id, None)
            if parts:
                self._submit(self._save, event.utterance_id, datetime.now(), parts)

    def link(self, output_id: UUID, source_ids: tuple[UUID, ...]) -> None:
        if not self._enabled:
            return
        sources = [str(source) for source in source_ids if source != output_id]
        if sources:
            self._submit(self._save_links, str(output_id), sources)

    def close(self) -> None:
        self._open.clear()
        self._writer.shutdown(wait=True)

    def _submit(self, action, *args) -> None:
        def run() -> None:
            try:
                with self._lock:
                    action(*args)
            except OSError as exc:
                logger.warning("[Recordings] write failed: %s", type(exc).__name__)

        try:
            self._writer.submit(run)
        except RuntimeError:
            pass

    def _save(self, utterance_id: UUID, ended_at: datetime, parts: list[np.ndarray]) -> None:
        if not self._enabled:
            return
        self.directory.mkdir(parents=True, exist_ok=True)
        target = self.directory / f"{ended_at:%Y%m%d-%H%M%S-%f}_{utterance_id}.wav"
        temporary = target.with_suffix(".part")
        with wave.open(str(temporary), "wb") as output:
            output.setnchannels(1)
            output.setsampwidth(2)
            output.setframerate(RECORDING_SAMPLE_RATE_HZ)
            output.writeframes(np.concatenate(parts)[:_MAX_CLIP_SAMPLES].tobytes())
        os.replace(temporary, target)
        for path in _clips(self.directory)[: -self.limit]:
            path.unlink(missing_ok=True)

    def _save_links(self, output_id: str, sources: list[str]) -> None:
        if not self._enabled:
            return
        if not self._links_loaded:
            self._links.update(_load_links(self.directory))
            self._links_loaded = True
        merged = list(dict.fromkeys([*self._links.get(output_id, []), *sources]))
        if merged == self._links.get(output_id):
            return
        self._links[output_id] = merged
        self._links.move_to_end(output_id)
        while len(self._links) > _MAX_LINKS:
            self._links.popitem(last=False)
        self.directory.mkdir(parents=True, exist_ok=True)
        temporary = self.directory / f"{_INDEX_NAME}.part"
        temporary.write_text(json.dumps(self._links), encoding="utf-8")
        os.replace(temporary, self.directory / _INDEX_NAME)

    def _clear(self) -> None:
        self._links.clear()
        self._links_loaded = False
        for path in (
            *_clips(self.directory),
            *self.directory.glob("*_*.part"),
            self.directory / _INDEX_NAME,
            self.directory / f"{_INDEX_NAME}.part",
        ):
            path.unlink(missing_ok=True)
        try:
            self.directory.rmdir()
        except OSError:
            pass


def _pcm16(samples: np.ndarray) -> np.ndarray:
    values = np.nan_to_num(np.asarray(samples, dtype=np.float32).reshape(-1))
    return (np.clip(values, -1.0, 1.0) * 32767.0).astype("<i2")


__all__ = [
    "RECENT_RECORDINGS_LIMIT",
    "RECORDING_SAMPLE_RATE_HZ",
    "RecentRecordings",
    "recordings_dir",
    "recordings_for",
]
