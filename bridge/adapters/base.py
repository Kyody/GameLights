"""Base interface for pluggable game/application adapters."""

from __future__ import annotations

from typing import Any

from core.bus import EventBus


class GameAdapter:
    """Common contract for any game or app adapter that feeds the EventBus."""

    game_id: str = "generic"
    display_name: str = "Generic Adapter"
    priority: int = 10

    def __init__(self, config: dict[str, Any], bus: EventBus) -> None:
        self.config = config
        self.bus = bus
        self.enabled: bool = True

    def start(self) -> None:
        """Start listening for telemetry (socket, log tail, HTTP poll, etc.)."""

    def stop(self) -> None:
        """Cleanly stop background threads/sockets."""

    def simulate(self, payload: dict[str, Any]) -> None:
        """Inject a test/simulated scenario payload into the adapter."""

    def get_scenarios(self) -> list[dict[str, Any]]:
        """Return dashboard test scenarios: [{id, label, danger, payload}, ...]."""
        return []

    def get_events(self) -> list[dict[str, str]]:
        """Return toggleable event catalog: [{id, label}, ...]."""
        return []

    def status(self) -> dict[str, Any]:
        return {
            "game": self.game_id,
            "display_name": self.display_name,
            "enabled": self.enabled,
            "priority": self.priority,
        }
