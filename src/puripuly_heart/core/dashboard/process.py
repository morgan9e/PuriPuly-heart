from __future__ import annotations

import asyncio
import json
import os
import subprocess
import tempfile
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Literal, Protocol, cast

from puripuly_heart.core.lifecycle import LifecycleScope
from puripuly_heart.core.overlay.manifest import OverlayLaunchManifest
from puripuly_heart.core.overlay.process_adapter import _AsyncioOverlayProcess
from puripuly_heart.core.overlay.process_runners import DefaultOverlayProcessRunner
from puripuly_heart.core.owned_thread import run_owned_thread_call, wait_for_owned_future

from .bridge import DashboardBridge

GenerationOutcome = Literal["stopped", "steamvr_stopped", "failed"]


class DashboardProcess(Protocol):
    @property
    def pid(self) -> int | None: ...

    @property
    def returncode(self) -> int | None: ...

    async def wait_for_exit(self) -> int | None: ...

    async def terminate(self) -> None: ...

    async def finish_readers(self) -> None: ...


class DashboardProcessRunner:
    def __init__(self, executable_path: Path | None = None) -> None:
        self.executable_path = executable_path

    def prepare(self) -> Path:
        return DefaultOverlayProcessRunner(executable_path=self.executable_path).prepare(
            cast(OverlayLaunchManifest, {})
        )

    async def spawn(
        self, executable: Path, manifest_path: Path, *, task_factory: Callable
    ) -> DashboardProcess:
        kwargs: dict = {}
        if os.name == "nt":
            kwargs["creationflags"] = (
                subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS
            )
        process = await asyncio.create_subprocess_exec(
            str(executable),
            "--role",
            "dashboard",
            "--config",
            str(manifest_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            **kwargs,
        )
        return _AsyncioOverlayProcess(process=process, task_factory=task_factory)


class DashboardSupervisor:
    def __init__(
        self,
        *,
        bridge: DashboardBridge,
        steamvr_running: Callable[[], Awaitable[bool]],
        diagnostic: Callable[[str, dict], None],
        thumbnail_path: Callable[[], Path | None] = lambda: None,
        runner: DashboardProcessRunner | None = None,
        poll_interval: float = 3.0,
        startup_timeout: float = 15.0,
        shutdown_timeout: float = 3.0,
        steamvr_exit_timeout: float = 60.0,
        failure_limit: int = 3,
        temporary_root: Path | None = None,
    ) -> None:
        self.bridge = bridge
        self._steamvr_running = steamvr_running
        self._diagnostic = diagnostic
        self._thumbnail_path = thumbnail_path
        self._runner = runner or DashboardProcessRunner()
        self._poll_interval = poll_interval
        self._startup_timeout = startup_timeout
        self._shutdown_timeout = shutdown_timeout
        self._steamvr_exit_timeout = steamvr_exit_timeout
        self._failure_limit = failure_limit
        self._temporary_root = temporary_root
        self._scope = LifecycleScope("DashboardSupervisor")
        self._stop = asyncio.Event()
        self._task: asyncio.Task | None = None
        self._reader_sequence = 0
        self.process: DashboardProcess | None = None
        self.generation = 0
        self.failures = 0
        self.last_outcome: GenerationOutcome | None = None

    @property
    def pid(self) -> int | None:
        return getattr(self.process, "pid", None)

    async def start(self) -> None:
        if self._stop.is_set() or self._task is not None and not self._task.done():
            return
        await self.bridge.start()
        self._task = self._scope.create_task(self._run(), name="supervise")

    async def _pause(self, seconds: float) -> bool:
        try:
            await asyncio.wait_for(self._stop.wait(), timeout=seconds)
        except TimeoutError:
            return False
        return True

    async def _run(self) -> None:
        while not self._stop.is_set():
            if not await self._steamvr_running():
                self.failures = 0
                if await self._pause(self._poll_interval):
                    return
                continue
            if self.failures >= self._failure_limit:
                if await self._pause(self._poll_interval):
                    return
                continue
            outcome = await self._run_generation()
            self.last_outcome = outcome
            if outcome == "stopped":
                return
            if outcome == "steamvr_stopped":
                self.failures = 0
                await self._wait_for_steamvr_exit()
                continue
            self.failures += 1
            if await self._pause(min(2.0**self.failures, 30.0)):
                return

    async def _wait_for_steamvr_exit(self) -> None:
        deadline = asyncio.get_running_loop().time() + self._steamvr_exit_timeout
        while asyncio.get_running_loop().time() < deadline:
            if not await self._steamvr_running():
                return
            if await self._pause(1.0):
                return

    def _reader_task(self, coroutine, *, task_name: str):
        self._reader_sequence += 1
        return self._scope.create_task(coroutine, name=f"{task_name}-{self._reader_sequence}")

    async def _run_generation(self) -> GenerationOutcome:
        self.generation += 1
        generation = self.generation
        manifest = await self.bridge.activate(generation)
        thumbnail = self._thumbnail_path()
        if thumbnail is not None:
            manifest["thumbnail_path"] = str(thumbnail)
        directory = tempfile.TemporaryDirectory(
            prefix="puripuly-dashboard-child-", dir=self._temporary_root
        )
        process: DashboardProcess | None = None
        waiters: list[asyncio.Task] = []
        try:
            manifest_path = Path(directory.name) / "launch.json"
            executable = await run_owned_thread_call(self._runner.prepare)
            await run_owned_thread_call(lambda: _write_manifest(manifest_path, manifest))
            if self._stop.is_set():
                return "stopped"
            process = await self._runner.spawn(
                executable, manifest_path, task_factory=self._reader_task
            )
            self.process = process
            self._diagnostic("process_started", {"generation": generation, "pid": self.pid})
            exit_wait = self._scope.create_task(process.wait_for_exit(), name=f"exit-{generation}")
            ready_wait = self._scope.create_task(
                self.bridge.ready.wait(), name=f"ready-{generation}"
            )
            stop_wait = self._scope.create_task(self._stop.wait(), name=f"stop-{generation}")
            waiters.extend((exit_wait, ready_wait, stop_wait))
            done, _ = await asyncio.wait(
                waiters, timeout=self._startup_timeout, return_when=asyncio.FIRST_COMPLETED
            )
            if stop_wait in done:
                return "stopped"
            if ready_wait not in done or exit_wait in done:
                self._diagnostic(
                    "process_failed",
                    {"generation": generation, "failure_code": "dashboard_child_start_failed"},
                )
                return "failed"
            self.failures = 0
            disconnect_wait = self._scope.create_task(
                self.bridge.disconnected.wait(), name=f"disconnect-{generation}"
            )
            waiters.append(disconnect_wait)
            await asyncio.wait(
                (exit_wait, stop_wait, disconnect_wait), return_when=asyncio.FIRST_COMPLETED
            )
            if self._stop.is_set():
                return "stopped"
            exit_code = await process.wait_for_exit()
            if exit_code == 0:
                self._diagnostic("steamvr_stopped", {"generation": generation})
                return "steamvr_stopped"
            self._diagnostic(
                "process_failed",
                {
                    "generation": generation,
                    "failure_code": "dashboard_child_exited",
                    "exit_code": exit_code,
                },
            )
            return "failed"
        except Exception as exc:
            self._diagnostic(
                "process_failed",
                {
                    "generation": generation,
                    "failure_code": "dashboard_child_unavailable",
                    "error_type": type(exc).__name__,
                },
            )
            return "failed"
        finally:
            try:
                if process is not None:
                    await self._stop_child(process)
            finally:
                for task in waiters:
                    task.cancel()
                if waiters:
                    await asyncio.gather(*waiters, return_exceptions=True)
                await run_owned_thread_call(directory.cleanup)

    async def _stop_child(self, process: DashboardProcess) -> None:
        try:
            if process.returncode is None:
                self.bridge.request_shutdown()
                try:
                    await asyncio.wait_for(process.wait_for_exit(), timeout=self._shutdown_timeout)
                except TimeoutError:
                    await process.terminate()
            await process.wait_for_exit()
        finally:
            try:
                await process.finish_readers()
            finally:
                self.process = None

    def request_shutdown(self) -> None:
        self._stop.set()
        self.bridge.request_shutdown()

    async def close(self) -> None:
        self.request_shutdown()
        try:
            if self._task is not None:
                await wait_for_owned_future(self._task)
        finally:
            try:
                await self._scope.close()
            finally:
                await self.bridge.close()


def _write_manifest(path: Path, manifest: dict) -> None:
    with path.open("x", encoding="utf-8") as stream:
        json.dump(manifest, stream, separators=(",", ":"))
    if os.name != "nt":
        path.chmod(0o600)
