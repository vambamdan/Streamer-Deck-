"""The scenes and sounds the user put on the Show page."""

import asyncio

from deck.app import ShowScenesArgs, ShowSoundsArgs
from deck.show import ShowPage


def test_places_are_kept_including_empty_ones(tmp_path):
    state = {}
    page = ShowPage(tmp_path / "data" / "show.json", state.update)
    assert page.view() == {"show.scenes": None, "show.sounds": None}
    asyncio.run(page.set("scenes", ["Büro", None, "Gameplay"]))
    assert state["show.scenes"] == ["Büro", None, "Gameplay"] and state["show.sounds"] is None
    assert ShowPage(tmp_path / "data" / "show.json", state.update).view()["show.scenes"] == ["Büro", None, "Gameplay"]
    asyncio.run(page.set("scenes", None))
    assert state["show.scenes"] is None


def test_a_damaged_file_starts_afresh(tmp_path):
    (tmp_path / "show.json").write_text('{"scenes": [1, 2], "sounds": []}')
    assert ShowPage(tmp_path / "show.json", print).view()["show.scenes"] is None


def test_only_sensible_places_are_accepted():
    for model, good, bad in (
        (ShowScenesArgs, ["a", None], [["a"] * 7, [""], [5], "a"]),
        (ShowSoundsArgs, ["0123456789ab", None], [["../x"], ["0123456789ab"] * 9]),
    ):
        model.model_validate({"places": good})
        model.model_validate({"places": None})
        for places in bad:
            try:
                model.model_validate({"places": places})
            except ValueError:
                continue
            raise AssertionError(places)
