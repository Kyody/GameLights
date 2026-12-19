"""Output registry & factory supporting multiple hardware/feedback outputs."""

from __future__ import annotations

import logging
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from .base import BaseController
from .console_sim import ConsoleSimulatorController
from .govee_lan import GoveeLanController
from .tuya_feit import TuyaFeitBulbController

if TYPE_CHECKING:
    from light_engine import LightCommand

log = logging.getLogger("lightsync")


class MultiOutput(BaseController):
    """Fans out commands to multiple outputs with optional mute & brightness scale."""

    name = "MultiOutput"

    def __init__(self, outputs: list[BaseController]) -> None:
        self._outputs = outputs
        self.muted = False
        self.brightness_scale = 1.0  # 0.0 .. 1.0

    def apply(self, cmd: LightCommand) -> None:
        if self.muted:
            return
        if self.brightness_scale < 0.999:
            scaled = max(0, min(100, int(round(cmd.brightness * max(0.0, min(1.0, self.brightness_scale))))))
            cmd = replace(cmd, brightness=scaled)
        for out in self._outputs:
            out.apply(cmd)

    def close(self) -> None:
        for out in self._outputs:
            out.close()

    def status(self) -> dict[str, Any]:
        return {
            "muted": self.muted,
            "brightness_scale": round(self.brightness_scale, 2),
            "outputs": [o.status() for o in self._outputs],
        }


def build_controller(config: dict[str, Any]) -> tuple[BaseController, list[str]]:
    """Returns (output_controller, active_device_names). Falls back cleanly to simulator."""
    outputs_cfg = config.get("outputs") if isinstance(config.get("outputs"), dict) else {}
    mode = str(outputs_cfg.get("mode", config.get("mode", "auto"))).lower()
    bulbs_cfg = outputs_cfg.get("feit_bulbs") or config.get("feit_bulbs", [])
    govee_cfg = outputs_cfg.get("govee_lan", [])

    configured_feit = [
        b
        for b in bulbs_cfg
        if b.get("enabled", True) and str(b.get("id", "")).strip() and str(b.get("local_key", "")).strip()
    ]
    configured_govee = [
        g
        for g in govee_cfg
        if g.get("enabled", True) and str(g.get("ip", "")).strip()
    ]

    if mode == "simulator" or (mode == "auto" and not configured_feit and not configured_govee):
        return MultiOutput([ConsoleSimulatorController()]), []

    if mode == "tuya" and not configured_feit:
        raise RuntimeError(
            "mode is 'tuya' but no Feit bulbs have id & local_key configured. "
            "Run: python bridge/setup_feit.py"
        )

    controllers: list[BaseController] = []
    names: list[str] = []

    if mode in ("auto", "tuya"):
        for b in configured_feit:
            try:
                controllers.append(TuyaFeitBulbController(b))
                names.append(b.get("name", b["id"]))
            except Exception as exc:
                log.error("Could not init Feit bulb '%s': %s", b.get("name", "unknown"), exc)

    if mode in ("auto", "govee"):
        for g in configured_govee:
            try:
                controllers.append(GoveeLanController(g))
                names.append(g.get("name", g["ip"]))
            except Exception as exc:
                log.error("Could not init Govee light '%s': %s", g.get("name", g.get("ip", "unknown")), exc)

    if not controllers:
        log.warning("No physical lights initialized — falling back to console simulator.")
        return MultiOutput([ConsoleSimulatorController()]), []

    return MultiOutput(controllers), names
