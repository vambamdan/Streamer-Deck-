"""Pretend Windows audio for tests and for trying the deck."""

from dataclasses import replace

from ..actions import ActionError
from .base import AudioSnapshot, Level, OnAudio


class FakeAudio:
    def __init__(self) -> None:
        self.master = Level(0.8, False)
        self.apps = {name: Level(1.0, False) for name in ("Discord.exe", "Spotify.exe", "Game.exe")}
        self._on_change: OnAudio = lambda snapshot: None

    async def start(self, on_change: OnAudio) -> None:
        self._on_change = on_change
        self.report()

    async def stop(self) -> None:
        pass

    def report(self) -> None:
        self._on_change(AudioSnapshot(self.master, dict(self.apps), frozenset({"Game.exe"} & self.apps.keys())))

    async def set_volume(self, process: str | None, volume: float) -> None:
        self._change(process, volume=volume)

    async def set_muted(self, process: str | None, muted: bool) -> None:
        self._change(process, muted=muted)

    def _change(self, process: str | None, **change) -> None:
        if process is None:
            self.master = replace(self.master, **change)
        elif process in self.apps:
            self.apps[process] = replace(self.apps[process], **change)
        else:
            raise ActionError("app_not_running")
        self.report()
