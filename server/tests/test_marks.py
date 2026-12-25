"""Marking funny moments."""

import asyncio

import pytest

from deck.actions import ActionError
from deck.marks import Marks
from deck.obs.fake import FakeObs


def marking(test):
    def wrapper(tmp_path):
        async def go():
            obs, state = FakeObs(), {}
            obs.folder = tmp_path
            marks = Marks(obs, state.get, state.update)

            def on_obs(changes):
                state.update(changes)
                marks.on_obs(changes)

            await obs.start(on_obs)
            running = lambda ms, name="on": {"state": name, "ms": ms, "problem": None}
            await test(marks, obs, state, tmp_path, running)

        asyncio.run(go())

    return wrapper


def lines(file):
    return file.read_text(encoding="utf-8").splitlines()[2:]


@marking
async def test_the_times_are_listed_next_to_the_video(marks, obs, state, folder, running):
    await obs.set_recording(True)
    state["obs.record"] = running(754_900)
    await marks.mark()
    state |= {"obs.record": running(3_725_000), "obs.stream": running(3_900_000), "obs.scene": "Büro 🔥"}
    await marks.mark()
    assert lines(folder / "Pretend recording - marks.txt") == ["0:12:34   Facecam", "1:02:05   Büro 🔥   (in the stream: 1:05:00)"]
    assert state["pc.marks"] == {"count": 2, "ms": 3_725_000} and obs.chapters == ["Mark 0:12:34", "Mark 1:02:05"]
    await obs.set_recording(False)
    assert state["pc.marks"] is None


@marking
async def test_a_stream_without_a_recording_can_be_marked_too(marks, obs, state, folder, running):
    await obs.set_streaming(True)
    state["obs.stream"] = running(61_000, "reconnecting")
    await marks.mark()
    state["obs.stream"] = running(121_000)  # its start time must not name a second file
    await marks.mark()
    (file,) = folder.iterdir()
    assert file.name.startswith("Stream 20") and lines(file) == ["0:01:01   Facecam", "0:02:01   Facecam"] and obs.chapters == []


@marking
async def test_a_recording_that_can_not_hold_chapters_still_gets_its_list(marks, obs, state, folder, running):
    async def refuse(name):
        raise ActionError("obs_refused")

    obs.add_chapter = refuse
    await obs.set_recording(True)
    await marks.mark()
    state["obs.record"] = running(5000, "paused")
    await marks.mark()
    assert len(lines(folder / "Pretend recording - marks.txt")) == 2


@marking
async def test_a_mark_that_was_not_saved_is_never_shown_as_saved(marks, obs, state, folder, running):
    with pytest.raises(ActionError, match="nothing_to_mark"):
        await marks.mark()
    await obs.set_recording(True)
    (folder / "Pretend recording - marks.txt").mkdir()  # so it can not be written
    with pytest.raises(ActionError, match="not_saved"):
        await marks.mark()
    assert state.get("pc.marks") is None
