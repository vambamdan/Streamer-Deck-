"""The producer in your ear: a voice in the host's headphones says what just happened, so nobody has to look at the iPad.

It speaks only about what OBS confirmed, never about what was tapped. Viewers don't hear it, because OBS
doesn't capture the deck. If Desktop Audio is unmuted in OBS they might, so then it stays silent.
"""

import asyncio
import json
import logging
import os
import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Protocol

from .actions import ActionError

log = logging.getLogger(__name__)

LOOK_FOR_OUTPUTS_EVERY = 10.0
REMIND_EVERY = 20.0  # still muted, while people are watching
GONE_AFTER = 4.0  # a page that reloads is back sooner
LOUDNESS = (30, 55, 80, 100)
SPEED = 2  # from -10 to 10
FAVORITE_VOICE = "Hazel"
ASYNC, PURGE, NOT_XML = 1, 2, 16


class Voice(Protocol):
    """Both may raise OSError."""

    def outputs(self) -> list[str]: ...
    def say(self, text: str, output: str, loudness: int) -> None:
        """Starts speaking and returns at once. Cuts off what it was saying."""
        ...


class FakeVoice:
    def __init__(self) -> None:
        self.names = ["Headphones", "Monitor"]
        self.said: list[str] = []

    def outputs(self) -> list[str]:
        return list(self.names)

    def say(self, text: str, output: str, loudness: int) -> None:
        if output not in self.names:
            raise OSError("that output is gone")
        self.said.append(text)


class WindowsVoice:
    """The voice that comes with Windows. Use it from one thread only."""

    def __init__(self) -> None:
        self._voice: Any = None

    def _ready(self) -> Any:
        import comtypes
        import comtypes.client

        if self._voice is None:
            comtypes.CoInitialize()
            self._voice = comtypes.client.CreateObject("SAPI.SpVoice", dynamic=True)
            self._voice.Rate = SPEED
            for voice in self._all(self._voice.GetVoices("", "")):
                if FAVORITE_VOICE in voice.GetDescription(0):
                    self._voice.Voice = voice
        return self._voice

    @staticmethod
    def _all(tokens: Any) -> list[Any]:
        return [tokens.Item(i) for i in range(tokens.Count)]

    def _tokens(self) -> dict[str, Any]:
        return {token.GetDescription(0): token for token in self._all(self._ready().GetAudioOutputs("", ""))}

    def outputs(self) -> list[str]:
        return self._checked(lambda: list(self._tokens()))

    def say(self, text: str, output: str, loudness: int) -> None:
        def speak() -> None:
            voice = self._ready()
            if voice.AudioOutput.GetDescription(0) != output:
                token = self._tokens().get(output)
                if token is None:
                    raise OSError("that output is gone")  # never another one: it could be a loudspeaker
                voice.AudioOutput = token
            voice.Volume = loudness
            voice.Speak(text, ASYNC | PURGE | NOT_XML)

        self._checked(speak)

    def _checked(self, work: Callable[[], Any]) -> Any:
        from comtypes import COMError

        try:
            return work()
        except COMError as error:
            self._voice = None  # start afresh next time
            raise OSError("the Windows voice failed") from error


def real_voice() -> Voice:
    return WindowsVoice() if sys.platform == "win32" else FakeVoice()


def seconds_for(text: str) -> float:
    """About how long it takes to say this."""
    return 0.35 + 0.06 * len(text)


class Ear:
    def __init__(self, file: Path, voice: Voice, publish: Callable[[dict[str, Any]], None]) -> None:
        self._file = file
        self._voice = voice
        self._publish = publish
        self._thread = ThreadPoolExecutor(1, thread_name_prefix="ear")
        self._last: dict[str, Any] = {"marks": 0}  # what was true before, per subject
        self._waiting: dict[str, str] = {}  # only the newest news per subject is worth saying
        self._news = asyncio.Event()
        self._outputs: list[str] = []
        self._leaks = False
        self._devices = 0
        self._on, self._output, self._loudness = False, None, LOUDNESS[-2]
        try:
            saved = json.loads(file.read_text(encoding="utf-8"))
            self._on, self._output = saved["on"] is True, saved["output"] if isinstance(saved["output"], str) else None
            self._loudness = saved["loudness"] if saved["loudness"] in LOUDNESS else self._loudness
        except (OSError, ValueError, KeyError, TypeError):
            pass  # not set up yet, or unreadable: stay silent until the user switches it on

    def view(self) -> dict[str, Any]:
        problem = None
        if self._on:
            problem = "ear_leaks" if self._leaks else "ear_gone" if self._output not in self._outputs else None
        return {"ear.on": self._on, "ear.output": self._output, "ear.outputs": self._outputs,
                "ear.loudness": self._loudness, "ear.problem": problem}

    # --- what the user sets -------------------------------------------------

    async def set_on(self, on: bool) -> None:
        if on and self._output is None:
            raise ActionError("ear_no_output")  # guessing could put the voice on a loudspeaker
        self._save(on=on)
        self._tell("ear", "With you, boss")

    async def set_output(self, output: str) -> None:
        if output not in self._outputs:
            raise ActionError("ear_gone")
        self._save(on=True, output=output)
        self._tell("ear", "With you, boss")

    async def set_loudness(self, loudness: int) -> None:
        self._save(loudness=loudness)
        self._tell("ear", "This loud")

    def _save(self, **change: Any) -> None:
        new = {"on": self._on, "output": self._output, "loudness": self._loudness} | change
        temporary = self._file.with_suffix(".tmp")
        try:
            self._file.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_text(json.dumps(new), encoding="utf-8")
            os.replace(temporary, self._file)
        except OSError:
            raise ActionError("not_saved") from None
        self._on, self._output, self._loudness = new.values()
        if not self._on:
            self._waiting.clear()
        self._publish(self.view())

    # --- what it hears about ------------------------------------------------

    def on_message(self, message: dict[str, Any]) -> None:
        """Follows the deck's own state, so it says the same as the screen shows."""
        for path, value in message["changes"].items():
            match path:
                case "obs.status":
                    self._changed("obs", value == "connected", {True: "OBS is back", False: "OBS is gone"})
                case "obs.scene":
                    if value is not None:
                        self._changed("scene", value, {value: value})
                case "channels.mic":
                    muted = value["muted"] if value and value["status"] == "ready" else None
                    self._changed("mic", muted, {True: "Muted", False: "Mic on"})
                case "view.webcam":
                    self._changed("webcam", value, {False: "Camera off", True: "Camera on"})
                case "obs.stream" if value:
                    self._changed("stream", value["state"], {
                        "on": "Stream is back" if self._last.get("stream") == "reconnecting" else "You're live", "off": "Stream stopped by itself" if value["problem"] else "Off air",
                        "reconnecting": "Stream trouble"})
                case "obs.record" if value:
                    self._changed("record", value["state"], {
                        "on": "Recording", "paused": "Recording paused", "off": "Recording failed" if value["problem"] else "Recording stopped"})
                case "obs.replay" if value:
                    self._counted("replay", value["saves"], "Replay saved")
                case "pc.marks":
                    self._counted("marks", value["count"] if value else 0, "Marked")
                case "pc.timer":
                    self._changed("timer", bool(value and value["state"] == "done"), {True: "Time's up"})

    def on_inputs(self, inputs: dict[str, dict[str, Any]]) -> None:
        self._leaks = any(name.startswith("Desktop Audio") and not value["muted"] for name, value in inputs.items())
        self._publish(self.view())

    def device(self, change: int) -> None:
        """A device came or went."""
        self._devices += change

    def failed(self) -> None:
        self._tell("failed", "Didn't work")

    def _changed(self, subject: str, now: Any, words: dict[Any, str]) -> None:
        if now is None:
            return  # unknown is not news
        before = self._last.get(subject)
        self._last[subject] = now
        if before is not None and before != now and now in words:
            self._tell(subject, words[now])

    def _counted(self, subject: str, count: int, word: str) -> None:
        before = self._last.get(subject)
        self._last[subject] = count
        if before is not None and count > before:
            self._tell(subject, word)

    def _tell(self, subject: str, words: str) -> None:
        if self._on and not self._leaks:
            self._waiting.pop(subject, None)  # so it moves to the end of the line
            self._waiting[subject] = words
            self._news.set()

    # --- speaking -----------------------------------------------------------

    async def run(self) -> None:
        await asyncio.gather(self._speak(), self._watch_outputs(), self._watch_over_the_host())

    async def _speak(self) -> None:
        loop = asyncio.get_running_loop()
        while True:
            await self._news.wait()
            if not self._waiting:
                self._news.clear()
                continue
            subject = next(iter(self._waiting))
            words = self._waiting.pop(subject)
            try:
                await loop.run_in_executor(self._thread, self._voice.say, words, self._output, self._loudness)
            except OSError:
                log.warning("The voice in your ear could not speak.")
                await self._look()
            except Exception:
                log.exception("Unexpected problem with the voice")
            # Let it finish, unless there is newer news about the same thing.
            until = loop.time() + seconds_for(words)
            while loop.time() < until and subject not in self._waiting:
                await asyncio.sleep(0.03)

    async def _watch_over_the_host(self) -> None:
        """Two things nobody notices while looking at the camera: talking while muted, and an iPad that lost the PC."""
        now = asyncio.get_running_loop().time
        muted_since, alone_since, warned = None, None, False
        while True:
            await asyncio.sleep(0.5)
            live = self._last.get("stream") in ("on", "reconnecting")
            if not (live and self._last.get("mic") is True and self._last.get("obs")):
                muted_since = None
            elif muted_since is None or now() - muted_since >= REMIND_EVERY:
                if muted_since is not None:
                    self._tell("mic", "Still muted")
                muted_since = now()
            if self._devices:
                if warned:
                    self._tell("device", "Deck is back")
                alone_since, warned = None, False
            elif alone_since is None:
                alone_since = now()
            elif live and not warned and now() - alone_since >= GONE_AFTER:
                self._tell("device", "Deck is gone")
                warned = True

    async def _watch_outputs(self) -> None:
        while True:
            await self._look()
            await asyncio.sleep(LOOK_FOR_OUTPUTS_EVERY)

    async def _look(self) -> None:
        try:
            self._outputs = await asyncio.get_running_loop().run_in_executor(self._thread, self._voice.outputs)
        except Exception as error:
            log.debug("No voice outputs: %s", type(error).__name__)
            self._outputs = []
        self._publish(self.view())

    def close(self) -> None:
        self._thread.shutdown(wait=False, cancel_futures=True)
