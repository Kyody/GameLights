"""Dynamic adapter registry — discovers GameAdapter subclasses automatically."""

from __future__ import annotations

import importlib
import inspect
import logging
import pkgutil
from typing import Any

from core.bus import EventBus

from .base import GameAdapter
from .seven_days import SevenDaysAdapter

log = logging.getLogger("lightsync")


def discover_adapter_classes() -> list[type[GameAdapter]]:
    """Return built-in + drop-in GameAdapter subclasses found under `adapters/`."""
    found: dict[str, type[GameAdapter]] = {
        SevenDaysAdapter.game_id: SevenDaysAdapter,
    }
    try:
        pkg = importlib.import_module("adapters")
        if hasattr(pkg, "__path__"):
            for mod_info in pkgutil.iter_modules(pkg.__path__):
                if mod_info.name.startswith("_") or mod_info.name in ("base", "registry"):
                    continue
                try:
                    mod = importlib.import_module(f"adapters.{mod_info.name}")
                except Exception as exc:
                    log.warning("Skipping adapter module '%s': %s", mod_info.name, exc)
                    continue
                for _, obj in inspect.getmembers(mod, inspect.isclass):
                    if (
                        issubclass(obj, GameAdapter)
                        and obj is not GameAdapter
                        and obj.__module__ == mod.__name__
                    ):
                        found[obj.game_id] = obj
    except Exception as exc:
        log.warning("Adapter discovery warning: %s", exc)

    return sorted(found.values(), key=lambda c: c.priority, reverse=True)


def build_adapters(config: dict[str, Any], bus: EventBus, include_disabled: bool = False) -> list[GameAdapter]:
    """Instantiate discovered adapters using `config['adapters']`."""
    instances: list[GameAdapter] = []
    for cls in discover_adapter_classes():
        try:
            adapter = cls(config, bus)
            if include_disabled or adapter.enabled:
                instances.append(adapter)
        except Exception as exc:
            log.error("Failed creating adapter '%s': %s", cls.game_id, exc)
    return instances
