"""The emergency switch for the webcam.

It works on the camera source itself, with a filter that turns its picture black. So one command reaches
every scene, the Fire effect's copy and what viewers see in studio mode, which hiding a source would not.
Black rather than see-through: nothing that lies behind the camera may suddenly show. OBS keeps the filter
when it or the deck restarts, so the camera never comes back by itself.
"""

import asyncio
import logging
from collections.abc import Callable
from typing import Any

from .actions import ActionError
from .obs.base import ObsAdapter

log = logging.getLogger(__name__)

FILTER = "Camera cut (Streamer Deck)"
KIND = "color_filter_v2"
BLACK = {"color_multiply": 0}
TRY_AGAIN = 1.0


class Webcam:
    def __init__(self, source: str, obs: ObsAdapter, publish: Callable[[dict[str, Any]], None]):
        self._source = source
        self._obs = obs
        self._publish = publish
        self._connected = False
        self._on: bool | None = None  # whether viewers can see it; None when unknown or not in OBS
        self._look = asyncio.Event()
        self._reading = asyncio.Lock()

    def on_obs(self, changes: dict[str, Any]) -> None:
        if "obs.status" in changes:
            self._connected = changes["obs.status"] == "connected"
        if not self._connected or changes.get("obs.inputs") == {}:  # gone, or switching scene collections
            self._report(None)
        if changes.keys() & {"obs.status", "obs.layout"}:
            self._look.set()

    def _report(self, on: bool | None) -> None:
        self._on = on
        self._publish({"view.webcam": on})

    async def run(self) -> None:
        while True:
            await self._look.wait()
            self._look.clear()
            try:
                await self._read()
            except ActionError:
                await asyncio.sleep(TRY_AGAIN)
                self._look.set()
            except Exception:
                log.exception("Unexpected problem while checking the webcam")

    async def _read(self) -> None:
        async with self._reading:  # so an older answer never replaces a newer one
            if not self._connected:
                return
            try:
                found = await self._obs.filters(self._source)
            except ActionError as error:
                self._report(None)
                if error.code == "obs_refused":  # this scene collection has no such source
                    return
                raise
            if self._connected:
                self._report(not any(f["name"] == FILTER and f["on"] for f in found))

    async def set(self, on: bool) -> None:
        if not self._connected:
            raise ActionError("obs_offline")
        try:
            await self._obs.set_filter(self._source, FILTER, not on)
        except ActionError as error:
            if error.code != "obs_refused":
                raise
            if not on:  # the first time, or somebody removed the filter
                try:
                    await self._obs.add_filter(self._source, FILTER, KIND, BLACK)
                except ActionError as error:
                    raise ActionError("no_webcam" if error.code == "obs_refused" else error.code) from None
        await self._read()
        if self._on is not on:
            raise ActionError("no_webcam" if self._on is None else "obs_refused")
