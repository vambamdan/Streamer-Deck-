"""The REGDAWG share price: falls each time the user dies. The server keeps count; OBS only draws it.

The picture is a page on the PC (overlays/share_price.html) in an OBS browser source. It gets the numbers
as browser events sent through OBS, so the deck needs no open web address for it.
"""

import asyncio
import json
import logging
import os
import random
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .actions import ActionError
from .obs.base import ObsAdapter
from .sounds import Soundboard

log = logging.getLogger(__name__)

EVENT = "regdawg-share-price"
START_PRICE = 100.0
DROPS = (0.08, 0.30)
MAX_POINTS = 40
MAX_UNDO = 20
POPUP_SECONDS = 8.0  # how long a crash shows when the price is not always on screen
REPEAT_SECONDS = 1.0  # so a page that was just loaded catches up; it hides itself after some silence
DOUBLE_TAP = 0.5


def opening() -> dict[str, Any]:
    history = [round(START_PRICE * random.uniform(0.93, 1.02), 2) for _ in range(11)]
    return {"price": START_PRICE, "deaths": 0, "history": [*history, START_PRICE]}


class Stock:
    def __init__(self, file: Path, sound: Path, source: str, obs: ObsAdapter, sounds: Soundboard | None,
                 publish: Callable[[dict[str, Any]], None]):
        self._file = file
        self._sound = sound.resolve()
        self._source = source
        self._obs = obs
        self._sounds = sounds
        self._publish = publish
        self._connected = False
        self._ready = False
        self._popup_until = 0.0
        self._last_death = 0.0
        self._now, self._past, self._shown = opening(), [], False
        self._load()

    def on_obs(self, changes: dict[str, Any]) -> None:
        if "obs.status" in changes:
            self._connected = changes["obs.status"] == "connected"
        if "obs.inputs" in changes:
            self._ready = self._source in changes["obs.inputs"]
        self._ready = self._ready and self._connected
        self._report()

    async def died(self) -> None:
        self._require_ready()
        now = time.monotonic()
        if now - self._last_death < DOUBLE_TAP:
            return
        self._last_death, self._popup_until = now, now + POPUP_SECONDS
        price = self._now["price"]
        lower = max(0.01, round(price * (1 - random.uniform(*DROPS)), 2))
        self._past = [*self._past, self._now][-MAX_UNDO:]
        history = [*self._now["history"], round(price * random.uniform(0.99, 1.01), 2), lower]
        self._now = {"price": lower, "deaths": self._now["deaths"] + 1, "history": history[-MAX_POINTS:]}
        await self._show()
        if self._sounds:
            try:
                await self._sounds.play_effect(self._sound)
            except ActionError:
                pass  # the picture still works without its sound

    async def undo(self) -> None:
        self._require_ready()
        if self._past:
            self._now = self._past.pop()
            await self._show()

    async def reset(self) -> None:
        self._require_ready()
        self._now, self._past, self._popup_until = opening(), [], 0.0
        await self._show()

    async def set_shown(self, on: bool) -> None:
        self._require_ready()
        self._shown = on
        if not on:
            self._popup_until = 0.0
        await self._show()

    async def run(self) -> None:
        while True:
            if self._ready:
                try:
                    await self._send()
                except ActionError:
                    pass  # OBS is busy or gone; its own status says so
            await asyncio.sleep(REPEAT_SECONDS)

    async def _show(self) -> None:
        self._save()
        self._report()
        await self._send()

    async def _send(self) -> None:
        visible = self._shown or time.monotonic() < self._popup_until
        # OBS drops lists of numbers from these events, so the history travels as text.
        history = " ".join(map(str, self._now["history"]))
        await self._obs.send_to_pages(EVENT, self._now | {"history": history, "visible": visible, "start": START_PRICE})

    def _report(self) -> None:
        self._publish({"bits.stock": None if not self._ready else {
            "price": self._now["price"], "deaths": self._now["deaths"], "shown": self._shown, "undo": bool(self._past)}})

    def _require_ready(self) -> None:
        if not self._ready:
            raise ActionError("stock_not_here" if self._connected else "obs_offline")

    def _load(self) -> None:
        """A restart of the deck must not wipe tonight's losses."""
        try:
            saved = json.loads(self._file.read_text(encoding="utf-8"))
            for state in (saved["now"], *saved["past"]):
                float(state["price"]), int(state["deaths"]), [float(p) for p in state["history"]]
            self._now, self._past, self._shown = saved["now"], list(saved["past"]), bool(saved["shown"])
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError):
            log.warning("The saved share price could not be read, so it starts again.")

    def _save(self) -> None:
        temporary = self._file.with_suffix(".tmp")
        try:
            self._file.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_text(json.dumps({"now": self._now, "past": self._past, "shown": self._shown}), encoding="utf-8")
            os.replace(temporary, self._file)
        except OSError:
            log.warning("The share price could not be saved.")
