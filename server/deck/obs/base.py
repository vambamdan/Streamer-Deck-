"""What the deck needs from OBS. Implemented by the real adapter and the fake."""

from collections.abc import Callable
from typing import Any, Protocol

Publish = Callable[[dict[str, Any]], None]

# obs.status is one of: "offline", "connected", "auth_failed"
INITIAL_OBS_STATE: dict[str, Any] = {
    "status": "offline",
    "scenes": [],  # names, in the order OBS shows them
    "scene": None,
    "transitions": [],  # [{"name": str, "fixed": bool}]; fixed ones have no duration
    "transition": None,
    "duration_ms": None,
    "stream": None,
    "record": None,
    "replay": None,
}

# What to show while OBS is gone: nothing, rather than an old "live" or "recording".
NO_OUTPUTS: dict[str, Any] = {"obs.stream": None, "obs.record": None, "obs.replay": None}


class ObsAdapter(Protocol):
    """Publishes the state above, and these:

    obs.inputs: {name: {"mul": volume from 0 to 1 or above, "muted": bool}}
    obs.stream and obs.record: None when unknown, or {
        "state": "off", "starting", "on", "reconnecting" (stream), "paused" (record) or "stopping",
        "ms": how long it has been running,
        "problem": None, "not_started" or "ended" (it stopped without being asked to),
        "dropped": frames lost since the start, "dropping": whether frames are being lost now (stream only)}
    obs.replay: None when unknown, or {"state": "unavailable", "off" or "on", "saves": how many were saved}
    """

    async def start(self, publish: Publish) -> None: ...
    async def stop(self) -> None: ...
    async def switch_scene(self, scene: str) -> None: ...
    async def set_transition(self, transition: str) -> None: ...
    async def set_duration(self, ms: int) -> None: ...
    async def set_input_volume(self, name: str, mul: float) -> None: ...
    async def set_input_muted(self, name: str, muted: bool) -> None: ...
    async def set_input_program(self, name: str, program: str) -> None:
        """Makes an Application Audio Capture source listen to a running program, such as "Game.exe"."""
        ...
    async def set_media_file(self, name: str, path: str | None) -> None:
        """Plays a file from the start in a media source, or stops and empties it."""
        ...
    async def restart_media(self, name: str) -> None: ...
    async def is_media_playing(self, name: str) -> bool: ...
    async def set_monitored(self, name: str, on: bool) -> None:
        """Whether the PC's user hears the source too, besides the stream."""
        ...
    async def is_monitored(self, name: str) -> bool: ...
    async def set_streaming(self, on: bool) -> None: ...
    async def set_recording(self, on: bool) -> None: ...
    async def start_replay(self) -> None: ...
    async def save_replay(self) -> None: ...
