"""What the deck needs from Windows audio. The real pycaw adapter arrives in phase 2."""

from dataclasses import dataclass
from typing import Protocol


@dataclass
class AppAudio:
    process: str  # for example "Discord.exe"; covers all of that app's sessions
    volume: float  # 0.0 to 1.0
    muted: bool


class AudioAdapter(Protocol):
    async def list_apps(self) -> list[AppAudio]: ...
    async def set_volume(self, process: str, volume: float) -> None: ...
    async def set_muted(self, process: str, muted: bool) -> None: ...
