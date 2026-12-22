import pytest
from fastapi.testclient import TestClient

from deck.app import create_app
from deck.audio.fake import FakeAudio
from deck.auth import DeviceBook, Pairing
from deck.config import Config
from deck.obs.fake import FakeObs


@pytest.fixture
def obs():
    return FakeObs()


@pytest.fixture
def client_dir(tmp_path):
    folder = tmp_path / "dist"
    folder.mkdir()
    (folder / "index.html").write_text("deck page")
    return folder


@pytest.fixture
def book(tmp_path):
    return DeviceBook(tmp_path / "data" / "devices.json")


@pytest.fixture
def pairing(book):
    return Pairing(book)


@pytest.fixture
def token(book):
    return book.add("Test iPad")


@pytest.fixture
def app(obs, client_dir, book, pairing):
    return create_app(Config(), obs, FakeAudio(), client_dir, book, pairing)


@pytest.fixture
def web(app):
    with TestClient(app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 50000)) as client:
        yield client
