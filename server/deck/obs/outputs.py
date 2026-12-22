"""Follows OBS's stream, recording and replay buffer from its events and regular status checks."""

import logging
import time
from collections import deque
from typing import Any

log = logging.getLogger(__name__)

EVENT_STATES = {
    "OBS_WEBSOCKET_OUTPUT_STARTING": "starting",
    "OBS_WEBSOCKET_OUTPUT_STARTED": "on",
    "OBS_WEBSOCKET_OUTPUT_RESUMED": "on",
    "OBS_WEBSOCKET_OUTPUT_RECONNECTED": "on",
    "OBS_WEBSOCKET_OUTPUT_RECONNECTING": "reconnecting",
    "OBS_WEBSOCKET_OUTPUT_PAUSED": "paused",
    "OBS_WEBSOCKET_OUTPUT_STOPPING": "stopping",
    "OBS_WEBSOCKET_OUTPUT_STOPPED": "off",
}
RUNNING = ("on", "reconnecting", "paused")
DROP_WINDOW = 15  # status checks, so about 15 seconds
DROPPING_SHARE = 0.01
START_LIMIT = 30  # seconds; OBS may never say that a start failed


class Output:
    """The stream or the recording."""

    def __init__(self, name: str) -> None:
        self._name = name
        self.view: dict[str, Any] | None = None
        self._start_began = 0.0

    def move(self, state: str) -> None:
        """Changes the state, and notices when it stopped without being asked to."""
        old = self.view or {"state": state, "ms": 0, "problem": None}
        if state == old["state"]:
            problem = old["problem"]
        elif state == "off":
            problem = {"starting": "not_started", "stopping": None}.get(old["state"], "ended")
        else:
            problem = None
        starting = state == "starting" or (state != "off" and old["state"] == "off")
        if self.view is None or state != old["state"]:
            log.log(logging.WARNING if problem else logging.INFO, "%s: %s%s", self._name, state,
                    f" ({problem})" if problem else "")
        if state == "starting" and old["state"] != "starting":
            self._start_began = time.monotonic()
        self.view = old | {"state": state, "problem": problem, "ms": 0 if starting or state == "off" else old["ms"]}

    def check(self, status: dict[str, Any]) -> None:
        """Takes OBS's answer to a status request."""
        old = self.view["state"] if self.view else None
        if not status["outputActive"]:
            # OBS counts as inactive until a start has succeeded.
            waiting = old == "starting" and time.monotonic() - self._start_began < START_LIMIT
            self.move("starting" if waiting else "off")
            return
        if old != "stopping":
            self.move("reconnecting" if status.get("outputReconnecting")
                      else "paused" if status.get("outputPaused") else "on")
        self.view |= {"ms": int(status["outputDuration"])}


class Outputs:
    def __init__(self) -> None:
        self.stream = Output("Stream")
        self.record = Output("Recording")
        self.replay: dict[str, Any] | None = None
        self.news = 0  # events so far, to spot answers that are older than an event
        self._frames: deque[tuple[int, int]] = deque(maxlen=DROP_WINDOW)

    def view(self) -> dict[str, Any]:
        stream = self.stream.view
        if stream is not None:
            lost, sent = 0, 0
            if stream["state"] != "off" and self._frames:
                lost = self._frames[-1][0] - self._frames[0][0]
                sent = self._frames[-1][1] - self._frames[0][1]
            stream = stream | {
                "dropped": self._frames[-1][0] if self._frames else 0,
                "dropping": lost > 0 and lost >= sent * DROPPING_SHARE,
            }
        return {"obs.stream": stream, "obs.record": self.record.view, "obs.replay": self.replay}

    def check(self, stream: dict[str, Any], record: dict[str, Any], replay: dict[str, Any] | None) -> None:
        self.stream.check(stream)
        self.record.check(record)
        saves = self.replay["saves"] if self.replay else 0
        state = "unavailable" if replay is None else "on" if replay["outputActive"] else "off"
        self.replay = {"state": state, "saves": saves}
        if stream["outputActive"]:
            frames = (stream["outputSkippedFrames"], stream["outputTotalFrames"])
            if self._frames and frames[1] < self._frames[-1][1]:
                self._frames.clear()  # a new stream started counting from zero
            self._frames.append(frames)

    def on_event(self, event: str, data: dict[str, Any]) -> bool:
        """Returns whether the event was about an output."""
        if event == "ReplayBufferSaved":
            if self.replay:
                self.replay = self.replay | {"saves": self.replay["saves"] + 1}
        elif event in ("StreamStateChanged", "RecordStateChanged", "ReplayBufferStateChanged"):
            state = EVENT_STATES.get(data["outputState"])
            if event == "ReplayBufferStateChanged":
                if self.replay and state in ("on", "off"):
                    self.replay = self.replay | {"state": state}
            elif state:
                if event == "StreamStateChanged" and state == "starting":
                    self._frames.clear()
                (self.stream if event == "StreamStateChanged" else self.record).move(state)
        else:
            return False
        self.news += 1
        return True
