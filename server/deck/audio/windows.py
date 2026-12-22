"""Real Windows volume control. Every Windows audio call happens on one dedicated thread."""

import asyncio
import logging
import queue
import threading
import time
from collections.abc import Callable

import comtypes
import psutil
from pycaw.api.audioclient import ISimpleAudioVolume
from pycaw.api.audiopolicy import IAudioSessionControl2, IAudioSessionManager2
from pycaw.api.endpointvolume import IAudioEndpointVolume
from pycaw.constants import EDataFlow, ERole
from pycaw.utils import AudioUtilities

from ..actions import ActionError
from .base import AudioSnapshot, Level, OnAudio

log = logging.getLogger(__name__)

SCAN_SECONDS = 1.0
RESTART_SECONDS = 2.0
TIMEOUT_SECONDS = 3.0
DEVICE_ACTIVE = 1
SESSION_EXPIRED = 2
STEAM_GAMES = "\\steamapps\\common\\"
NOT_GAMES = {"obs64.exe", "wallpaper32.exe", "wallpaper64.exe"}  # also installed through Steam


def is_steam_game(path: str) -> bool:
    path = path.casefold()
    return STEAM_GAMES in path and path.rpartition("\\")[2] not in NOT_GAMES


class WindowsAudio:
    def __init__(self) -> None:
        self._jobs: queue.Queue[tuple[Callable[[], None], asyncio.Future] | None] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._on_change: OnAudio = lambda snapshot: None

    async def start(self, on_change: OnAudio) -> None:
        self._loop = asyncio.get_running_loop()
        self._on_change = on_change
        self._thread = threading.Thread(target=self._run, name="windows-audio", daemon=True)
        self._thread.start()

    async def stop(self) -> None:
        if self._thread:
            self._jobs.put(None)
            await asyncio.to_thread(self._thread.join, 2)

    async def set_volume(self, process: str | None, volume: float) -> None:
        if process is None:
            await self._do(lambda: self._master().SetMasterVolumeLevelScalar(volume, None))
        else:
            await self._do(lambda: self._each_session(process, lambda s: s.SetMasterVolume(volume, None)))

    async def set_muted(self, process: str | None, muted: bool) -> None:
        if process is None:
            await self._do(lambda: self._master().SetMute(muted, None))
        else:
            await self._do(lambda: self._each_session(process, lambda s: s.SetMute(muted, None)))

    async def _do(self, job: Callable[[], None]) -> None:
        done = asyncio.get_running_loop().create_future()
        self._jobs.put((job, done))
        try:
            async with asyncio.timeout(TIMEOUT_SECONDS):
                await done
        except TimeoutError:
            raise ActionError("audio_timeout") from None

    # --- everything below runs on the audio thread --------------------------

    def _run(self) -> None:
        while not self._work():
            time.sleep(RESTART_SECONDS)

    def _work(self) -> bool:
        """Returns True when asked to stop, and False when it broke down and should start over."""
        self._last: AudioSnapshot | None = None
        comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        try:
            self._devices = AudioUtilities.GetDeviceEnumerator()
            self._names: dict[int, str] = {}
            self._games: dict[str, bool] = {}  # by program, remembered for as long as it has sound
            self._sessions: dict[str, list] = {}
            self._scan()
            next_scan = time.monotonic() + SCAN_SECONDS
            while True:
                try:
                    item = self._jobs.get(timeout=max(0.0, next_scan - time.monotonic()))
                except queue.Empty:
                    self._scan()
                    next_scan = time.monotonic() + SCAN_SECONDS
                    continue
                if item is None:
                    return True
                self._run_job(*item)
        except Exception:
            log.exception("Windows volume control stopped working. Starting it again.")
            self._report(AudioSnapshot())
            return False
        finally:
            self._sessions = {}
            self._devices = None
            comtypes.CoUninitialize()

    def _run_job(self, job: Callable[[], None], done: asyncio.Future) -> None:
        if done.cancelled():
            return  # the device was already told this tap failed, so it must not happen later
        error: Exception | None = None
        try:
            try:
                job()
            except (OSError, comtypes.COMError):
                self._scan()  # the app or device went away, or was replaced; look again once
                job()
            self._report(self._read())
        except ActionError as known:
            error = known
        except (OSError, comtypes.COMError):
            error = ActionError("app_not_running")
        except Exception:
            log.exception("Unexpected problem changing a volume")
            error = ActionError("internal")

        def finish() -> None:
            if not done.done():
                done.set_exception(error) if error else done.set_result(None)

        self._loop.call_soon_threadsafe(finish)

    def _master(self):
        device = self._devices.GetDefaultAudioEndpoint(EDataFlow.eRender.value, ERole.eMultimedia.value)
        return device.Activate(IAudioEndpointVolume._iid_, comtypes.CLSCTX_ALL, None).QueryInterface(IAudioEndpointVolume)

    def _each_session(self, process: str, change: Callable) -> None:
        sessions = self._sessions.get(process.casefold())
        if not sessions:
            raise ActionError("app_not_running")
        for _, volume in sessions:
            change(volume)

    def _scan(self) -> None:
        """Finds every app's sound sessions on every output, not only the default one."""
        sessions: dict[str, list] = {}
        names: dict[int, str] = {}
        try:
            outputs = self._devices.EnumAudioEndpoints(EDataFlow.eRender.value, DEVICE_ACTIVE)
            for index in range(outputs.GetCount()):
                try:
                    self._scan_output(outputs.Item(index), sessions, names)
                except (OSError, comtypes.COMError):
                    continue  # unplugged while we were looking
        except (OSError, comtypes.COMError):
            pass  # Windows audio is restarting; the next scan tries again
        except Exception:
            log.exception("Unexpected problem looking for apps")  # keep the thread alive for the rest of the show
        self._sessions, self._names = sessions, names
        self._games = {key: self._games[key] for key in sessions if key in self._games}
        self._report(self._read())

    def _scan_output(self, output, sessions: dict[str, list], names: dict[int, str]) -> None:
        manager = output.Activate(IAudioSessionManager2._iid_, comtypes.CLSCTX_ALL, None)
        found = manager.QueryInterface(IAudioSessionManager2).GetSessionEnumerator()
        for index in range(found.GetCount()):
            control = found.GetSession(index).QueryInterface(IAudioSessionControl2)
            pid = control.GetProcessId()
            if pid == 0 or control.GetState() == SESSION_EXPIRED:
                continue  # 0 is Windows' own system sounds
            try:
                name = names[pid] = self._names.get(pid) or psutil.Process(pid).name()
            except psutil.Error:
                continue
            if name.casefold() not in self._games:
                try:
                    self._games[name.casefold()] = is_steam_game(psutil.Process(pid).exe())
                except (psutil.Error, OSError):
                    pass  # not readable right now; the next scan tries again
            sessions.setdefault(name.casefold(), []).append((name, control.QueryInterface(ISimpleAudioVolume)))

    def _read(self) -> AudioSnapshot:
        try:
            endpoint = self._master()
            master = Level(round(endpoint.GetMasterVolumeLevelScalar(), 3), bool(endpoint.GetMute()))
        except (OSError, comtypes.COMError):
            master = None
        apps = {}
        for sessions in self._sessions.values():
            try:
                levels = [(volume.GetMasterVolume(), bool(volume.GetMute())) for _, volume in sessions]
            except (OSError, comtypes.COMError):
                continue
            # Only call an app muted when every one of its sessions is.
            apps[sessions[0][0]] = Level(round(max(v for v, _ in levels), 3), all(m for _, m in levels))
        return AudioSnapshot(master, apps, frozenset(name for name in apps if self._games.get(name.casefold())))

    def _report(self, snapshot: AudioSnapshot) -> None:
        if snapshot != self._last:
            self._last = snapshot
            self._loop.call_soon_threadsafe(self._on_change, snapshot)
