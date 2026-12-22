"""Loads and validates config.yaml."""

from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

Port = Annotated[int, Field(ge=1024, le=65535)]
# OBS itself only accepts 50 to 20000 ms.
DurationMs = Annotated[int, Field(ge=50, le=20000)]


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


class Config(Section):
    server: ServerConfig = ServerConfig()
    obs: ObsConfig = ObsConfig()
    transitions: TransitionConfig = TransitionConfig()


def load_config(path: Path) -> Config:
    try:
        raw = YAML(typ="safe").load(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ConfigError(f"{path.name} is missing.") from None
    except YAMLError as error:
        raise ConfigError(f"{path.name} is not valid YAML:\n{error}") from None
    try:
        return Config.model_validate(raw or {})
    except ValidationError as error:
        problems = [f"  {'.'.join(map(str, e['loc'])) or 'file'}: {e['msg']}" for e in error.errors()]
        raise ConfigError(f"{path.name} has a problem:\n" + "\n".join(problems)) from None
