"""The Fire effect: it must always end with the overlay hidden and leave the user's layout alone."""

import asyncio

import pytest
from fastapi.testclient import TestClient
from test_app import WS, act, hello

from deck import fire as fire_module
from deck.actions import ActionError
from deck.app import create_app
from deck.config import Config, FireConfig, SoundsConfig
from deck.fire import Fire, fire_steps
from deck.obs.base import Step
from deck.obs.fake import FakeObs

CONFIG = FireConfig(scene="Fire effect", camera="Camera")
UP = {"obs.status": "connected", "obs.scenes": ["Facecam", "Fire effect"], "obs.scene": "Facecam"}
HIDE = Step.show("Facecam", 9, False)


def steps_for(focus=(0.5, 0.45), camera=(640, 480)):
    size = {"id": 1, "width": camera[0], "height": camera[1]}
    return fire_steps("Facecam", 9, FireConfig(scene="Fire effect", focus=focus), (1920, 1080, 60), size,
                      {"id": 2, "width": 1600, "height": 700})


@pytest.mark.parametrize("focus", [(0.5, 0.45), (0, 0), (1, 1)])
@pytest.mark.parametrize("camera", [(640, 480), (1920, 1080), (1080, 1920)])
def test_the_camera_always_fills_the_screen(focus, camera):
    for step in steps_for(focus, camera):
        if step.request == "SetSceneItemTransform" and step.data["sceneItemId"] == 1:
            t = step.data["sceneItemTransform"]
            assert t["positionX"] <= 0.01 and t["positionY"] <= 0.01
            assert t["positionX"] + camera[0] * t["scaleX"] >= 1919.9 and t["positionY"] + camera[1] * t["scaleY"] >= 1079.9


def test_it_only_shows_and_hides_the_overlay_in_the_users_scene():
    steps = steps_for()
    assert [s for s in steps if s.data.get("sceneName") == "Facecam"] == [Step.show("Facecam", 9, True), HIDE]
    assert steps[-1] == HIDE
    assert 2 < sum(s.data.get("sleepFrames", 0) for s in steps) / 60 < 4


def effect(test, obs=None):
    async def go():
        fake, state = obs or FakeObs(), {}
        fire = Fire(CONFIG, fire_module.Path("terminated.wav"), fake, None, state.update)
        await test(fire, fake, state)

    asyncio.run(go())


def test_a_second_press_while_it_runs_does_nothing():
    async def test(fire, obs, state):
        fire.on_obs(UP)
        await asyncio.gather(fire.play(), fire.play())
        await asyncio.sleep(0.01)
        assert obs.steps.count(HIDE) == 1 and state["bits.fire"] == "ready"

    effect(test)


def test_a_failure_midway_still_hides_the_overlay():
    class Breaks(FakeObs):
        async def run_frames(self, steps):
            if len(steps) > 1:
                raise ActionError("obs_timeout")
            await super().run_frames(steps)

    async def test(fire, obs, state):
        fire.on_obs(UP)
        await fire.play()
        await asyncio.sleep(0.01)
        assert obs.steps == [HIDE] and state["bits.fire"] == "ready"

    effect(test, Breaks())


def test_an_overlay_left_by_a_crash_is_hidden_on_connect():
    class Left(FakeObs):
        async def scene_items(self, scene):
            items = await super().scene_items(scene)
            return {name: item | {"visible": True} for name, item in items.items()}

    async def test(fire, obs, state):
        task = asyncio.create_task(fire.run())
        fire.on_obs(UP)
        await asyncio.sleep(0.01)
        task.cancel()
        assert obs.steps == [HIDE]

    effect(test, Left())


def test_a_camera_without_picture_is_explained():
    class Off(FakeObs):
        async def scene_items(self, scene):
            return {name: item | {"width": 0} for name, item in (await super().scene_items(scene)).items()}

    async def test(fire, obs, state):
        fire.on_obs(UP)
        with pytest.raises(ActionError, match="camera_off"):
            await fire.play()
        assert obs.steps == [] and state["bits.fire"] == "ready"

    effect(test, Off())


def test_from_the_ipad(obs, audio, client_dir, book, pairing, token, tmp_path):
    config = Config(sounds=SoundsConfig(source="Soundboard"), fire=CONFIG)
    app = create_app(config, obs, audio, client_dir, book, pairing, sounds_dir=tmp_path, effects_dir=tmp_path)
    with TestClient(app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 50000)) as web:
        with web.websocket_connect(WS) as socket:
            state = hello(socket, token)["state"]
            assert "Fire effect" not in state["obs"]["scenes"] and state["bits"]["fire"] == "ready"
            assert act(socket, "fire.play", {})[0] is None
            assert obs.files["Soundboard pad 1"].endswith("terminated.wav")
