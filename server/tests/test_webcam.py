"""The emergency switch for the webcam."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from deck.actions import ActionError
from deck.app import create_app
from deck.obs.fake import FakeObs
from deck.view import View
from deck.webcam import BLACK, FILTER, Webcam
from obs_server import ObsServer
from test_app import WS, hello
from test_real_obs import free_port, running


def watching(test):
    def wrapper(tmp_path):
        async def go():
            obs, state = FakeObs(), {}
            webcam = Webcam("Camera", obs, state.update)
            await obs.start(webcam.on_obs)
            task = asyncio.create_task(webcam.run())
            await asyncio.sleep(0.05)
            try:
                await test(webcam, obs, state)
            finally:
                task.cancel()

        asyncio.run(go())

    wrapper.__name__ = test.__name__
    return wrapper


def cut(obs):
    return [f["on"] for f in obs.source_filters["Camera"] if f["name"] == FILTER]


@watching
async def test_cuts_and_brings_back(webcam, obs, state):
    assert state["view.webcam"] is True and cut(obs) == []  # nothing is added to OBS before it is needed
    await webcam.set(False)
    assert state["view.webcam"] is False and cut(obs) == [True]
    await webcam.set(False)  # tapping twice in a panic changes nothing
    assert state["view.webcam"] is False
    await webcam.set(True)
    assert state["view.webcam"] is True and cut(obs) == [False]
    await webcam.set(False)
    assert cut(obs) == [True]


@watching
async def test_works_in_studio_mode_and_stays_cut_after_scene_changes_and_restarts(webcam, obs, state):
    await obs.set_studio(True)
    await webcam.set(False)
    await obs.switch_scene("Gameplay")
    assert state["view.webcam"] is False
    obs.set_online(False)
    assert state["view.webcam"] is None
    with pytest.raises(ActionError, match="obs_offline"):
        await webcam.set(False)
    obs.set_online(True)
    await asyncio.sleep(0.05)
    assert state["view.webcam"] is False


@watching
async def test_follows_a_change_made_in_obs(webcam, obs, state):
    await webcam.set(False)
    await obs.set_filter("Camera", FILTER, False)
    await asyncio.sleep(0.05)
    assert state["view.webcam"] is True


@watching
async def test_never_claims_a_cut_that_did_not_happen(webcam, obs, state):
    async def says_yes(*args):
        pass

    obs.add_filter = says_yes
    with pytest.raises(ActionError, match="obs_refused"):
        await webcam.set(False)
    assert state["view.webcam"] is True


def test_the_camera_page_does_not_list_it(tmp_path):
    async def go():
        obs, state = FakeObs(), {}
        await obs.start(lambda changes: None)
        await obs.add_filter("Camera", FILTER, "", {})
        view = View(tmp_path / "zoom.json", set(), [], obs, state.update)
        await obs.start(view.on_obs)
        await view.refresh()
        assert FILTER not in [f["name"] for f in state["view.filters"]]
        with pytest.raises(ActionError):
            await view.set_filter("Camera", FILTER, False)

    asyncio.run(go())


def test_with_the_real_protocol():
    async def go():
        server = ObsServer(free_port())
        await server.start()
        async with running(server) as (adapter, store):
            async with asyncio.timeout(5):
                while store.get("obs.status") != "connected":
                    await asyncio.sleep(0.01)
            state = {}
            webcam = Webcam("Camera", adapter, state.update)
            webcam.on_obs({"obs.status": "connected"})
            await webcam.set(False)
            assert state["view.webcam"] is False
            assert server.created == [{"sourceName": "Camera", "filterName": FILTER, "filterKind": "color_filter_v2", "filterSettings": BLACK}]
            await webcam.set(True)
            await webcam.set(False)
            assert len(server.created) == 1 and state["view.webcam"] is False
            gone = Webcam("Gone", adapter, state.update)  # not in this scene collection
            gone.on_obs({"obs.status": "connected"})
            with pytest.raises(ActionError, match="no_webcam"):
                await gone.set(False)
            await gone._read()
            assert state["view.webcam"] is None
        await server.stop()

    asyncio.run(go())


def test_a_device_can_cut_it(config, obs, audio, client_dir, book, pairing, token):
    config.webcam.source = "Camera"
    app = create_app(config, obs, audio, client_dir, book, pairing)
    with TestClient(app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 50000)) as web, web.websocket_connect(WS) as socket:
        hello(socket, token)
        for args, wanted in (({"on": False}, True), ({"on": "no"}, "bad_arguments"), ({"source": "Mic/Aux", "on": False}, "bad_arguments")):
            socket.send_json({"type": "action", "t": 2, "id": "a1", "action": "webcam.set", "args": args})
            while (message := socket.receive_json())["type"] != "result":
                pass
            assert wanted == (message["ok"] or message["error"])
        assert cut(obs) == [True]
