"""Keeps the server on the home network, and finds the PC's address."""

import ipaddress
import socket
from urllib.parse import urlsplit

from starlette.responses import PlainTextResponse


def is_local_ip(text: str) -> bool:
    try:
        ip = ipaddress.ip_address(text)
    except ValueError:
        return False
    return ip.is_private or ip.is_loopback


def lan_ip() -> str:
    """The address other devices use to reach this PC. Sends no network traffic."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))
            return probe.getsockname()[0]
        except OSError:
            return "127.0.0.1"


class LocalOnly:
    """Rejects outside addresses, and web pages on other sites that try to reach the deck."""

    def __init__(self, app):
        self.app = app
        name = socket.gethostname().lower()
        self.names = {"localhost", name, f"{name}.local"}

    def _allowed(self, scope) -> bool:
        headers = {key.decode("latin-1"): value.decode("latin-1") for key, value in scope["headers"]}
        host = headers.get("host", "")
        try:
            hostname = urlsplit(f"//{host}").hostname or ""
        except ValueError:
            return False
        if not is_local_ip((scope.get("client") or ("",))[0]):
            return False
        if hostname not in self.names and not is_local_ip(hostname):
            return False
        origin = headers.get("origin")
        return origin is None or urlsplit(origin).netloc.lower() == host.lower()

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket") and not self._allowed(scope):
            if scope["type"] == "websocket":
                await receive()
                await send({"type": "websocket.close", "code": 1008})
            else:
                await PlainTextResponse("Local network only", status_code=403)(scope, receive, send)
            return
        await self.app(scope, receive, send)
