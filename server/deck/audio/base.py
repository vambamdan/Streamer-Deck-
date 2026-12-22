"""What the deck needs from Windows audio. Implemented by the real adapter and the fake."""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class Level:
    volume: float  # 0.0 to 1.0, as in the Windows volume mixer
    muted: bool


@dataclass(frozen=True)
class AudioSnapshot:
    master: Level | None = None  # None when the PC has no sound output
    apps: dict[str, Level] = field(default_factory=dict)  # by program, such as "Discord.exe"
    games: frozenset[str] = frozenset()  # which of those apps are games installed through Steam


OnAudio = Callable[[AudioSnapshot], None]


class AudioAdapter(Protocol):
    """`process` is a program's file name, or None for the PC's master volume."""

    async def start(self, on_change: OnAudio) -> None: ...
    async def stop(self) -> None: ...
    async def set_volume(self, process: str | None, volume: float) -> None: ...
    async def set_muted(self, process: str | None, muted: bool) -> None: ...
