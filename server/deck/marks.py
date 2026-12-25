"""Marks funny moments, and lists their times in a text file next to the recording."""

import asyncio
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from .actions import ActionError
from .obs.base import ObsAdapter

RUNNING = ("on", "paused", "reconnecting")
INTRO = "Each time is when Mark was tapped, so the moment itself is just before it.\n\n"


def clock(ms: int) -> str:
    seconds = ms // 1000
    return f"{seconds // 3600}:{seconds // 60 % 60:02}:{seconds % 60:02}"


class Marks:
    def __init__(self, obs: ObsAdapter, get: Callable[[str], Any], publish: Callable[[dict[str, Any]], None]) -> None:
        self._obs = obs
        self._get = get
        self._publish = publish
        self._of: tuple[str, str | None] | None = None  # what the count belongs to
        self._file: Path | None = None
        self._count = 0

    def on_obs(self, changes: dict[str, Any]) -> None:
        """A finished recording or stream takes its list with it."""
        if self._of and (changes.get(f"obs.{self._of[0]}") or {}).get("state") in ("off", "starting"):
            self._of = self._file = None
            self._publish({"pc.marks": None})

    def _running(self, output: str) -> dict[str, Any] | None:
        view = self._get(f"obs.{output}")
        return view if view and view["state"] in RUNNING else None

    async def mark(self) -> None:
        record, stream = self._running("record"), self._running("stream")
        main = record or stream
        if main is None:
            raise ActionError("nothing_to_mark")
        scene = self._get("obs.scene")
        folder, video = await self._obs.recording_place()
        of = ("record", video) if record else ("stream", None)
        if of != self._of or self._file is None:
            began = datetime.now() - timedelta(milliseconds=main["ms"])
            name = Path(video).stem if record and video else f"{'Recording' if record else 'Stream'} {began:%Y-%m-%d %H-%M}"
            self._of, self._file, self._count = of, folder / f"{name} - marks.txt", 0
        line = f"{clock(main['ms'])}   {scene}"
        if record and stream:
            line += f"   (in the stream: {clock(stream['ms'])})"
        try:
            await asyncio.to_thread(self._write, self._file, line)
        except OSError:
            raise ActionError("not_saved") from None
        self._count += 1
        self._publish({"pc.marks": {"count": self._count, "ms": main["ms"]}})
        if record and record["state"] == "on":
            try:
                await self._obs.add_chapter(f"Mark {clock(record['ms'])}")
            except ActionError:
                pass  # only Hybrid MP4 can hold chapters; the list has the time anyway

    @staticmethod
    def _write(file: Path, line: str) -> None:
        with file.open("a", encoding="utf-8") as out:
            out.write(f"{'' if out.tell() else INTRO}{line}\n")
