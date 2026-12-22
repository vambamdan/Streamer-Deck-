"""Writes what happened to a file, so a problem during a show can be looked up afterwards."""

import logging
import os
import queue
from logging.handlers import QueueHandler, QueueListener, RotatingFileHandler
from pathlib import Path

MAX_BYTES = 1_000_000
OLD_FILES = 5
SCREEN_EXIT_WAIT = 1.0

# For things that belong on the PC's screen but never in the file, such as pairing codes.
SCREEN_ONLY = {"screen_only": True}


class LogFile(RotatingFileHandler):
    """Keeps writing to the same file when another program has it open and Windows won't let it be renamed."""

    def doRollover(self) -> None:
        if self.stream:
            self.stream.close()
            self.stream = None
        trial = f"{self.baseFilename}.moving"
        try:
            os.replace(self.baseFilename, trial)
            os.replace(trial, self.baseFilename)
        except OSError:
            self.stream = self._open()
            return
        super().doRollover()


def start_logging(path: Path):
    """Returns a function that finishes the logs, and says whether the screen kept up."""
    path.parent.mkdir(parents=True, exist_ok=True)
    screen = logging.StreamHandler()
    screen.setLevel(logging.INFO)
    screen.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%H:%M:%S"))
    file = LogFile(path, maxBytes=MAX_BYTES, backupCount=OLD_FILES, encoding="utf-8")
    file.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    file.addFilter(lambda record: not getattr(record, "screen_only", False))

    # Each has its own thread: selecting text in the window can pause its output,
    # and that must never freeze the deck or the log file.
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    logging.getLogger("deck").setLevel(logging.DEBUG)  # taps go to the file only
    listeners = []
    for handler in screen, file:
        waiting: queue.Queue = queue.Queue(maxsize=10_000)  # a paused window must not fill the memory
        feeder = QueueHandler(waiting)
        feeder.setLevel(handler.level)
        feeder.handleError = lambda record: None  # full: drop the line
        root.addHandler(feeder)
        listener = QueueListener(waiting, handler)
        listener.start()
        listeners.append(listener)

    def finish() -> bool:
        screen_listener, file_listener = listeners
        file_listener.stop()
        thread = screen_listener._thread
        try:
            screen_listener.enqueue_sentinel()
        except queue.Full:
            return False
        thread.join(SCREEN_EXIT_WAIT)
        return not thread.is_alive()

    return finish
