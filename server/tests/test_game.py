"""The source that follows whichever game is running."""

import asyncio

import pytest
from fastapi.testclient import TestClient
from test_app import WS, hello
from test_real_obs import free_port, running, scenario, until

from deck import game as game_module
from deck.actions import ActionError
from deck.app import create_app
from deck.audio.base import AudioSnapshot, Level
from deck.audio.windows import is_steam_game
from deck.config import ChannelConfig, Config, GameConfig
from deck.game import GameSound


class Obs:
    def __init__(self):
        self.asked, self.refuse = [], 0

    async def set_input_program(self, name, program):
        self.asked.append(program)
        if self.refuse:
            self.refuse -= 1
            raise ActionError("app_not_running")


def sound(*games, others=()):
    return AudioSnapshot(None, {n: Level(1, False) for n in (*others, *games)}, frozenset(games))


UP = {"obs.status": "connected", "obs.inputs": {"Game": {}}}


def follow(steps, programs=()):
    async def go():
        obs = Obs()
        game = GameSound("Game", list(programs), obs, lambda: None)
        task = asyncio.create_task(game.run())
        try:
            await steps(game, obs)
        finally:
            task.cancel()

    asyncio.run(go())


settle = lambda: asyncio.sleep(0.03)


def test_follows_the_running_game_and_only_games():
    async def steps(game, obs):
        game.on_obs(UP)
        game.on_audio(sound(others=["chrome.exe"]))
        await settle()
        assert obs.asked == [] and game.playing is None
        game.on_audio(sound("Valheim.exe", others=["chrome.exe"]))
        await settle()
        assert obs.asked == ["Valheim.exe"] and game.playing == "Valheim.exe"
        game.on_audio(sound("Valheim.exe", "Other.exe"))
        await settle()
        assert obs.asked == ["Valheim.exe"]  # the first game keeps the source
        game.on_audio(sound("Other.exe"))
        await settle()
        assert game.playing == "Other.exe"
        game.on_audio(sound())
        assert game.playing is None

    follow(steps)


def test_a_game_outside_steam_can_be_named():
    async def steps(game, obs):
        game.on_obs(UP)
        game.on_audio(sound(others=["Overwatch.exe"]))
        await settle()
        assert game.playing == "Overwatch.exe"

    follow(steps, programs=["overwatch.EXE"])


def test_retries_and_never_claims_a_game_early(monkeypatch):
    monkeypatch.setattr(game_module, "RETRY_SECONDS", 0.05)

    async def steps(game, obs):
        obs.refuse = 1
        game.on_obs(UP)
        game.on_audio(sound("Valheim.exe"))
        await settle()
        assert game.playing is None
        await asyncio.sleep(0.1)
        assert game.playing == "Valheim.exe" and len(obs.asked) == 2

    follow(steps)


def test_checks_again_after_obs_restarts():
    async def steps(game, obs):
        game.on_obs(UP)
        game.on_audio(sound("Valheim.exe"))
        await settle()
        game.on_obs({"obs.status": "offline"})
        assert game.playing is None
        game.on_obs(UP)
        await settle()
        assert len(obs.asked) == 2 and game.playing == "Valheim.exe"

    follow(steps)


@pytest.mark.parametrize("path, expected", [
    (r"D:\Steam-\steamapps\common\Valheim\valheim.exe", True),
    (r"D:\Steam-\SteamApps\Common\OBS Studio\bin\64bit\obs64.exe", False),
    (r"C:\Program Files (x86)\Steam\steam.exe", False),
    (r"C:\Program Files\Google\Chrome\Application\chrome.exe", False),
])
def test_recognizes_steam_games(path, expected):
    assert is_steam_game(path) is expected


def test_the_strip_shows_the_game(obs, audio, client_dir, book, pairing, token):
    config = Config(channels=[ChannelConfig(id="game", name="Game", kind="obs", target="Game")], game=GameConfig(source="Game"))
    app = create_app(config, obs, audio, client_dir, book, pairing)
    with TestClient(app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 50000)) as web:
        with web.websocket_connect(WS) as socket:
            channel = hello(socket, token)["state"]["channels"]["game"]
            while channel["playing"] is None:
                channel = socket.receive_json()["changes"].get("channels.game", channel)
            assert channel["playing"] == "Game.exe" and obs.programs == {"Game": "Game.exe"}


@scenario
async def test_points_the_real_source_at_the_program(server):
    server.inputs["Game"] = [1.0, True]
    server.windows = ["Chat:Chrome_1:chrome.exe", "Valheim#3A x:Unity:valheim.exe"]
    async with running(server) as (adapter, store):
        await until(store, status="connected")
        await adapter.set_input_program("Game", "Valheim.exe")
        assert server.settings["Game"] == {"window": "Valheim#3A x:Unity:valheim.exe", "priority": 2}
        assert server.inputs["Game"][1] is True  # changing the game never unmutes
        with pytest.raises(ActionError, match="app_not_running"):
            await adapter.set_input_program("Game", "missing.exe")
        server.windows = []  # already right: must not ask again, which would interrupt the sound
        await adapter.set_input_program("Game", "Valheim.exe")
