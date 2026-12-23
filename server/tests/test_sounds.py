"""The soundboard's pads, with pretend OBS and a stand-in OBS server."""

import asyncio

import pytest
from fastapi.testclient import TestClient
from test_app import WS, act, hello
from test_real_obs import running, scenario, until

from deck import sounds as sounds_module
from deck.actions import ActionError
from deck.app import create_app
from deck.config import Config, SoundsConfig
from deck.obs.base import Step
from deck.obs.fake import FakeObs
from deck.sounds import PLAYERS, Soundboard

PADS = [f"Soundboard pad {n}" for n in range(1, PLAYERS + 1)]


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
            socket.first = hello(socket, token)["state"]
            yield socket


def heard(obs):
    """The files that viewers hear."""
    return [obs.files[p].rsplit("/")[-1] for p in PADS if p in obs.playing and not obs.inputs[p]["muted"]]


def test_lists_sounds_by_name_and_hides_the_machinery(device, folder):
    sounds = device.first["sounds"]
    assert [s["name"] for s in sounds["list"]] == ["Stamp", "Bell"]
    assert set(sounds["list"][0]) == {"id", "name"} and folder.name + "/" not in str(sounds)
    assert not set(PADS) & set(device.first["audio"]["inputs"])
    assert "Soundboard pads" not in device.first["obs"]["scenes"]


def test_play_together_and_kill(device, obs):
    stamp, bell = (s["id"] for s in device.first["sounds"]["list"])
    assert act(device, "sound.play", {"id": stamp})[0] is None
    assert act(device, "sound.play", {"id": bell})[1]["sounds.playing"] == sorted([stamp, bell])
    assert sorted(heard(obs)) == ["01 Stamp.MP3", "02 Bell.wav"]
    error, changes = act(device, "sound.stop", {})
    assert error is None and changes["sounds.playing"] == [] and heard(obs) == []
    act(device, "sound.play", {"id": stamp})
    assert heard(obs) == ["01 Stamp.MP3"]


@pytest.mark.parametrize("args, error", [
    ({"id": "../../secret"}, "bad_arguments"),
    ({"id": "C:/Windows/x.wav"}, "bad_arguments"),
    ({"id": "0123456789ab"}, "sound_missing"),
])
def test_only_listed_sounds_can_play(device, obs, args, error):
    assert act(device, "sound.play", args)[0] == error and heard(obs) == []


def test_choosing_to_hear_the_sounds(device, obs):
    assert act(device, "sound.heard", {"on": True})[1]["sounds.heard"] is True
    assert all(obs.monitored[p] for p in PADS)


def board(folder, steps, obs=None):
    async def go():
        fake, state = obs or FakeObs(), {}
        sounds = Soundboard(folder, "Soundboard", fake, state.update)
        await fake.start(sounds.on_obs)
        task = asyncio.create_task(sounds.run())
        try:
            await steps(sounds, fake, state)
        finally:
            task.cancel()

    asyncio.run(go())


def test_spamming_uses_a_rested_player_for_every_hit(folder):
    async def steps(sounds, obs, state):
        used = []
        original = obs.run_steps

        async def watch(steps):
            used.extend(s.data["inputName"] for s in steps if s == Step.restart(s.data["inputName"]) or s.data.get("inputSettings", {}).get("local_file"))
            await original(steps)

        obs.run_steps = watch
        id = state["sounds.list"][0]["id"]
        for _ in range(PLAYERS):
            await sounds.play(id)
            assert heard(obs) == ["01 Stamp.MP3"], "the previous hit is cut, so layers never pile up"
        assert sorted(used) == sorted(PADS)

    board(folder, steps)


def test_players_copy_the_soundboards_volume_and_mute(folder):
    async def steps(sounds, obs, state):
        await sounds.play(state["sounds.list"][0]["id"])
        obs.inputs["Soundboard"] = {"mul": 0.25, "muted": True}
        sounds.on_obs({"obs.inputs": obs.inputs})
        await asyncio.sleep(0.12)
        assert all(obs.inputs[p] == {"mul": 0.25, "muted": True} for p in PADS)
        await sounds.play(state["sounds.list"][1]["id"])
        assert heard(obs) == [], "a muted soundboard stays silent"
        obs.inputs["Soundboard"] = {"mul": 0.25, "muted": False}
        sounds.on_obs({"obs.inputs": obs.inputs})
        await asyncio.sleep(0.12)
        assert sorted(heard(obs)) == ["01 Stamp.MP3", "02 Bell.wav"]

    board(folder, steps)


def test_unmuting_after_a_kill_brings_nothing_back(folder):
    async def steps(sounds, obs, state):
        await sounds.play(state["sounds.list"][0]["id"])
        await sounds.stop()
        for muted in (True, False):
            obs.inputs["Soundboard"] = {"mul": 1.0, "muted": muted}
            sounds.on_obs({"obs.inputs": obs.inputs})
            await asyncio.sleep(0.12)
        assert obs.inputs[PADS[0]]["muted"]

    board(folder, steps)


def test_finished_sounds_go_dark_and_players_are_emptied(folder, monkeypatch):
    for name, value in (("CHECK_SECONDS", 0.01), ("START_GRACE", 0.02), ("EMPTY_AFTER", 0.05)):
        monkeypatch.setattr(sounds_module, name, value)

    async def steps(sounds, obs, state):
        await sounds.play(state["sounds.list"][0]["id"])
        assert state["sounds.playing"]
        obs.playing.clear()  # it ended
        await asyncio.sleep(0.2)
        assert state["sounds.playing"] == [] and not any(obs.files.values())

    board(folder, steps)


def test_after_a_failure_the_players_are_prepared_again(folder):
    async def steps(sounds, obs, state):
        id = state["sounds.list"][0]["id"]
        await sounds.play(id)
        original = obs.run_steps

        async def broken(steps):
            raise ActionError("obs_timeout")

        obs.run_steps = broken
        with pytest.raises(ActionError, match="obs_timeout"):
            await sounds.stop()
        obs.run_steps = original
        await sounds.stop()
        assert heard(obs) == [] and not any(obs.files.values())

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
        assert (state["sounds.playing"], state["sounds.available"]) == ([], False)
        with pytest.raises(ActionError, match="obs_offline"):
            await sounds.play(state["sounds.list"][0]["id"])

    board(folder, steps)


@scenario
async def test_real_adapter_runs_a_batch(server):
    server.inputs["Soundboard pad 1"] = [1.0, False]
    async with running(server) as (adapter, store):
        await until(store, status="connected")
        pad = PADS[0]
        await adapter.run_steps([Step.volume(pad, 0.5), Step.mute(pad, True), Step.load(pad, "C:\\sounds\\a b.wav"), Step.monitor(pad, True)])
        assert server.settings[pad]["local_file"] == "C:/sounds/a b.wav" and server.inputs[pad] == [0.5, True]
        assert await adapter.is_media_playing(pad) and await adapter.is_monitored(pad)
        await adapter.run_steps([Step.stop_media(pad)])
        assert not await adapter.is_media_playing(pad)
        await adapter.send_to_pages("news", {"a": 1})
        assert server.pages == [{"event_name": "news", "event_data": {"a": 1}}]
