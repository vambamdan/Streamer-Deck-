"""The real OBS adapter, tested against a stand-in server that speaks OBS's protocol."""

import asyncio
import socket
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from obs_server import PASSWORD, ObsServer

from deck.actions import ActionError
from deck.obs import outputs, real
from deck.obs.base import INITIAL_OBS_STATE
from deck.obs.base import Step
from deck.obs.real import RealObs
from deck.state import StateStore


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


async def until(store, **expected):
    async with asyncio.timeout(4):
        while any(store.get(f"obs.{key}") != value for key, value in expected.items()):
            await asyncio.sleep(0.01)


@asynccontextmanager
async def running(server, password=PASSWORD):
    store = StateStore({"obs": INITIAL_OBS_STATE | {"inputs": {}, "layout": 0, "scene_ids": {}, "collection": None}})
    adapter = RealObs(server.port, password, retry_delays=(0.05,))
    await adapter.start(store.patch)
    try:
        yield adapter, store
    finally:
        await adapter.stop()


def scenario(test):
    """Runs an async test with a started stand-in server."""

    def wrapper():
        async def go():
            server = ObsServer(free_port())
            await server.start()
            try:
                await test(server)
            finally:
                await server.stop()

        asyncio.run(go())

    wrapper.__name__ = test.__name__
    return wrapper


@scenario
async def test_reads_everything_on_connect(server):
    async with running(server) as (_, store):
        await until(store, status="connected")
        assert store.snapshot()["state"]["obs"] == {
            "studio": False, "preview": None, "camera": False, "layout": 1,
            "scene_ids": {s: f"id of {s}" for s in ("Facecam", "Gameplay", "BRB")}, "collection": "Main",
            "status": "connected",
            "scenes": ["Facecam", "Gameplay", "BRB"],
            "scene": "Facecam",
            "transitions": [{"name": "Cut", "fixed": True, "cut": True}, {"name": "Fade", "fixed": False, "cut": False}],
            "transition": "Fade",
            "duration_ms": 300,
            "inputs": {"Mic/Aux": {"mul": 1.0, "muted": False}, "Desktop Audio": {"mul": 0.5, "muted": True}},
            "stream": {"state": "off", "ms": 0, "problem": None, "dropped": 0, "dropping": False},
            "record": {"state": "off", "ms": 0, "problem": None},
            "replay": {"state": "off", "saves": 0},
        }


@scenario
async def test_commands_reach_obs_and_come_back_as_state(server):
    async with running(server) as (obs, store):
        await until(store, status="connected")
        await obs.switch_scene("Gameplay")
        await obs.set_duration(500)
        await until(store, scene="Gameplay", duration_ms=500)
        await obs.set_transition("Cut")
        await until(store, transition="Cut", duration_ms=None)
        with pytest.raises(ActionError, match="obs_refused"):
            await obs.switch_scene("Deleted scene")


@scenario
async def test_follows_changes_made_in_obs(server):
    async with running(server) as (_, store):
        await until(store, status="connected")
        await server.change_scene("BRB")
        await until(store, scene="BRB")
        server.scenes = ["Intro", "Gameplay", "BRB"]
        await server.event("SceneListChanged", scenes=[])
        await until(store, scenes=["Intro", "Gameplay", "BRB"])


@scenario
async def test_input_volume_and_mute_work_both_ways(server):
    async with running(server) as (obs, store):
        await until(store, status="connected")
        await obs.set_input_volume("Mic/Aux", 0.25)
        await obs.set_input_muted("Mic/Aux", True)
        await server.mute("Desktop Audio", False)
        await until(store, inputs={"Mic/Aux": {"mul": 0.25, "muted": True}, "Desktop Audio": {"mul": 0.5, "muted": False}})


@scenario
async def test_a_mute_during_a_full_read_is_not_lost(server):
    async def mute_after_answering():
        server.on_batch = None
        await server.mute("Mic/Aux", True)

    server.on_batch = mute_after_answering
    async with running(server) as (_, store):
        await until(store, status="connected")
        assert store.get("obs.inputs")["Mic/Aux"]["muted"] is True


@scenario
async def test_old_mute_state_never_returns_while_obs_restarts(server):
    async with running(server) as (_, store):
        await until(store, status="connected")
        await server.mute("Mic/Aux", True)
        await until(store, inputs={"Mic/Aux": {"mul": 1.0, "muted": True}, "Desktop Audio": {"mul": 0.5, "muted": True}})
        await server.stop()
        await until(store, status="offline")
        server.inputs["Mic/Aux"][1] = False
        server.ready = False
        await server.start()
        async with asyncio.timeout(3):
            while not server.clients:
                await asyncio.sleep(0.01)
        await server.mute("Desktop Audio", False)
        await asyncio.sleep(0.2)
        assert store.get("obs.inputs") == {}
        server.ready = True
        await until(store, status="connected")
        assert store.get("obs.inputs")["Mic/Aux"]["muted"] is False


@scenario
async def test_mute_state_is_hidden_while_switching_scene_collection(server):
    async with running(server) as (_, store):
        await until(store, status="connected")
        server.ready = False
        await server.event("CurrentSceneCollectionChanging")
        await until(store, inputs={})
        server.ready = True
        async with asyncio.timeout(3):
            while not store.get("obs.inputs"):
                await asyncio.sleep(0.01)


@scenario
async def test_survives_an_obs_restart(server):
    async with running(server) as (obs, store):
        await until(store, status="connected")
        await server.stop()
        await until(store, status="offline")
        with pytest.raises(ActionError, match="obs_offline"):
            await obs.switch_scene("Gameplay")
        server.scene = "BRB"
        await server.start()
        await until(store, status="connected", scene="BRB")
        await obs.switch_scene("Gameplay")
        await until(store, scene="Gameplay")


@scenario
async def test_wrong_password_is_reported(server):
    async with running(server, "wrong") as (_, store):
        await until(store, status="auth_failed")


@scenario
async def test_waits_while_obs_is_still_loading(server):
    server.ready = False
    async with running(server) as (_, store):
        await asyncio.sleep(0.3)
        assert store.get("obs.status") == "offline"
        server.ready = True
        await until(store, status="connected")


@scenario
async def test_frozen_obs_fails_the_tap(server):
    original, real.REQUEST_TIMEOUT = real.REQUEST_TIMEOUT, 0.1
    checks, real.CHECK_OUTPUTS_EVERY = real.CHECK_OUTPUTS_EVERY, 60
    try:
        async with running(server) as (obs, store):
            await until(store, status="connected")
            server.silent = True
            with pytest.raises(ActionError, match="obs_timeout"):
                await obs.switch_scene("Gameplay")
    finally:
        real.REQUEST_TIMEOUT = original
        real.CHECK_OUTPUTS_EVERY = checks


async def reaches(store, key, **expected):
    async with asyncio.timeout(4):
        while not (store.get(f"obs.{key}") or {}).items() >= expected.items():
            await asyncio.sleep(0.01)


@scenario
async def test_stream_and_recording_start_run_and_stop(server):
    async with running(server) as (obs, store):
        await until(store, status="connected")
        for key, switch in ("stream", obs.set_streaming), ("record", obs.set_recording):
            await switch(True)
            await reaches(store, key, state="on")
            getattr(server, key)["outputDuration"] = 65_000
            await reaches(store, key, state="on", ms=65_000)
            await switch(True)  # already running: fine
            await switch(False)
            await reaches(store, key, state="off", ms=0, problem=None)
            await switch(False)  # already stopped: fine


@scenario
async def test_says_when_the_stream_fails_to_start_or_dies(server):
    async with running(server) as (obs, store):
        await until(store, status="connected")
        server.stream_fails = True
        await obs.set_streaming(True)
        await reaches(store, "stream", state="off", problem="not_started")
        server.stream_fails = False
        await obs.set_streaming(True)
        await reaches(store, "stream", state="on", problem=None)
        server.stream["outputReconnecting"] = True
        await server.output("Stream", "RECONNECTING")
        await reaches(store, "stream", state="reconnecting")
        await server.output("Stream", "STOPPED", active=False)
        await reaches(store, "stream", state="off", problem="ended")


@scenario
async def test_a_status_answer_never_undoes_a_newer_event(server):
    async with running(server) as (_, store):
        await until(store, status="connected")

        async def start_after_answering():
            server.on_batch = None
            await server.output("Record", "STARTED", active=True)

        seen = []
        store.subscribe(lambda message: seen.append(message["changes"].get("obs.record")))
        server.on_batch = start_after_answering
        await reaches(store, "record", state="on")
        await asyncio.sleep(0.3)
        assert all(view["state"] == "on" for view in seen if view)


@scenario
async def test_reports_dropped_frames_while_they_happen(server):
    original, real.CHECK_OUTPUTS_EVERY = real.CHECK_OUTPUTS_EVERY, 0
    try:
        async with running(server) as (obs, store):
            await until(store, status="connected")
            await obs.set_streaming(True)
            server.stream["outputTotalFrames"] = 1000
            await reaches(store, "stream", dropped=0, dropping=False)
            await asyncio.sleep(0.4)
            server.stream |= {"outputTotalFrames": 1060, "outputSkippedFrames": 20}
            await reaches(store, "stream", dropped=20, dropping=True)
            await asyncio.sleep(0.4)
            server.stream["outputTotalFrames"] = 9000
            await reaches(store, "stream", dropped=20, dropping=False)
    finally:
        real.CHECK_OUTPUTS_EVERY = original


@scenario
async def test_paused_recording_is_followed(server):
    async with running(server) as (obs, store):
        await until(store, status="connected")
        await obs.set_recording(True)
        server.record["outputPaused"] = True
        await server.output("Record", "PAUSED")
        await reaches(store, "record", state="paused")
        await asyncio.sleep(1.3)
        assert store.get("obs.record")["state"] == "paused"


@scenario
async def test_changes_during_any_part_of_a_full_read_are_kept(server):
    async with running(server) as (_, store):
        await until(store, status="connected")
        for muted, scene, batch in (True, "BRB", 1), (False, "Gameplay", 2):
            left = [batch]

            async def change_after_answering():
                left[0] -= 1
                if left[0] == 0:
                    server.on_batch = None
                    await server.mute("Mic/Aux", muted)
                    await server.change_scene(scene)

            server.on_batch = change_after_answering
            await server.event("InputCreated")
            async with asyncio.timeout(4):
                while server.on_batch:
                    await asyncio.sleep(0.01)
            await asyncio.sleep(0.3)
            assert store.get("obs.inputs")["Mic/Aux"]["muted"] is muted
            assert store.get("obs.scene") == scene


@scenario
async def test_a_start_that_obs_never_reports_on_gives_up(server):
    original, outputs.START_LIMIT = outputs.START_LIMIT, 1.5
    try:
        async with running(server) as (_, store):
            await until(store, status="connected")
            await server.output("Stream", "STARTING")
            await reaches(store, "stream", state="starting")
            await reaches(store, "stream", state="off", problem="not_started")
    finally:
        outputs.START_LIMIT = original


@scenario
async def test_a_short_freeze_keeps_the_connection(server):
    timeout, real.REQUEST_TIMEOUT = real.REQUEST_TIMEOUT, 0.2
    checks, real.CHECK_OUTPUTS_EVERY = real.CHECK_OUTPUTS_EVERY, 0
    try:
        async with running(server) as (obs, store):
            await until(store, status="connected")
            await obs.set_recording(True)
            seen = []
            store.subscribe(lambda message: seen.append(message["changes"].get("obs.status")))
            server.silent = True
            await until(store, record=None)
            server.inputs["Mic/Aux"][1] = True  # a change whose event got lost
            server.silent = False
            await reaches(store, "record", state="on")
            await obs.set_input_volume("Mic/Aux", 0.5)
            async with asyncio.timeout(3):
                while not store.get("obs.inputs")["Mic/Aux"]["muted"]:
                    await asyncio.sleep(0.01)
            assert not any(seen)
    finally:
        real.REQUEST_TIMEOUT, real.CHECK_OUTPUTS_EVERY = timeout, checks


@scenario
async def test_replay_buffer(server):
    async with running(server) as (obs, store):
        await until(store, status="connected")
        with pytest.raises(ActionError, match="obs_refused"):
            await obs.save_replay()
        await obs.start_replay()
        await obs.save_replay()
        await until(store, replay={"state": "on", "saves": 1})
        server.replay = None
        await until(store, replay={"state": "unavailable", "saves": 1})


@scenario
async def test_live_state_disappears_with_obs_and_is_read_again(server):
    async with running(server) as (obs, store):
        await until(store, status="connected")
        await obs.set_streaming(True)
        await reaches(store, "stream", state="on")
        await server.stop()
        await until(store, status="offline", stream=None, record=None, replay=None)
        await server.start()
        await until(store, status="connected")
        assert store.get("obs.stream")["state"] == "on"


def test_starts_without_obs():
    async def go():
        async with running(ObsServer(free_port())) as (_, store):
            await asyncio.sleep(0.2)
            assert store.get("obs.status") == "offline"

    asyncio.run(go())


@scenario
async def test_animations_run_frame_by_frame_and_failures_are_noticed(server):
    async with running(server) as (adapter, store):
        await until(store, status="connected")
        assert await adapter.canvas() == (1920, 1080, 60)
        server.items["Facecam"] = [{"sourceName": "Fire effect", "sceneItemId": 9, "sceneItemEnabled": True,
                                    "sceneItemTransform": {"sourceWidth": 1920.0, "sourceHeight": 1080.0}}]
        items = await adapter.scene_items("Facecam")
        assert {name: {k: v for k, v in item.items() if k not in ("transform", "source")} for name, item in items.items()} == {"Fire effect": {"id": 9, "visible": True, "width": 1920, "height": 1080}}
        await adapter.run_frames([Step.wait(1), Step.show("Facecam", 9, False)])
        assert [r["requestType"] for r in server.animations[0]] == ["Sleep", "SetSceneItemEnabled"]
        server.ready = False
        with pytest.raises(ActionError, match="obs_refused"):
            await adapter.run_frames([Step.wait(1)])


@scenario
async def test_studio_mode_filters_and_the_virtual_camera(server):
    async with running(server) as (adapter, store):
        await until(store, status="connected", studio=False, preview=None, camera=False)
        layout = store.get("obs.layout")
        await adapter.set_studio(True)
        await until(store, studio=True, preview="Facecam")
        await adapter.set_preview("BRB")
        await until(store, preview="BRB")
        await adapter.take()
        await until(store, scene="BRB")
        await adapter.set_virtual_camera(True)
        await until(store, camera=True)
        assert await adapter.filters("Mic/Aux") == [{"name": "Gate", "on": True}]
        await adapter.set_filter("Mic/Aux", "Gate", False)
        assert await adapter.filters("Mic/Aux") == [{"name": "Gate", "on": False}]
        assert store.get("obs.layout") > layout
        assert await adapter.stats() == {"fps": 60.0, "cpu": 1.5, "disk_gb": 2.0}


@scenario
async def test_obs_without_a_virtual_camera_still_connects(server):
    server.camera = None
    async with running(server) as (_, store):
        await until(store, status="connected", camera=None)


@scenario
async def test_two_copies_of_a_source_are_told_apart(server):
    async with running(server) as (adapter, store):
        await until(store, status="connected")
        item = lambda id: {"sourceName": "Camera", "sceneItemId": id, "sceneItemEnabled": True,
                           "sceneItemTransform": {"sourceWidth": 640.0, "sourceHeight": 480.0}}
        server.items["Facecam"] = [item(1), item(2)]
        items = await adapter.scene_items("Facecam")
        assert {name: (i["id"], i["source"]) for name, i in items.items()} == {"Camera": (2, "Camera"), "Camera (2)": (1, "Camera")}


@scenario
async def test_knows_which_video_is_being_recorded(server):
    async with running(server) as (obs, store):
        await until(store, status="connected")
        assert await obs.recording_place() == (Path("D:/Videos"), None)
        await obs.set_recording(True)
        await reaches(store, "record", state="on")
        assert await obs.recording_place() == (Path("D:/Videos"), "show.mp4")
