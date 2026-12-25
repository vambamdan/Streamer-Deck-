"""Mixer channels, using pretend OBS and pretend Windows audio."""

import asyncio

import pytest
from test_app import WS, act, hello

from deck.actions import ActionError, ActionRegistry
from deck.audio import windows
from deck.config import load_config, save_channel
from deck.connection import MAX_QUEUED, DeviceConnection
from deck.mixer import level_to_mul, mul_to_db, mul_to_level
from deck.state import StateStore


@pytest.fixture
def device(web, token):
    with web.websocket_connect(WS) as socket:
        socket.channels = hello(socket, token)["state"]["channels"]
        yield socket


def test_channels_start_with_their_real_levels(device):
    assert list(device.channels) == ["mic", "discord", "alerts", "master"]
    assert device.channels["mic"] == {
        "name": "Mic", "kind": "obs", "target": "Mic/Aux", "status": "ready", "level": 1.0, "db": 0.0, "muted": False}
    assert device.channels["discord"]["status"] == "ready"  # matched despite different capitals
    assert device.channels["alerts"]["status"] == "unset"
    assert device.channels["master"]["level"] == 0.8


def test_volume_and_mute_reach_the_right_place(device, obs, audio):
    error, changes = act(device, "volume.set", {"channel": "mic", "level": 0.5})
    assert error is None and obs.inputs["Mic/Aux"]["mul"] == 0.125
    assert (changes["channels.mic"]["level"], changes["channels.mic"]["db"]) == (0.5, -18.1)
    act(device, "volume.mute", {"channel": "mic", "muted": True})
    assert obs.inputs["Mic/Aux"]["muted"] is True
    act(device, "volume.mute", {"channel": "master", "muted": True})
    assert audio.master.muted is True


@pytest.mark.parametrize("action, args", [
    ("volume.set", {"channel": "mic", "level": 1.1}),
    ("volume.set", {"channel": "mic", "level": -0.1}),
    ("volume.set", {"channel": "nope", "level": 0.5}),
    ("volume.mute", {"channel": "mic", "muted": "yes"}),
    ("channel.assign", {"channel": "master", "kind": "app", "target": "Game.exe"}),
    ("channel.assign", {"channel": "mic", "kind": "app", "target": None}),
])
def test_bad_requests_change_nothing(device, action, args):
    assert act(device, action, args) == ("bad_arguments", {})


def test_not_a_number_is_refused(device):
    device.send_text('{"type":"action","t":2,"id":"a","action":"volume.set","args":{"channel":"mic","level":NaN}}')
    assert device.receive_json()["error"] == "bad_arguments"


def test_channel_can_be_pointed_at_something_else(device, obs):
    assert act(device, "channel.assign", {"channel": "alerts", "kind": "obs", "target": "Browser"})[0] is None
    act(device, "volume.mute", {"channel": "alerts", "muted": True})
    assert obs.inputs["Browser"]["muted"] is True
    _, changes = act(device, "channel.assign", {"channel": "alerts", "kind": None, "target": None})
    assert changes["channels.alerts"]["status"] == "unset"
    assert act(device, "channel.assign", {"channel": "alerts", "kind": "app", "target": "cmd.exe"})[0] == "channel_unavailable"


def test_closed_app_shows_missing_then_comes_back(web, device, audio):
    discord = audio.apps.pop("Discord.exe")
    web.portal.call(audio.report)
    assert device.receive_json()["changes"]["channels.discord"]["status"] == "missing"
    assert act(device, "volume.set", {"channel": "discord", "level": 0.5}) == ("channel_unavailable", {})
    audio.apps["Discord.exe"] = discord
    web.portal.call(audio.report)
    assert device.receive_json()["changes"]["channels.discord"]["status"] == "ready"


def test_obs_closing_leaves_windows_channels_working(web, device, obs):
    web.portal.call(obs.set_online, False)
    changes = device.receive_json()["changes"]
    assert changes["channels.mic"]["status"] == "missing" and changes["channels.mic"]["muted"] is None
    assert act(device, "volume.set", {"channel": "discord", "level": 0.5})[0] is None


def test_volume_curve():
    for level in (0.1, 0.33, 0.5, 1.0):
        assert mul_to_level(level_to_mul(level)) == level
    assert (mul_to_level(0), mul_to_db(0)) == (0.0, None)
    assert (mul_to_level(2.0), mul_to_db(2.0)) == (1.0, 6.0)  # boosted in OBS


def test_saving_a_choice_keeps_comments(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("# my notes\nchannels:\n  - {id: game, name: Game, kind: app, target: }  # changes a lot\n")
    save_channel(path, "game", "app", "Fortnite: Client.exe")
    assert "# my notes" in path.read_text() and "# changes a lot" in path.read_text()
    assert load_config(path).channels[0].target == "Fortnite: Client.exe"
    save_channel(path, "game", "app", None)
    assert load_config(path).channels[0].target is None


def test_a_stuck_windows_app_does_not_delay_the_mic_mute(device, audio, obs):
    async def stuck(process, volume):
        await asyncio.sleep(60)

    audio.set_volume = stuck
    device.send_json({"type": "action", "t": 2, "id": "s", "action": "volume.set", "args": {"channel": "discord", "level": 0.5}})
    assert act(device, "volume.mute", {"channel": "mic", "muted": True})[0] is None
    assert obs.inputs["Mic/Aux"]["muted"] is True


def test_taps_on_the_same_mute_keep_their_order(device, obs):
    original = obs.set_input_muted

    async def slower_to_mute(name, muted):
        await asyncio.sleep(0.05 if muted else 0)
        await original(name, muted)

    obs.set_input_muted = slower_to_mute
    for id, muted in (("1", True), ("2", False)):
        device.send_json({"type": "action", "t": 2, "id": id, "action": "volume.mute", "args": {"channel": "mic", "muted": muted}})
    results = []
    while len(results) < 2:
        if (message := device.receive_json())["type"] == "result":
            results.append(message["id"])
    assert results == ["1", "2"] and obs.inputs["Mic/Aux"]["muted"] is False


def test_a_tap_that_timed_out_never_happens_later(monkeypatch):
    monkeypatch.setattr(windows, "TIMEOUT_SECONDS", 0.05)
    happened = []

    async def scenario():
        audio = windows.WindowsAudio()  # not started: this stands for a hung audio thread
        audio._loop = asyncio.get_running_loop()
        with pytest.raises(ActionError, match="audio_timeout"):
            await audio._do(lambda: happened.append("changed"))
        audio._run_job(*audio._jobs.get_nowait())

    asyncio.run(scenario())
    assert happened == []


def test_a_device_that_falls_behind_gets_the_newest_state():
    async def scenario():
        store = StateStore({"channels": {"mic": 0, "muted": False}})
        device = DeviceConnection(None, store, ActionRegistry(), None, None)
        store.subscribe(device._enqueue)
        for number in range(1, MAX_QUEUED + 1):
            store.patch({"channels.mic": number})
        store.patch({"channels.muted": True})
        waiting = [device._outbox.get_nowait() for _ in range(device._outbox.qsize())]
        assert waiting == [store.snapshot()] and waiting[0]["state"]["channels"]["muted"] is True

    asyncio.run(scenario())


def test_wrongly_encoded_config_is_reported(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_bytes("# caf\u00e9\nchannels: []\n".encode("latin-1"))
    with pytest.raises(OSError):
        save_channel(path, "game", "app", "Game.exe")
