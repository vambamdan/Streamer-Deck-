"""A pretend OBS for tests and for trying the deck without the real one."""

from ..actions import ActionError
from .base import Publish


class FakeObs:
    def __init__(self) -> None:
        self.scenes = ["Facecam", "Gameplay", "In the Cyber Bunker", "Be Right Back"]
        self.transitions = [{"name": "Cut", "fixed": True}, {"name": "Fade", "fixed": False}]
        self.scene = "Facecam"
        self.transition = "Fade"
        self.duration_ms = 300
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
            })
        else:
            self._publish({"obs.status": "offline"})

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

    def _require(self, known: bool) -> None:
        if not self.online:
            raise ActionError("obs_offline")
        if not known:
            raise ActionError("obs_refused")
