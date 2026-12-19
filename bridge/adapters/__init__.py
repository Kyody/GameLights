"""Pluggable game & app adapters."""

from .base import GameAdapter
from .registry import build_adapters, discover_adapter_classes
from .seven_days import SEVEN_DAYS_SCENARIOS, SevenDaysAdapter, normalize_7d2d_packet

__all__ = [
    "GameAdapter",
    "SEVEN_DAYS_SCENARIOS",
    "SevenDaysAdapter",
    "build_adapters",
    "discover_adapter_classes",
    "normalize_7d2d_packet",
]
