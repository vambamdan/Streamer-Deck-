"""The soundboard: plays files from the sounds folder on stream, through several OBS media sources.

Measured in OBS 33: one media source that is restarted 10 times a second stays mostly silent, but it plays
every hit when it gets about 0.7 seconds of rest. So each hit goes to the next of ten players ("pads").
A stopped player still sounds for up to half a second. Muting it works at once, so that is how sounds stop.
"""

import asyncio
import hashlib
import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .actions import ActionError
from .obs.base import ObsAdapter, Step

log = logging.getLogger(__name__)

TYPES = {".mp3", ".wav", ".ogg", ".flac", ".m4a"}
MAX_SOUNDS = 60
PLAYERS = 10
CHECK_SECONDS = 0.2
SCAN_SECONDS = 2.0
START_GRACE = 0.4  # OBS may say "not playing" for a moment while it opens the file
TAIL_SECONDS = 0.5  # how long a stopped player may still sound, so it stays muted
EMPTY_AFTER = 10.0  # a player keeps its file this long, so the next hit starts faster
EFFECT = "effect"


def sound_id(file: Path) -> str:
    return hashlib.sha256(file.name.casefold().encode()).hexdigest()[:12]


def sound_name(file: Path) -> str:
    """Numbers in front only set the order: "03 Sad quarter.wav" is shown as "Sad quarter"."""
    return re.sub(r"^\d+[ ._-]+", "", file.stem).strip() or file.stem


@dataclass
class Player:
    name: str
    file: str | None = None
    sound: str | None = None  # what viewers hear from it now
    muted: bool = False
    used: float = 0.0
    quiet_from: float = 0.0


class Soundboard:
    """`source` never plays anything: its volume and mute are the soundboard's, and the players copy them."""

    def __init__(self, folder: Path, source: str, obs: ObsAdapter, publish: Callable[[dict[str, Any]], None]):
        self._folder = folder.resolve()
        self._source = source
        self._scene = f"{source} pads"
        self._players = [Player(f"{source} pad {n}") for n in range(1, PLAYERS + 1)]
        self._obs = obs
        self._publish = publish
        self._files: dict[str, Path] = {}
        self._available = False
        self._connected = False
        self._heard: bool | None = None
        self._master: tuple[float, bool] = (1.0, False)
        self._prepared = False  # whether the players in OBS are known to match ours
        self._changed = asyncio.Event()
        self._turn = asyncio.Lock()  # taps take effect one at a time, in the order they came
        self.scan()

    def view(self) -> dict[str, Any]:
        return {
            "sounds.available": self._available,
            "sounds.list": [{"id": id, "name": sound_name(file)} for id, file in self._files.items()],
            "sounds.playing": sorted({p.sound for p in self._players if p.sound}),
            "sounds.heard": self._heard,
        }

    def scan(self) -> None:
        try:
            files = sorted((f for f in self._folder.iterdir() if f.suffix.casefold() in TYPES and f.is_file()),
                           key=lambda f: f.name.casefold())
        except OSError:
            files = []
        self._files = {sound_id(file): file for file in files[:MAX_SOUNDS]}

    def on_obs(self, changes: dict[str, Any]) -> dict[str, Any]:
        """Returns the changes without the players and their scene, which are not for the user to control."""
        if "obs.status" in changes:
            self._connected = changes["obs.status"] == "connected"
        if "obs.inputs" in changes:
            inputs = changes["obs.inputs"]
            names = {p.name for p in self._players}
            self._available = self._source in inputs and names <= inputs.keys()
            if self._available:
                master = (inputs[self._source]["mul"], inputs[self._source]["muted"])
                if master != self._master:
                    self._master = master
                    self._changed.set()
            changes = changes | {"obs.inputs": {n: v for n, v in inputs.items() if n not in names}}
        if "obs.scenes" in changes:
            changes = changes | {"obs.scenes": [s for s in changes["obs.scenes"] if s != self._scene]}
        if not self._connected:
            self._available = False
        if not self._available:
            self._forget()
        elif not self._prepared:
            self._changed.set()
        self._publish(self.view())
        return changes

    async def play(self, id: str) -> None:
        file = self._files.get(id)
        if file is None:
            raise ActionError("sound_missing")
        await self._start(id, file)

    async def play_effect(self, file: Path) -> None:
        """Plays a sound that has no button of its own."""
        await self._start(EFFECT, file)

    async def stop(self) -> None:
        """The kill switch."""
        async with self._turn:
            await self._prepare()
            now = time.monotonic()
            await self._send([step for p in self._players if p.file for step in self._silence(p, now)])

    async def set_heard(self, on: bool) -> None:
        async with self._turn:
            await self._prepare()
            await self._send([Step.monitor(p.name, on) for p in self._players])
            self._heard = on
            self._publish(self.view())

    async def run(self) -> None:
        async with asyncio.TaskGroup() as tasks:
            tasks.create_task(self._repeat(self._look_after, CHECK_SECONDS))
            tasks.create_task(self._repeat(self._follow_volume, 0.05))

    async def _repeat(self, step: Callable[[], Any], pause: float) -> None:
        while True:
            try:
                await step()
            except ActionError:
                await asyncio.sleep(0.5)  # OBS is busy or gone; its own status says so
            except Exception:
                log.exception("Unexpected problem with the soundboard")
                await asyncio.sleep(1)
            await asyncio.sleep(pause)

    _next_scan = 0.0

    async def _look_after(self) -> None:
        now = time.monotonic()
        if now >= self._next_scan:
            self._next_scan = now + SCAN_SECONDS
            self.scan()
            self._publish(self.view())
        if not self._available:
            return
        async with self._turn:
            for player in self._players:
                if player.sound and now - player.used > START_GRACE and not await self._obs.is_media_playing(player.name):
                    player.sound = None
                    self._publish(self.view())
            # Without a file, OBS can't play the last sound again when it starts.
            idle = [p for p in self._players if p.file and not p.sound and now - p.used > EMPTY_AFTER]
            if idle:
                await self._send([Step.load(p.name, None) for p in idle])
                for player in idle:
                    player.file = None

    async def _follow_volume(self) -> None:
        await self._changed.wait()
        self._changed.clear()
        if not self._available:
            return
        async with self._turn:
            await self._prepare()
            volume, muted = self._master
            steps = [Step.volume(p.name, volume) for p in self._players]
            for player in self._players:
                if player.muted != muted and (muted or player.sound):
                    player.muted = muted
                    steps.append(Step.mute(player.name, muted))
            await self._send(steps)

    async def _start(self, id: str, file: Path) -> None:
        async with self._turn:
            await self._prepare()
            now, path, muted = time.monotonic(), str(file), self._master[1]
            before = [p for p in self._players if p.sound == id]
            player = min(self._players, key=lambda p: (p.sound is not None, p.quiet_from > now, p.file != path, p.used))
            steps = [Step.mute(player.name, muted)] if player.muted != muted else []
            steps.append(Step.restart(player.name) if player.file == path else Step.load(player.name, path))
            player.file, player.sound, player.muted, player.used = path, id, muted, now
            # Hitting a pad again cuts its previous hit, or the layers would pile up and distort.
            steps += [step for p in before if p is not player for step in self._silence(p, now)]
            await self._send(steps)

    def _silence(self, player: Player, now: float) -> list[Step]:
        if player.sound:
            player.quiet_from = now + TAIL_SECONDS
        player.sound, player.muted = None, True
        return [Step.mute(player.name, True), Step.stop_media(player.name)]

    async def _prepare(self) -> None:
        """Brings the players in OBS to a known state after connecting or after a problem."""
        if not self._available:
            raise ActionError("sounds_unavailable" if self._connected else "obs_offline")
        if self._prepared:
            return
        heard = await self._obs.is_monitored(self._players[0].name)
        volume, muted = self._master
        steps = []
        for player in self._players:
            steps += [Step.load(player.name, None), Step.volume(player.name, volume),
                      Step.mute(player.name, muted), Step.monitor(player.name, heard)]
            player.file, player.sound, player.muted, player.quiet_from = None, None, muted, 0.0
        await self._obs.run_steps(steps)
        self._heard, self._prepared = heard, self._available
        self._publish(self.view())

    async def _send(self, steps: list[Step]) -> None:
        try:
            if steps:
                await self._obs.run_steps(steps)
        except BaseException:
            self._forget()  # it is unknown which steps happened
            self._changed.set()
            raise
        finally:
            self._publish(self.view())

    def _forget(self) -> None:
        self._prepared, self._heard = False, None
        for player in self._players:
            player.sound = None
