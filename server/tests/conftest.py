import pytest
from fastapi.testclient import TestClient

from deck.app import create_app
from deck.audio.fake import FakeAudio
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
def app(obs, client_dir):
    return create_app(Config(), obs, FakeAudio(), client_dir)


@pytest.fixture
def web(app):
    with TestClient(app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 50000)) as client:
        yield client
