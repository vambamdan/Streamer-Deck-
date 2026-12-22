import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from deck.connection import TapClock

WS = "ws://127.0.0.1:8765/ws"


def hello(socket):
    socket.send_json({"type": "hello", "t": 1})
    return socket.receive_json()


def test_serves_the_page(web):
    response = web.get("/")
    assert response.text == "deck page"
    assert response.headers["cache-control"] == "no-cache"


def test_device_gets_full_state_then_pong(web):
    with web.websocket_connect(WS) as socket:
        state = hello(socket)
        assert state["type"] == "state" and state["state"]["obs"]["status"] == "connected"
        socket.send_json({"type": "ping", "t": 5})
        assert socket.receive_json() == {"type": "pong", "t": 5}


def test_unknown_action_is_refused(web):
    with web.websocket_connect(WS) as socket:
        hello(socket)
        socket.send_json({"type": "action", "t": 2, "id": "a1", "action": "shell.run", "args": {"cmd": "x"}})
        assert socket.receive_json() == {"type": "result", "id": "a1", "ok": False, "error": "unknown_action"}


@pytest.mark.parametrize("message", ["not json", "[]", '{"type":"hello"}', '{"type":"other","t":1}'])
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
