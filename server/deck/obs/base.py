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
}


class ObsAdapter(Protocol):
    """Also publishes "obs.inputs": {name: {"mul": volume from 0 to 1 or above, "muted": bool}}."""

    async def start(self, publish: Publish) -> None: ...
    async def stop(self) -> None: ...
    async def switch_scene(self, scene: str) -> None: ...
    async def set_transition(self, transition: str) -> None: ...
    async def set_duration(self, ms: int) -> None: ...
    async def set_input_volume(self, name: str, mul: float) -> None: ...
    async def set_input_muted(self, name: str, muted: bool) -> None: ...
