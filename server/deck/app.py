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
from .game import GameSound
from .mixer import Mixer, Save
from .network import LocalOnly
from .obs.base import INITIAL_OBS_STATE, ObsAdapter
from .state import StateStore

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


def create_app(
    config: Config,
    obs: ObsAdapter,
    audio: AudioAdapter,
    client_dir: Path,
    book: DeviceBook,
    pairing: Pairing,
    save_channel: Save = lambda id, kind, target: None,
    fake: bool = False,
) -> FastAPI:
    store = StateStore({
        "deck": {"fake": fake, "build": hashlib.sha256((client_dir / "index.html").read_bytes()).hexdigest()[:12], "durations_ms": config.transitions.durations_ms},
        "obs": INITIAL_OBS_STATE,
        "channels": {channel.id: None for channel in config.channels},
        "audio": {"apps": [], "inputs": []},
    })
    mixer = Mixer(config.channels, obs, audio, store.patch, save_channel)
    game = None
    if config.game.source:
        game = mixer.game = GameSound(config.game.source, config.game.programs, obs, lambda: store.patch(mixer.view()))
    store.patch(mixer.view())
    actions = ActionRegistry()
    register_obs_actions(actions, obs)
    register_mixer_actions(actions, mixer)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        def on_audio(snapshot):
            mixer.on_audio(snapshot)
            if game:
                game.on_audio(snapshot)

        def on_obs(changes):
            mixer.on_obs(changes)
            if game:
                game.on_obs(changes)

        following = asyncio.create_task(game.run()) if game else None
        await audio.start(on_audio)
        await obs.start(on_obs)
        yield
        if following:
            following.cancel()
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
