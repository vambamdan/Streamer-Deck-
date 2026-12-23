"""Builds the web app from its parts."""

import asyncio
import hashlib
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, WebSocket
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .actions import ActionRegistry, Args
from .audio.base import AudioAdapter
from .auth import DeviceBook, Pairing, PairingError
from .config import Config, DurationMs
from .connection import DeviceConnection
from .fire import Fire
from .game import GameSound
from .mixer import Mixer, Save
from .network import LocalOnly
from .obs.base import INITIAL_OBS_STATE, ObsAdapter
from .sounds import Soundboard
from .state import StateStore
from .stock import Stock
from .transitions import TransitionSwitch

CSP = "default-src 'self'; connect-src 'self' ws:; frame-ancestors 'none'"


class SceneArgs(Args):
    scene: Annotated[str, Field(min_length=1, max_length=300)]


class TransitionArgs(Args):
    transition: Annotated[str, Field(min_length=1, max_length=300)]


class DurationArgs(Args):
    ms: DurationMs


class SwitchArgs(Args):
    on: bool


class NoArgs(Args):
    pass


ChannelId = Annotated[str, Field(max_length=31)]


class VolumeArgs(Args):
    channel: ChannelId
    level: Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


class MuteArgs(Args):
    channel: ChannelId
    muted: bool


class AssignArgs(Args):
    channel: ChannelId
    kind: Literal["obs", "app"] | None
    target: Annotated[str, Field(min_length=1, max_length=300)] | None


class SoundArgs(Args):
    id: Annotated[str, Field(pattern=r"^[0-9a-f]{12}$")]


class PairRequest(BaseModel):
    code: Annotated[str, Field(max_length=20)]
    name: Annotated[str, Field(pattern=r"^[\w .'()-]{1,40}$")]


def register_obs_actions(actions: ActionRegistry, obs: ObsAdapter) -> None:
    async def switch_scene(args: SceneArgs) -> None:
        await obs.switch_scene(args.scene)

    async def set_transition(args: TransitionArgs) -> None:
        await obs.set_transition(args.transition)

    async def set_duration(args: DurationArgs) -> None:
        await obs.set_duration(args.ms)

    actions.register("scene.switch", SceneArgs, switch_scene)
    actions.register("transition.set", TransitionArgs, set_transition)
    actions.register("transition.duration", DurationArgs, set_duration)

    # The device says which state it wants, so a double tap can never undo itself.
    async def set_streaming(args: SwitchArgs) -> None:
        await obs.set_streaming(args.on)

    async def set_recording(args: SwitchArgs) -> None:
        await obs.set_recording(args.on)

    async def start_replay(args: NoArgs) -> None:
        await obs.start_replay()

    async def save_replay(args: NoArgs) -> None:
        await obs.save_replay()

    actions.register("stream.set", SwitchArgs, set_streaming)
    actions.register("record.set", SwitchArgs, set_recording)
    actions.register("replay.start", NoArgs, start_replay)
    actions.register("replay.save", NoArgs, save_replay)


def register_mixer_actions(actions: ActionRegistry, mixer: Mixer) -> None:
    async def set_level(args: VolumeArgs) -> None:
        await mixer.set_level(args.channel, args.level)

    async def set_muted(args: MuteArgs) -> None:
        await mixer.set_muted(args.channel, args.muted)

    async def assign(args: AssignArgs) -> None:
        await mixer.assign(args.channel, args.kind, args.target)

    actions.register("volume.set", VolumeArgs, set_level)
    actions.register("volume.mute", MuteArgs, set_muted)
    actions.register("channel.assign", AssignArgs, assign)


def register_sound_actions(actions: ActionRegistry, sounds: Soundboard) -> None:
    async def play(args: SoundArgs) -> None:
        await sounds.play(args.id)

    async def stop(args: NoArgs) -> None:
        await sounds.stop()

    async def set_heard(args: SwitchArgs) -> None:
        await sounds.set_heard(args.on)

    actions.register("sound.play", SoundArgs, play)
    actions.register("sound.stop", NoArgs, stop)
    actions.register("sound.heard", SwitchArgs, set_heard)


def register_stock_actions(actions: ActionRegistry, stock: Stock) -> None:
    async def died(args: NoArgs) -> None:
        await stock.died()

    async def undo(args: NoArgs) -> None:
        await stock.undo()

    async def reset(args: NoArgs) -> None:
        await stock.reset()

    async def set_shown(args: SwitchArgs) -> None:
        await stock.set_shown(args.on)

    actions.register("stock.died", NoArgs, died)
    actions.register("stock.undo", NoArgs, undo)
    actions.register("stock.reset", NoArgs, reset)
    actions.register("stock.shown", SwitchArgs, set_shown)


def create_app(
    config: Config,
    obs: ObsAdapter,
    audio: AudioAdapter,
    client_dir: Path,
    book: DeviceBook,
    pairing: Pairing,
    save_channel: Save = lambda id, kind, target: None,
    fake: bool = False,
    sounds_dir: Path = Path("sounds"),
    effects_dir: Path = Path("effects"),
    data_dir: Path = Path("data"),
) -> FastAPI:
    store = StateStore({
        "deck": {"fake": fake, "build": hashlib.sha256((client_dir / "index.html").read_bytes()).hexdigest()[:12], "durations_ms": config.transitions.durations_ms},
        "obs": INITIAL_OBS_STATE,
        "channels": {channel.id: None for channel in config.channels},
        "audio": {"apps": [], "inputs": []},
        "sounds": {"available": False, "list": [], "playing": [], "heard": None},
        "bits": {"fire": None, "stock": None},
    })
    mixer = Mixer(config.channels, obs, audio, store.patch, save_channel)
    game = None
    if config.game.source:
        game = mixer.game = GameSound(config.game.source, config.game.programs, obs, lambda: store.patch(mixer.view()))
    store.patch(mixer.view())
    actions = ActionRegistry()
    register_obs_actions(actions, obs)
    register_mixer_actions(actions, mixer)
    transitions = TransitionSwitch(obs)

    async def set_transitions(args: SwitchArgs) -> None:
        await transitions.set(args.on)

    actions.register("transition.enabled", SwitchArgs, set_transitions)
    sounds = None
    if config.sounds.source:
        sounds = Soundboard(sounds_dir, config.sounds.source, obs, store.patch)
        store.patch(sounds.view())
        register_sound_actions(actions, sounds)
    fire = None
    if config.fire.scene:
        fire = Fire(config.fire, effects_dir / "terminated.wav", obs, sounds, store.patch)

        async def play_fire(args: NoArgs) -> None:
            await fire.play()

        actions.register("fire.play", NoArgs, play_fire)
    stock = None
    if config.stock.source:
        stock = Stock(data_dir / "share_price.json", effects_dir / "share_crash.wav", config.stock.source, obs, sounds, store.patch)
        register_stock_actions(actions, stock)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        def on_audio(snapshot):
            mixer.on_audio(snapshot)
            if game:
                game.on_audio(snapshot)

        def on_obs(changes):
            transitions.on_obs(changes)
            if sounds:
                changes = sounds.on_obs(changes)
            if fire:
                changes = fire.on_obs(changes)
            if stock:
                stock.on_obs(changes)
            mixer.on_obs(changes)
            if game:
                game.on_obs(changes)

        helpers = [asyncio.create_task(part.run()) for part in (game, sounds, fire, stock) if part]
        await audio.start(on_audio)
        await obs.start(on_obs)
        yield
        for helper in helpers:
            helper.cancel()
        await obs.stop()
        await audio.stop()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(LocalOnly)

    @app.middleware("http")
    async def headers(request, call_next):
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = CSP
        # Built asset names change with their content; everything else must be rechecked.
        if not request.url.path.startswith("/assets/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    @app.get("/api/health")
    async def health():
        return {"ok": True}

    @app.post("/api/pair")
    async def pair(request: PairRequest):
        try:
            return {"token": pairing.pair(request.code, request.name)}
        except PairingError as error:
            return JSONResponse({"error": error.code}, status_code=403)

    @app.websocket("/ws")
    async def ws(socket: WebSocket):
        await DeviceConnection(socket, store, actions, book).run()

    app.mount("/", StaticFiles(directory=client_dir, html=True))
    return app
