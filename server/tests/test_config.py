from pathlib import Path

import pytest

from deck.config import ConfigError, load_config

ROOT = Path(__file__).resolve().parents[2]


def write(tmp_path, text):
    path = tmp_path / "config.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_shipped_config_is_valid():
    assert load_config(ROOT / "config.yaml").server.port == 8765


def test_empty_file_uses_defaults(tmp_path):
    assert load_config(write(tmp_path, "")).obs.port == 4455


@pytest.mark.parametrize("text, expected", [
    ("server: {prot: 8765}", "server.prot"),
    ("server: {port: 80}", "server.port"),
    ("transitions: {durations_ms: [10]}", "transitions.durations_ms.0"),
    ("- a list", "file"),
    ("server: [unclosed", "not valid YAML"),
])
def test_mistakes_name_the_problem(tmp_path, text, expected):
    with pytest.raises(ConfigError, match=expected):
        load_config(write(tmp_path, text))
