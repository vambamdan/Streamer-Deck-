"""Talks to the real OBS through its WebSocket server, and reconnects when OBS restarts."""

import asyncio
import logging
from pathlib import Path
from typing import Any

import simpleobsws
from websockets.exceptions import WebSocketException

from ..actions import ActionError
from .base import MONITOR_OFF, NO_OUTPUTS, Publish, Step
from .outputs import Outputs

log = logging.getLogger(__name__)
# Its debug messages include the login exchange.
logging.getLogger("simpleobsws").setLevel(logging.WARNING)

# General, Config, Scenes, Inputs, Transitions, Filters, Outputs, SceneItems, Ui
EVENTS = 1 | 2 | 4 | 8 | 16 | 32 | 64 | 128 | 1024
AUTH_FAILED_CLOSE_CODE = 4009
RETRY_DELAYS = (1, 2, 3, 5)
LOGIN_TIMEOUT = 5
REQUEST_TIMEOUT = 3
ANIMATION_TIMEOUT = 12
CHECK_OUTPUTS_EVERY = 1.0
ALREADY_RUNNING, NOT_RUNNING = 500, 501
ALREADY_PAUSED, NOT_PAUSED = 502, 503
PLAYING_STATES = {f"OBS_MEDIA_STATE_{state}" for state in ("PLAYING", "OPENING", "BUFFERING")}
MATCH_BY_PROGRAM = 2  # OBS then finds the program again after a restart, whatever its window title

REFRESH_ON = {
    "SceneListChanged",
    "SceneNameChanged",
    "CurrentSceneCollectionChanging",
    "CurrentSceneCollectionChanged",
    "CurrentSceneTransitionChanged",
    "CurrentProfileChanged",
    "InputCreated",
    "InputRemoved",
    "InputNameChanged",
}

# The sources on screen, or their filters, may look different after these.
LAYOUT_EVENTS = {
    "SceneItemCreated", "SceneItemRemoved", "SceneItemListReindexed", "SceneItemEnableStateChanged",
    "SourceFilterCreated", "SourceFilterRemoved", "SourceFilterListReindexed", "SourceFilterNameChanged",
    "SourceFilterEnableStateChanged",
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
        self._layout = 0
        self._record_file: Path | None = None
        self._inputs: dict[str, dict[str, Any]] = {}
        self._input_news: dict[str, dict[str, Any]] = {}  # events since the last full read began
        self._outputs = Outputs()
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

    async def set_input_volume(self, name: str, mul: float) -> None:
        await self._command("SetInputVolume", {"inputName": name, "inputVolumeMul": mul})

    async def set_input_muted(self, name: str, muted: bool) -> None:
        await self._command("SetInputMute", {"inputName": name, "inputMuted": muted})

    async def set_input_program(self, name: str, program: str) -> None:
        # OBS writes a window as "title:class:program".
        ending = f":{program}".casefold()
        current = (await self._command("GetInputSettings", {"inputName": name}))["inputSettings"]
        if current.get("window", "").casefold().endswith(ending) and current.get("priority") == MATCH_BY_PROGRAM:
            return
        listed = await self._command("GetInputPropertiesListPropertyItems", {"inputName": name, "propertyName": "window"})
        window = next((w for item in listed["propertyItems"] if (w := str(item["itemValue"])).casefold().endswith(ending)), None)
        if window is None:
            raise ActionError("app_not_running")  # it has no window yet
        await self._command("SetInputSettings", {
            "inputName": name, "inputSettings": {"window": window, "priority": MATCH_BY_PROGRAM}})

    async def is_media_playing(self, name: str) -> bool:
        return (await self._command("GetMediaInputStatus", {"inputName": name}))["mediaState"] in PLAYING_STATES

    async def is_monitored(self, name: str) -> bool:
        return (await self._command("GetInputAudioMonitorType", {"inputName": name}))["monitorType"] != MONITOR_OFF

    async def canvas(self) -> tuple[int, int, float]:
        video = await self._command("GetVideoSettings")
        return video["baseWidth"], video["baseHeight"], video["fpsNumerator"] / video["fpsDenominator"]

    async def scene_items(self, scene: str) -> dict[str, dict[str, Any]]:
        items = (await self._command("GetSceneItemList", {"sceneName": scene}))["sceneItems"]
        found: dict[str, dict[str, Any]] = {}
        for item in reversed(items):  # OBS starts at the bottom
            source = name = item["sourceName"]
            copy = 2
            while name in found:
                name, copy = f"{source} ({copy})", copy + 1
            found[name] = {
                "source": source, "id": item["sceneItemId"], "visible": item["sceneItemEnabled"],
                "width": item["sceneItemTransform"]["sourceWidth"], "height": item["sceneItemTransform"]["sourceHeight"],
                "transform": item["sceneItemTransform"],
            }
        return found

    async def set_item_visible(self, scene: str, item: int, visible: bool) -> None:
        step = Step.show(scene, item, visible)
        await self._command(step.request, step.data)

    async def filters(self, source: str) -> list[dict[str, Any]]:
        found = (await self._command("GetSourceFilterList", {"sourceName": source}))["filters"]
        return [{"name": f["filterName"], "on": f["filterEnabled"]} for f in found]

    async def set_filter(self, source: str, name: str, on: bool) -> None:
        await self._command("SetSourceFilterEnabled", {"sourceName": source, "filterName": name, "filterEnabled": on})

    async def add_filter(self, source: str, name: str, kind: str, settings: dict[str, Any]) -> None:
        await self._command("CreateSourceFilter", {
            "sourceName": source, "filterName": name, "filterKind": kind, "filterSettings": settings})

    async def set_studio(self, on: bool) -> None:
        await self._command("SetStudioModeEnabled", {"studioModeEnabled": on})

    async def set_preview(self, scene: str) -> None:
        await self._command("SetCurrentPreviewScene", {"sceneName": scene})

    async def take(self) -> None:
        await self._command("TriggerStudioModeTransition")

    async def screenshot(self, source: str, file: Path) -> None:
        await self._command("SaveSourceScreenshot", {
            "sourceName": source, "imageFormat": "png", "imageFilePath": str(file)})

    async def pause_recording(self, on: bool) -> None:
        await self._command("PauseRecord" if on else "ResumeRecord", fine=ALREADY_PAUSED if on else NOT_PAUSED)

    async def add_chapter(self, name: str) -> None:
        await self._command("CreateRecordChapter", {"chapterName": name})

    async def recording_place(self) -> tuple[Path, str | None]:
        if self._record_file:
            return self._record_file.parent, self._record_file.name
        return Path((await self._command("GetRecordDirectory"))["recordDirectory"]), None

    async def set_virtual_camera(self, on: bool) -> None:
        await self._command("StartVirtualCam" if on else "StopVirtualCam", fine=ALREADY_RUNNING if on else NOT_RUNNING)

    async def stats(self) -> dict[str, float]:
        found = await self._command("GetStats")
        return {"fps": found["activeFps"], "cpu": found["cpuUsage"], "disk_gb": found["availableDiskSpace"] / 1024}

    async def run_frames(self, steps: list[Step]) -> None:
        await self._batch(steps, simpleobsws.RequestBatchExecutionType.SerialFrame, ANIMATION_TIMEOUT)

    async def run_steps(self, steps: list[Step]) -> None:
        await self._batch(steps, simpleobsws.RequestBatchExecutionType.SerialRealtime, REQUEST_TIMEOUT)

    async def send_to_pages(self, event: str, data: dict[str, Any]) -> None:
        await self._command("CallVendorRequest", {"vendorName": "obs-browser", "requestType": "emit_event",
                                                  "requestData": {"event_name": event, "event_data": data}})

    async def _batch(self, steps: list[Step], how: simpleobsws.RequestBatchExecutionType, timeout: float) -> None:
        if self._client is None:
            raise ActionError("obs_offline")
        try:
            answers = await self._client.call_batch(
                [simpleobsws.Request(step.request, step.data) for step in steps], timeout=timeout,
                execution_type=how)
        except simpleobsws.MessageTimeout:
            raise ActionError("obs_timeout") from None
        except (simpleobsws.NotIdentifiedError, WebSocketException, OSError):
            raise ActionError("obs_offline") from None
        if not all(answer.ok() for answer in answers):
            raise ActionError("obs_refused")

    async def set_streaming(self, on: bool) -> None:
        await self._command("StartStream" if on else "StopStream", fine=ALREADY_RUNNING if on else NOT_RUNNING)

    async def set_recording(self, on: bool) -> None:
        await self._command("StartRecord" if on else "StopRecord", fine=ALREADY_RUNNING if on else NOT_RUNNING)

    async def start_replay(self) -> None:
        await self._command("StartReplayBuffer", fine=ALREADY_RUNNING)

    async def save_replay(self) -> None:
        await self._command("SaveReplayBuffer")

    async def _command(self, request: str, data: dict[str, Any] | None = None, fine: int | None = None) -> dict[str, Any]:
        """`fine` is a refusal that means OBS is already in the wanted state."""
        if self._client is None:
            raise ActionError("obs_offline")
        try:
            response = await self._client.call(simpleobsws.Request(request, data), timeout=REQUEST_TIMEOUT)
        except simpleobsws.MessageTimeout:
            raise ActionError("obs_timeout") from None
        except (simpleobsws.NotIdentifiedError, WebSocketException, OSError):
            raise ActionError("obs_offline") from None
        if not response.ok() and response.requestStatus.code != fine:
            log.warning("OBS refused %s: %s", request, response.requestStatus.comment)
            raise ActionError("obs_refused")
        return response.responseData or {}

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
            self._inputs = {}  # never show an old mute state after a reconnect
            self._outputs = Outputs()
            self._record_file = None  # another recording may be running by the time OBS is back
            await client.disconnect()

    async def _keep_fresh(self, client: simpleobsws.WebSocketClient) -> None:
        clock = asyncio.get_running_loop().time
        next_check = 0.0
        stalled = False
        while client.ws_open:
            try:
                async with asyncio.timeout(0.25):
                    await self._refresh_wanted.wait()
            except TimeoutError:
                if self._client and clock() >= next_check:
                    next_check = clock() + CHECK_OUTPUTS_EVERY
                    try:
                        checked = await self._check_outputs(client)
                    except simpleobsws.MessageTimeout:
                        # OBS is stuck for a moment. Keep the connection, so the mic button works as soon as it recovers.
                        stalled = True
                        self._outputs = Outputs()
                        self._publish(NO_OUTPUTS)
                        continue
                    if checked:
                        self._publish(self._outputs.view())
                        if stalled:
                            stalled = False
                            self._refresh_wanted.set()
                continue
            self._refresh_wanted.clear()
            try:
                await self._check_outputs(client)
                # Must come last: an event during a later await would be overwritten by these older answers.
                changes = await self._read_everything(client)
            except NotReady:
                # OBS is loading or switching collections: better no mic state than an old one.
                self._inputs = {}
                self._publish({"obs.inputs": {}})
                await asyncio.sleep(0.5)
                self._refresh_wanted.set()
                continue
            self._client = client
            self._publish(changes | self._outputs.view() | {"obs.status": "connected"})
            self._set_status("connected")

    def _set_status(self, status: str) -> None:
        if status != self._status:
            log.info({
                "connected": "Connected to OBS.",
                "offline": "OBS is not reachable. Waiting for it to open.",
                "auth_failed": "OBS rejected the password. Check OBS_WEBSOCKET_PASSWORD in .env, then restart the deck.",
            }[status])
            self._status = status
        self._publish({"obs.status": status} | ({} if status == "connected" else NO_OUTPUTS))

    # --- state ------------------------------------------------------------

    async def _read_everything(self, client: simpleobsws.WebSocketClient) -> dict[str, Any]:
        async def get(request: str) -> dict[str, Any]:
            response = await client.call(simpleobsws.Request(request), timeout=REQUEST_TIMEOUT)
            if not response.ok():
                raise NotReady
            return response.responseData

        scene_changes = self._scene_changes
        self._input_news = {}
        scenes = await get("GetSceneList")
        transitions = await get("GetSceneTransitionList")
        current = await get("GetCurrentSceneTransition")
        changes = {
            # The highest index is the top of the list in OBS.
            "obs.scenes": [s["sceneName"] for s in sorted(scenes["scenes"], key=lambda s: -s["sceneIndex"])],
            "obs.scene": scenes["currentProgramSceneName"],
            "obs.scene_ids": {s["sceneName"]: s["sceneUuid"] for s in scenes["scenes"]},
            "obs.collection": (await get("GetSceneCollectionList"))["currentSceneCollectionName"],
            "obs.transitions": [
                {"name": t["transitionName"], "fixed": t["transitionFixed"],
                 "cut": t["transitionKind"] == "cut_transition"} for t in transitions["transitions"]
            ],
            "obs.transition": current["transitionName"],
            "obs.duration_ms": current["transitionDuration"],
        }
        changes["obs.studio"] = (await get("GetStudioModeEnabled"))["studioModeEnabled"]
        changes["obs.preview"] = (await get("GetCurrentPreviewScene"))["currentPreviewSceneName"] if changes["obs.studio"] else None
        # OBS refuses this one when no virtual camera is installed.
        camera = await client.call(simpleobsws.Request("GetVirtualCamStatus"), timeout=REQUEST_TIMEOUT)
        changes["obs.camera"] = camera.responseData["outputActive"] if camera.ok() else None
        self._layout += 1
        changes["obs.layout"] = self._layout
        inputs = await self._read_inputs(client, [i["inputName"] for i in (await get("GetInputList"))["inputs"]])
        # Anything an event told us while we were asking is newer than the answers.
        self._inputs = {name: values | self._input_news.get(name, {}) for name, values in inputs.items()}
        changes["obs.inputs"] = self._inputs
        if scene_changes != self._scene_changes:
            del changes["obs.scene"]  # an event delivered something newer while we were asking
        return changes

    async def _read_inputs(self, client: simpleobsws.WebSocketClient, names: list[str]) -> dict[str, dict[str, Any]]:
        if not names:
            return {}
        requests = [
            simpleobsws.Request(kind, {"inputName": name}) for name in names for kind in ("GetInputVolume", "GetInputMute")
        ]
        answers = await client.call_batch(requests, timeout=REQUEST_TIMEOUT)
        inputs = {}
        for name, volume, mute in zip(names, answers[::2], answers[1::2]):
            if volume.ok() and mute.ok():  # OBS refuses these for inputs without sound
                inputs[name] = {"mul": volume.responseData["inputVolumeMul"], "muted": mute.responseData["inputMuted"]}
        return inputs

    async def _check_outputs(self, client: simpleobsws.WebSocketClient) -> bool:
        """Asks how the stream, recording and replay buffer are doing. False if the answers were unusable."""
        for _ in range(3):
            news = self._outputs.news
            stream, record, replay = await client.call_batch(
                [simpleobsws.Request(name) for name in ("GetStreamStatus", "GetRecordStatus", "GetReplayBufferStatus")],
                timeout=REQUEST_TIMEOUT,
            )
            if not (stream.ok() and record.ok()):
                return False
            if news == self._outputs.news:  # else an event is newer than these answers, so ask again
                # OBS refuses the replay question when the replay buffer is switched off in its settings.
                self._outputs.check(stream.responseData, record.responseData, replay.responseData if replay.ok() else None)
                return True
        return False

    def _input_changed(self, name: str, **change) -> None:
        self._input_news[name] = self._input_news.get(name, {}) | change
        if name in self._inputs:
            self._inputs = self._inputs | {name: self._inputs[name] | change}
            self._publish({"obs.inputs": self._inputs})

    async def _on_event(self, event: str, data: dict[str, Any] | None) -> None:
        if event == "CurrentProgramSceneChanged":
            self._scene_changes += 1
            self._publish({"obs.scene": data["sceneName"]})
        elif event == "CurrentSceneTransitionDurationChanged":
            self._publish({"obs.duration_ms": data["transitionDuration"]})
        elif event == "InputVolumeChanged":
            self._input_changed(data["inputName"], mul=data["inputVolumeMul"])
        elif event == "InputMuteStateChanged":
            self._input_changed(data["inputName"], muted=data["inputMuted"])
        elif event == "CurrentPreviewSceneChanged":
            self._publish({"obs.preview": data["sceneName"]})
        elif event == "StudioModeStateChanged":
            self._publish({"obs.studio": data["studioModeEnabled"]} | ({} if data["studioModeEnabled"] else {"obs.preview": None}))
            self._refresh_wanted.set()  # it does not say which scene is in the preview
        elif event == "VirtualcamStateChanged":
            self._publish({"obs.camera": data["outputActive"]})
        elif event in LAYOUT_EVENTS:
            self._layout += 1
            self._publish({"obs.layout": self._layout})
        elif self._outputs.on_event(event, data or {}):
            if event == "RecordStateChanged" and data["outputState"].endswith(("_STARTED", "_STARTING")):
                self._record_file = Path(data["outputPath"]) if data.get("outputPath") else None
            if self._client:
                self._publish(self._outputs.view())
        elif event in REFRESH_ON:
            self._refresh_wanted.set()
