"""Base interface for room hardware and desktop feedback outputs."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from light_engine import LightCommand


class BaseController:
    """Common interface for all output devices (bulbs, simulators, sound cues, widgets)."""

    name: str = "output"

    def apply(self, cmd: LightCommand) -> None:
        raise NotImplementedError

    def close(self) -> None:
        pass

    def status(self) -> dict[str, Any]:
        return {"name": self.name, "type": self.__class__.__name__}
