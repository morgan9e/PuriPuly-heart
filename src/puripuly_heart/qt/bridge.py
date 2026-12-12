from __future__ import annotations

import asyncio
import json
import os
import secrets
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Coroutine
from concurrent.futures import Future
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Signal

from puripuly_heart.cli.transport import ControlTransportError, follow, request
from puripuly_heart.core.control_instance import InstanceRecord, discover
from puripuly_heart.runtime_layout import current_runtime_layout

EVENT_TOPICS = [
    "operation",
    "auth",
    "settings",
    "capture",
    "transcript",
    "translation",
    "session_state_changed",
    "error",
    "gap",
]
HOST_START_TIMEOUT_S = 120.0
RECONNECT_DELAY_S = 2.0

Done = Callable[[Any, BaseException | None], None]


class ControlBridge(QObject):
    attached = Signal(dict)
    detached = Signal(str)
    launching = Signal()
    event = Signal(dict)
    _deliver = Signal(object, object, object)

    def __init__(self, settings_path: Path, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.settings_path = settings_path
        self.record: InstanceRecord | None = None
        self.launched_by_client = False
        self._launch_requested = True
        self._closing = False
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(
            target=self._loop.run_forever, name="puripuly-qt-control", daemon=True
        )
        self._attach_task: Future | None = None
        self._deliver.connect(self._on_deliver)

    def start(self) -> None:
        self._thread.start()
        self._attach_task = self._schedule(self._attach_loop())

    def close(self) -> None:
        self._closing = True
        if self._attach_task is not None:
            self._attach_task.cancel()
        self._loop.call_soon_threadsafe(self._loop.stop)

    def request_launch(self) -> None:
        self._launch_requested = True
        if self._attach_task is None or self._attach_task.done():
            self._attach_task = self._schedule(self._attach_loop())

    def query(self, name: str, values: dict | None = None, done: Done | None = None) -> None:
        self._schedule(self._request("query", {"name": name, "values": values or {}}), done)

    def submit(
        self,
        name: str,
        values: dict,
        done: Done | None = None,
        *,
        expected_revision: int | None = None,
    ) -> None:
        self._schedule(self._submit(name, values, expected_revision), done)

    def _schedule(self, coro: Coroutine, done: Done | None = None) -> Future:
        future = asyncio.run_coroutine_threadsafe(coro, self._loop)
        if done is not None:
            future.add_done_callback(lambda f: self._deliver.emit(done, *_outcome(f)))
        return future

    def _on_deliver(self, done: Done, result: Any, error: BaseException | None) -> None:
        done(result, error)

    async def _request(self, method: str, arguments: dict, timeout: float = 30.0) -> dict:
        record = self.record
        if record is None:
            raise ControlTransportError("instance_unavailable", "PuriPuly is not running")
        return await request(record, method, arguments, timeout=timeout)

    async def _submit(self, name: str, values: dict, expected_revision: int | None) -> dict:
        receipt = await self._request(
            "submit",
            {
                "name": name,
                "values": values,
                "request_id": secrets.token_hex(16),
                "expected_revision": expected_revision,
            },
        )
        while not receipt.get("terminal"):
            receipt = await self._request(
                "wait", {"operation_id": receipt["operation_id"], "timeout": 25}, timeout=35
            )
        return receipt

    async def _attach_loop(self) -> None:
        while not self._closing:
            try:
                record = await asyncio.to_thread(discover, self.settings_path)
                if record is None:
                    if not self._launch_requested:
                        self.record = None
                        self.detached.emit("PuriPuly is not running")
                        return
                    self._launch_requested = False
                    self.launching.emit()
                    record = await self._launch_host()
                    self.launched_by_client = True
                self._launch_requested = False
                status = await request(
                    record, "query", {"name": "app.status", "values": {}}, timeout=10
                )
                self.record = record
                self.attached.emit(status)
                async for event in follow(
                    record,
                    {
                        "topics": EVENT_TOPICS,
                        "include_transcripts": True,
                        "include_translations": True,
                    },
                ):
                    self.event.emit(event)
                raise ControlTransportError("connection_lost", "Event stream ended")
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.record = None
                if self._closing:
                    return
                self.detached.emit(_describe(exc))
                await asyncio.sleep(RECONNECT_DELAY_S)

    async def _launch_host(self) -> InstanceRecord:
        layout = current_runtime_layout()
        fd, filename = tempfile.mkstemp(prefix="puripuly-qt-ready-", suffix=".json")
        os.close(fd)
        ready = Path(filename)
        ready.unlink()
        module = "product_bootstrap" if layout.host_kind == "native" else "puripuly_heart.main"
        argv = [
            str(layout.python_executable),
            "-m",
            module,
            "run-headless",
            "--config",
            str(self.settings_path),
            "--ready-file",
            str(ready),
        ]
        options: dict[str, Any] = {
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
            "close_fds": True,
        }
        if layout.host_kind == "native":
            options["env"] = layout.python_child_environment()
        if sys.platform == "win32":
            options["creationflags"] = (
                subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
            )
        else:
            options["start_new_session"] = True
        try:
            process = subprocess.Popen(argv, **options)
            deadline = time.monotonic() + HOST_START_TIMEOUT_S
            while time.monotonic() < deadline:
                if ready.exists():
                    status = json.loads(ready.read_text(encoding="utf-8"))
                    if status.get("state") != "ready":
                        raise ControlTransportError(
                            "startup_failed",
                            f"PuriPuly failed to start ({status.get('reason', 'unknown')})",
                        )
                    record = await asyncio.to_thread(discover, self.settings_path)
                    if record is None or record.instance_id != status.get("instance_id"):
                        raise ControlTransportError(
                            "startup_failed", "Started host did not match discovery"
                        )
                    return record
                if process.poll() is not None:
                    raise ControlTransportError(
                        "startup_failed", f"PuriPuly exited during startup ({process.returncode})"
                    )
                await asyncio.sleep(0.1)
            raise ControlTransportError("startup_unknown", "PuriPuly did not start in time")
        finally:
            ready.unlink(missing_ok=True)


def _outcome(future: Future) -> tuple[Any, BaseException | None]:
    if future.cancelled():
        return None, asyncio.CancelledError()
    error = future.exception()
    if error is not None:
        return None, error
    return future.result(), None


def _describe(error: BaseException) -> str:
    if isinstance(error, ControlTransportError):
        return f"{error} ({error.code})"
    return f"{type(error).__name__}: {error}"


def describe_error(error: BaseException | None) -> str:
    return "" if error is None else _describe(error)


def receipt_message(receipt: dict) -> str:
    status = str(receipt.get("status", "unknown"))
    error = receipt.get("error")
    if isinstance(error, dict):
        detail = error.get("message") or error.get("code")
        if detail:
            return f"{status}: {detail}"
    reason = receipt.get("reason") or receipt.get("failure_reason")
    return f"{status}: {reason}" if reason else status
