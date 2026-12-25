"""The user's own keys, the PC shortcuts and the timer."""

import asyncio
import json
import time

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from test_app import WS, act, hello

from deck.actions import ActionError, ActionRegistry, Args
from deck.app import create_app
from deck.config import ChannelConfig, Config, ShortcutConfig
from deck.keys import Key, Keys
from deck.pc import FakeDesktop, WindowsDesktop, key_codes
from deck.timer import Timer


class Text(Args):
    id: str


def keyed(test):
    def wrapper(tmp_path):
        async def go():
            done, state, actions = [], {}, ActionRegistry()

            async def note(args):
                if args.id == "broken":
                    raise ActionError("sound_missing")
                done.append(args.id)

            actions.register("sound.play", Text, note)
            actions.register("stream.set", Args, note)
            keys = Keys(tmp_path / "keys.json", actions, state.update)
            state.update(keys.view())
            await test(keys, done, state)

        asyncio.run(go())

    wrapper.__name__ = test.__name__
    return wrapper


def play(*ids, order="all", wait=0):
    return {"order": order, "steps": [{"action": "sound.play", "args": {"id": id}, "wait_ms": wait} for id in ids]}


async def add(keys, state, **parts):
    await keys.save(state["keys.pages"][0]["id"], Key(name="Test", **parts))
    return state["keys.pages"][0]["keys"][-1]["id"]


@keyed
async def test_tap_double_and_hold_do_different_things(keys, done, state):
    id = await add(keys, state, tap=play("a"), double=play("b"), hold=play("c"))
    for how in ("hold", "tap", "double"):
        await keys.press(id, how)
    assert done == ["c", "a", "b"]
    with pytest.raises(ActionError, match="key_empty"):
        await keys.press(await add(keys, state, tap=play("a")), "hold")


@keyed
async def test_steps_run_in_order_and_a_second_press_stops_them(keys, done, state):
    id = await add(keys, state, tap=play("a", "b", wait=20))
    await keys.press(id, "tap")
    assert state["keys.running"] == [id]
    await asyncio.sleep(0.1)
    assert done == ["a", "b"] and state["keys.running"] == []
    slow = await add(keys, state, tap=play("c", "d", wait=200))
    await keys.press(slow, "tap")
    await asyncio.sleep(0.01)
    await keys.press(slow, "tap")
    await asyncio.sleep(0.3)
    assert done == ["a", "b"] and state["keys.running"] == []


@keyed
async def test_turns_and_random(keys, done, state):
    id = await add(keys, state, tap=play("on", "off", order="turns"))
    for _ in range(3):
        await keys.press(id, "tap")
    assert done == ["on", "off", "on"]
    id = await add(keys, state, tap=play("x", "y", order="random"))
    await keys.press(id, "tap")
    assert len(done) == 4 and done[-1] in "xy"


@keyed
async def test_a_failing_step_stops_the_rest_and_is_reported(keys, done, state):
    id = await add(keys, state, tap=play("a", "broken", "b"))
    await keys.press(id, "tap")
    await asyncio.sleep(0.05)
    assert done == ["a"] and state["keys.problem"] == {"key": id, "error": "sound_missing", "n": 1}


@keyed
async def test_a_key_never_leaves_the_mic_open_halfway(keys, done, state):
    class Mute(Args):
        channel: str
        muted: bool

    async def mute(args):
        done.append(args.muted)

    keys._actions.register("volume.mute", Mute, mute)
    step = lambda muted, wait=0: {"action": "volume.mute", "args": {"channel": "mic", "muted": muted}, "wait_ms": wait}
    sound = lambda id, wait=0: {"action": "sound.play", "args": {"id": id}, "wait_ms": wait}
    broken = await add(keys, state, tap={"steps": [step(False), sound("broken"), step(True, 500)]})
    await keys.press(broken, "tap")
    await asyncio.sleep(0.05)
    assert done == [False, True]
    slow = await add(keys, state, tap={"steps": [step(False), sound("a", 5000), step(True)]})
    await keys.press(slow, "tap")
    await asyncio.sleep(0.02)
    await keys.press(slow, "tap")
    await asyncio.sleep(0.02)
    assert done == [False, True, False, True] and state["keys.running"] == []


@keyed
async def test_two_presses_at_the_same_moment_leave_no_stuck_key(keys, done, state):
    id = await add(keys, state, tap=play("a", "b", wait=20))
    await asyncio.gather(keys.press(id, "tap"), keys.press(id, "tap"))
    await asyncio.sleep(0.05)
    assert state["keys.running"] == [] and done == []


@keyed
async def test_keys_can_not_go_live_or_do_unknown_things(keys, done, state):
    for action, error in ("stream.set", "not_for_keys"), ("key.press", "not_for_keys"), ("sound.play", "bad_arguments"):
        with pytest.raises(ActionError, match=error):
            await add(keys, state, tap={"steps": [{"action": action}]})
    with pytest.raises(ActionError, match="not_for_keys"):
        await add(keys, state, tap={"steps": [{"action": "record.set", "args": {"on": False}}]})
    assert state["keys.pages"][0]["keys"] == []


@keyed
async def test_editing_moving_and_pages(keys, done, state):
    first, second = await add(keys, state, tap=play("a")), await add(keys, state, tap=play("b"))
    page = state["keys.pages"][0]["id"]
    await keys.move(second, -1)
    assert [k["id"] for k in state["keys.pages"][0]["keys"]] == [second, first]
    await keys.save(page, Key(id=first, name="Renamed", color="red", tap=play("z")))
    assert state["keys.pages"][0]["keys"][1]["name"] == "Renamed"
    with pytest.raises(ActionError, match="last_page|page_not_empty"):
        await keys.delete_page(page)
    await keys.save_page(None, "Gaming")
    await keys.save_page(state["keys.pages"][1]["id"], "Horror night")
    assert [p["name"] for p in state["keys.pages"]] == ["My keys", "Horror night"]
    await keys.delete_page(state["keys.pages"][1]["id"])
    await keys.delete(first)
    again = Keys(keys._file, keys._actions, lambda changes: None)
    assert [k["id"] for k in again.view()["keys.pages"][0]["keys"]] == [second]


def test_a_damaged_file_is_never_overwritten(tmp_path):
    file = tmp_path / "keys.json"
    file.write_text('{"pages": [', encoding="utf-8")
    keys = Keys(file, ActionRegistry(), lambda changes: None)
    assert keys.view()["keys.pages"] == []
    with pytest.raises(ActionError, match="keys_broken"):
        asyncio.run(keys.save_page(None, "New"))
    assert file.read_text() == '{"pages": ['


def test_a_stuck_shortcut_does_not_delay_a_mic_key(obs, audio, client_dir, book, pairing, token, tmp_path):
    class Slow(FakeDesktop):
        def open(self, target):
            time.sleep(1)

    config = Config(channels=[ChannelConfig(id="mic", name="Mic", kind="obs", target="Mic/Aux")], shortcuts=[ShortcutConfig(id="slow", name="Slow", open="x")])
    app = create_app(config, obs, audio, client_dir, book, pairing, sounds_dir=tmp_path, effects_dir=tmp_path, data_dir=tmp_path / "data", desktop=Slow())
    with TestClient(app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 50000)) as web:
        with web.websocket_connect(WS) as socket:
            page = hello(socket, token)["state"]["keys"]["pages"][0]["id"]
            for step in {"action": "shortcut.run", "args": {"id": "slow"}}, {"action": "volume.mute", "args": {"channel": "mic", "muted": True}}:
                changes = act(socket, "key.save", {"page": page, "key": {"name": "K", "tap": {"steps": [step]}}})[1]
            slow, mute = (key["id"] for key in changes["keys.pages"][0]["keys"])
            socket.send_json({"type": "action", "t": 3, "id": "slow", "action": "key.press", "args": {"key": slow, "how": "tap"}})
            began = time.monotonic()
            assert act(socket, "key.press", {"key": mute, "how": "tap"})[0] is None
            assert time.monotonic() - began < 0.5 and obs.inputs["Mic/Aux"]["muted"]


def test_from_the_ipad(obs, audio, client_dir, book, pairing, token, tmp_path):
    config = Config(channels=[ChannelConfig(id="mic", name="Mic", kind="obs", target="Mic/Aux")], shortcuts=[
        ShortcutConfig(id="notes", name="Notes", open="C:/secret/notes.txt"), ShortcutConfig(id="mute", name="Mute", keys="ctrl+shift+m"),
        ShortcutConfig(id="gg", name="GG", text="gg")])
    desktop = FakeDesktop()
    app = create_app(config, obs, audio, client_dir, book, pairing, sounds_dir=tmp_path, effects_dir=tmp_path,
                     data_dir=tmp_path / "data", shots_dir=tmp_path / "shots", desktop=desktop)
    with TestClient(app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 50000)) as web:
        with web.websocket_connect(WS) as socket:
            state = hello(socket, token)["state"]
            assert state["keys"]["shortcuts"][0] == {"id": "notes", "name": "Notes"} and "secret" not in json.dumps(state)
            page = state["keys"]["pages"][0]["id"]
            steps = [{"action": "scene.switch", "args": {"scene": "Gameplay"}}, {"action": "shortcut.run", "args": {"id": "mute"}, "wait_ms": 5}]
            error, changes = act(socket, "key.save", {"page": page, "key": {"name": "Go", "tap": {"steps": steps}}})
            assert error is None
            assert act(socket, "key.press", {"key": changes["keys.pages"][0]["keys"][0]["id"], "how": "tap"})[0] is None
            for id in "notes", "gg":
                assert act(socket, "shortcut.run", {"id": id})[0] is None
            assert act(socket, "shortcut.run", {"id": "calc.exe"})[0] == "shortcut_gone"
            assert act(socket, "media.press", {"key": "win"})[0] == "bad_arguments"
            assert act(socket, "media.press", {"key": "play"})[0] is None
            time.sleep(0.2)  # the second step of the key follows by itself
            assert ("open", "C:/secret/notes.txt") in desktop.done and ("type", "gg") in desktop.done
            assert ("press", [0x11, 0x10, ord("M")]) in desktop.done and ("press", [0xB3]) in desktop.done
            assert obs.scene == "Gameplay"
            # Studio mode, screenshot, pause and chapters
            assert act(socket, "studio.take", {})[0] == "studio_off"
            assert act(socket, "studio.set", {"on": True})[1] == {"obs.studio": True, "obs.preview": "Gameplay"}
            assert act(socket, "studio.preview", {"scene": "Facecam"})[1] == {"obs.preview": "Facecam"}
            act(socket, "studio.take", {})
            assert obs.scene == "Facecam"
            assert act(socket, "screen.shot", {})[0] is None and obs.shots[0][1].endswith(".png")
            assert act(socket, "record.chapter", {})[0] == "nothing_to_mark"
            obs.folder = tmp_path / "videos"
            act(socket, "record.set", {"on": True})
            assert act(socket, "record.chapter", {})[0] is None and obs.chapters == ["Mark 0:00:00"]
            assert "0:00:00   Facecam\n" in (obs.folder / "Pretend recording - marks.txt").read_text(encoding="utf-8")
            assert act(socket, "record.pause", {"on": True})[1]["obs.record"]["state"] == "paused"
            assert act(socket, "camera.set", {"on": True})[1] == {"obs.camera": True}
            assert act(socket, "zoom.aim", {"source": "Camera", "zoom": 9, "x": 0, "y": 0})[0] == "bad_arguments"


@pytest.mark.parametrize("bad", [{}, {"keys": "ctrl+hello"}, {"keys": "m+ctrl"}, {"open": "a", "text": "b"}])
def test_a_wrong_shortcut_is_explained_at_startup(bad):
    with pytest.raises(ValidationError):
        ShortcutConfig(id="x", name="X", **bad)


def test_key_codes():
    assert key_codes("Win + Shift + S") == [0x5B, 0x10, ord("S")] and key_codes("f13") == [0x7C]


def test_the_real_pc_reports_its_load():
    load = WindowsDesktop().load()
    assert load["cpu"] == 0 and 0 < load["ram"] <= 100


def test_timer(monkeypatch):
    now, state = [100.0], {}
    monkeypatch.setattr("deck.timer.time.monotonic", lambda: now[0])

    async def go():
        timer = Timer(state.update)
        seen = lambda: timer.view()["pc.timer"]
        await timer.start(300)
        now[0] += 10
        assert seen() == {"kind": "down", "state": "running", "ms": 290000}
        await timer.pause(True)
        now[0] += 50
        await timer.pause(False)
        now[0] += 290
        assert seen() == {"kind": "down", "state": "done", "ms": 0}
        await timer.start(0)
        now[0] += 5
        assert seen() == {"kind": "up", "state": "running", "ms": 5000}
        await timer.stop()
        assert state["pc.timer"] is None

    asyncio.run(go())


def test_a_pause_that_obs_ignores_is_explained(web, token, obs, monkeypatch):
    monkeypatch.setattr("deck.app.PAUSE_TRIES", 2)

    async def ignore(on):
        pass

    obs.pause_recording = ignore
    with web.websocket_connect(WS) as socket:
        hello(socket, token)
        act(socket, "record.set", {"on": True})
        assert act(socket, "record.pause", {"on": True})[0] == "no_pause"
