"""Backwards-compatibility shim — actual implementations live in `outputs/`."""

from outputs import (
    BaseController,
    ConsoleSimulatorController,
    MultiOutput,
    TuyaFeitBulbController,
    build_controller,
)

__all__ = [
    "BaseController",
    "ConsoleSimulatorController",
    "MultiOutput",
    "TuyaFeitBulbController",
    "build_controller",
]
