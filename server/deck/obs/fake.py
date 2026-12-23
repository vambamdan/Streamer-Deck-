"""A pretend OBS for tests and for trying the deck without the real one."""

import time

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
                "obs.transitions": self.transitions,
                "obs.transition": self.transition,
                "obs.duration_ms": self.duration_ms,
                "obs.inputs": self.inputs,
                "obs.stream": self._output("stream"),
                "obs.record": self._output("record"),
                "obs.replay": self.replay,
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
        item = lambda id: {"id": id, "visible": False, "width": 1600, "height": 900}
        return {"Camera": item(1), "Fire stamp": item(2)} if scene == "Fire effect" else {"Fire effect": item(9)}

    async def run_frames(self, steps: list[Step]) -> None:
        self._require(True)
        self.steps += steps

    async def run_steps(self, steps: list[Step]) -> None:
        self._require(True)
        for step in steps:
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
            self._publish({f"obs.{output}": self._output(output)})

    def _output(self, output: str) -> dict:
        started = self.started[output]
        ms = 0 if started is None else int((time.monotonic() - started) * 1000)
        view = {"state": "off" if started is None else "on", "ms": ms, "problem": None}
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
