"""The Fire button: zooms in on the camera and slams a stamp over it, then puts everything back.

It all happens in an overlay: an OBS scene with its own copy of the camera, placed hidden on top of the
real scenes. The user's own layout is never changed, so undoing the effect only means hiding the overlay.
"""

import asyncio
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .actions import ActionError
from .config import FireConfig
from .obs.base import ObsAdapter, Step
from .sounds import Soundboard

log = logging.getLogger(__name__)

ZOOM_SECONDS = 0.6  # the slam in terminated.wav comes at this moment
SLAM_SECONDS = 0.1
SHAKE_SECONDS = 0.35
SHOW_SECONDS = 1.7
ZOOM = 1.45
STAMP_WIDTH = 0.72  # of the canvas
HIDE_TRIES = 5


def fire_steps(scene: str, overlay_id: int, config: FireConfig, canvas: tuple[int, int, float],
               camera: dict[str, Any], stamp: dict[str, Any]) -> list[Step]:
    """Everything OBS must do, frame by frame, ending with the overlay hidden again."""
    width, height, fps = canvas
    frames = lambda seconds: max(1, round(seconds * fps))

    def place_camera(zoom: float, dx: float = 0, dy: float = 0) -> Step:
        scale = max(width / camera["width"], height / camera["height"]) * zoom
        w, h = camera["width"] * scale, camera["height"] * scale
        # Aim at the face, but never past the edge of the picture.
        x = min(0.0, max(width - w, width / 2 - config.focus[0] * w + dx))
        y = min(0.0, max(height - h, height / 2 - config.focus[1] * h + dy))
        return Step.move(config.scene, camera["id"], x, y, scale)

    def place_stamp(size: float, dx: float = 0, dy: float = 0) -> Step:
        scale = width * STAMP_WIDTH / stamp["width"] * size
        x = width / 2 - stamp["width"] * scale / 2 + dx
        y = height * 0.62 - stamp["height"] * scale / 2 + dy
        return Step.move(config.scene, stamp["id"], x, y, scale)

    steps = [Step.show(config.scene, stamp["id"], False), place_camera(1), Step.show(scene, overlay_id, True), Step.wait(1)]
    for n in range(1, frames(ZOOM_SECONDS) + 1):
        part = n / frames(ZOOM_SECONDS)
        steps += [place_camera(1 + (ZOOM - 1) * part * part), Step.wait(1)]
    slam = frames(SLAM_SECONDS)
    for n in range(slam + 1):
        steps.append(place_stamp(1 + 2.2 * (1 - n / slam) ** 2))
        if n == 0:
            steps.append(Step.show(config.scene, stamp["id"], True))
        steps.append(Step.wait(1))
    shake = frames(SHAKE_SECONDS)
    for n in range(shake + 1):
        force = width * 0.012 * (1 - n / shake) * (1 if n // 2 % 2 else -1)
        steps += [place_camera(ZOOM, force, -force / 2), place_stamp(1, -force / 2, force / 2), Step.wait(1)]
    return steps + [Step.wait(frames(SHOW_SECONDS)), Step.show(scene, overlay_id, False)]


class Fire:
    def __init__(self, config: FireConfig, sound: Path, obs: ObsAdapter, sounds: Soundboard | None,
                 publish: Callable[[dict[str, Any]], None]):
        self._config = config
        self._sound = sound.resolve()
        self._obs = obs
        self._sounds = sounds
        self._publish = publish
        self._connected = False
        self._scenes: list[str] = []
        self._scene: str | None = None
        self._studio = False
        self._running: asyncio.Task | None = None
        self._tidy = asyncio.Event()

    def on_obs(self, changes: dict[str, Any]) -> dict[str, Any]:
        """Returns the changes without the overlay, which is not a scene to switch to."""
        was = self._connected
        if "obs.status" in changes:
            self._connected = changes["obs.status"] == "connected"
        if "obs.scene" in changes:
            self._scene = changes["obs.scene"]
        self._studio = changes.get("obs.studio", self._studio) is True
        if "obs.scenes" in changes:
            self._scenes = changes["obs.scenes"]
            changes = changes | {"obs.scenes": [s for s in self._scenes if s != self._config.scene]}
        if self._connected and not was:
            self._tidy.set()
        self._report()
        return changes

    def _report(self) -> None:
        ready = self._connected and self._config.scene in self._scenes
        self._publish({"bits.fire": None if not ready else "running" if self._running else "ready"})

    async def run(self) -> None:
        """After connecting, hides an overlay that a crash may have left on screen."""
        while True:
            await self._tidy.wait()
            self._tidy.clear()
            for scene in self._scenes:
                try:
                    item = (await self._obs.scene_items(scene)).get(self._config.scene)
                    if item and item["visible"] and not self._running:
                        await self._obs.run_frames([Step.show(scene, item["id"], False)])
                except ActionError:
                    break  # OBS went away; connecting again starts this over

    async def play(self) -> None:
        if self._running:
            return
        # Taken before the first await, so two taps can never both start it.
        self._running = asyncio.current_task()
        try:
            scene = self._scene
            if not self._connected or scene is None:
                raise ActionError("obs_offline")
            if self._studio:  # viewers then see a copy of the scene, which the overlay never reaches
                raise ActionError("studio_on")
            overlay = (await self._obs.scene_items(scene)).get(self._config.scene)
            parts = await self._obs.scene_items(self._config.scene) if overlay else {}
            camera, stamp = parts.get(self._config.camera), parts.get(self._config.stamp)
            if not overlay or not camera or not stamp:
                raise ActionError("fire_not_here")
            if not camera["width"] or not camera["height"]:
                raise ActionError("camera_off")
            if not stamp["width"]:
                raise ActionError("fire_not_here")
            steps = fire_steps(scene, overlay["id"], self._config, await self._obs.canvas(), camera, stamp)
        except BaseException:
            self._running = None
            raise
        self._running = asyncio.create_task(self._perform(steps, steps[-1]))
        self._report()

    async def _perform(self, steps: list[Step], hide: Step) -> None:
        try:
            if self._sounds:
                try:
                    await self._sounds.play_effect(self._sound)
                except ActionError:
                    pass  # the picture still works without its sound
            await self._obs.run_frames(steps)
        except ActionError as error:
            log.warning("The Fire effect was cut short: %s", error.code)
            for _ in range(HIDE_TRIES):
                try:
                    await self._obs.run_frames([hide])
                    break
                except ActionError:
                    await asyncio.sleep(0.5)
        except Exception:
            log.exception("Unexpected problem with the Fire effect")
        finally:
            self._running = None
            self._report()
