import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from deck.connection import TapClock

WS = "ws://127.0.0.1:8765/ws"


def hello(socket, token):
    socket.send_json({"type": "hello", "t": 1, "token": token})
    return socket.receive_json()


def test_serves_the_page(web):
    response = web.get("/")
    assert response.text == "deck page"
    assert response.headers["cache-control"] == "no-cache"


def test_device_gets_full_state_then_pong(web, token):
    with web.websocket_connect(WS) as socket:
        state = hello(socket, token)
        assert state["type"] == "state" and state["state"]["obs"]["status"] == "connected"
        socket.send_json({"type": "ping", "t": 5})
        assert socket.receive_json() == {"type": "pong", "t": 5}


def test_unknown_action_is_refused(web, token):
    with web.websocket_connect(WS) as socket:
        hello(socket, token)
        socket.send_json({"type": "action", "t": 2, "id": "a1", "action": "shell.run", "args": {"cmd": "x"}})
        assert socket.receive_json() == {"type": "result", "id": "a1", "ok": False, "error": "unknown_action"}


@pytest.mark.parametrize("message", ["not json", "[]", '{"type":"hello"}', '{"type":"other","t":1}', "123"])
def test_bad_first_message_closes(web, message):
    with web.websocket_connect(WS) as socket:
        socket.send_text(message)
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
        assert closed.value.code == 4400


def test_outside_address_is_refused(app):
    with TestClient(app, base_url="http://127.0.0.1:8765", client=("8.8.8.8", 1)) as outside:
        assert outside.get("/api/health").status_code == 403


@pytest.mark.parametrize("headers", [{"host": "evil.example"}, {"origin": "http://evil.example"}])
def test_other_websites_are_refused(web, headers):
    assert web.get("/api/health", headers=headers).status_code == 403
    with pytest.raises(WebSocketDisconnect):
        with web.websocket_connect(WS, headers=headers):
            pass


def test_tap_clock_spots_a_tap_delayed_by_a_dropout(monkeypatch):
    now = [100.0]
    monkeypatch.setattr("deck.connection.time.monotonic", lambda: now[0])
    clock = TapClock()
    assert clock.lateness_ms(5000) == 0
    now[0] += 4
    assert clock.lateness_ms(9000) == 0  # sent on time
    now[0] += 4
    assert clock.lateness_ms(9500) == 3500  # sent 0.5 s later, arrived 4 s later


def act(socket, action, args):
    """Sends one action and returns its result plus the state changes that came with it."""
    socket.send_json({"type": "action", "t": 2, "id": "a1", "action": action, "args": args})
    changes = {}
    while (message := socket.receive_json())["type"] != "result":
        # These follow on their own clock, so they can arrive in the middle of anything.
        changes |= {path: value for path, value in message["changes"].items() if path != "pc.stats" and not path.startswith("view.")}
    return message.get("error"), changes


def test_actions_change_obs_and_update_devices(web, token, obs):
    with web.websocket_connect(WS) as socket:
        hello(socket, token)
        assert act(socket, "scene.switch", {"scene": "Gameplay"}) == (None, {"obs.scene": "Gameplay"})
        assert act(socket, "transition.set", {"transition": "Cut"}) == (None, {"obs.transition": "Cut"})
        assert act(socket, "transition.duration", {"ms": 500}) == (None, {"obs.duration_ms": 500})
        assert (obs.scene, obs.transition, obs.duration_ms) == ("Gameplay", "Cut", 500)


def test_show_controls(web, token, obs):
    with web.websocket_connect(WS) as socket:
        hello(socket, token)
        for action, key in ("stream.set", "obs.stream"), ("record.set", "obs.record"):
            error, changes = act(socket, action, {"on": True})
            assert error is None and changes[key]["state"] == "on"
            assert act(socket, action, {"on": True}) == (None, {})  # a second tap changes nothing
            error, changes = act(socket, action, {"on": False})
            assert error is None and changes[key]["state"] == "off"
            assert act(socket, action, {})[0] == "bad_arguments"
            assert act(socket, action, {"on": 1})[0] == "bad_arguments"
        assert act(socket, "replay.save", {})[0] == "obs_refused"
        assert act(socket, "replay.start", {})[1]["obs.replay"]["state"] == "on"
        assert act(socket, "replay.save", {})[1]["obs.replay"]["saves"] == 1


@pytest.mark.parametrize("args", [{}, {"scene": 5}, {"scene": "A", "extra": 1}, None, []])
def test_malformed_arguments_are_refused(web, token, args):
    with web.websocket_connect(WS) as socket:
        hello(socket, token)
        assert act(socket, "scene.switch", args) == ("bad_arguments", {})


def test_a_change_made_by_one_device_reaches_the_other(web, token):
    with web.websocket_connect(WS) as ipad, web.websocket_connect(WS) as phone:
        hello(ipad, token), hello(phone, token)
        act(ipad, "scene.switch", {"scene": "Gameplay"})
        assert phone.receive_json()["changes"] == {"obs.scene": "Gameplay"}


@pytest.mark.parametrize("bad_token", [None, "", "guess", 7])
def test_unpaired_device_gets_nothing(web, token, bad_token):
    with web.websocket_connect(WS) as socket:
        socket.send_json({"type": "hello", "t": 1, "token": bad_token})
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
        assert closed.value.code == 4401


def test_revoking_cuts_off_a_connected_device(web, token, book, obs):
    with web.websocket_connect(WS) as socket:
        hello(socket, token)
        assert book.revoke(next(iter(book.list())))
        socket.send_json({"type": "action", "t": 2, "id": "a", "action": "scene.switch", "args": {"scene": "Gameplay"}})
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
        assert closed.value.code == 4401 and obs.scene == "Facecam"


def test_pairing_over_http_gives_a_working_token(web, pairing):
    assert web.post("/api/pair", json={"code": "nope", "name": "iPad"}).json() == {"error": "wrong_code"}
    token = web.post("/api/pair", json={"code": pairing.code, "name": "iPad"}).json()["token"]
    with web.websocket_connect(WS) as socket:
        assert hello(socket, token)["type"] == "state"
