import logging
import subprocess
import sys
from pathlib import Path

from deck.logs import LogFile

SCRIPT = """
import logging, sys
from pathlib import Path
from deck.logs import SCREEN_ONLY, start_logging
finish = start_logging(Path(sys.argv[1]))
log = logging.getLogger("deck.test")
log.info("Connected")
log.info("code 123 456", extra=SCREEN_ONLY)
log.debug("tap")
finish()
"""

BLOCKED_SCREEN = """
import logging, os, sys
from pathlib import Path
from deck.logs import start_logging
finish = start_logging(Path(sys.argv[1]))
for n in range(3000):
    logging.getLogger("deck.test").info("line %d %s", n, "x" * 60)
if not finish():
    os._exit(7)
"""


def test_a_paused_window_never_stops_the_file_or_the_exit(tmp_path):
    file = tmp_path / "deck.log"
    run = subprocess.Popen([sys.executable, "-c", BLOCKED_SCREEN, str(file)], cwd=Path(__file__).parents[1],
                           stderr=subprocess.PIPE)  # nobody reads this, so it fills up and blocks
    try:
        assert run.wait(10) == 7
    finally:
        run.kill()
        run.stderr.close()
    assert "line 2999" in file.read_text(encoding="utf-8")


def test_keeps_logging_when_another_program_holds_the_file(tmp_path):
    handler = LogFile(tmp_path / "deck.log", maxBytes=200, backupCount=2, encoding="utf-8")
    write = lambda n: handler.emit(logging.makeLogRecord({"msg": f"line {n} " + "x" * 50}))
    for n in range(4):
        write(n)
    with open(tmp_path / "deck.log", encoding="utf-8"):
        for n in range(4, 12):
            write(n)
    write(12)
    handler.close()
    saved = "".join(p.read_text(encoding="utf-8") for p in tmp_path.iterdir())
    assert all(f"line {n} " in saved for n in range(13))


def test_log_file_keeps_taps_but_never_pairing_codes(tmp_path):
    file = tmp_path / "logs" / "deck.log"
    run = subprocess.run([sys.executable, "-c", SCRIPT, str(file)], cwd=Path(__file__).parents[1],
                         capture_output=True, text=True, timeout=20, check=True)
    saved = file.read_text(encoding="utf-8")
    assert "Connected" in saved and "tap" in saved and "123" not in saved
    assert "code 123 456" in run.stderr and "tap" not in run.stderr


def test_device_actions_are_logged_without_their_contents(web, token, caplog):
    from test_app import WS, act, hello
    caplog.set_level(logging.DEBUG, logger="deck")
    with web.websocket_connect(WS) as socket:
        hello(socket, token)
        act(socket, "scene.switch", {"scene": "Gameplay"})
        act(socket, "volume.set", {"channel": "mic", "level": 0.5})
        act(socket, "x\n" * 200, {})
    text = caplog.text
    assert "Test iPad connected" in text and "'scene.switch' ok" in text and "unknown_action" in text
    assert "Gameplay" not in text and "volume.set" not in text and token not in text
    assert "x\n" not in text
