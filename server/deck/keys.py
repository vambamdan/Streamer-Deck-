"""The user's own keys: each one runs a list of deck actions, on a tap, a double tap or a hold.

A key can only do what the deck already allows, with the same checks. Going live, ending the stream and
stopping a recording stay out, because those need a deliberate hold on their own button.
"""

import asyncio
import json
import logging
import random
import secrets
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field, ValidationError, model_validator

from .actions import ActionError, ActionRegistry, Args

log = logging.getLogger(__name__)

ALLOWED = {
    "scene.switch", "transition.set", "transition.duration", "transition.enabled", "volume.set", "volume.mute",
    "record.set", "record.pause", "record.chapter", "replay.start", "replay.save", "sound.play", "sound.stop",
    "fire.play", "stock.died", "stock.shown", "source.visible", "filter.set", "zoom.aim", "studio.set", "studio.take",
    "screen.shot", "camera.set", "media.press", "shortcut.run", "timer.start", "timer.stop",
}
MAX_PAGES = 10
KEYS_PER_PAGE = 36
SCENE_TRIES = 100

Id = Annotated[str, Field(pattern=r"^[0-9a-f]{8}$")]
Title = Annotated[str, Field(min_length=1, max_length=24, pattern=r"\S")]
Gesture = Literal["tap", "double", "hold"]


class KeyStep(Args):
    action: Annotated[str, Field(max_length=40)]
    args: Annotated[dict[str, str | int | float | bool | None], Field(max_length=8)] = {}
    wait_ms: Annotated[int, Field(ge=0, le=30000)] = 0  # before this step


class Press(Args):
    order: Literal["all", "random", "turns"] = "all"  # turns: each press does the next step
    steps: Annotated[list[KeyStep], Field(min_length=1, max_length=20)]


class Key(Args):
    id: Id | None = None  # none: a new key
    name: Title
    icon: Annotated[str, Field(max_length=16)] = ""
    color: Literal["plain", "gold", "red", "green", "blue", "purple"] = "plain"
    tap: Press | None = None
    double: Press | None = None
    hold: Press | None = None

    @model_validator(mode="after")
    def does_something(self):
        if not (self.tap or self.double or self.hold):
            raise ValueError("a key needs at least one step")
        return self


class Page(Args):
    id: Id
    name: Title
    keys: Annotated[list[Key], Field(max_length=KEYS_PER_PAGE)] = []


class Book(Args):
    pages: Annotated[list[Page], Field(max_length=MAX_PAGES)]


class Keys:
    def __init__(self, file: Path, actions: ActionRegistry, publish: Callable[[dict[str, Any]], None],
                 scenes: Callable[[], tuple[str | None, str | None]] = lambda: (None, None)):
        """`scenes` gives the scene on screen and the one in the preview."""
        self._scenes = scenes
        self._file = file
        self._actions = actions
        self._publish = publish
        self._running: dict[str, asyncio.Task] = {}
        self._turns: dict[tuple[str, str], int] = {}
        self._problems = 0
        self._readable = True
        self._pages = self._load()

    def _load(self) -> list[Page]:
        try:
            return Book.model_validate_json(self._file.read_text(encoding="utf-8")).pages
        except FileNotFoundError:
            return [Page(id=secrets.token_hex(4), name="My keys")]
        except (OSError, ValueError):
            # Never written over: the user may be able to repair it.
            log.error("%s could not be read. Your keys are hidden until it is repaired or removed.", self._file.name)
            self._readable = False
            return []

    def view(self) -> dict[str, Any]:
        return {"keys.pages": [page.model_dump() for page in self._pages], "keys.running": list(self._running),
                "keys.shortcuts": self.shortcuts, "keys.problem": None}

    shortcuts: list[dict[str, str]] = []

    # --- pressing ---------------------------------------------------------

    async def press(self, id: str, how: Gesture) -> None:
        """Starts the key's steps. Pressing a key that is still busy stops it."""
        if id in self._running:
            self._running[id].cancel()
            return
        press = getattr(self._find(id)[1], how)
        if press is None:
            raise ActionError("key_empty")
        steps = press.steps
        if press.order == "random":
            steps = [random.choice(steps)]
        elif press.order == "turns":
            turn = self._turns.get((id, how), 0) % len(steps)
            self._turns[id, how] = turn + 1
            steps = [steps[turn]]
        if len(steps) == 1 and not steps[0].wait_ms:
            await self._do(steps[0])  # so a mistake is shown on the key at once
            return
        task = self._running[id] = asyncio.create_task(self._perform(id, steps))
        self._show_running()

        def finished(_: asyncio.Task) -> None:  # also when it was stopped before it began
            self._running.pop(id, None)
            self._show_running()

        task.add_done_callback(finished)

    async def _perform(self, id: str, steps: list[KeyStep]) -> None:
        done = 0
        try:
            for step in steps:
                await asyncio.sleep(step.wait_ms / 1000)
                await self._do(step)
                done += 1
        except ActionError as error:
            self._problems += 1
            self._publish({"keys.problem": {"key": id, "error": error.code, "n": self._problems}})
        except asyncio.CancelledError:
            pass
        except Exception:
            log.exception("Unexpected problem with a key")
        # A key that opens the mic and closes it later must never leave it open halfway.
        for step in steps[done:]:
            if step.action == "volume.mute" and step.args.get("muted") is True:
                try:
                    await self._do(step)
                except ActionError as error:
                    log.warning("A stopped key could not mute: %s", error.code)

    async def _do(self, step: KeyStep) -> None:
        self._check(step)
        target = {"scene.switch": step.args.get("scene"), "studio.take": self._scenes()[1]}.get(step.action)
        await self._actions.run(step.action, step.args)
        # The next step may be about the new scene, and OBS announces the change a moment later.
        for _ in range(SCENE_TRIES):
            if target is None or self._scenes()[0] == target:
                break
            await asyncio.sleep(0.01)

    def _check(self, step: KeyStep) -> None:
        if step.action not in ALLOWED or (step.action == "record.set" and step.args.get("on") is not True):
            raise ActionError("not_for_keys")
        self._actions.check(step.action, step.args)

    def _show_running(self) -> None:
        self._publish({"keys.running": list(self._running)})

    def close(self) -> None:
        for task in list(self._running.values()):
            task.cancel()

    # --- editing ----------------------------------------------------------

    def _page(self, id: str) -> Page:
        page = next((p for p in self._pages if p.id == id), None)
        if page is None:
            raise ActionError("key_gone")
        return page

    def _find(self, id: str) -> tuple[Page, Key]:
        for page in self._pages:
            for key in page.keys:
                if key.id == id:
                    return page, key
        raise ActionError("key_gone")

    def _store(self, pages: list[Page]) -> None:
        if not self._readable:
            raise ActionError("keys_broken")
        text = json.dumps({"pages": [page.model_dump() for page in pages]}, ensure_ascii=False, indent=1)
        temporary = self._file.with_suffix(".tmp")
        try:
            self._file.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_text(text, encoding="utf-8")
            temporary.replace(self._file)
        except OSError:
            raise ActionError("not_saved") from None
        self._pages = pages
        self._publish({"keys.pages": [page.model_dump() for page in pages]})

    def _with(self, changed: Page) -> list[Page]:
        return [changed if page.id == changed.id else page for page in self._pages]

    async def save(self, page_id: str, key: Key) -> None:
        for press in (key.tap, key.double, key.hold):
            for step in press.steps if press else []:
                self._check(step)
        page = self._page(page_id)
        if key.id is None:
            if len(page.keys) >= KEYS_PER_PAGE:
                raise ActionError("page_full")
            keys = [*page.keys, key.model_copy(update={"id": secrets.token_hex(4)})]
        elif any(k.id == key.id for k in page.keys):
            keys = [key if k.id == key.id else k for k in page.keys]
            self._turns = {turn: n for turn, n in self._turns.items() if turn[0] != key.id}
        else:
            raise ActionError("key_gone")
        self._store(self._with(page.model_copy(update={"keys": keys})))

    async def delete(self, id: str) -> None:
        page, _ = self._find(id)
        self._store(self._with(page.model_copy(update={"keys": [k for k in page.keys if k.id != id]})))
        if id in self._running:
            self._running[id].cancel()

    async def move(self, id: str, by: int) -> None:
        page, key = self._find(id)
        keys = [k for k in page.keys if k.id != id]
        keys.insert(max(0, min(len(keys), page.keys.index(key) + by)), key)
        self._store(self._with(page.model_copy(update={"keys": keys})))

    async def save_page(self, id: str | None, name: str) -> None:
        if id is not None:
            self._store(self._with(self._page(id).model_copy(update={"name": name})))
            return
        if len(self._pages) >= MAX_PAGES:
            raise ActionError("page_full")
        self._store([*self._pages, Page(id=secrets.token_hex(4), name=name)])

    async def delete_page(self, id: str) -> None:
        if self._page(id).keys:
            raise ActionError("page_not_empty")
        if len(self._pages) == 1:
            raise ActionError("last_page")
        self._store([page for page in self._pages if page.id != id])


class PressArgs(Args):
    key: Id
    how: Gesture


class SaveArgs(Args):
    page: Id
    key: Key


class KeyArgs(Args):
    key: Id


class MoveArgs(Args):
    key: Id
    by: Annotated[int, Field(ge=-KEYS_PER_PAGE, le=KEYS_PER_PAGE)]


class SavePageArgs(Args):
    page: Id | None = None
    name: Title


class PageArgs(Args):
    page: Id


def register_key_actions(actions: ActionRegistry, keys: Keys) -> None:
    actions.register("key.press", PressArgs, lambda a: keys.press(a.key, a.how))
    actions.register("key.save", SaveArgs, lambda a: keys.save(a.page, a.key))
    actions.register("key.delete", KeyArgs, lambda a: keys.delete(a.key))
    actions.register("key.move", MoveArgs, lambda a: keys.move(a.key, a.by))
    actions.register("page.save", SavePageArgs, lambda a: keys.save_page(a.page, a.name))
    actions.register("page.delete", PageArgs, lambda a: keys.delete_page(a.page))
