"""The falling share price and the transitions switch."""

import asyncio

import pytest
from fastapi.testclient import TestClient
from test_app import WS, act, hello

from deck import stock as stock_module
from deck.actions import ActionError
from deck.app import create_app
from deck.config import Config, StockConfig
from deck.obs.fake import FakeObs
from deck.stock import Stock


@pytest.fixture(autouse=True)
def no_double_tap(monkeypatch):
    monkeypatch.setattr(stock_module, "DOUBLE_TAP", 0)


@pytest.fixture
def connect(obs, audio, client_dir, book, pairing, token, tmp_path):
    def start():
        app = create_app(Config(stock=StockConfig(source="Share price")), obs, audio, client_dir, book, pairing, data_dir=tmp_path)
        return TestClient(app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 50000))

    return start


def test_deaths_undo_and_restart(connect, obs, token):
    with connect() as web, web.websocket_connect(WS) as socket:
        assert hello(socket, token)["state"]["bits"]["stock"] == {"price": 100, "deaths": 0, "shown": False, "undo": False}
        first = act(socket, "stock.died", {})[1]["bits.stock"]
        second = act(socket, "stock.died", {})[1]["bits.stock"]
        assert 100 > first["price"] > second["price"] > 0 and second["deaths"] == 2
        assert obs.pages[-1]["visible"] and obs.pages[-1]["history"].endswith(f" {second['price']}")
        assert act(socket, "stock.undo", {})[1]["bits.stock"] == first
    with connect() as web, web.websocket_connect(WS) as socket:
        assert hello(socket, token)["state"]["bits"]["stock"] == first, "a restart of the deck keeps the count"
        assert act(socket, "stock.reset", {})[1]["bits.stock"]["deaths"] == 0
        assert act(socket, "stock.shown", {"on": True})[1]["bits.stock"]["shown"] is True


def stock(tmp_path, steps, saved=None):
    file = tmp_path / "share_price.json"
    if saved is not None:
        file.write_text(saved)

    async def go():
        obs, state = FakeObs(), {}
        price = Stock(file, tmp_path / "crash.wav", "Share price", obs, None, state.update)
        price.on_obs({"obs.status": "connected", "obs.inputs": obs.inputs})
        await steps(price, obs, state)

    asyncio.run(go())


def test_a_crash_shows_briefly_when_not_always_on_screen(tmp_path, monkeypatch):
    monkeypatch.setattr(stock_module, "POPUP_SECONDS", 0.05)
    monkeypatch.setattr(stock_module, "REPEAT_SECONDS", 0.02)

    async def steps(price, obs, state):
        task = asyncio.create_task(price.run())
        await price.died()
        assert obs.pages[-1]["visible"]
        await asyncio.sleep(0.12)
        assert not obs.pages[-1]["visible"]
        await price.set_shown(True)
        assert obs.pages[-1]["visible"]
        task.cancel()

    stock(tmp_path, steps)


def test_the_price_never_reaches_zero_and_stays_small(tmp_path):
    async def steps(price, obs, state):
        for _ in range(200):
            await price.died()
        assert state["bits.stock"]["price"] >= 0.01 and state["bits.stock"]["deaths"] == 200
        assert len(obs.pages[-1]["history"].split()) <= 40

    stock(tmp_path, steps)


@pytest.mark.parametrize("saved", ["", "{}", "[]", '{"now": {"price": "x"}, "past": [], "shown": true}'])
def test_a_damaged_file_starts_a_new_day(tmp_path, saved):
    async def steps(price, obs, state):
        assert state["bits.stock"]["price"] == 100

    stock(tmp_path, steps, saved)


def test_without_its_source_it_says_so(tmp_path):
    async def steps(price, obs, state):
        price.on_obs({"obs.inputs": {}})
        assert state["bits.stock"] is None
        with pytest.raises(ActionError, match="stock_not_here"):
            await price.died()

    stock(tmp_path, steps)


def test_transitions_switch_remembers_the_last_one(web, token, obs):
    obs.transitions.append({"name": "Doors", "fixed": True, "cut": False})
    with web.websocket_connect(WS) as socket:
        hello(socket, token)
        obs.set_online(True)
        act(socket, "transition.set", {"transition": "Doors"})
        act(socket, "transition.enabled", {"on": False})
        assert obs.transition == "Cut"
        act(socket, "transition.enabled", {"on": True})
        assert obs.transition == "Doors"


def test_switching_on_without_any_transition_is_explained(web, token, obs):
    obs.transitions[:] = [{"name": "Cut", "fixed": True, "cut": True}]
    with web.websocket_connect(WS) as socket:
        hello(socket, token)
        assert act(socket, "transition.enabled", {"on": True})[0] == "no_transition"
