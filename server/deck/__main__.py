"""Starts the deck server: python -m deck"""

import argparse
import logging
import os
import socket
import sys
from pathlib import Path

import qrcode
import uvicorn
from dotenv import load_dotenv

from .app import create_app
from .audio.fake import FakeAudio
from .auth import DeviceBook, Pairing
from .config import ConfigError, load_config
from .network import lan_ip
from .obs.fake import FakeObs
from .obs.real import RealObs

ROOT = Path(__file__).resolve().parents[2]
BOOK = DeviceBook(ROOT / "data" / "devices.json")


def print_banner(url: str, fake: bool) -> None:
    code = qrcode.QRCode(border=2)
    code.add_data(url)
    code.print_ascii(invert=True)
    print(f"  Open this on the iPad:  {url}")
    if fake:
        print("  FAKE MODE: buttons control a pretend OBS, not the real one.")
    print("  Press Ctrl+C to stop.\n", flush=True)


def print_code(code: str) -> None:
    print(f"  Pairing code for a new device:  {code[:3]} {code[3:]}\n", flush=True)


def list_devices() -> int:
    devices = BOOK.list()
    for device_id, device in devices.items():
        print(f"{device_id}  {device['name']}  (paired {device['paired']})")
    if not devices:
        print("No devices are paired.")
    return 0


def revoke_device(device_id: str) -> int:
    found = BOOK.revoke(device_id)
    print("Removed. It must pair again to connect." if found else f"No device has the ID {device_id}.")
    return 0 if found else 1


def serve(host: str, fake: bool) -> int:
    config = load_config(ROOT / "config.yaml")
    port = config.server.port
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        listener.bind((host, port))
    except OSError:
        print(f"Port {port} is already in use. Is the deck server already running in another window?")
        return 1
    load_dotenv(ROOT / ".env")
    obs = FakeObs() if fake else RealObs(config.obs.port, os.environ.get("OBS_WEBSOCKET_PASSWORD", ""))
    print_banner(f"http://{'localhost' if host == '127.0.0.1' else lan_ip()}:{port}", fake)
    pairing = Pairing(BOOK, print_code)
    app = create_app(config, obs, FakeAudio(), ROOT / "client" / "dist", BOOK, pairing, fake)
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
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("devices", help="list paired devices")
    commands.add_parser("revoke", help="remove a paired device").add_argument("id")
    options = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    if options.command == "devices":
        return list_devices()
    if options.command == "revoke":
        return revoke_device(options.id)
    try:
        return serve("127.0.0.1" if options.this_pc_only else "0.0.0.0", options.fake)
    except ConfigError as error:
        print(error)
        return 1
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
