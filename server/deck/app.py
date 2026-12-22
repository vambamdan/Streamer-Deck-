"""Builds the web app from its parts."""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket
from fastapi.staticfiles import StaticFiles

from .actions import ActionRegistry
from .audio.base import AudioAdapter
from .config import Config
from .connection import DeviceConnection
from .network import LocalOnly
from .obs.base import INITIAL_OBS_STATE, ObsAdapter
from .state import StateStore

CSP = "default-src 'self'; connect-src 'self' ws:; frame-ancestors 'none'"


def create_app(config: Config, obs: ObsAdapter, audio: AudioAdapter, client_dir: Path, fake: bool = False) -> FastAPI:
    store = StateStore({
        "deck": {"fake": fake, "durations_ms": config.transitions.durations_ms},
        "obs": INITIAL_OBS_STATE,
    })
    actions = ActionRegistry()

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

    @app.websocket("/ws")
    async def ws(socket: WebSocket):
        await DeviceConnection(socket, store, actions).run()

    app.mount("/", StaticFiles(directory=client_dir, html=True))
    return app
