"""Sources, filters and the zoom: a zoom must never damage the user's layout."""

import asyncio
import json

import pytest

from deck.actions import ActionError
from deck.obs.fake import FakeObs
from deck.view import KEPT, Aim, View, original, zoomed_transform

BASE = {"sourceWidth": 640, "sourceHeight": 480, "cropLeft": 10, "cropRight": 30, "cropTop": 0, "cropBottom": 20,
        "scaleX": 2.0, "scaleY": 1.5, "boundsType": "OBS_BOUNDS_NONE", "positionX": 5, "positionY": 6}


@pytest.mark.parametrize("zoom", [1.01, 1.5, 2.37, 4])
@pytest.mark.parametrize("x, y", [(0, 0), (0.5, 0.5), (1, 1), (0.31, 0.88)])
def test_the_frame_stays_the_same_size_and_the_picture_stays_inside_it(zoom, x, y):
    t = zoomed_transform(BASE, Aim(zoom, x, y))
    wide, high = 640 - t["cropLeft"] - t["cropRight"], 480 - t["cropTop"] - t["cropBottom"]
    assert wide * t["scaleX"] == pytest.approx(600 * 2) and high * t["scaleY"] == pytest.approx(460 * 1.5)
    assert t["cropLeft"] >= 10 and t["cropRight"] >= 30 and t["cropTop"] >= 0 and t["cropBottom"] >= 20
    assert set(t) == set(KEPT)  # never its position


def test_right_is_right_on_a_mirrored_source():
    plain, mirrored = zoomed_transform(BASE, Aim(2, 1, 0.5)), zoomed_transform(BASE | {"scaleX": -2.0}, Aim(2, 1, 0.5))
    assert plain["cropRight"] == 30 and mirrored["cropLeft"] == 10


def test_a_source_in_a_box_is_only_cropped():
    t = zoomed_transform(BASE | {"boundsType": "OBS_BOUNDS_SCALE_INNER"}, Aim(2, 0.5, 0.5))
    assert (t["scaleX"], t["scaleY"]) == (2.0, 1.5) and t["cropLeft"] == 160


def viewing(test, obs=None, file=None):
    def wrapper(tmp_path):
        async def go():
            fake, state = obs() if obs else FakeObs(), {}
            path = tmp_path / "zoom.json"
            if file:
                path.write_text(file, encoding="utf-8")
            view = View(path, {"Fire effect"}, ["Mic/Aux"], fake, state.update)
            await fake.start(view.on_obs)
            task = asyncio.create_task(view.run())
            await asyncio.sleep(0.2)
            try:
                await test(view, fake, state, path)
            finally:
                task.cancel()

        asyncio.run(go())

    wrapper.__name__ = test.__name__
    return wrapper


async def settle(check):
    async with asyncio.timeout(4):
        while not check():
            await asyncio.sleep(0.01)


def camera(obs, scene="Facecam"):
    return obs.items[scene]["Camera"]["transform"]


@viewing
async def test_lists_sources_and_filters_without_the_decks_own(view, obs, state, path):
    assert state["view.items"] == [{"name": "Camera", "visible": True, "zoomable": True},
                                   {"name": "Game picture", "visible": True, "zoomable": True},
                                   {"name": "Game", "visible": True, "zoomable": False}]
    assert [f["source"] for f in state["view.filters"]] == ["Camera", "Mic/Aux"]
    await view.set_visible("Camera", False)
    await view.set_filter("Mic/Aux", "Noise suppression", False)
    await settle(lambda: not state["view.items"][0]["visible"] and not state["view.filters"][1]["on"])
    with pytest.raises(ActionError, match="source_not_here"):
        await view.set_visible("Fire effect", True)


@viewing
async def test_zoom_in_and_back_leaves_no_trace(view, obs, state, path):
    before = dict(camera(obs))
    await asyncio.gather(view.aim("Camera", 2, 0.2, 0.5), view.aim("Camera", 3, 1, 0))
    assert state["view.zooms"] == {"Camera": {"zoom": 3, "x": 1, "y": 0}}
    await settle(lambda: camera(obs)["cropLeft"] == 427)
    assert json.loads(path.read_text())[0]["base"] == original(before)
    await view.aim("Camera", 1, 0.5, 0.5)
    await settle(lambda: camera(obs) == before and path.read_text() == "[]")
    assert state["view.zooms"] == {}


@viewing
async def test_zooming_right_after_a_scene_change_works(view, obs, state, path):
    await obs.switch_scene("Gameplay")
    await view.aim("Camera", 2, 0, 0)
    await settle(lambda: camera(obs, "Gameplay")["cropRight"] == 320)
    assert camera(obs)["cropRight"] == 0


@viewing
async def test_a_tap_meant_for_another_scene_is_refused(view, obs, state, path):
    with pytest.raises(ActionError, match="scene_changed"):
        await view.aim("Camera", 2, 0.5, 0.5, "Gameplay")
    with pytest.raises(ActionError, match="no_picture"):
        await view.aim("Game", 2, 0.5, 0.5)


@viewing
async def test_stopping_the_deck_undoes_a_zoom(view, obs, state, path):
    before = dict(camera(obs))
    await view.aim("Camera", 2, 0, 0)
    await settle(lambda: camera(obs) != before)
    await view.close()
    assert camera(obs) == before and path.read_text() == "[]"


@viewing
async def test_an_obs_restart_undoes_a_zoom(view, obs, state, path):
    before = dict(camera(obs))
    await view.aim("Camera", 2, 0, 0)
    await settle(lambda: camera(obs) != before)
    obs.set_online(False)
    assert state["view.items"] == [] and state["view.zooms"] == {}
    await asyncio.sleep(0.05)
    obs.set_online(True)
    await settle(lambda: camera(obs) == before and path.read_text() == "[]")
    await view.aim("Camera", 2, 0, 0)  # and it works again


@viewing
async def test_removing_one_source_keeps_the_way_back_for_the_other(view, obs, state, path):
    game = obs.items["Facecam"]["Game picture"]["transform"]
    before = dict(game)
    await view.aim("Camera", 4, 0, 0)
    await view.aim("Game picture", 2, 0, 0)
    del obs.items["Facecam"]["Camera"]
    await settle(lambda: game["cropRight"] == 960)
    await view.aim("Game picture", 1, 0.5, 0.5)
    await settle(lambda: game == before)


@viewing
async def test_renaming_the_scene_or_source_keeps_the_way_back(view, obs, state, path):
    before = dict(camera(obs))
    await view.aim("Camera", 2, 0, 0)
    await settle(lambda: camera(obs)["cropRight"] == 320)
    obs.items["Studio"] = obs.items.pop("Facecam")
    obs.items["Studio"]["Webcam"] = obs.items["Studio"].pop("Camera")
    obs.ids["Studio"] = obs.ids.pop("Facecam")
    obs.scenes[0] = obs.scene = "Studio"
    obs.set_online(True)
    await settle(lambda: "Webcam" in state["view.zooms"])
    await view.aim("Webcam", 1, 0.5, 0.5)
    await settle(lambda: obs.items["Studio"]["Webcam"]["transform"] == before)


@viewing
async def test_another_scene_collection_is_left_alone_and_the_first_repaired_later(view, obs, state, path):
    before = dict(camera(obs))
    await view.aim("Camera", 2, 0, 0)
    await settle(lambda: camera(obs)["cropRight"] == 320)
    obs.collection = "Other"
    obs.set_online(True)
    await asyncio.sleep(0.3)
    assert camera(obs)["cropRight"] == 320 and len(json.loads(path.read_text())) == 1
    obs.collection = "Main"
    obs.set_online(True)
    await settle(lambda: camera(obs) == before and path.read_text() == "[]")


@viewing
async def test_studio_mode_never_pretends_to_hide_the_camera(view, obs, state, path):
    await obs.set_studio(True)
    for change in view.set_visible("Camera", False), view.aim("Camera", 2, 0, 0):
        with pytest.raises(ActionError, match="studio_on"):
            await change
    assert obs.items["Facecam"]["Camera"]["visible"]


def test_a_camera_that_starts_later_can_be_zoomed(tmp_path, monkeypatch):
    monkeypatch.setattr("deck.view.LOOK_AGAIN", 0.05)

    async def check(view, obs, state, path):
        camera(obs).update(sourceWidth=0)
        await settle(lambda: not state["view.items"][0]["zoomable"])
        camera(obs).update(sourceWidth=640)
        await settle(lambda: state["view.items"][0]["zoomable"])
        await view.aim("Camera", 2, 0, 0)
        await settle(lambda: camera(obs)["cropRight"] == 320)
        camera(obs).update(sourceWidth=1280)  # another camera resolution
        await settle(lambda: camera(obs)["cropRight"] == 640)

    viewing(check)(tmp_path)


def zoomed_obs():
    obs = FakeObs()
    camera(obs).update(cropLeft=160, cropRight=160, scaleX=4.5)
    return obs


LEFT = json.dumps([{"scene": "id of Facecam", "item": 1, "collection": "Main", "base": {
    "cropLeft": 0, "cropRight": 0, "cropTop": 0, "cropBottom": 0, "scaleX": 2.25, "scaleY": 2.25}}])


def test_a_zoom_left_by_a_crash_is_undone(tmp_path):
    async def check(view, obs, state, path):
        assert (camera(obs)["cropLeft"], camera(obs)["scaleX"]) == (0, 2.25) and path.read_text() == "[]"

    viewing(check, zoomed_obs, LEFT)(tmp_path)


def test_a_damaged_file_does_not_stop_the_deck(tmp_path):
    async def check(view, obs, state, path):
        await view.aim("Camera", 2, 0, 0)

    viewing(check, None, '[{"scene": 3')(tmp_path)
