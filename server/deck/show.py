"""What the user put on the Show page: up to six scenes and eight sounds, each in a fixed place.

Until the user chooses, the page fills itself with the first scenes and sounds there are.
"""

import asyncio
import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .actions import ActionError

SCENES, SOUNDS = 6, 8


class ShowPage:
    def __init__(self, file: Path, publish: Callable[[dict[str, Any]], None]) -> None:
        self._file = file
        self._publish = publish
        self._places: dict[str, list[str | None] | None] = {"scenes": None, "sounds": None}
        try:
            saved = json.loads(file.read_text(encoding="utf-8"))
            for kind, size in (("scenes", SCENES), ("sounds", SOUNDS)):
                places = saved[kind]
                if isinstance(places, list) and len(places) <= size and all(p is None or isinstance(p, str) for p in places):
                    self._places[kind] = places
        except (OSError, ValueError, KeyError, TypeError):
            pass  # not chosen yet, or unreadable: the page fills itself

    def view(self) -> dict[str, Any]:
        return {f"show.{kind}": places for kind, places in self._places.items()}

    async def set(self, kind: str, places: list[str | None] | None) -> None:
        new = self._places | {kind: places}
        try:
            await asyncio.to_thread(self._write, json.dumps(new, ensure_ascii=False))
        except OSError:
            raise ActionError("not_saved") from None
        self._places = new
        self._publish(self.view())

    def _write(self, text: str) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._file.with_suffix(".tmp")
        temporary.write_text(text, encoding="utf-8")
        os.replace(temporary, self._file)
