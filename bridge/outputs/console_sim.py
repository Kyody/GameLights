"""Terminal truecolor swatch simulator output."""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

from .base import BaseController

if TYPE_CHECKING:
    from light_engine import LightCommand


class ConsoleSimulatorController(BaseController):
    """Prints a truecolor swatch line in the terminal when state changes."""

    name = "Console Simulator"

    def __init__(self) -> None:
        self._last_key: tuple[int, int, int, int, str] | None = None

    def apply(self, cmd: LightCommand) -> None:
        key = (cmd.r // 12, cmd.g // 12, cmd.b // 12, cmd.brightness // 5, cmd.reason)
        if key == self._last_key:
            return
        self._last_key = key
        swatch = f"\x1b[48;2;{cmd.r};{cmd.g};{cmd.b}m      \x1b[0m"
        sys.stdout.write(
            f"\r{swatch} #{cmd.r:02x}{cmd.g:02x}{cmd.b:02x}  {cmd.brightness:3d}%  [{cmd.state_name}] {cmd.reason:<48}\n"
        )
        sys.stdout.flush()
