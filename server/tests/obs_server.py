"""A small stand-in for OBS's WebSocket server that speaks the real protocol, including login."""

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
                request = msgpack.unpackb(raw)["d"]
                if self.silent:
                    continue
                code, data = await self._answer(request["requestType"], request.get("requestData"))
                await self._send(socket, 7, {
                    "requestType": request["requestType"],
                    "requestId": request["requestId"],
                    "requestStatus": {"result": code == 100, "code": code},
                    "responseData": data,
                })
        except ConnectionClosed:
            pass
        finally:
            self.clients.discard(socket)

    async def _answer(self, kind, data):
        if not self.ready:
            return 207, None
        match kind:
            case "GetSceneList":
                last = len(self.scenes) - 1
                scenes = [{"sceneName": s, "sceneIndex": last - i} for i, s in enumerate(self.scenes)]
                return 100, {"currentProgramSceneName": self.scene, "scenes": scenes[::-1]}
            case "GetSceneTransitionList":
                return 100, {"transitions": [
                    {"transitionName": "Cut", "transitionFixed": True},
                    {"transitionName": "Fade", "transitionFixed": False},
                ]}
            case "GetCurrentSceneTransition":
                duration = None if self.transition == "Cut" else self.duration
                return 100, {"transitionName": self.transition, "transitionDuration": duration}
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
