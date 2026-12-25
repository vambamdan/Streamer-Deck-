"""The voice in the host's ear, with a pretend voice."""

import asyncio

import pytest

from deck import ear as ear_module
from deck.actions import ActionError
from deck.ear import Ear, FakeVoice
from deck.state import StateStore

OUTPUT = {"ms": 0, "problem": None}
MIC = {"status": "ready", "muted": False}


def listening(test):
    def wrapper(tmp_path, monkeypatch):
        monkeypatch.setattr(ear_module, "seconds_for", lambda text: 0.05)

        async def go():
            store = StateStore({
                "obs": {"status": "connected", "scene": None, "stream": None, "record": None, "replay": None},
                "channels": {"mic": None}, "pc": {"marks": None, "timer": None}, "view": {"webcam": None},
                "ear": dict.fromkeys(("on", "output", "outputs", "loudness", "problem"))})
            voice = FakeVoice()
            ear = Ear(tmp_path / "ear.json", voice, store.patch)
            store.subscribe(ear.on_message)
            running = asyncio.create_task(ear.run())
            await asyncio.sleep(0.05)
            await ear.set_output("Headphones")
            store.patch({"obs.scene": "Facecam", "view.webcam": True, "channels.mic": MIC, "obs.stream": OUTPUT | {"state": "off"}, "obs.record": OUTPUT | {"state": "off"}})
            await asyncio.sleep(0.15)
            assert voice.said == ["With you, boss"]  # how things already were is not news
            voice.said.clear()
            await test(ear, voice, store, tmp_path)
            running.cancel()
            ear.close()

        asyncio.run(go())

    return wrapper


@listening
async def test_it_says_what_was_confirmed(ear, voice, store, folder):
    for change, words in (
        ({"obs.scene": "In the Cyber Bunker"}, "In the Cyber Bunker"),
        ({"channels.mic": MIC | {"muted": True}}, "Muted"),
        ({"channels.mic": MIC}, "Mic on"),
        ({"view.webcam": False}, "Camera off"),
        ({"view.webcam": True}, "Camera on"),
        ({"obs.stream": OUTPUT | {"state": "on"}}, "You're live"),
        ({"obs.stream": OUTPUT | {"state": "reconnecting"}}, "Stream trouble"),
        ({"obs.stream": OUTPUT | {"state": "on"}}, "Stream is back"),
        ({"obs.stream": OUTPUT | {"state": "off", "problem": "ended"}}, "Stream stopped by itself"),
        ({"obs.record": OUTPUT | {"state": "on"}}, "Recording"),
        ({"pc.marks": {"count": 1, "ms": 5}}, "Marked"),
    ):
        store.patch(change)
        await asyncio.sleep(0.12)
        assert voice.said == [words]
        voice.said.clear()
    ear.failed()
    await asyncio.sleep(0.12)
    assert voice.said == ["Didn't work"]


@listening
async def test_quick_taps_end_with_the_truth(ear, voice, store, folder):
    for scene in "Gameplay", "Facecam", "Bunker":
        store.patch({"obs.scene": scene})
    await asyncio.sleep(0.12)
    assert voice.said == ["Bunker"]


@listening
async def test_an_unknown_state_is_not_announced(ear, voice, store, folder):
    store.patch({"channels.mic": MIC | {"status": "missing", "muted": None}, "obs.stream": None, "obs.scene": None})
    await asyncio.sleep(0.12)
    assert voice.said == []


@listening
async def test_it_stays_silent_when_viewers_could_hear_it(ear, voice, store, folder):
    ear.on_inputs({"Desktop Audio": {"mul": 1.0, "muted": False}})
    assert store.get("ear.problem") == "ear_leaks"
    store.patch({"obs.scene": "Gameplay"})
    await asyncio.sleep(0.12)
    assert voice.said == []
    ear.on_inputs({"Desktop Audio": {"mul": 1.0, "muted": True}})
    assert store.get("ear.problem") is None


@listening
async def test_unplugged_headphones_never_move_the_voice_elsewhere(ear, voice, store, folder):
    voice.names.remove("Headphones")
    store.patch({"obs.scene": "Gameplay"})
    await asyncio.sleep(0.15)
    assert voice.said == [] and store.get("ear.problem") == "ear_gone"


@listening
async def test_off_is_silent_and_the_choice_is_remembered(ear, voice, store, folder):
    await ear.set_loudness(30)
    await ear.set_on(False)
    voice.said.clear()
    store.patch({"obs.scene": "Gameplay"})
    await asyncio.sleep(0.12)
    assert voice.said == []
    view = Ear(folder / "ear.json", voice, store.patch).view()
    assert (view["ear.on"], view["ear.output"], view["ear.loudness"]) == (False, "Headphones", 30)


def test_it_warns_about_a_muted_mic_and_a_lost_deck(tmp_path, monkeypatch):
    monkeypatch.setattr(ear_module, "REMIND_EVERY", 0.6)
    monkeypatch.setattr(ear_module, "GONE_AFTER", 0.4)

    @listening
    async def test(ear, voice, store, folder):
        store.patch({"obs.status": "offline"})
        store.patch({"obs.status": "connected", "channels.mic": MIC | {"muted": True}, "obs.stream": OUTPUT | {"state": "on"}})
        ear.device(+1)
        await asyncio.sleep(1.8)
        assert voice.said.count("Still muted") >= 1 and "Deck is gone" not in voice.said
        ear.device(-1)
        await asyncio.sleep(1.4)
        ear.device(+1)
        await asyncio.sleep(0.8)
        assert voice.said.count("Deck is gone") == 1 and "Deck is back" in voice.said

    test(tmp_path, monkeypatch)


def test_it_needs_headphones_first(tmp_path):
    ear = Ear(tmp_path / "ear.json", FakeVoice(), lambda changes: None)
    for wrong in (lambda: ear.set_on(True), lambda: ear.set_output("Somewhere")):
        with pytest.raises(ActionError):
            asyncio.run(wrong())
    assert ear.view()["ear.on"] is False
