"""Builds the web app from its parts."""

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, WebSocket
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .actions import ActionRegistry, Args
from .audio.base import AudioAdapter
from .auth import DeviceBook, Pairing, PairingError
from .config import Config, DurationMs
from .connection import DeviceConnection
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


def create_app(
    config: Config,
    obs: ObsAdapter,
    audio: AudioAdapter,
    client_dir: Path,
    book: DeviceBook,
    pairing: Pairing,
    fake: bool = False,
) -> FastAPI:
    store = StateStore({
        "deck": {"fake": fake, "durations_ms": config.transitions.durations_ms},
        "obs": INITIAL_OBS_STATE,
    })
    actions = ActionRegistry()
    register_obs_actions(actions, obs)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await obs.start(store.patch)
        yield
        await obs.stop()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.store = store
    app.state.audio = audio  # used from phase 2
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
