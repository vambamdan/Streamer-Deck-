"""The PC itself: media keys, the shortcuts from config.yaml, and how hard it is working.

A device can only name a shortcut by its id. What it opens or types is written in config.yaml on the PC.
"""

import asyncio
import ctypes
import logging
import os
import sys
from collections.abc import Callable
from ctypes import wintypes
from typing import Any, Protocol

from .actions import ActionError
from .config import ShortcutConfig
from .obs.base import ObsAdapter

log = logging.getLogger(__name__)

STATS_EVERY = 2.0
MEDIA = {"play": 0xB3, "next": 0xB0, "previous": 0xB1, "stop": 0xB2}
MODIFIERS = {"ctrl": 0x11, "alt": 0x12, "shift": 0x10, "win": 0x5B}
NAMED = {
    "enter": 0x0D, "tab": 0x09, "space": 0x20, "esc": 0x1B, "backspace": 0x08, "delete": 0x2E, "insert": 0x2D,
    "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "printscreen": 0x2C, "pause": 0x13,
} | {f"f{n}": 0x6F + n for n in range(1, 25)} | {c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"} | {
    f"num{n}": 0x60 + n for n in range(10)}


def key_codes(combination: str) -> list[int]:
    """"ctrl+shift+m" as Windows key codes. Raises ValueError for a key it doesn't know."""
    *modifiers, last = [part.strip().lower() for part in combination.split("+")]
    if any(m not in MODIFIERS for m in modifiers) or last not in NAMED:
        raise ValueError(f"'{combination}' is not a key combination such as ctrl+shift+m")
    return [*(MODIFIERS[m] for m in modifiers), NAMED[last]]


class Desktop(Protocol):
    def press(self, codes: list[int]) -> None: ...
    def type(self, text: str) -> None: ...
    def open(self, target: str) -> None: ...
    def load(self) -> dict[str, float]:
        """{"cpu": percent since the last call, "ram": percent in use}"""
        ...


class FakeDesktop:
    def __init__(self) -> None:
        self.done: list[tuple[str, Any]] = []

    def press(self, codes: list[int]) -> None:
        self.done.append(("press", codes))

    def type(self, text: str) -> None:
        self.done.append(("type", text))

    def open(self, target: str) -> None:
        self.done.append(("open", target))

    def load(self) -> dict[str, float]:
        return {"cpu": 23.0, "ram": 41.0}


class _KeyInput(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _MouseInput(ctypes.Structure):  # the largest member, so INPUT gets its true size
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _InputUnion(ctypes.Union):
    _fields_ = [("ki", _KeyInput), ("mi", _MouseInput)]


class _Input(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _InputUnion)]


class _MemoryStatus(ctypes.Structure):
    _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD)] + [
        (name, ctypes.c_uint64) for name in ("total", "free", "total_page", "free_page", "total_virtual", "free_virtual", "extended")]


KEY_UP, UNICODE, EXTENDED = 2, 4, 1
EXTENDED_KEYS = {*range(0x21, 0x2F), 0x5B, *MEDIA.values()}


class WindowsDesktop:
    def __init__(self) -> None:
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._times: tuple[int, int] | None = None

    def _send(self, keys: list[tuple[int, int, int]]) -> None:
        inputs = (_Input * len(keys))(*(_Input(1, _InputUnion(ki=_KeyInput(vk, scan, flags, 0, 0))) for vk, scan, flags in keys))
        if self._user32.SendInput(len(keys), inputs, ctypes.sizeof(_Input)) != len(keys):
            raise OSError("Windows did not accept the keys")

    def press(self, codes: list[int]) -> None:
        extra = lambda vk: EXTENDED if vk in EXTENDED_KEYS else 0
        scan = lambda vk: self._user32.MapVirtualKeyW(vk, 0)
        self._send([(vk, scan(vk), extra(vk)) for vk in codes] + [(vk, scan(vk), extra(vk) | KEY_UP) for vk in reversed(codes)])

    def type(self, text: str) -> None:
        units = memoryview(text.encode("utf-16-le")).cast("H")
        self._send([(0, unit, UNICODE | up) for unit in units for up in (0, KEY_UP)])

    def open(self, target: str) -> None:
        os.startfile(target)

    def load(self) -> dict[str, float]:
        idle, kernel, user = (ctypes.c_uint64() for _ in range(3))
        self._kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user))
        now = (idle.value, kernel.value + user.value)  # Windows counts idle time as kernel time
        before, self._times = self._times or now, now
        total = now[1] - before[1]
        memory = _MemoryStatus(dwLength=ctypes.sizeof(_MemoryStatus))
        self._kernel32.GlobalMemoryStatusEx(ctypes.byref(memory))
        return {"cpu": 100 * (1 - (now[0] - before[0]) / total) if total else 0.0, "ram": float(memory.dwMemoryLoad)}


def real_desktop() -> Desktop:
    return WindowsDesktop() if sys.platform == "win32" else FakeDesktop()


class Pc:
    def __init__(self, shortcuts: list[ShortcutConfig], desktop: Desktop, obs: ObsAdapter,
                 publish: Callable[[dict[str, Any]], None]):
        self._shortcuts = {shortcut.id: shortcut for shortcut in shortcuts}
        self._desktop = desktop
        self._obs = obs
        self._publish = publish

    def list(self) -> list[dict[str, str]]:
        return [{"id": s.id, "name": s.name} for s in self._shortcuts.values()]

    async def media(self, key: str) -> None:
        await self._run(self._desktop.press, [MEDIA[key]])

    async def shortcut(self, id: str) -> None:
        shortcut = self._shortcuts.get(id)
        if shortcut is None:
            raise ActionError("shortcut_gone")
        if shortcut.open:
            await self._run(self._desktop.open, shortcut.open)
        elif shortcut.keys:
            await self._run(self._desktop.press, key_codes(shortcut.keys))
        else:
            await self._run(self._desktop.type, shortcut.text)

    @staticmethod
    async def _run(work: Callable, argument: Any) -> None:
        try:
            await asyncio.to_thread(work, argument)
        except OSError as error:
            log.warning("Windows refused a shortcut: %s", type(error).__name__)
            raise ActionError("windows_refused") from None

    async def run(self) -> None:
        while True:
            try:
                stats = {key: round(value) for key, value in self._desktop.load().items()} | {"fps": None, "obs_cpu": None, "disk_gb": None}
                try:
                    obs = await self._obs.stats()
                    stats |= {"fps": round(obs["fps"]), "obs_cpu": round(obs["cpu"], 1), "disk_gb": round(obs["disk_gb"])}
                except ActionError:
                    pass
                self._publish({"pc.stats": stats})
            except Exception:
                log.exception("Unexpected problem while measuring the PC")
            await asyncio.sleep(STATS_EVERY)
