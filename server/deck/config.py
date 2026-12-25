"""Loads and validates config.yaml."""

import os
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

Port = Annotated[int, Field(ge=1024, le=65535)]
# OBS itself only accepts 50 to 20000 ms.
DurationMs = Annotated[int, Field(ge=50, le=20000)]
ChannelKind = Literal["obs", "app", "master"]


class ConfigError(Exception):
    pass


class Section(BaseModel):
    # Unknown keys are errors, so a typo never gets silently ignored.
    model_config = ConfigDict(extra="forbid")


class ServerConfig(Section):
    port: Port = 8765


class ObsConfig(Section):
    port: Port = 4455


class TransitionConfig(Section):
    durations_ms: Annotated[list[DurationMs], Field(min_length=1, max_length=6)] = [150, 300, 500, 1000]


class ChannelConfig(Section):
    id: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]{0,30}$")]
    name: Annotated[str, Field(min_length=1, max_length=30)]
    kind: ChannelKind
    target: str | None = None

    @model_validator(mode="after")
    def master_has_no_target(self):
        if self.kind == "master" and self.target is not None:
            raise ValueError("a master channel controls the whole PC, so it cannot have a target")
        return self


class GameConfig(Section):
    source: Annotated[str, Field(min_length=1, max_length=300)] | None = None
    programs: list[Annotated[str, Field(min_length=1, max_length=260)]] = []


class SoundsConfig(Section):
    source: Annotated[str, Field(min_length=1, max_length=300)] | None = None


Part = Annotated[float, Field(ge=0, le=1)]
Name = Annotated[str, Field(min_length=1, max_length=300)]


class StockConfig(Section):
    source: Name | None = None


class WebcamConfig(Section):
    source: Name | None = None


class FireConfig(Section):
    scene: Name | None = None
    camera: Name = "Video Capture Device"
    stamp: Name = "Fire stamp"
    focus: tuple[Part, Part] = (0.5, 0.45)


class ShortcutConfig(Section):
    """Something a key may do on the PC. Exactly one of open, keys and text."""

    id: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]{0,30}$")]
    name: Annotated[str, Field(min_length=1, max_length=30)]
    open: Annotated[str, Field(min_length=1, max_length=1000)] | None = None  # a program, file or website
    keys: Annotated[str, Field(min_length=1, max_length=60)] | None = None  # such as ctrl+shift+m
    text: Annotated[str, Field(min_length=1, max_length=500)] | None = None  # typed into the program in front

    @model_validator(mode="after")
    def does_one_thing(self):
        if sum(value is not None for value in (self.open, self.keys, self.text)) != 1:
            raise ValueError("a shortcut needs exactly one of: open, keys, text")
        if self.keys:
            from .pc import key_codes  # it needs this module too
            key_codes(self.keys)
        return self


class Config(Section):
    server: ServerConfig = ServerConfig()
    obs: ObsConfig = ObsConfig()
    transitions: TransitionConfig = TransitionConfig()
    game: GameConfig = GameConfig()
    sounds: SoundsConfig = SoundsConfig()
    fire: FireConfig = FireConfig()
    webcam: WebcamConfig = WebcamConfig()
    stock: StockConfig = StockConfig()
    shortcuts: Annotated[list[ShortcutConfig], Field(max_length=50)] = []
    channels: Annotated[list[ChannelConfig], Field(max_length=8)] = []

    @model_validator(mode="after")
    def channel_ids_are_unique(self):
        ids = [channel.id for channel in self.channels]
        if len(ids) != len(set(ids)):
            raise ValueError("two channels have the same id")
        shortcuts = [shortcut.id for shortcut in self.shortcuts]
        if len(shortcuts) != len(set(shortcuts)):
            raise ValueError("two shortcuts have the same id")
        return self


def load_config(path: Path) -> Config:
    try:
        raw = YAML(typ="safe").load(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ConfigError(f"{path.name} is missing.") from None
    except UnicodeDecodeError:
        raise ConfigError(f"{path.name} must be saved as UTF-8 text.") from None
    except YAMLError as error:
        raise ConfigError(f"{path.name} is not valid YAML:\n{error}") from None
    try:
        return Config.model_validate(raw or {})
    except ValidationError as error:
        problems = [f"  {'.'.join(map(str, e['loc'])) or 'file'}: {e['msg']}" for e in error.errors()]
        raise ConfigError(f"{path.name} has a problem:\n" + "\n".join(problems)) from None


def save_channel(path: Path, id: str, kind: ChannelKind, target: str | None) -> None:
    """Changes one channel in config.yaml, keeping comments and everything else as written."""
    yaml = YAML()
    yaml.width = 200
    try:
        document = yaml.load(path.read_text(encoding="utf-8"))
        channel = next(c for c in document["channels"] if c["id"] == id)
    except (YAMLError, UnicodeDecodeError, KeyError, TypeError, StopIteration):
        raise OSError(f"{path.name} was changed while the deck was running") from None
    channel["kind"], channel["target"] = kind, target
    temporary = path.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as file:
        yaml.dump(document, file)
    os.replace(temporary, path)
