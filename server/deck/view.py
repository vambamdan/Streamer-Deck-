"""What is on screen: the current scene's sources, their filters, and the zoom joystick.

Zooming keeps the source's frame where it is and shows a smaller part of the picture inside it, by cropping.
So the user's layout stays intact, and undoing a zoom means putting back the old crop and scale. Those are
kept in a file, because OBS would otherwise save a zoomed layout when the deck stops halfway.
"""

import asyncio
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .actions import ActionError
from .obs.base import ObsAdapter, Step
from .webcam import FILTER as CAMERA_CUT

log = logging.getLogger(__name__)

MAX_ZOOM = 4.0
SETTLE = 0.1  # OBS often announces several changes at once
FRAME = 1 / 30
EASE = 0.3  # the part of the remaining way done in each frame
CLOSE = 0.002
KEPT = ("cropLeft", "cropRight", "cropTop", "cropBottom", "scaleX", "scaleY")
LOOK_AGAIN = 3.0  # OBS doesn't say when a camera or game starts giving a picture
MIN_PICTURE = 16  # pixels; less than this can't be zoomed


@dataclass
class Aim:
    zoom: float = 1.0
    x: float = 0.5  # which part of the picture: 0 is its left edge, 1 its right edge
    y: float = 0.5


@dataclass
class Zoomed:
    """One source that is, or was just, zoomed in."""

    scene: str  # its id, which survives renaming
    item: int
    collection: str | None
    base: dict[str, Any]  # its transform before the zoom
    now: Aim = field(default_factory=Aim)
    goal: Aim = field(default_factory=Aim)
    resized: bool = False  # its picture got another size, so the crop must be worked out again


def original(base: dict[str, Any]) -> dict[str, Any]:
    return {key: base[key] for key in KEPT}


def zoomed_transform(base: dict[str, Any], aim: Aim) -> dict[str, Any]:
    """The crop and scale that show the aimed part of the picture in the same frame as before."""
    if aim.zoom <= 1:
        return original(base)
    changes: dict[str, Any] = {}
    for axis, first, last, size, part in (("X", "cropLeft", "cropRight", "sourceWidth", aim.x),
                                          ("Y", "cropTop", "cropBottom", "sourceHeight", aim.y)):
        scale = base[f"scale{axis}"]
        whole = base[size] - base[first] - base[last]
        shown = max(1, round(whole / aim.zoom))
        # On a mirrored source, right on screen is left in the picture.
        start = round((whole - shown) * (part if scale >= 0 else 1 - part))
        changes[first] = int(base[first] + start)
        changes[last] = int(whole - shown - start + base[last])
        # A source fitted into a box is scaled by OBS itself.
        changes[f"scale{axis}"] = scale * whole / shown if base["boundsType"] == "OBS_BOUNDS_NONE" else scale
    return changes


def can_zoom(item: dict[str, Any]) -> bool:
    t = item["transform"]
    return (item["visible"] and t["sourceWidth"] - t["cropLeft"] - t["cropRight"] >= MIN_PICTURE
            and t["sourceHeight"] - t["cropTop"] - t["cropBottom"] >= MIN_PICTURE)


class View:
    def __init__(self, file: Path, hidden: set[str], also_filters: list[str], obs: ObsAdapter,
                 publish: Callable[[dict[str, Any]], None]):
        self._file = file
        self._hidden = hidden  # the deck's own sources, which are not the user's to switch
        self._also_filters = also_filters  # sound sources that are in no scene, such as the mic
        self._obs = obs
        self._publish = publish
        self._connected = False
        self._scene: str | None = None
        self._ids: dict[str, str] = {}
        self._collection: str | None = None
        self._studio = False
        self._changed = asyncio.Event()
        self._moving = asyncio.Event()
        self._items: dict[str, dict[str, Any]] = {}
        self._zoomed: dict[tuple[str, int], Zoomed] = {}
        self._starting = asyncio.Lock()
        self._reading = asyncio.Lock()
        self._left = self._load()  # zooms from before a crash, still to be undone
        self._undo_left = bool(self._left)

    def on_obs(self, changes: dict[str, Any]) -> dict[str, Any]:
        """Returns the changes without what means nothing to devices."""
        was = self._connected
        if "obs.status" in changes:
            self._connected = changes["obs.status"] == "connected"
        self._ids = changes.get("obs.scene_ids", self._ids)
        self._studio = changes.get("obs.studio", self._studio) is True
        collection = changes.get("obs.collection", self._collection)
        if (was and not self._connected) or collection != self._collection:
            # OBS keeps the zoom, but its numbers may be different when it, or this collection, returns.
            self._left += [self._record(z) for z in self._zoomed.values()]
            self._zoomed.clear()
            self._items = {}
            self._report([])
        if (self._connected and not was) or collection != self._collection:
            self._undo_left = bool(self._left)
        self._collection = collection
        if "obs.scene" in changes and changes["obs.scene"] != self._scene:
            self._scene = changes["obs.scene"]
            self._items = {}
            self._report([])
        if changes.keys() & {"obs.scene", "obs.status", "obs.layout"}:
            self._changed.set()
        return {key: value for key, value in changes.items() if key not in ("obs.layout", "obs.scene_ids", "obs.collection")}

    # --- what is there ----------------------------------------------------

    async def run(self) -> None:
        await asyncio.gather(self._follow(), self._animate())

    async def _follow(self) -> None:
        while True:
            try:
                async with asyncio.timeout(LOOK_AGAIN):
                    await self._changed.wait()
                await asyncio.sleep(SETTLE)
                news = True
            except TimeoutError:
                news = False
            self._changed.clear()
            try:
                await self.refresh(news)
            except ActionError:
                pass  # OBS is gone or changing; it announces itself again
            except Exception:
                log.exception("Unexpected problem while reading the sources")

    async def refresh(self, with_filters: bool = True) -> None:
        async with self._reading:  # nobody may see a source before an old zoom on it was undone
            if not self._connected or self._scene is None:
                return
            if self._undo_left:
                await self._restore_left()
                self._undo_left = False
            scene = self._scene
            items = {name: item for name, item in (await self._obs.scene_items(scene)).items() if item["source"] not in self._hidden}
            filters: list[dict[str, Any]] | None = None
            if with_filters:
                filters = []
                for source in dict.fromkeys([*(item["source"] for item in items.values()), *self._also_filters]):
                    try:
                        filters += [{"source": source, **found} for found in await self._obs.filters(source)
                                    if found["name"] != CAMERA_CUT]  # it has its own button
                    except ActionError as error:
                        if error.code != "obs_refused":  # refused: that source does not exist
                            raise
            if scene == self._scene and self._connected:
                self._items = items
                self._follow_sizes()
                self._report(filters)

    def _follow_sizes(self) -> None:
        for item in self._items.values():
            z = self._zoomed.get((self._ids.get(self._scene), item["id"]))
            size = {key: item["transform"][key] for key in ("sourceWidth", "sourceHeight")}
            if z and all(size.values()) and size != {key: z.base[key] for key in size}:
                z.base = z.base | size
                z.resized = True
                self._moving.set()

    def _report(self, filters: list[dict[str, Any]] | None = None) -> None:
        names = {(self._ids.get(self._scene), item["id"]): name for name, item in self._items.items()}
        changes: dict[str, Any] = {
            "view.items": [{"name": name, "visible": item["visible"], "zoomable": can_zoom(item)} for name, item in self._items.items()],
            "view.zooms": {names[key]: {"zoom": round(z.goal.zoom, 3), "x": round(z.goal.x, 3), "y": round(z.goal.y, 3)}
                           for key, z in self._zoomed.items() if key in names and z.goal.zoom > 1},
        }
        if filters is not None:
            changes["view.filters"] = filters
        self._publish(changes)

    # --- switches ---------------------------------------------------------

    async def _here(self, source: str, scene: str | None) -> dict[str, Any]:
        if not self._connected:
            raise ActionError("obs_offline")
        if scene is not None and scene != self._scene:
            raise ActionError("scene_changed")
        if not self._items:
            await self.refresh()  # the scene changed a moment ago, for example in an earlier step of a key
        if source not in self._items:
            raise ActionError("source_not_here")
        return self._items[source]

    async def set_visible(self, source: str, on: bool, scene: str | None = None) -> None:
        item = await self._here(source, scene)
        self._no_studio()
        await self._obs.set_item_visible(self._scene, item["id"], on)

    def _no_studio(self) -> None:
        """In studio mode viewers see a copy of the scene, so a "hidden" camera would still be on air."""
        if self._studio:
            raise ActionError("studio_on")

    async def set_filter(self, source: str, name: str, on: bool) -> None:
        if source in self._hidden or name == CAMERA_CUT:
            raise ActionError("source_not_here")
        await self._obs.set_filter(source, name, on)

    # --- zoom -------------------------------------------------------------

    async def aim(self, source: str, zoom: float, x: float, y: float, scene: str | None = None) -> None:
        """Glides to this part of the picture. Zoom 1 puts the source back exactly as it was."""
        found = await self._here(source, scene)
        name, scene = self._scene, self._ids.get(self._scene)
        key = (scene, found["id"])
        if zoom > 1:
            self._no_studio()
        async with self._starting:  # two quick messages must not both remember "the original"
            if key not in self._zoomed:
                if zoom <= 1:
                    return
                item = next((i for i in (await self._obs.scene_items(name)).values() if i["id"] == found["id"]), None)
                if scene is None or item is None or not can_zoom(item):
                    raise ActionError("no_picture")
                if not self._connected or self._ids.get(name) != scene:
                    raise ActionError("scene_changed")
                self._zoomed[key] = Zoomed(scene, item["id"], self._collection, item["transform"], Aim(1, x, y))
                try:
                    self._save()  # before OBS changes anything
                except OSError:
                    del self._zoomed[key]
                    raise ActionError("not_saved") from None
            self._zoomed[key].goal = Aim(zoom, x, y)
        self._report()
        self._moving.set()

    async def _animate(self) -> None:
        clock = asyncio.get_running_loop().time
        while True:
            await self._moving.wait()
            began = clock()
            moving = [z for z in self._zoomed.values() if z.now != z.goal or z.resized]
            if not moving:
                self._moving.clear()
                continue
            for z in moving:
                z.resized = False
                self._step(z)
            steps = [Step.transform(z.scene, z.item, zoomed_transform(z.base, z.now)) for z in moving]
            gone: list[Zoomed] = []
            try:
                try:
                    await self._obs.run_steps(steps)
                except ActionError as error:
                    if error.code != "obs_refused":
                        raise
                    for z, step in zip(moving, steps):  # one of them was removed; the others go on
                        try:
                            await self._obs.run_steps([step])
                        except ActionError as error:
                            if error.code != "obs_refused":
                                raise
                            gone.append(z)
            except ActionError:
                for z in moving:
                    z.resized = True  # not certain that it arrived, so send it again
                await asyncio.sleep(0.5)
            except Exception:
                log.exception("Unexpected problem while zooming")
                await asyncio.sleep(0.5)
            else:
                done = [z for z in moving if z in gone or (z.now == z.goal and z.goal.zoom <= 1)]
                for z in done:
                    if self._zoomed.get((z.scene, z.item)) is z:
                        del self._zoomed[z.scene, z.item]
                        if z in gone:  # perhaps only its scene collection is gone
                            self._left.append(self._record(z))
                if done:
                    self._save_quietly()
                    self._report()
                if gone:
                    self._changed.set()
            await asyncio.sleep(max(0.0, FRAME - (clock() - began)))

    @staticmethod
    def _step(z: Zoomed) -> None:
        goal = z.goal
        ways = [(goal.zoom - z.now.zoom), (goal.x - z.now.x), (goal.y - z.now.y)]
        if max(map(abs, ways)) < CLOSE or (goal.zoom <= 1 and z.now.zoom < 1 + CLOSE * 5):
            z.now = goal
        else:
            z.now = Aim(z.now.zoom + ways[0] * EASE, z.now.x + ways[1] * EASE, z.now.y + ways[2] * EASE)

    # --- undoing what a crash left behind ---------------------------------

    @staticmethod
    def _record(z: Zoomed) -> dict[str, Any]:
        return {"scene": z.scene, "item": z.item, "collection": z.collection, "base": original(z.base)}

    def _save(self) -> None:
        records = [*self._left, *(self._record(z) for z in self._zoomed.values())]
        self._file.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._file.with_suffix(".tmp")
        temporary.write_text(json.dumps(records), encoding="utf-8")
        temporary.replace(self._file)

    def _save_quietly(self) -> None:
        try:
            self._save()
        except OSError:
            log.warning("Could not update %s.", self._file.name)

    def _load(self) -> list[dict[str, Any]]:
        try:
            records = json.loads(self._file.read_text(encoding="utf-8"))
            return [{"scene": str(r["scene"]), "item": int(r["item"]), "collection": r["collection"],
                     "base": {key: float(r["base"][key]) if key.startswith("scale") else int(r["base"][key]) for key in KEPT}}
                    for r in records]
        except FileNotFoundError:
            return []
        except (OSError, ValueError, KeyError, TypeError):
            log.warning("%s could not be read, so an old zoom may still be in OBS.", self._file.name)
            return []

    async def _restore_left(self) -> None:
        for record in list(self._left):
            if record["collection"] != self._collection:
                continue  # it waits until that scene collection is open again
            try:
                await self._obs.run_steps([Step.transform(record["scene"], record["item"], record["base"])])
            except ActionError as error:
                if error.code != "obs_refused":  # refused: the source was removed for good
                    raise
            self._left.remove(record)
        self._save_quietly()

    async def close(self) -> None:
        """Puts every source back before the deck stops."""
        if not self._connected:
            return
        for key, z in list(self._zoomed.items()):
            try:
                await self._obs.run_steps([Step.transform(z.scene, z.item, original(z.base))])
                del self._zoomed[key]
            except ActionError:
                pass  # the file still knows, so the next start undoes it
        self._save_quietly()
