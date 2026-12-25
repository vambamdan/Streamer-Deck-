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
from .ear import Ear
from .state import StateStore

log = logging.getLogger(__name__)

HELLO_TIMEOUT = 5.0
SILENCE_TIMEOUT = 15.0  # devices ping every 2 seconds
STALE_AFTER_MS = 1500
MAX_QUEUED = 200
MAX_RUNNING = 50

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
    def __init__(self, socket: WebSocket, store: StateStore, actions: ActionRegistry, book: DeviceBook, ear: Ear):
        self._socket = socket
        self._store = store
        self._actions = actions
        self._book = book
        self._ear = ear
        self._token: Any = None
        self._name: str | None = None
        self._clock = TapClock()
        self._running: set[asyncio.Task] = set()
        self._lanes: dict[tuple, asyncio.Task] = {}  # the newest action of each kind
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
            self._name = self._book.name_of(self._token)
            log.info("%s connected.", self._name)
            self._ear.device(+1)
            try:
                await self._serve()
            finally:
                self._ear.device(-1)
                log.info("%s disconnected.", self._name)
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
            for task in self._running:
                task.cancel()  # a tap still waiting must not happen after the device is gone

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
                    self._start_action(message, lateness)
                case _:
                    raise ValueError("unknown message type")

    def _check_paired(self) -> None:
        if not self._book.is_known(self._token):
            raise NotPaired

    def _start_action(self, message: dict[str, Any], lateness: float) -> None:
        """Runs an action without holding up the others, so a stuck app never delays a mic mute.

        Actions of the same kind on the same channel or key still happen in the order they were tapped.
        """
        args = message.get("args")
        lane = (str(message.get("action")), str(args.get("channel", args.get("key"))) if isinstance(args, dict) else "")
        id = str(message["id"])[:40]
        if len(self._running) >= MAX_RUNNING:
            self._enqueue({"type": "result", "id": id, "ok": False, "error": "busy"})
            return
        task = asyncio.create_task(self._run_action(id, message, lateness, self._lanes.get(lane)))
        self._running.add(task)
        self._lanes[lane] = task

        def finished(_: asyncio.Task) -> None:
            self._running.discard(task)
            if self._lanes.get(lane) is task:
                del self._lanes[lane]

        task.add_done_callback(finished)

    async def _run_action(self, id: str, message: dict[str, Any], lateness: float, before: asyncio.Task | None) -> None:
        if before:
            started = time.monotonic()
            await asyncio.wait({before})
            lateness += (time.monotonic() - started) * 1000
        result: dict[str, Any] = {"type": "result", "id": id, "ok": True}
        try:
            if lateness > STALE_AFTER_MS:
                raise ActionError("too_late")
            await self._actions.run(message.get("action"), message.get("args", {}))
        except ActionError as error:
            result |= {"ok": False, "error": error.code}
        except Exception:
            log.exception("Action failed unexpectedly")
            result |= {"ok": False, "error": "internal"}
        if not result["ok"] and message.get("action") != "volume.set":
            self._ear.failed()
        # Slider moves would fill the log. The name comes from the device, so it is cut short and quoted.
        if not result["ok"] or message.get("action") != "volume.set":
            log.debug("%s: %.40r %s", self._name, message.get("action"), result.get("error", "ok"))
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
        if self._outbox.full():
            # The device fell behind. Replace the backlog with the current state, so nothing is missed.
            while not self._outbox.empty():
                self._outbox.get_nowait()
            self._outbox.put_nowait(self._store.snapshot())
            if message["type"] in ("patch", "state"):
                return  # already part of that snapshot
        self._outbox.put_nowait(message)

    async def _close(self, code: int) -> None:
        try:
            await self._socket.close(code)
        except (RuntimeError, WebSocketDisconnect):
            pass  # already closed
