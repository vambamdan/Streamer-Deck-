"""The fixed list of things a device may ask for, each with validated arguments."""

from collections.abc import Awaitable, Callable
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError


class ActionError(Exception):
    """An action failed for a known reason. `code` is sent to the device."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ActionRegistry:
    def __init__(self) -> None:
        self._actions: dict[str, tuple[type[Args], Callable[[Any], Awaitable[None]]]] = {}

    def register(self, name: str, args: type[Args], handler: Callable[[Any], Awaitable[None]]) -> None:
        self._actions[name] = (args, handler)

    def check(self, name: Any, args: Any) -> tuple[Args, Callable[[Any], Awaitable[None]]]:
        entry = self._actions.get(name) if isinstance(name, str) else None
        if entry is None:
            raise ActionError("unknown_action")
        model, handler = entry
        try:
            return model.model_validate(args), handler
        except ValidationError:
            raise ActionError("bad_arguments") from None

    async def run(self, name: Any, args: Any) -> None:
        parsed, handler = self.check(name, args)
        await handler(parsed)
