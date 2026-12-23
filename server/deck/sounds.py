"""The soundboard: plays files from the sounds folder on stream, through one OBS media source."""

import asyncio
import hashlib
import logging
import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .actions import ActionError
from .obs.base import ObsAdapter

log = logging.getLogger(__name__)

TYPES = {".mp3", ".wav", ".ogg", ".flac", ".m4a"}
MAX_SOUNDS = 60
CHECK_SECONDS = 0.25
SCAN_SECONDS = 2.0
START_GRACE = 1.0  # OBS may say "not playing" for a moment while it opens the file
DOUBLE_TAP = 0.25


def sound_id(file: Path) -> str:
    return hashlib.sha256(file.name.casefold().encode()).hexdigest()[:12]


def sound_name(file: Path) -> str:
    """Numbers in front only set the order: "03 Sad quarter.wav" is shown as "Sad quarter"."""
    return re.sub(r"^\d+[ ._-]+", "", file.stem).strip() or file.stem


class Soundboard:
    def __init__(self, folder: Path, source: str, obs: ObsAdapter, publish: Callable[[dict[str, Any]], None]):
        self._folder = folder.resolve()
        self._source = source
        self._obs = obs
        self._publish = publish
        self._files: dict[str, Path] = {}
        self._available = False
        self._connected = False
        self._heard: bool | None = None
        self._playing: str | None = None
        self._started = 0.0
        self._turn = asyncio.Lock()  # taps take effect one at a time, in the order they came
        self.scan()

    def view(self) -> dict[str, Any]:
        return {
            "sounds.available": self._available,
            "sounds.list": [{"id": id, "name": sound_name(file)} for id, file in self._files.items()],
            "sounds.playing": self._playing,
            "sounds.heard": self._heard,
        }

    def scan(self) -> None:
        try:
            files = sorted((f for f in self._folder.iterdir() if f.suffix.casefold() in TYPES and f.is_file()),
                           key=lambda f: f.name.casefold())
        except OSError:
            files = []
        self._files = {sound_id(file): file for file in files[:MAX_SOUNDS]}

    def on_obs(self, changes: dict[str, Any]) -> None:
        if "obs.status" in changes:
            self._connected = changes["obs.status"] == "connected"
        if "obs.inputs" in changes:
            self._available = self._source in changes["obs.inputs"]
        if not self._connected:
            self._available = False
        if not self._available:
            self._playing = self._heard = None
        self._publish(self.view())

    async def play(self, id: str) -> None:
        async with self._turn:
            file = self._files.get(id)
            if file is None:
                raise ActionError("sound_missing")
            self._require_source()
            again = id == self._playing
            if again and time.monotonic() - self._started < DOUBLE_TAP:
                return
            if again:
                await self._obs.restart_media(self._source)
            else:
                await self._obs.set_media_file(self._source, str(file))
            self._started = time.monotonic()
            self._set_playing(id)

    async def play_effect(self, file: Path) -> None:
        """Plays a sound that has no button of its own."""
        async with self._turn:
            self._require_source()
            await self._obs.set_media_file(self._source, None)  # so the same effect can play twice in a row
            await self._obs.set_media_file(self._source, str(file))
            self._started = time.monotonic()
            self._set_playing("effect")

    async def stop(self) -> None:
        async with self._turn:
            self._require_source()
            await self._clear()

    async def set_heard(self, on: bool) -> None:
        self._require_source()
        await self._obs.set_monitored(self._source, on)
        self._heard = on
        self._publish(self.view())

    async def run(self) -> None:
        next_scan = 0.0
        while True:
            try:
                await self._check_playing()
                if time.monotonic() >= next_scan:
                    next_scan = time.monotonic() + SCAN_SECONDS
                    self.scan()
                    if self._available:
                        self._heard = await self._obs.is_monitored(self._source)
                    self._publish(self.view())
            except ActionError:
                pass  # OBS is busy or gone; its own status says so
            except Exception:
                log.exception("Unexpected problem with the soundboard")
            await asyncio.sleep(CHECK_SECONDS)

    async def _check_playing(self) -> None:
        async with self._turn:
            if self._playing is None or time.monotonic() - self._started < START_GRACE:
                return
            if not await self._obs.is_media_playing(self._source):
                await self._clear()

    async def _clear(self) -> None:
        # Without a file, OBS can't play the last sound again when it starts.
        await self._obs.set_media_file(self._source, None)
        self._set_playing(None)

    def _set_playing(self, id: str | None) -> None:
        self._playing = id if self._available else None
        self._publish(self.view())

    def _require_source(self) -> None:
        if not self._available:
            raise ActionError("sounds_unavailable" if self._connected else "obs_offline")
