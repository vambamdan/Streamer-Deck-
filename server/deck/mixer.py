"""Turns OBS inputs and Windows apps into the deck's volume channels."""

import math
from collections.abc import Callable
from typing import Any

from .actions import ActionError
from .audio.base import AudioAdapter, AudioSnapshot
from .config import ChannelConfig, ChannelKind
from .game import GameSound
from .obs.base import ObsAdapter

SILENT_MUL = 1e-5  # -100 dB, the bottom of the OBS fader

Save = Callable[[str, ChannelKind, str | None], None]


def level_to_mul(level: float) -> float:
    """Slider position to OBS volume. The cube gives the useful -30 to 0 dB range most of the slider."""
    return level**3


def mul_to_level(mul: float) -> float:
    # OBS allows boosts above 0 dB; the slider stops at the top but the dB value stays true.
    return 0.0 if mul < SILENT_MUL else round(min(1.0, mul ** (1 / 3)), 3)


def mul_to_db(mul: float) -> float | None:
    return None if mul < SILENT_MUL else round(20 * math.log10(mul), 1)


class Mixer:
    def __init__(self, channels: list[ChannelConfig], obs: ObsAdapter, audio: AudioAdapter,
                 publish: Callable[[dict[str, Any]], None], save: Save):
        self._channels = {channel.id: channel for channel in channels}
        self._obs = obs
        self._audio = audio
        self._publish = publish
        self._save = save
        self._inputs: dict[str, dict[str, Any]] = {}  # OBS inputs: {name: {"mul", "muted"}}
        self._obs_connected = False
        self._sound = AudioSnapshot()
        self.game: GameSound | None = None

    def on_obs(self, changes: dict[str, Any]) -> None:
        """Receives everything the OBS adapter publishes; inputs become channels, the rest passes through."""
        changes = dict(changes)
        inputs = changes.pop("obs.inputs", None)
        if "obs.status" in changes:
            self._obs_connected = changes["obs.status"] == "connected"
        if not self._obs_connected:
            inputs = {}
        if inputs is not None:
            self._inputs = inputs
            changes |= self.view()
        self._publish(changes)

    def on_audio(self, snapshot: AudioSnapshot) -> None:
        self._sound = snapshot
        self._publish(self.view())

    def view(self) -> dict[str, Any]:
        changes: dict[str, Any] = {f"channels.{id}": self._describe(c) for id, c in self._channels.items()}
        changes["audio.apps"] = sorted(self._sound.apps, key=str.casefold)
        changes["audio.inputs"] = list(self._inputs)
        return changes

    def _describe(self, channel: ChannelConfig) -> dict[str, Any]:
        view = {"name": channel.name, "kind": channel.kind, "target": channel.target,
                "status": "missing", "level": None, "db": None, "muted": None}
        if channel.kind != "master" and channel.target is None:
            return view | {"status": "unset"}
        if channel.kind == "obs":
            if self.game and channel.target == self.game.source:
                view["playing"] = self.game.playing
            source = self._inputs.get(channel.target)
            if source is None:
                return view
            mul = source["mul"]
            return view | {"status": "ready", "level": mul_to_level(mul), "db": mul_to_db(mul), "muted": source["muted"]}
        level = self._sound.master if channel.kind == "master" else self._sound.apps.get(self._running_name(channel))
        if level is None:
            return view
        return view | {"status": "ready", "level": level.volume, "muted": level.muted}

    def _running_name(self, channel: ChannelConfig) -> str | None:
        """The app's name as Windows reports it now; config.yaml may use different capitals."""
        if channel.kind == "master":
            return None
        return next((name for name in self._sound.apps if name.casefold() == channel.target.casefold()), None)

    async def set_level(self, id: str, level: float) -> None:
        channel = self._ready(id)
        if channel.kind == "obs":
            await self._obs.set_input_volume(channel.target, level_to_mul(level))
        else:
            await self._audio.set_volume(self._running_name(channel), level)

    async def set_muted(self, id: str, muted: bool) -> None:
        channel = self._ready(id)
        if channel.kind == "obs":
            await self._obs.set_input_muted(channel.target, muted)
        else:
            await self._audio.set_muted(self._running_name(channel), muted)

    async def assign(self, id: str, kind: ChannelKind | None, target: str | None) -> None:
        channel = self._known(id)
        choices = {"obs": self._inputs, "app": self._sound.apps}
        if channel.kind == "master" or kind == "master" or (kind is None) != (target is None):
            raise ActionError("bad_arguments")
        if kind is not None and target not in choices[kind]:
            raise ActionError("channel_unavailable")
        updated = channel.model_copy(update={"kind": kind or channel.kind, "target": target})
        try:
            self._save(id, updated.kind, target)
        except OSError:
            raise ActionError("not_saved") from None
        self._channels[id] = updated
        self._publish(self.view())

    def _known(self, id: str) -> ChannelConfig:
        if id not in self._channels:
            raise ActionError("bad_arguments")
        return self._channels[id]

    def _ready(self, id: str) -> ChannelConfig:
        channel = self._known(id)
        if self._describe(channel)["status"] != "ready":
            raise ActionError("channel_unavailable")
        return channel
