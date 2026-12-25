"""What the deck needs from OBS. Implemented by the real adapter and the fake."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

Publish = Callable[[dict[str, Any]], None]

# obs.status is one of: "offline", "connected", "auth_failed"
INITIAL_OBS_STATE: dict[str, Any] = {
    "status": "offline",
    "scenes": [],  # names, in the order OBS shows them
    "scene": None,
    "transitions": [],  # [{"name": str, "fixed": bool, "cut": bool}]; fixed ones have no duration
    "transition": None,
    "duration_ms": None,
    "stream": None,
    "record": None,
    "replay": None,
    "studio": None,  # whether studio mode is on
    "preview": None,  # the scene waiting in studio mode
    "camera": None,  # whether the virtual camera runs; None when OBS has none
}

# What to show while OBS is gone: nothing, rather than an old "live" or "recording".
NO_OUTPUTS: dict[str, Any] = {"obs.stream": None, "obs.record": None, "obs.replay": None}


MONITOR_OFF, MONITOR_ON = "OBS_MONITORING_TYPE_NONE", "OBS_MONITORING_TYPE_MONITOR_AND_OUTPUT"


@dataclass(frozen=True)
class Step:
    """One thing to do in a batch: an animation played frame by frame, or changes that belong together."""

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

    @staticmethod
    def transform(scene_id: str, item: int, values: dict[str, Any]) -> "Step":
        return Step("SetSceneItemTransform", {"sceneUuid": scene_id, "sceneItemId": item, "sceneItemTransform": values})

    @staticmethod
    def load(source: str, file: str | None) -> "Step":
        """Plays a file from the start in a media source, or empties it."""
        return Step("SetInputSettings", {"inputName": source, "inputSettings": {
            "local_file": Path(file).as_posix() if file else "", "is_local_file": True, "looping": False}})

    @staticmethod
    def restart(source: str) -> "Step":
        return Step("TriggerMediaInputAction", {
            "inputName": source, "mediaAction": "OBS_WEBSOCKET_MEDIA_INPUT_ACTION_RESTART"})

    @staticmethod
    def stop_media(source: str) -> "Step":
        return Step("TriggerMediaInputAction", {
            "inputName": source, "mediaAction": "OBS_WEBSOCKET_MEDIA_INPUT_ACTION_STOP"})

    @staticmethod
    def mute(source: str, muted: bool) -> "Step":
        return Step("SetInputMute", {"inputName": source, "inputMuted": muted})

    @staticmethod
    def volume(source: str, mul: float) -> "Step":
        return Step("SetInputVolume", {"inputName": source, "inputVolumeMul": mul})

    @staticmethod
    def monitor(source: str, on: bool) -> "Step":
        """Whether the PC's user hears the source too, besides the stream."""
        return Step("SetInputAudioMonitorType", {
            "inputName": source, "monitorType": MONITOR_ON if on else MONITOR_OFF})


class ObsAdapter(Protocol):
    """Publishes the state above, and these:

    obs.inputs: {name: {"mul": volume from 0 to 1 or above, "muted": bool}}
    obs.stream and obs.record: None when unknown, or {
        "state": "off", "starting", "on", "reconnecting" (stream), "paused" (record) or "stopping",
        "ms": how long it has been running,
        "problem": None, "not_started" or "ended" (it stopped without being asked to),
        "dropped": frames lost since the start, "dropping": whether frames are being lost now (stream only)}
    obs.layout: a new number whenever sources or filters may have changed (never sent to devices)
    obs.scene_ids: {scene name: an id that survives renaming}, and obs.collection: the scene collection's name
        (neither is sent to devices)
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
    async def is_media_playing(self, name: str) -> bool: ...
    async def is_monitored(self, name: str) -> bool: ...
    async def canvas(self) -> tuple[int, int, float]:
        """Width, height and frames per second."""
        ...
    async def scene_items(self, scene: str) -> dict[str, dict[str, Any]]:
        """From top to bottom, by source name: {"id", "source", "visible", "width", "height", "transform"}.

        Width and height are the source's own size. A second copy of a source is listed as "name (2)".
        """
        ...
    async def set_item_visible(self, scene: str, item: int, visible: bool) -> None: ...
    async def filters(self, source: str) -> list[dict[str, Any]]:
        """[{"name", "on"}], in OBS's order."""
        ...
    async def set_filter(self, source: str, name: str, on: bool) -> None: ...
    async def add_filter(self, source: str, name: str, kind: str, settings: dict[str, Any]) -> None:
        """Adds a filter at the end of the source's list, switched on."""
        ...
    async def set_studio(self, on: bool) -> None: ...
    async def set_preview(self, scene: str) -> None: ...
    async def take(self) -> None:
        """Puts the preview on screen, with the current transition."""
        ...
    async def screenshot(self, source: str, file: Path) -> None: ...
    async def pause_recording(self, on: bool) -> None: ...
    async def add_chapter(self, name: str) -> None: ...
    async def recording_place(self) -> tuple[Path, str | None]:
        """The folder for recordings, and the current video's file name if OBS told it."""
        ...
    async def set_virtual_camera(self, on: bool) -> None: ...
    async def stats(self) -> dict[str, float]:
        """{"fps", "cpu": percent used by OBS, "disk_gb": free space for recordings}."""
        ...
    async def run_frames(self, steps: list[Step]) -> None: ...
    async def run_steps(self, steps: list[Step]) -> None:
        """Like run_frames, but as fast as possible."""
        ...
    async def send_to_pages(self, event: str, data: dict[str, Any]) -> None:
        """Sends an event to the web pages in OBS's browser sources."""
        ...
    async def set_streaming(self, on: bool) -> None: ...
    async def set_recording(self, on: bool) -> None: ...
    async def start_replay(self) -> None: ...
    async def save_replay(self) -> None: ...
