"""One connected device: sends it state, and runs the actions it asks for."""

import asyncio
import json
import logging
import time
from collections import deque
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect

from .actions import ActionError, ActionRegistry
from .auth import DeviceBook
from .state import StateStore

log = logging.getLogger(__name__)

HELLO_TIMEOUT = 5.0
SILENCE_TIMEOUT = 15.0  # devices ping every 2 seconds
STALE_AFTER_MS = 1500
MAX_QUEUED = 200

CLOSE_BAD_MESSAGE = 4400
CLOSE_NOT_PAIRED = 4401


class NotPaired(Exception):
    pass


class TapClock:
    """Detects taps that sat in a network buffer during a Wi-Fi dropout.

    Every message carries the device's own clock. The smallest recent difference
    between that clock and ours is the normal delay; a tap far beyond it is old.
    """

    def __init__(self) -> None:
        self._offsets: deque[float] = deque(maxlen=30)

    def lateness_ms(self, device_ms: float) -> float:
        offset = time.monotonic() * 1000 - device_ms
        self._offsets.append(offset)
        return offset - min(self._offsets)


class DeviceConnection:
    def __init__(self, socket: WebSocket, store: StateStore, actions: ActionRegistry, book: DeviceBook):
        self._socket = socket
        self._store = store
        self._actions = actions
        self._book = book
        self._token: Any = None
        self._clock = TapClock()
        self._outbox: asyncio.Queue[dict] = asyncio.Queue(maxsize=MAX_QUEUED)

    async def run(self) -> None:
        await self._socket.accept()
        try:
            async with asyncio.timeout(HELLO_TIMEOUT):
                hello = await self._receive()
            if hello["type"] != "hello":
                raise ValueError("expected hello")
            self._token = hello.get("token")
            self._check_paired()
            self._clock.lateness_ms(hello["t"])
            await self._serve()
        except (WebSocketDisconnect, TimeoutError):
            await self._close(1000)
        except NotPaired:
            await self._close(CLOSE_NOT_PAIRED)
        except (ValueError, KeyError, TypeError):
            await self._close(CLOSE_BAD_MESSAGE)

    async def _serve(self) -> None:
        # No await between these two lines, so no change can slip in between them.
        self._enqueue(self._store.snapshot())
        unsubscribe = self._store.subscribe(self._enqueue)
        writer = asyncio.create_task(self._write())
        try:
            await self._read()
        finally:
            unsubscribe()
            writer.cancel()

    async def _read(self) -> None:
        while True:
            async with asyncio.timeout(SILENCE_TIMEOUT):
                message = await self._receive()
            self._check_paired()  # so revoking a device cuts it off within one ping
            lateness = self._clock.lateness_ms(message["t"])
            match message["type"]:
                case "ping":
                    self._enqueue({"type": "pong", "t": message["t"]})
                case "sync":
                    self._enqueue(self._store.snapshot())
                case "action":
                    await self._run_action(message, lateness)
                case _:
                    raise ValueError("unknown message type")

    def _check_paired(self) -> None:
        if not self._book.is_known(self._token):
            raise NotPaired

    async def _run_action(self, message: dict[str, Any], lateness: float) -> None:
        result: dict[str, Any] = {"type": "result", "id": str(message["id"])[:40], "ok": True}
        try:
            if lateness > STALE_AFTER_MS:
                raise ActionError("too_late")
            await self._actions.run(message.get("action"), message.get("args", {}))
        except ActionError as error:
            result |= {"ok": False, "error": error.code}
        except Exception:
            log.exception("Action failed unexpectedly")
            result |= {"ok": False, "error": "internal"}
        self._enqueue(result)

    async def _write(self) -> None:
        try:
            while True:
                message = await self._outbox.get()
                await self._socket.send_text(json.dumps(message, separators=(",", ":")))
        except (RuntimeError, WebSocketDisconnect):
            pass  # the device is gone; the reader notices and ends the connection

    async def _receive(self) -> dict[str, Any]:
        message = json.loads(await self._socket.receive_text())
        if not isinstance(message, dict) or type(message.get("t")) not in (int, float):
            raise ValueError("bad message")
        return message

    def _enqueue(self, message: dict) -> None:
        # A patch dropped here leaves a gap in `rev`, which makes the device ask for a full sync.
        try:
            self._outbox.put_nowait(message)
        except asyncio.QueueFull:
            pass

    async def _close(self, code: int) -> None:
        try:
            await self._socket.close(code)
        except (RuntimeError, WebSocketDisconnect):
            pass  # already closed
