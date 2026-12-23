"""The transitions switch: off means every scene change is an instant cut."""

from typing import Any

from .actions import ActionError
from .obs.base import ObsAdapter


class TransitionSwitch:
    def __init__(self, obs: ObsAdapter):
        self._obs = obs
        self._all: list[dict[str, Any]] = []
        self._favorite: str | None = None  # the last one used, so switching on brings it back

    def on_obs(self, changes: dict[str, Any]) -> None:
        self._all = changes.get("obs.transitions", self._all)
        current = changes.get("obs.transition")
        if any(t["name"] == current and not t["cut"] for t in self._all):
            self._favorite = current

    async def set(self, on: bool) -> None:
        names = [t["name"] for t in self._all if t["cut"] != on]
        if not names:
            raise ActionError("no_transition" if on else "no_cut")
        await self._obs.set_transition(self._favorite if on and self._favorite in names else names[0])
