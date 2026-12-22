"""The soundboard, with pretend OBS and a stand-in OBS server."""

import asyncio

import pytest
from fastapi.testclient import TestClient
from test_app import WS, act, hello
from test_real_obs import running, scenario, until

from deck import sounds as sounds_module
from deck.actions import ActionError
from deck.app import create_app
from deck.config import Config, SoundsConfig
from deck.obs.fake import FakeObs
from deck.sounds import Soundboard

UP = {"obs.status": "connected", "obs.inputs": {"Soundboard": {}}}


@pytest.fixture
def folder(tmp_path):
    folder = tmp_path / "sounds"
    folder.mkdir()
    for name in ("02 Bell.wav", "01 Stamp.MP3", "notes.txt"):
        (folder / name).write_bytes(b"x")
    return folder


@pytest.fixture
def device(obs, audio, client_dir, book, pairing, token, folder):
    app = create_app(Config(sounds=SoundsConfig(source="Soundboard")), obs, audio, client_dir, book, pairing, sounds_dir=folder)
    with TestClient(app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 50000)) as web:
        with web.websocket_connect(WS) as socket:
            socket.sounds = hello(socket, token)["state"]["sounds"]
            yield socket


def test_lists_sounds_by_name_without_paths(device, folder):
    assert [s["name"] for s in device.sounds["list"]] == ["Stamp", "Bell"]
    assert set(device.sounds["list"][0]) == {"id", "name"} and str(folder) not in str(device.sounds)


def test_play_and_stop(device, obs, folder):
    stamp, bell = (s["id"] for s in device.sounds["list"])
    assert act(device, "sound.play", {"id": stamp})[0] is None
    assert obs.media == str(folder / "01 Stamp.MP3")
    act(device, "sound.play", {"id": bell})
    assert obs.media == str(folder / "02 Bell.wav")
    error, changes = act(device, "sound.stop", {})
    assert error is None and obs.media is None and changes["sounds.playing"] is None


@pytest.mark.parametrize("args, error", [
    ({"id": "../../secret"}, "bad_arguments"),
    ({"id": "C:/Windows/x.wav"}, "bad_arguments"),
    ({"id": "0123456789ab"}, "sound_missing"),
])
def test_only_listed_sounds_can_play(device, obs, args, error):
    assert act(device, "sound.play", args)[0] == error and obs.media is None


def test_choosing_to_hear_the_sounds(device, obs):
    assert act(device, "sound.heard", {"on": True})[1]["sounds.heard"] is True
    assert obs.monitored is True


def board(folder, steps):
    async def go():
        obs, state = FakeObs(), {}
        sounds = Soundboard(folder, "Soundboard", obs, state.update)
        sounds.on_obs(UP)
        task = asyncio.create_task(sounds.run())
        try:
            await steps(sounds, obs, state)
        finally:
            task.cancel()

    asyncio.run(go())


def test_a_finished_sound_is_cleared(folder, monkeypatch):
    monkeypatch.setattr(sounds_module, "CHECK_SECONDS", 0.01)
    monkeypatch.setattr(sounds_module, "START_GRACE", 0.05)

    async def steps(sounds, obs, state):
        cleared = []
        original = obs.set_media_file

        async def watch(name, path):
            cleared.append(path)
            await original(name, path)

        obs.set_media_file = watch
        await sounds.play(state["sounds.list"][0]["id"])
        assert state["sounds.playing"]
        obs.media = None  # it ended
        await asyncio.sleep(0.15)
        assert state["sounds.playing"] is None and cleared[-1] is None

    board(folder, steps)


def test_a_double_tap_plays_once_and_a_later_tap_restarts(folder, monkeypatch):
    monkeypatch.setattr(sounds_module, "DOUBLE_TAP", 0.05)

    async def steps(sounds, obs, state):
        restarts = []

        async def restart(name):
            restarts.append(name)

        obs.restart_media = restart
        id = state["sounds.list"][0]["id"]
        await sounds.play(id)
        await sounds.play(id)
        assert restarts == []
        await asyncio.sleep(0.06)
        await sounds.play(id)
        assert restarts == ["Soundboard"]

    board(folder, steps)


def test_new_files_appear_and_obs_closing_is_shown(folder, monkeypatch):
    monkeypatch.setattr(sounds_module, "CHECK_SECONDS", 0.01)
    monkeypatch.setattr(sounds_module, "SCAN_SECONDS", 0.01)

    async def steps(sounds, obs, state):
        (folder / "03 New.ogg").write_bytes(b"x")
        await asyncio.sleep(0.1)
        assert state["sounds.list"][-1]["name"] == "New"
        await sounds.play(state["sounds.list"][0]["id"])
        sounds.on_obs({"obs.status": "offline"})
        assert (state["sounds.playing"], state["sounds.available"]) == (None, False)
        with pytest.raises(ActionError, match="obs_offline"):
            await sounds.play(state["sounds.list"][0]["id"])

    board(folder, steps)


@scenario
async def test_real_adapter_plays_files(server):
    server.inputs["Soundboard"] = [1.0, False]
    async with running(server) as (adapter, store):
        await until(store, status="connected")
        await adapter.set_media_file("Soundboard", "C:\\sounds\\a b.wav")
        assert server.settings["Soundboard"]["local_file"] == "C:/sounds/a b.wav"
        assert await adapter.is_media_playing("Soundboard") is False
        await adapter.restart_media("Soundboard")
        assert await adapter.is_media_playing("Soundboard") is True
        await adapter.set_monitored("Soundboard", True)
        assert await adapter.is_monitored("Soundboard") is True
        await adapter.set_media_file("Soundboard", None)
        assert server.settings["Soundboard"]["local_file"] == ""
