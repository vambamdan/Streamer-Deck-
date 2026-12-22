"""The single source of truth that every connected device mirrors."""

from collections.abc import Callable
from copy import deepcopy
from typing import Any

Listener = Callable[[dict], None]


class StateStore:
    """State is {section: {key: value}}; changes are addressed as "section.key"."""

    def __init__(self, initial: dict[str, dict[str, Any]]):
        self._state = deepcopy(initial)
        self._rev = 0
        self._listeners: list[Listener] = []

    def get(self, path: str) -> Any:
        section, key = path.split(".", 1)
        return self._state[section][key]

    def snapshot(self) -> dict:
        return {"type": "state", "rev": self._rev, "state": deepcopy(self._state)}

    def patch(self, changes: dict[str, Any]) -> None:
        """Apply changes and tell listeners, skipping values that did not change."""
        actual = {path: value for path, value in changes.items() if self.get(path) != value}
        if not actual:
            return
        for path, value in actual.items():
            section, key = path.split(".", 1)
            self._state[section][key] = deepcopy(value)
        self._rev += 1
        message = {"type": "patch", "rev": self._rev, "changes": actual}
        for listener in list(self._listeners):
            listener(message)

    def subscribe(self, listener: Listener) -> Callable[[], None]:
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)
