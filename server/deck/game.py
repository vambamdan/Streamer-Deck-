"""Keeps one OBS sound source pointed at whichever game is running, so one mute covers every game."""

import asyncio
import logging
from collections.abc import Callable
from typing import Any

from .actions import ActionError
from .audio.base import AudioSnapshot
from .obs.base import ObsAdapter

log = logging.getLogger(__name__)

RETRY_SECONDS = 2.0


class GameSound:
    def __init__(self, source: str, programs: list[str], obs: ObsAdapter, on_change: Callable[[], None]):
        self.source = source
        self._programs = {name.casefold() for name in programs}  # games Steam doesn't know
        self._obs = obs
        self._on_change = on_change
        self._games: list[str] = []
        self._available = False  # OBS is connected and has the source
        self._connected = False
        self._linked: str | None = None  # the program OBS confirmed it is listening to
        self._shown: str | None = None
        self._wake = asyncio.Event()

    @property
    def playing(self) -> str | None:
        """The game OBS is listening to, or None. Never a guess: OBS confirmed it."""
        return self._linked if self._available and self._linked in self._games else None

    def on_audio(self, snapshot: AudioSnapshot) -> None:
        self._games = [name for name in snapshot.apps if name in snapshot.games or name.casefold() in self._programs]
        self._update()

    def on_obs(self, changes: dict[str, Any]) -> None:
        if "obs.status" in changes:
            self._connected = changes["obs.status"] == "connected"
        if "obs.inputs" in changes:
            self._available = self.source in changes["obs.inputs"]
        if not self._connected:
            self._available = False
        if not self._available:
            self._linked = None  # OBS may come back listening to something else
        self._update()

    def _update(self) -> None:
        self._wake.set()
        if self.playing != self._shown:
            self._shown = self.playing
            self._on_change()

    async def run(self) -> None:
        while True:
            await self._wake.wait()
            self._wake.clear()
            # A game that is still running keeps the source, even when a second one opens.
            if not self._available or not self._games or self._linked in self._games:
                continue
            game = self._games[-1]
            try:
                await self._obs.set_input_program(self.source, game)
            except ActionError as error:
                log.debug("OBS can't listen to the game yet: %s", error.code)
                await asyncio.sleep(RETRY_SECONDS)
                self._wake.set()
                continue
            except Exception:
                log.exception("Unexpected problem pointing OBS at the game")
                await asyncio.sleep(RETRY_SECONDS)
                self._wake.set()
                continue
            if self._available:
                self._linked = game
                log.info("Game sound in OBS now follows %s.", game)
            self._update()
