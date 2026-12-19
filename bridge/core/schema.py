"""Normalized, game-agnostic state and event schema."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any


@dataclass
class AmbientState:
    """Background mood for a game (time of day, biome/theme, weather)."""

    period: str = "day"  # dawn | day | dusk | night | idle
    time_hours: float = 12.0
    day: int | None = None
    theme: str = "unknown"  # e.g. pine_forest, desert, snow, clear
    weather: str = "clear"  # clear | rain | snow | storm | fog
    weather_intensity: float = 0.0  # 0.0 .. 1.0
    rgb_hint: tuple[int, int, int] | None = None
    brightness_hint: float | None = None  # 0.0 .. 1.0
    label: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "period": self.period,
            "time_hours": round(self.time_hours, 2),
            "day": self.day,
            "theme": self.theme,
            "weather": self.weather,
            "weather_intensity": round(self.weather_intensity, 3),
            "rgb_hint": list(self.rgb_hint) if self.rgb_hint is not None else None,
            "brightness_hint": round(self.brightness_hint, 3) if self.brightness_hint is not None else None,
            "label": self.label,
        }


@dataclass
class Alert:
    """Active ongoing condition (blood moon, low health, aggro, storm, death, etc.)."""

    id: str
    priority: int
    kind: str = "state"  # state | pulse | heartbeat | flicker | ambient_override
    label: str = ""
    color_key: str | None = None
    rgb: tuple[int, int, int] | None = None
    intensity: float = 1.0  # 0.0 .. 1.0
    speed: float = 1.0
    animated: bool = True
    metadata: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "priority": self.priority,
            "kind": self.kind,
            "label": self.label,
            "color_key": self.color_key,
            "rgb": list(self.rgb) if self.rgb is not None else None,
            "intensity": round(self.intensity, 3),
            "speed": round(self.speed, 3),
            "animated": self.animated,
            "metadata": self.metadata,
        }


@dataclass
class Event:
    """One-shot transient event (damage flash, lightning, incoming call ping, etc.)."""

    id: str
    priority: int
    duration_s: float = 0.45
    color_key: str | None = None
    rgb: tuple[int, int, int] | None = None
    label: str = ""
    timestamp: float = field(default_factory=time.monotonic)

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "priority": self.priority,
            "duration_s": round(self.duration_s, 3),
            "color_key": self.color_key,
            "rgb": list(self.rgb) if self.rgb is not None else None,
            "label": self.label,
        }


@dataclass
class NormalizedState:
    """Standardized snapshot published by any game/app adapter."""

    game: str  # adapter id, e.g. "7d2d", "minecraft", "animal_crossing", "discord"
    display_name: str = ""
    active: bool = False
    priority: int = 10  # adapter arbitration when multiple adapters are active
    ambient: AmbientState = field(default_factory=AmbientState)
    alerts: list[Alert] = field(default_factory=list)
    events: list[Event] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.monotonic)

    def as_dict(self) -> dict[str, Any]:
        return {
            "game": self.game,
            "display_name": self.display_name or self.game,
            "active": self.active,
            "priority": self.priority,
            "ambient": self.ambient.as_dict(),
            "alerts": [a.as_dict() for a in self.alerts],
            "events": [e.as_dict() for e in self.events],
            "timestamp": round(self.timestamp, 3),
        }
