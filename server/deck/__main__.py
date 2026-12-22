"""Starts the deck server: python -m deck"""

import argparse
import logging
import socket
import sys
from pathlib import Path

import qrcode
import uvicorn

from .app import create_app
from .audio.fake import FakeAudio
from .config import ConfigError, load_config
from .network import lan_ip
from .obs.fake import FakeObs

ROOT = Path(__file__).resolve().parents[2]


def print_banner(url: str, fake: bool) -> None:
    code = qrcode.QRCode(border=2)
    code.add_data(url)
    code.print_ascii(invert=True)
    print(f"  Open this on the iPad:  {url}")
    if fake:
        print("  FAKE MODE: buttons control a pretend OBS, not the real one.")
    print("  Press Ctrl+C to stop.\n", flush=True)


def serve(host: str, fake: bool) -> int:
    config = load_config(ROOT / "config.yaml")
    port = config.server.port
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        listener.bind((host, port))
    except OSError:
        print(f"Port {port} is already in use. Is the deck server already running in another window?")
        return 1
    app = create_app(config, FakeObs(), FakeAudio(), ROOT / "client" / "dist", fake=True)
    print_banner(f"http://{lan_ip()}:{port}", True)
    server = uvicorn.Server(uvicorn.Config(
        app, log_level="warning", access_log=False, ws="websockets-sansio",
        ws_max_size=64 * 1024, timeout_graceful_shutdown=2,
    ))
    server.run(sockets=[listener])
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="deck")
    parser.add_argument("--fake", action="store_true", help="use a pretend OBS")
    parser.add_argument("--this-pc-only", action="store_true", help="do not listen on the network")
    options = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    try:
        return serve("127.0.0.1" if options.this_pc_only else "0.0.0.0", options.fake)
    except ConfigError as error:
        print(error)
        return 1
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
