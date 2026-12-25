"""One timer for the deck: a countdown, or a stopwatch when it starts from zero."""

import asyncio
import time
from collections.abc import Callable
from typing import Any


class Timer:
    def __init__(self, publish: Callable[[dict[str, Any]], None]):
        self._publish = publish
        self._seconds = 0  # 0: a stopwatch
        self._passed = 0.0  # before the last pause
        self._since: float | None = None  # when it last started running
        self._active = False
        self._wake = asyncio.Event()

    def view(self) -> dict[str, Any]:
        if not self._active:
            return {"pc.timer": None}
        passed = self._passed + (time.monotonic() - self._since if self._since is not None else 0)
        left = self._seconds - passed
        down = self._seconds > 0
        state = "done" if down and left <= 0 else "running" if self._since is not None else "paused"
        return {"pc.timer": {"kind": "down" if down else "up", "state": state,
                             "ms": max(0, int((left if down else passed) * 1000))}}

    async def start(self, seconds: int) -> None:
        self._seconds, self._passed, self._since, self._active = seconds, 0.0, time.monotonic(), True
        self._tell()

    async def pause(self, on: bool) -> None:
        if not self._active or on == (self._since is None):
            return
        if on:
            self._passed += time.monotonic() - self._since
            self._since = None
        else:
            self._since = time.monotonic()
        self._tell()

    async def stop(self) -> None:
        self._active = False
        self._tell()

    def _tell(self) -> None:
        self._publish(self.view())
        self._wake.set()

    async def run(self) -> None:
        """Repeats the time every second, so a device that connects later is right too."""
        while True:
            timer = self.view()["pc.timer"]
            self._publish({"pc.timer": timer})
            self._wake.clear()
            wait = None if timer is None or timer["state"] != "running" else 1.0
            if wait and timer["kind"] == "down":
                wait = min(wait, timer["ms"] / 1000 + 0.02)
            try:
                async with asyncio.timeout(wait):
                    await self._wake.wait()
            except TimeoutError:
                pass
