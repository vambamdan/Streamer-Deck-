"""A pretend OBS for tests and for trying the deck without the real one."""

import tempfile
import time
from pathlib import Path

from ..actions import ActionError
from .base import MONITOR_ON, NO_OUTPUTS, Publish, Step


class FakeObs:
    def __init__(self) -> None:
        self.scenes = ["Facecam", "Gameplay", "In the Cyber Bunker", "Be Right Back", "Fire effect", "Soundboard pads"]
        self.transitions = [{"name": "Cut", "fixed": True, "cut": True},
                            {"name": "Fade", "fixed": False, "cut": False}]
        self.scene = "Facecam"
        self.transition = "Fade"
        self.duration_ms = 300
        self.inputs = {name: {"mul": 1.0, "muted": False} for name in ("Desktop Audio", "Mic/Aux", "Browser", "Game", "Share price", "Soundboard",
                                                                         *(f"Soundboard pad {n}" for n in range(1, 11)))}
        self.programs: dict[str, str] = {}  # what each app capture source listens to
        self.steps: list[Step] = []
        self.playing: dict[str, float] = {}  # media sources, and when each one started
        self.files: dict[str, str] = {}
        self.monitored: dict[str, bool] = {}
        self.pages: list[dict] = []  # what browser sources were sent
        self.started: dict[str, float | None] = {"stream": None, "record": None}
        self.replay = {"state": "off", "saves": 0}
        self.studio = False
        self.preview: str | None = None
        self.camera = False
        self.paused = False
        self.chapters: list[str] = []
        self.folder = Path(tempfile.gettempdir()) / "streamer-deck-fake"
        self.shots: list[tuple[str, str]] = []
        self.source_filters = {"Mic/Aux": [{"name": "Noise suppression", "on": True}], "Camera": [{"name": "Black and white", "on": False}]}
        size = lambda w, h, scale: {
            "sourceWidth": w, "sourceHeight": h, "positionX": 0, "positionY": 0, "scaleX": scale, "scaleY": scale,
            "cropLeft": 0, "cropRight": 0, "cropTop": 0, "cropBottom": 0, "boundsType": "OBS_BOUNDS_NONE"}
        item = lambda id, on, w, h, scale=1.0: {"id": id, "visible": on, "width": w, "height": h, "transform": size(w, h, scale)}
        self.items = {scene: {"Camera": item(1, True, 640, 480, 2.25), "Game picture": item(2, True, 1920, 1080), "Game": item(3, True, 0, 0),
                              "Fire effect": item(9, False, 1600, 900)} for scene in self.scenes}
        self.items["Fire effect"] = {"Camera": item(1, False, 1600, 900), "Fire stamp": item(2, False, 1600, 900)}
        self.ids = {scene: f"id of {scene}" for scene in self.scenes}
        self.collection = "Main"
        self._layout = 0
        self.online = True
        self._publish: Publish = lambda changes: None

    async def start(self, publish: Publish) -> None:
        self._publish = publish
        self.set_online(self.online)

    async def stop(self) -> None:
        pass

    def set_online(self, online: bool) -> None:
        self.online = online
        if online:
            self._publish({
                "obs.status": "connected",
                "obs.scenes": self.scenes,
                "obs.scene": self.scene,
                "obs.scene_ids": {scene: self.ids[scene] for scene in self.scenes},
                "obs.collection": self.collection,
                "obs.transitions": self.transitions,
                "obs.transition": self.transition,
                "obs.duration_ms": self.duration_ms,
                "obs.inputs": self.inputs,
                "obs.stream": self._output("stream"),
                "obs.record": self._output("record"),
                "obs.replay": self.replay,
                "obs.studio": self.studio,
                "obs.preview": self.preview,
                "obs.camera": self.camera,
                "obs.layout": self._layout,
            })
        else:
            self._publish({"obs.status": "offline"} | NO_OUTPUTS)

    async def switch_scene(self, scene: str) -> None:
        self._require(scene in self.scenes)
        self.scene = scene
        self._publish({"obs.scene": scene})

    async def set_transition(self, transition: str) -> None:
        self._require(any(t["name"] == transition for t in self.transitions))
        self.transition = transition
        self._publish({"obs.transition": transition})

    async def set_duration(self, ms: int) -> None:
        self._require(True)
        self.duration_ms = ms
        self._publish({"obs.duration_ms": ms})

    async def set_input_volume(self, name: str, mul: float) -> None:
        self._change_input(name, mul=mul)

    async def set_input_muted(self, name: str, muted: bool) -> None:
        self._change_input(name, muted=muted)

    async def set_input_program(self, name: str, program: str) -> None:
        self._require(name in self.inputs)
        self.programs[name] = program

    async def is_media_playing(self, name: str) -> bool:
        return time.monotonic() - self.playing.get(name, -99) < 2

    async def is_monitored(self, name: str) -> bool:
        return self.monitored.get(name, False)

    async def canvas(self) -> tuple[int, int, float]:
        return 1920, 1080, 60.0

    async def scene_items(self, scene: str) -> dict[str, dict]:
        self._require(scene in self.scenes)
        return {name: item | {"source": name, "transform": dict(item["transform"])} for name, item in self.items[scene].items()}

    def _changed_layout(self) -> None:
        self._layout += 1
        self._publish({"obs.layout": self._layout})

    async def set_item_visible(self, scene: str, item: int, visible: bool) -> None:
        self._require(scene in self.items)
        next(i for i in self.items[scene].values() if i["id"] == item)["visible"] = visible
        self._changed_layout()

    async def filters(self, source: str) -> list[dict]:
        self._require(True)
        return [dict(f) for f in self.source_filters.get(source, [])]

    async def set_filter(self, source: str, name: str, on: bool) -> None:
        found = next((f for f in self.source_filters.get(source, []) if f["name"] == name), None)
        self._require(found is not None)
        found["on"] = on
        self._changed_layout()

    async def add_filter(self, source: str, name: str, kind: str, settings: dict) -> None:
        self._require(all(f["name"] != name for f in self.source_filters.get(source, [])))
        self.source_filters.setdefault(source, []).append({"name": name, "on": True})
        self._changed_layout()

    async def set_studio(self, on: bool) -> None:
        self._require(True)
        self.studio, self.preview = on, self.scene if on else None
        self._publish({"obs.studio": self.studio, "obs.preview": self.preview})

    async def set_preview(self, scene: str) -> None:
        self._require(self.studio and scene in self.scenes)
        self.preview = scene
        self._publish({"obs.preview": scene})

    async def take(self) -> None:
        self._require(self.studio)
        self.scene, self.preview = self.preview, self.scene
        self._publish({"obs.scene": self.scene, "obs.preview": self.preview})

    async def screenshot(self, source: str, file: Path) -> None:
        self._require(True)
        self.shots.append((source, str(file)))

    async def pause_recording(self, on: bool) -> None:
        self._require(self.started["record"] is not None)
        self.paused = on
        self._publish({"obs.record": self._output("record")})

    async def add_chapter(self, name: str) -> None:
        self._require(self.started["record"] is not None)
        self.chapters.append(name)

    async def recording_place(self) -> tuple[Path, str | None]:
        self._require(True)
        self.folder.mkdir(exist_ok=True)
        return self.folder, "Pretend recording.mp4" if self.started["record"] is not None else None

    async def set_virtual_camera(self, on: bool) -> None:
        self._require(True)
        self.camera = on
        self._publish({"obs.camera": on})

    async def stats(self) -> dict[str, float]:
        self._require(True)
        return {"fps": 60.0, "cpu": 2.5, "disk_gb": 512.0}

    async def run_frames(self, steps: list[Step]) -> None:
        self._require(True)
        self.steps += steps

    async def run_steps(self, steps: list[Step]) -> None:
        self._require(True)
        for step in steps:
            if step.request == "SetSceneItemTransform":
                scene = next((name for name, id in self.ids.items() if id == step.data["sceneUuid"]), None)
                item = next((i for i in self.items.get(scene, {}).values() if i["id"] == step.data["sceneItemId"]), None)
                self._require(item is not None)
                item["transform"] |= step.data["sceneItemTransform"]
                continue
            name = step.data["inputName"]
            match step.request:
                case "SetInputSettings":
                    self.files[name] = step.data["inputSettings"]["local_file"]
                    self.playing.pop(name, None)
                    if self.files[name]:
                        self.playing[name] = time.monotonic()
                case "TriggerMediaInputAction":
                    self.playing.pop(name, None)
                    if step.data["mediaAction"].endswith("RESTART"):
                        self.playing[name] = time.monotonic()
                case "SetInputMute":
                    self.inputs[name]["muted"] = step.data["inputMuted"]
                case "SetInputVolume":
                    self.inputs[name]["mul"] = step.data["inputVolumeMul"]
                case "SetInputAudioMonitorType":
                    self.monitored[name] = step.data["monitorType"] == MONITOR_ON

    async def send_to_pages(self, event: str, data: dict) -> None:
        self._require(True)
        self.pages.append(data)

    async def set_streaming(self, on: bool) -> None:
        self._run("stream", on)

    async def set_recording(self, on: bool) -> None:
        self._run("record", on)

    async def start_replay(self) -> None:
        self._require(self.replay["state"] != "unavailable")
        self.replay = self.replay | {"state": "on"}
        self._publish({"obs.replay": self.replay})

    async def save_replay(self) -> None:
        self._require(self.replay["state"] == "on")
        self.replay = self.replay | {"saves": self.replay["saves"] + 1}
        self._publish({"obs.replay": self.replay})

    def _run(self, output: str, on: bool) -> None:
        self._require(True)
        if on != (self.started[output] is not None):
            self.started[output] = time.monotonic() if on else None
            self.paused = False
            self._publish({f"obs.{output}": self._output(output)})

    def _output(self, output: str) -> dict:
        started = self.started[output]
        ms = 0 if started is None else int((time.monotonic() - started) * 1000)
        view = {"state": "off" if started is None else "paused" if output == "record" and self.paused else "on", "ms": ms, "problem": None}
        return view | ({"dropped": 0, "dropping": False} if output == "stream" else {})

    def _change_input(self, name: str, **change) -> None:
        self._require(name in self.inputs)
        self.inputs = self.inputs | {name: self.inputs[name] | change}
        self._publish({"obs.inputs": self.inputs})

    def _require(self, known: bool) -> None:
        if not self.online:
            raise ActionError("obs_offline")
        if not known:
            raise ActionError("obs_refused")
