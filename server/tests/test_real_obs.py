"""The real OBS adapter, tested against a stand-in server that speaks OBS's protocol."""

import asyncio
import socket
from contextlib import asynccontextmanager

import pytest
from obs_server import PASSWORD, ObsServer

from deck.actions import ActionError
from deck.obs import real
from deck.obs.base import INITIAL_OBS_STATE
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
    store = StateStore({"obs": INITIAL_OBS_STATE | {"inputs": {}}})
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
            "status": "connected",
            "scenes": ["Facecam", "Gameplay", "BRB"],
            "scene": "Facecam",
            "transitions": [{"name": "Cut", "fixed": True}, {"name": "Fade", "fixed": False}],
            "transition": "Fade",
            "duration_ms": 300,
            "inputs": {"Mic/Aux": {"mul": 1.0, "muted": False}, "Desktop Audio": {"mul": 0.5, "muted": True}},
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
    try:
        async with running(server) as (obs, store):
            await until(store, status="connected")
            server.silent = True
            with pytest.raises(ActionError, match="obs_timeout"):
                await obs.switch_scene("Gameplay")
    finally:
        real.REQUEST_TIMEOUT = original


def test_starts_without_obs():
    async def go():
        async with running(ObsServer(free_port())) as (_, store):
            await asyncio.sleep(0.2)
            assert store.get("obs.status") == "offline"

    asyncio.run(go())
