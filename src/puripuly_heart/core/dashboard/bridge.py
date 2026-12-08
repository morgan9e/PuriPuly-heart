from __future__ import annotations

import asyncio
import hmac
import json
import secrets
from collections.abc import Callable
from uuid import uuid4

from websockets.asyncio.server import Server, ServerConnection, serve
from websockets.exceptions import ConnectionClosed

from puripuly_heart.core.lifecycle import LifecycleScope

DASHBOARD_PROTOCOL_VERSION = 2
DASHBOARD_CONTROL_IDS = ("talk", "translate", "listen", "captions")
DASHBOARD_LANGUAGE_SLOTS = ("self_source", "self_target", "peer_source", "peer_target")
_MAX_LANGUAGE_CODE_CHARS = 16


def valid_dashboard_message(value: object) -> bool:
    if not isinstance(value, dict):
        return False
    kind = value.get("type")
    if kind in ("dashboard_ready", "dashboard_shutdown_complete"):
        return set(value) == {"type"}
    revision = value.get("revision")
    if type(revision) is not int or revision < 0:
        return False
    if kind == "dashboard_language":
        code = value.get("code")
        return (
            set(value) == {"type", "slot", "code", "revision"}
            and value["slot"] in DASHBOARD_LANGUAGE_SLOTS
            and isinstance(code, str)
            and 0 < len(code) <= _MAX_LANGUAGE_CODE_CHARS
        )
    return (
        kind == "dashboard_set"
        and set(value) == {"type", "control", "enabled", "revision"}
        and value["control"] in DASHBOARD_CONTROL_IDS
        and type(value["enabled"]) is bool
    )


class DashboardBridge:
    def __init__(
        self,
        *,
        control: Callable[[str, bool], None],
        language: Callable[[str, str], None] | None = None,
    ) -> None:
        self._control = control
        self._language = language
        self._scope = LifecycleScope("DashboardBridge")
        self._server: Server | None = None
        self._connection: ServerConnection | None = None
        self._snapshot: dict = {"revision": 0, "title": "", "controls": [], "notice": None}
        self._changed = asyncio.Event()
        self._shutdown_requested = False
        self._generation = 0
        self._instance_id = ""
        self._token = ""
        self._url = ""
        self.ready = asyncio.Event()
        self.disconnected = asyncio.Event()
        self.shutdown_complete = asyncio.Event()

    @property
    def connected(self) -> bool:
        return self._connection is not None

    async def start(self) -> None:
        if self._server is not None:
            return
        self._server = await serve(
            self._handle,
            "127.0.0.1",
            0,
            max_size=4096,
            max_queue=16,
            ping_interval=10,
            ping_timeout=10,
            close_timeout=1,
            origins=[None],
        )
        port = self._server.sockets[0].getsockname()[1]
        self._url = f"ws://127.0.0.1:{port}"

    async def activate(self, generation: int) -> dict:
        if self._connection is not None:
            await self._connection.close(code=1001)
            self._connection = None
        self._generation = generation
        self._instance_id = str(uuid4())
        self._token = secrets.token_urlsafe(32)
        self._shutdown_requested = False
        self.ready.clear()
        self.disconnected.clear()
        self.shutdown_complete.clear()
        return {
            "protocol_version": DASHBOARD_PROTOCOL_VERSION,
            "role": "dashboard",
            "bridge_url": self._url,
            "session_token": self._token,
            "instance_id": self._instance_id,
            "generation": generation,
        }

    def publish(self, snapshot: dict) -> None:
        self._snapshot = snapshot
        self._changed.set()

    def request_shutdown(self) -> None:
        self._shutdown_requested = True
        self._changed.set()

    def _valid_auth(self, value: object) -> bool:
        if not isinstance(value, dict) or set(value) != {
            "type",
            "protocol_version",
            "role",
            "session_token",
            "instance_id",
            "generation",
        }:
            return False
        token = value["session_token"]
        return (
            value["type"] == "dashboard_auth"
            and type(value["protocol_version"]) is int
            and value["protocol_version"] == DASHBOARD_PROTOCOL_VERSION
            and value["role"] == "dashboard"
            and isinstance(token, str)
            and bool(self._token)
            and hmac.compare_digest(token.encode(), self._token.encode())
            and value["instance_id"] == self._instance_id
            and type(value["generation"]) is int
            and value["generation"] == self._generation
            and self._generation > 0
        )

    async def _handle(self, connection: ServerConnection) -> None:
        writer: asyncio.Task | None = None
        try:
            raw = await asyncio.wait_for(connection.recv(), timeout=3)
            try:
                auth = json.loads(raw) if isinstance(raw, str) else None
            except ValueError:
                auth = None
            if not self._valid_auth(auth) or self._connection is not None:
                await connection.close(code=1008)
                return
            generation = self._generation
            self._connection = connection
            snapshot = self._snapshot
            await connection.send(self._encode_snapshot(snapshot))
            writer = self._scope.create_task(
                self._write(connection, snapshot), name=f"writer-{generation}"
            )
            async for raw in connection:
                try:
                    value = json.loads(raw) if isinstance(raw, str) else None
                except ValueError:
                    value = None
                if generation != self._generation or not valid_dashboard_message(value):
                    await connection.close(code=1008)
                    return
                kind = value["type"]
                if kind == "dashboard_ready":
                    self.ready.set()
                elif kind == "dashboard_shutdown_complete":
                    self.shutdown_complete.set()
                elif kind == "dashboard_language":
                    if self._language is not None:
                        self._language(value["slot"], value["code"])
                else:
                    self._control(value["control"], value["enabled"])
        except ConnectionClosed, TimeoutError:
            pass
        finally:
            if writer is not None:
                writer.cancel()
                await asyncio.gather(writer, return_exceptions=True)
            if self._connection is connection:
                self._connection = None
                self.disconnected.set()

    @staticmethod
    def _encode_snapshot(snapshot: dict) -> str:
        return json.dumps(
            {"type": "dashboard_snapshot", "snapshot": snapshot},
            ensure_ascii=False,
            separators=(",", ":"),
        )

    async def _write(self, connection: ServerConnection, sent: dict) -> None:
        try:
            while True:
                self._changed.clear()
                if self._shutdown_requested:
                    await connection.send('{"type":"shutdown"}')
                    return
                if self._snapshot is not sent:
                    sent = self._snapshot
                    await connection.send(self._encode_snapshot(sent))
                await self._changed.wait()
        except ConnectionClosed:
            return

    async def close(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None
        await self._scope.close()
