"""A small stand-in for OBS's WebSocket server that speaks the real protocol, including login."""

import asyncio
import base64
import hashlib

import msgpack
from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

PASSWORD = "correct horse"


def _digest(text: str) -> str:
    return base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()


class ObsServer:
    def __init__(self, port: int):
        self.port = port
        self.scenes = ["Facecam", "Gameplay", "BRB"]  # top to bottom, as OBS shows them
        self.scene = "Facecam"
        self.transition = "Fade"
        self.duration = 300
        self.inputs = {"Mic/Aux": [1.0, False], "Desktop Audio": [0.5, True]}
        self.windows = []  # what app capture sources can listen to
        self.settings = {}
        self.items = {}  # by scene: what GetSceneItemList answers
        self.animations = []
        self.media = {}
        self.pages = []
        self.studio, self.preview, self.camera, self.gate = False, None, False, True
        self.monitor = "OBS_MONITORING_TYPE_NONE"
        self.added, self.created = {}, []  # filters by (source, name)
        self.silent_inputs = ["Display Capture"]  # inputs without sound
        self.stream = {"outputActive": False, "outputReconnecting": False, "outputDuration": 0,
                       "outputSkippedFrames": 0, "outputTotalFrames": 0}
        self.record = {"outputActive": False, "outputPaused": False, "outputDuration": 0}
        self.replay = False  # None: switched off in OBS's settings
        self.stream_fails = False
        self.on_batch = None
        self.ready = True
        self.silent = False
        self.clients = set()
        self._server = None

    async def start(self):
        self._server = await serve(self._handle, "127.0.0.1", self.port, subprotocols=["obswebsocket.msgpack"])

    async def stop(self):
        self._server.close()
        await self._server.wait_closed()

    async def event(self, name, **data):
        for client in list(self.clients):
            await self._send(client, 5, {"eventType": name, "eventIntent": 4, "eventData": data})

    async def change_scene(self, name):
        self.scene = name
        await self.event("CurrentProgramSceneChanged", sceneName=name)

    async def _send(self, socket, op, data):
        await socket.send(msgpack.packb({"op": op, "d": data}))

    async def _handle(self, socket):
        try:
            await self._send(socket, 0, {"rpcVersion": 1, "authentication": {"challenge": "c", "salt": "s"}})
            identify = msgpack.unpackb(await socket.recv())["d"]
            if identify.get("authentication") != _digest(_digest(PASSWORD + "s") + "c"):
                await socket.close(4009, "Authentication failed.")
                return
            await self._send(socket, 2, {"negotiatedRpcVersion": 1})
            self.clients.add(socket)
            async for raw in socket:
                message = msgpack.unpackb(raw)
                request = message["d"]
                if self.silent:
                    continue
                if message["op"] == 8:
                    if request.get("executionType") == 1:  # frame by frame
                        self.animations.append(request["requests"])
                        await asyncio.sleep(sum(r["requestData"].get("sleepFrames", 0) for r in request["requests"]) / 60)
                    results = [await self._result(r) for r in request["requests"]]
                    if self.on_batch:
                        await self.on_batch()
                    await self._send(socket, 9, {"requestId": request["requestId"], "results": results})
                    continue
                await self._send(socket, 7, await self._result(request) | {"requestId": request["requestId"]})
        except ConnectionClosed:
            pass
        finally:
            self.clients.discard(socket)

    async def _result(self, request):
        code, data = await self._answer(request["requestType"], request.get("requestData"))
        return {
            "requestType": request["requestType"],
            "requestStatus": {"result": code == 100, "code": code},
            "responseData": data,
        }

    async def mute(self, name, muted):
        self.inputs[name][1] = muted
        await self.event("InputMuteStateChanged", inputName=name, inputMuted=muted)

    async def output(self, name, state, active=None):
        """Announces a state, first changing whether the output runs if `active` is given."""
        if active is not None:
            getattr(self, name.lower())["outputActive"] = active
        await self.event(f"{name}StateChanged", outputActive=getattr(self, name.lower())["outputActive"],
                         outputState=f"OBS_WEBSOCKET_OUTPUT_{state}",
                         **({"outputPath": "D:/Videos/show.mp4" if state in ("STARTED", "STOPPED") else None} if name == "Record" else {}))

    async def _answer(self, kind, data):
        if not self.ready:
            return 207, None
        match kind:
            case "GetSceneList":
                last = len(self.scenes) - 1
                scenes = [{"sceneName": s, "sceneUuid": f"id of {s}", "sceneIndex": last - i} for i, s in enumerate(self.scenes)]
                return 100, {"currentProgramSceneName": self.scene, "scenes": scenes[::-1]}
            case "GetSceneTransitionList":
                return 100, {"transitions": [
                    {"transitionName": "Cut", "transitionKind": "cut_transition", "transitionFixed": True},
                    {"transitionName": "Fade", "transitionKind": "fade_transition", "transitionFixed": False},
                ]}
            case "GetCurrentSceneTransition":
                duration = None if self.transition == "Cut" else self.duration
                return 100, {"transitionName": self.transition, "transitionDuration": duration}
            case "GetStreamStatus":
                return 100, dict(self.stream)
            case "GetRecordStatus":
                return 100, dict(self.record)
            case "GetReplayBufferStatus":
                return (604, None) if self.replay is None else (100, {"outputActive": self.replay})
            case "StartStream" | "StartRecord":
                name = kind[5:]
                if getattr(self, name.lower())["outputActive"]:
                    return 500, None
                await self.output(name, "STARTING")
                if name == "Stream" and self.stream_fails:
                    await self.output(name, "STOPPED")
                else:
                    await self.output(name, "STARTED", active=True)
            case "StopStream" | "StopRecord":
                name = kind[4:]
                if not getattr(self, name.lower())["outputActive"]:
                    return 501, None
                await self.output(name, "STOPPING")
                await self.output(name, "STOPPED", active=False)
            case "StartReplayBuffer":
                if self.replay is None:
                    return 604, None
                self.replay = True
                await self.event("ReplayBufferStateChanged", outputActive=True, outputState="OBS_WEBSOCKET_OUTPUT_STARTED")
            case "SaveReplayBuffer":
                if not self.replay:
                    return 501, None
                await self.event("ReplayBufferSaved", savedReplayPath="C:/private/replay.mkv")
            case "GetRecordDirectory":
                return 100, {"recordDirectory": "D:/Videos"}
            case "GetSceneCollectionList":
                return 100, {"currentSceneCollectionName": "Main", "sceneCollections": ["Main"]}
            case "GetStudioModeEnabled":
                return 100, {"studioModeEnabled": self.studio}
            case "GetCurrentPreviewScene":
                return (100, {"currentPreviewSceneName": self.preview}) if self.studio else (506, None)
            case "SetStudioModeEnabled":
                self.studio, self.preview = data["studioModeEnabled"], self.scene
                await self.event("StudioModeStateChanged", studioModeEnabled=self.studio)
            case "SetCurrentPreviewScene":
                self.preview = data["sceneName"]
                await self.event("CurrentPreviewSceneChanged", sceneName=self.preview)
            case "TriggerStudioModeTransition":
                await self.change_scene(self.preview)
            case "GetVirtualCamStatus":
                return (604, None) if self.camera is None else (100, {"outputActive": self.camera})
            case "StartVirtualCam":
                self.camera = True
                await self.event("VirtualcamStateChanged", outputActive=True, outputState="OBS_WEBSOCKET_OUTPUT_STARTED")
            case "GetSourceFilterList":
                if data["sourceName"] == "Gone":
                    return 600, None
                filters = {"Gate": self.gate} | {name: on for (source, name), on in self.added.items() if source == data["sourceName"]}
                return 100, {"filters": [{"filterName": n, "filterEnabled": on, "filterIndex": i} for i, (n, on) in enumerate(filters.items())]}
            case "CreateSourceFilter":
                if data["sourceName"] == "Gone":
                    return 600, None
                self.added[data["sourceName"], data["filterName"]] = True
                self.created.append(data)
                await self.event("SourceFilterCreated", sourceName=data["sourceName"], filterName=data["filterName"])
            case "SetSourceFilterEnabled" if data["filterName"] != "Gate":
                key = data["sourceName"], data["filterName"]
                if key not in self.added:
                    return 600, None
                self.added[key] = data["filterEnabled"]
                await self.event("SourceFilterEnableStateChanged", **data)
            case "SetSourceFilterEnabled":
                self.gate = data["filterEnabled"]
                await self.event("SourceFilterEnableStateChanged", sourceName=data["sourceName"], filterName="Gate", filterEnabled=self.gate)
            case "GetStats":
                return 100, {"activeFps": 60.0, "cpuUsage": 1.5, "availableDiskSpace": 2048.0}
            case "GetVideoSettings":
                return 100, {"baseWidth": 1920, "baseHeight": 1080, "fpsNumerator": 60, "fpsDenominator": 1}
            case "GetSceneItemList":
                return 100, {"sceneItems": self.items.get(data["sceneName"], [])}
            case "GetMediaInputStatus":
                return 100, {"mediaState": f"OBS_MEDIA_STATE_{self.media.get(data['inputName'], 'NONE')}"}
            case "TriggerMediaInputAction":
                self.media[data["inputName"]] = "PLAYING" if data["mediaAction"].endswith("RESTART") else "STOPPED"
            case "CallVendorRequest":
                self.pages.append(data["requestData"])
            case "GetInputAudioMonitorType":
                return 100, {"monitorType": self.monitor}
            case "SetInputAudioMonitorType":
                self.monitor = data["monitorType"]
            case "GetInputSettings":
                return 100, {"inputSettings": dict(self.settings.get(data["inputName"], {}))}
            case "GetInputPropertiesListPropertyItems":
                return 100, {"propertyItems": [{"itemName": w, "itemValue": w, "itemEnabled": True} for w in self.windows]}
            case "SetInputSettings":
                self.settings.setdefault(data["inputName"], {}).update(data["inputSettings"])
                if "local_file" in data["inputSettings"]:
                    self.media[data["inputName"]] = "PLAYING" if data["inputSettings"]["local_file"] else "NONE"
            case "GetInputList":
                return 100, {"inputs": [{"inputName": n} for n in [*self.inputs, *self.silent_inputs]]}
            case "GetInputVolume" | "GetInputMute" | "SetInputVolume" | "SetInputMute" if data["inputName"] not in self.inputs:
                return 604, None
            case "GetInputVolume":
                return 100, {"inputVolumeMul": self.inputs[data["inputName"]][0]}
            case "GetInputMute":
                return 100, {"inputMuted": self.inputs[data["inputName"]][1]}
            case "SetInputVolume":
                self.inputs[data["inputName"]][0] = data["inputVolumeMul"]
                await self.event("InputVolumeChanged", inputName=data["inputName"], inputVolumeMul=data["inputVolumeMul"])
            case "SetInputMute":
                await self.mute(data["inputName"], data["inputMuted"])
            case "SetCurrentProgramScene":
                if data["sceneName"] not in self.scenes:
                    return 600, None
                await self.change_scene(data["sceneName"])
            case "SetCurrentSceneTransition":
                self.transition = data["transitionName"]
                await self.event("CurrentSceneTransitionChanged", transitionName=self.transition)
            case "SetCurrentSceneTransitionDuration":
                self.duration = data["transitionDuration"]
                await self.event("CurrentSceneTransitionDurationChanged", transitionDuration=self.duration)
        return 100, None
