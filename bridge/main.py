"""CLI entry point for the Game Event -> Room Hardware Hub."""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path
from typing import Any

from adapters import build_adapters as _build_adapters
from core import EventBus
from hub import LightSyncHub, should_send

CONFIG_PATH = Path(__file__).parent / "config.json"


def load_config(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def build_adapters(config: dict[str, Any], bus: EventBus):
    return _build_adapters(config, bus, include_disabled=False)


def main() -> None:
    parser = argparse.ArgumentParser(description="Game Event -> Room Hardware Smart Lighting Hub")
    parser.add_argument("--config", type=Path, default=None, help="Optional path to config.json")
    parser.add_argument("--simulator", action="store_true", help="Force simulator mode (no physical bulbs)")
    parser.add_argument("--no-web", action="store_true", help="Disable the local dashboard UI")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(message)s")

    hub = LightSyncHub(
        config_path=args.config,
        simulator=args.simulator,
        enable_web=not args.no_web,
    )
    hub.start()
    print("Press Ctrl+C to stop.")
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\nStopping Game Light Sync...")
    finally:
        hub.stop()


__all__ = ["CONFIG_PATH", "build_adapters", "load_config", "main", "should_send"]

if __name__ == "__main__":
    sys.exit(main() or 0)
