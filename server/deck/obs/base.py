"""What the deck needs from OBS. Implemented by the real adapter and the fake."""

from collections.abc import Callable
from dataclasses import dataclass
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


@dataclass(frozen=True)
class Step:
    """One thing to do in an animation that OBS plays by itself, frame by frame."""

    request: str
    data: dict[str, Any]

    @staticmethod
    def wait(frames: int) -> "Step":
        return Step("Sleep", {"sleepFrames": frames})

    @staticmethod
    def show(scene: str, item: int, visible: bool) -> "Step":
        return Step("SetSceneItemEnabled", {"sceneName": scene, "sceneItemId": item, "sceneItemEnabled": visible})

    @staticmethod
    def move(scene: str, item: int, x: float, y: float, scale: float) -> "Step":
        return Step("SetSceneItemTransform", {"sceneName": scene, "sceneItemId": item, "sceneItemTransform": {
            "positionX": x, "positionY": y, "scaleX": scale, "scaleY": scale}})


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
    async def canvas(self) -> tuple[int, int, float]:
        """Width, height and frames per second."""
        ...
    async def scene_items(self, scene: str) -> dict[str, dict[str, Any]]:
        """By source name: {"id", "visible", "width", "height"}, with the source's own size."""
        ...
    async def run_frames(self, steps: list[Step]) -> None: ...
    async def set_streaming(self, on: bool) -> None: ...
    async def set_recording(self, on: bool) -> None: ...
    async def start_replay(self) -> None: ...
    async def save_replay(self) -> None: ...
