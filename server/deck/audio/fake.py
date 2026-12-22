"""Pretend Windows audio for tests."""

from dataclasses import replace

from ..actions import ActionError
from .base import AppAudio


class FakeAudio:
    def __init__(self) -> None:
        self.apps = {name: AppAudio(name, 1.0, False) for name in ("Discord.exe", "Spotify.exe", "Game.exe")}

    async def list_apps(self) -> list[AppAudio]:
        return [replace(app) for app in self.apps.values()]

    async def set_volume(self, process: str, volume: float) -> None:
        self._app(process).volume = min(1.0, max(0.0, volume))

    async def set_muted(self, process: str, muted: bool) -> None:
        self._app(process).muted = muted

    def _app(self, process: str) -> AppAudio:
        if process not in self.apps:
            raise ActionError("app_not_running")
        return self.apps[process]
