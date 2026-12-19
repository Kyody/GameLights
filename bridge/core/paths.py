"""Per-user config paths and PyInstaller-safe resource resolution."""

from __future__ import annotations

import copy
import json
import os
import sys
from pathlib import Path
from typing import Any

from .version import APP_SLUG, DEFAULT_GITHUB_REPO


def is_frozen() -> bool:
    """True when running inside a PyInstaller executable."""
    return bool(getattr(sys, "frozen", False))


def resource_root() -> Path:
    """Root directory for bundled read-only resources."""
    if is_frozen() and hasattr(sys, "_MEIPASS"):
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parent.parent


def repo_root() -> Path:
    """Project root (one level above `bridge/` when running from source)."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent.parent


def get_user_data_dir() -> Path:
    """Per-user writable directory so shared builds never contain personal keys."""
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else (Path.home() / ".config")
    target = base / APP_SLUG
    target.mkdir(parents=True, exist_ok=True)
    return target


def get_user_config_path() -> Path:
    return get_user_data_dir() / "config.json"


def default_config() -> dict[str, Any]:
    """Clean default configuration with zero personal bulb IDs or local keys."""
    return {
        "udp_host": "127.0.0.1",
        "udp_port": 47720,
        "web_preview": True,
        "web_host": "127.0.0.1",
        "web_port": 47721,
        "mode": "auto",
        "tick_hz": 12,
        "min_send_interval_ms": 380,
        "min_color_delta": 8,
        "smoothing_speed": 4.2,
        "max_brightness": 100,
        "min_brightness": 35,
        "stale_timeout_s": 10.0,
        "github_repo": DEFAULT_GITHUB_REPO,
        "outputs": {
            "mode": "auto",
            "govee_lan": [],
            "feit_bulbs": [],
        },
        "feit_bulbs": [],
        "adapters": {
            "7d2d": {
                "enabled": True,
                "priority": 50,
                "udp_host": "127.0.0.1",
                "udp_port": 47720,
            }
        },
        "effects": {
            "damage_flash_seconds": 0.45,
            "low_health_threshold": 0.35,
            "blood_moon_warning_hour": 16,
            "blood_moon_pulse_speed": 1.6,
            "heartbeat_speed": 2.6,
            "lightning_chance_per_sec": 0.14,
        },
        "palette": {
            "menu": [90, 110, 140],
            "death": [120, 0, 0],
            "damage_flash": [255, 10, 10],
            "on_fire": [255, 95, 0],
            "blood_moon": [255, 0, 15],
            "blood_moon_warning": [255, 65, 15],
            "low_health": [255, 15, 25],
            "aggro": [255, 45, 0],
            "infected": [110, 220, 40],
            "bleeding": [190, 10, 20],
            "storm": [70, 115, 185],
            "lightning": [235, 245, 255],
            "rain": [90, 140, 200],
            "snow": [175, 220, 255],
            "biomes": {
                "pine_forest": [145, 220, 130],
                "desert": [255, 195, 105],
                "snow": [185, 225, 255],
                "burnt_forest": [215, 105, 55],
                "wasteland": [155, 165, 95],
                "unknown": [255, 220, 175],
            },
        },
    }


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Merge `override` onto a copy of `base` without dropping nested defaults."""
    out = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def resolve_config_path(explicit_path: Path | None = None) -> Path:
    """Resolve which config.json to use: explicit -> per-user %APPDATA% -> legacy local (source only)."""
    if explicit_path is not None:
        return explicit_path

    user_cfg = get_user_config_path()
    if user_cfg.exists():
        return user_cfg

    # When running from source in dev mode, keep honoring bridge/config.json if present.
    if not is_frozen():
        dev_cfg = Path(__file__).resolve().parent.parent / "config.json"
        if dev_cfg.exists():
            return dev_cfg

    return user_cfg


def load_or_init_config(path: Path | None = None) -> tuple[dict[str, Any], Path]:
    """Load config merged with clean defaults; create per-user config if missing."""
    cfg_path = resolve_config_path(path)
    base = default_config()
    if cfg_path.exists():
        raw = json.loads(cfg_path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            merged = deep_merge(base, raw)
            # Keep outputs.feit_bulbs & top-level feit_bulbs synchronized when only legacy exists.
            if not merged["outputs"].get("feit_bulbs") and merged.get("feit_bulbs"):
                merged["outputs"]["feit_bulbs"] = copy.deepcopy(merged["feit_bulbs"])
            return merged, cfg_path

    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(json.dumps(base, indent=2) + "\n", encoding="utf-8")
    return base, cfg_path


def save_user_config(cfg: dict[str, Any], path: Path | None = None) -> Path:
    """Atomically write config JSON to disk without touching unrelated files."""
    cfg_path = resolve_config_path(path)
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = cfg_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    tmp.replace(cfg_path)
    return cfg_path
