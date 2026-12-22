"""Pairs devices with a one-time code and remembers them by a revocable token."""

import hashlib
import json
import logging
import os
import secrets
import time
from collections.abc import Callable
from pathlib import Path

log = logging.getLogger(__name__)

MAX_WRONG_CODES = 5
LOCKOUT_SECONDS = 30


class PairingError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class DeviceBook:
    """Known devices. Only a hash of each token is saved, so the file cannot be used to connect."""

    def __init__(self, path: Path):
        self._path = path
        self._devices: dict[str, dict] = {}
        self._loaded = ""

    def list(self) -> dict[str, dict]:
        self._reload()
        return dict(self._devices)

    def add(self, name: str) -> str:
        self._reload()
        token = secrets.token_urlsafe(32)
        device_id = secrets.token_hex(3)
        self._devices[device_id] = {
            "name": name,
            "token_hash": self._hash(token),
            "paired": time.strftime("%Y-%m-%d %H:%M"),
        }
        self._save()
        return token

    def revoke(self, device_id: str) -> bool:
        self._reload()
        if self._devices.pop(device_id, None) is None:
            return False
        self._save()
        return True

    def name_of(self, token: object) -> str | None:
        """The paired device this token belongs to, or None."""
        if not isinstance(token, str):
            return None
        self._reload()
        wanted = self._hash(token)
        return next((d["name"] for d in self._devices.values() if secrets.compare_digest(d["token_hash"], wanted)), None)

    def is_known(self, token: object) -> bool:
        return self.name_of(token) is not None

    @staticmethod
    def _hash(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

    def _reload(self) -> None:
        """Picks up changes made by the `revoke` command while the server is running.

        Reads the file every time: Windows file times are too coarse to show every change.
        """
        try:
            text = self._path.read_text(encoding="utf-8")
        except FileNotFoundError:
            text = "{}"
        except PermissionError:
            return  # being replaced right now; the next check will see it
        if text == self._loaded:
            return
        self._loaded = text
        try:
            self._devices = json.loads(text)
        except ValueError:
            log.error("%s is damaged, so every device must pair again.", self._path.name)
            self._devices = {}

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(self._devices, indent=2)
        temporary = self._path.with_suffix(".tmp")
        temporary.write_text(text, encoding="utf-8")
        os.replace(temporary, self._path)
        self._loaded = text


class Pairing:
    """Hands out tokens for a six-digit code shown only on the PC."""

    def __init__(self, book: DeviceBook, announce: Callable[[str], None] = lambda code: None):
        self._book = book
        self._announce = announce
        self._locked_until = 0.0
        self._new_code()

    def _new_code(self) -> None:
        self.code = f"{secrets.randbelow(1_000_000):06d}"
        self._wrong = 0
        self._announce(self.code)

    def pair(self, code: str, name: str) -> str:
        if time.monotonic() < self._locked_until:
            raise PairingError("locked")
        if not secrets.compare_digest(code.encode(), self.code.encode()):
            self._wrong += 1
            if self._wrong >= MAX_WRONG_CODES:
                self._locked_until = time.monotonic() + LOCKOUT_SECONDS
                self._new_code()
            raise PairingError("wrong_code")
        token = self._book.add(name)
        log.info("Paired a new device: %s", name)
        self._new_code()
        return token
