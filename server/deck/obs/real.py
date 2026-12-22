"""Talks to the real OBS through its WebSocket server, and reconnects when OBS restarts."""

import asyncio
import logging
from typing import Any

import simpleobsws
from websockets.exceptions import WebSocketException

from ..actions import ActionError
from .base import Publish

log = logging.getLogger(__name__)
# Its debug messages include the login exchange.
logging.getLogger("simpleobsws").setLevel(logging.WARNING)

EVENTS = 1 | 2 | 4 | 16  # General, Config, Scenes, Transitions
AUTH_FAILED_CLOSE_CODE = 4009
RETRY_DELAYS = (1, 2, 3, 5)
LOGIN_TIMEOUT = 5
REQUEST_TIMEOUT = 3

REFRESH_ON = {
    "SceneListChanged",
    "SceneNameChanged",
    "CurrentSceneCollectionChanged",
    "CurrentSceneTransitionChanged",
    "CurrentProfileChanged",
}


class NotReady(Exception):
    """OBS answered, but cannot give its state yet (it is loading or switching collections)."""


class RealObs:
    def __init__(self, port: int, password: str, retry_delays: tuple[float, ...] = RETRY_DELAYS):
        self._url = f"ws://127.0.0.1:{port}"
        self._password = password
        self._retry_delays = retry_delays
        self._publish: Publish = lambda changes: None
        self._client: simpleobsws.WebSocketClient | None = None  # set only while usable
        self._supervisor: asyncio.Task | None = None
        self._refresh_wanted = asyncio.Event()
        self._scene_changes = 0
        self._status = ""

    async def start(self, publish: Publish) -> None:
        self._publish = publish
        self._supervisor = asyncio.create_task(self._supervise())

    async def stop(self) -> None:
        if self._supervisor:
            self._supervisor.cancel()
            await asyncio.gather(self._supervisor, return_exceptions=True)

    async def switch_scene(self, scene: str) -> None:
        await self._command("SetCurrentProgramScene", {"sceneName": scene})

    async def set_transition(self, transition: str) -> None:
        await self._command("SetCurrentSceneTransition", {"transitionName": transition})

    async def set_duration(self, ms: int) -> None:
        await self._command("SetCurrentSceneTransitionDuration", {"transitionDuration": ms})

    async def _command(self, request: str, data: dict[str, Any]) -> None:
        if self._client is None:
            raise ActionError("obs_offline")
        try:
            response = await self._client.call(simpleobsws.Request(request, data), timeout=REQUEST_TIMEOUT)
        except simpleobsws.MessageTimeout:
            raise ActionError("obs_timeout") from None
        except (simpleobsws.NotIdentifiedError, WebSocketException, OSError):
            raise ActionError("obs_offline") from None
        if not response.ok():
            log.warning("OBS refused %s: %s", request, response.requestStatus.comment)
            raise ActionError("obs_refused")

    # --- connection -------------------------------------------------------

    async def _supervise(self) -> None:
        failures = 0
        while True:
            status = "offline"
            try:
                status = await self._session()
            except (OSError, WebSocketException, TimeoutError, simpleobsws.MessageTimeout, simpleobsws.NotIdentifiedError):
                pass  # OBS is closed, or closed on us
            except Exception:
                log.exception("Unexpected problem with the OBS connection")
            # A session that got as far as "connected" starts the delays over.
            failures = 0 if self._status == "connected" else failures + 1
            self._set_status(status)
            await asyncio.sleep(self._retry_delays[min(failures, len(self._retry_delays) - 1)])

    async def _session(self) -> str:
        """Runs one connection until it ends, then returns the status to show."""
        client = simpleobsws.WebSocketClient(
            self._url, self._password, simpleobsws.IdentificationParameters(eventSubscriptions=EVENTS)
        )
        client.register_event_callback(self._on_event)
        try:
            async with asyncio.timeout(LOGIN_TIMEOUT):
                await client.connect()
                socket = client.ws
                while not client.is_identified() and client.ws_open:
                    await asyncio.sleep(0.02)
            if not client.is_identified():
                return "auth_failed" if socket.close_code == AUTH_FAILED_CLOSE_CODE else "offline"
            self._refresh_wanted.set()
            await self._keep_fresh(client)
            return "offline"
        finally:
            self._client = None
            await client.disconnect()

    async def _keep_fresh(self, client: simpleobsws.WebSocketClient) -> None:
        while client.ws_open:
            try:
                async with asyncio.timeout(0.25):
                    await self._refresh_wanted.wait()
            except TimeoutError:
                continue
            self._refresh_wanted.clear()
            try:
                changes = await self._read_everything(client)
            except NotReady:
                await asyncio.sleep(0.5)
                self._refresh_wanted.set()
                continue
            self._client = client
            self._publish(changes)
            self._set_status("connected")

    def _set_status(self, status: str) -> None:
        if status != self._status:
            log.info({
                "connected": "Connected to OBS.",
                "offline": "OBS is not reachable. Waiting for it to open.",
                "auth_failed": "OBS rejected the password. Check OBS_WEBSOCKET_PASSWORD in .env, then restart the deck.",
            }[status])
            self._status = status
        self._publish({"obs.status": status})

    # --- state ------------------------------------------------------------

    async def _read_everything(self, client: simpleobsws.WebSocketClient) -> dict[str, Any]:
        async def get(request: str) -> dict[str, Any]:
            response = await client.call(simpleobsws.Request(request), timeout=REQUEST_TIMEOUT)
            if not response.ok():
                raise NotReady
            return response.responseData

        scene_changes = self._scene_changes
        scenes = await get("GetSceneList")
        transitions = await get("GetSceneTransitionList")
        current = await get("GetCurrentSceneTransition")
        changes = {
            # The highest index is the top of the list in OBS.
            "obs.scenes": [s["sceneName"] for s in sorted(scenes["scenes"], key=lambda s: -s["sceneIndex"])],
            "obs.scene": scenes["currentProgramSceneName"],
            "obs.transitions": [
                {"name": t["transitionName"], "fixed": t["transitionFixed"]} for t in transitions["transitions"]
            ],
            "obs.transition": current["transitionName"],
            "obs.duration_ms": current["transitionDuration"],
        }
        if scene_changes != self._scene_changes:
            del changes["obs.scene"]  # an event delivered something newer while we were asking
        return changes

    async def _on_event(self, event: str, data: dict[str, Any] | None) -> None:
        if event == "CurrentProgramSceneChanged":
            self._scene_changes += 1
            self._publish({"obs.scene": data["sceneName"]})
        elif event == "CurrentSceneTransitionDurationChanged":
            self._publish({"obs.duration_ms": data["transitionDuration"]})
        elif event in REFRESH_ON:
            self._refresh_wanted.set()
