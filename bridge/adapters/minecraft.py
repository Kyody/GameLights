"""Minecraft client-side UDP adapter (Fabric/NeoForge compatible)."""

from __future__ import annotations

import json
import logging
import socket
import threading
import time
from typing import Any

from core.bus import EventBus
from core.schema import Alert, AmbientState, Event, NormalizedState

from .base import GameAdapter

log = logging.getLogger("lightsync")

MINECRAFT_EVENTS: list[dict[str, str]] = [
    {"id": "mc_death", "label": "MC: Death"},
    {"id": "mc_damage", "label": "MC: Damage Flash"},
    {"id": "mc_fire", "label": "MC: On Fire"},
    {"id": "mc_low_hp", "label": "MC: Low Health"},
    {"id": "mc_underwater", "label": "MC: Underwater"},
    {"id": "mc_poison", "label": "MC: Poison / Wither"},
    {"id": "mc_storm", "label": "MC: Thunderstorm"},
]

MINECRAFT_SCENARIOS: list[dict[str, Any]] = [
    {"id": "mc_day", "label": "Overworld Day", "danger": False, "payload": {"in_game": True, "dimension": "overworld", "time": 6000, "health_pct": 1.0}},
    {"id": "mc_sunset", "label": "Sunset", "danger": False, "payload": {"in_game": True, "dimension": "overworld", "time": 12500, "health_pct": 1.0}},
    {"id": "mc_night", "label": "Night", "danger": False, "payload": {"in_game": True, "dimension": "overworld", "time": 18000, "health_pct": 1.0}},
    {"id": "mc_nether", "label": "Nether", "danger": False, "payload": {"in_game": True, "dimension": "nether", "time": 6000, "health_pct": 1.0}},
    {"id": "mc_end", "label": "The End", "danger": False, "payload": {"in_game": True, "dimension": "end", "time": 6000, "health_pct": 1.0}},
    {"id": "mc_rain", "label": "Rain", "danger": False, "payload": {"in_game": True, "dimension": "overworld", "time": 6000, "raining": True, "health_pct": 1.0}},
    {"id": "mc_storm", "label": "Thunderstorm", "danger": False, "payload": {"in_game": True, "dimension": "overworld", "time": 10000, "raining": True, "thundering": True, "health_pct": 1.0}},
    {"id": "mc_fire", "label": "On Fire!", "danger": True, "payload": {"in_game": True, "dimension": "nether", "on_fire": True, "health_pct": 0.7}},
    {"id": "mc_damage", "label": "Damage Flash", "danger": True, "payload": {"in_game": True, "dimension": "overworld", "took_damage": True, "health_pct": 0.75}},
    {"id": "mc_low_hp", "label": "Low Health", "danger": True, "payload": {"in_game": True, "dimension": "overworld", "health_pct": 0.2}},
    {"id": "mc_drowning", "label": "Underwater", "danger": False, "payload": {"in_game": True, "dimension": "overworld", "underwater": True, "air_pct": 0.35, "health_pct": 0.9}},
    {"id": "mc_poison", "label": "Poison / Wither", "danger": True, "payload": {"in_game": True, "dimension": "overworld", "poisoned": True, "health_pct": 0.65}},
    {"id": "mc_death", "label": "Death", "danger": True, "payload": {"in_game": True, "dimension": "overworld", "is_dead": True, "health_pct": 0.0}},
]


def _mc_time_hours(ticks: int) -> float:
    # In Minecraft, 0 = 06:00, 6000 = 12:00, 12000 = 18:00, 18000 = 00:00
    return ((ticks % 24000) / 1000.0 + 6.0) % 24.0


def _mc_biome_rgb(biome: str, dim: str) -> tuple[int, int, int]:
    """Map vanilla & modded Minecraft biome IDs to ambient RGB colors."""
    b = (biome or "").lower()
    if "nether" in dim:
        if "warped" in b:
            return (45, 215, 195)
        if "soul" in b:
            return (75, 155, 225)
        if "basalt" in b:
            return (135, 105, 95)
        if "crimson" in b:
            return (220, 45, 65)
        return (255, 65, 25)
    if "end" in dim:
        if "barrens" in b:
            return (135, 95, 175)
        return (165, 85, 235)
    if "cherry" in b:
        return (255, 170, 205)
    if "flower" in b:
        return (255, 195, 165)
    if "meadow" in b:
        return (155, 230, 145)
    if "sunflower" in b:
        return (255, 220, 105)
    if "jungle" in b or "bamboo" in b:
        return (65, 215, 95)
    if "mushroom" in b:
        return (195, 120, 230)
    if "deep_dark" in b:
        return (35, 85, 120)
    if "pale" in b:
        return (165, 175, 195)
    if "lush" in b:
        return (155, 225, 115)
    if "dripstone" in b:
        return (175, 130, 95)
    if "swamp" in b or "mangrove" in b:
        return (115, 165, 85)
    if "dark_forest" in b:
        return (75, 135, 80)
    if "birch" in b:
        return (185, 225, 135)
    if "snow" in b or "ice" in b or "frozen" in b or "grove" in b or "peaks" in b:
        return (180, 225, 255)
    if "stony" in b or "windswept" in b:
        return (165, 175, 180)
    if "badlands" in b or "mesa" in b:
        return (235, 125, 65)
    if "savanna" in b:
        return (240, 185, 90)
    if "desert" in b or "beach" in b:
        return (255, 205, 115)
    if "warm_ocean" in b:
        return (60, 210, 225)
    if "cold_ocean" in b or "deep_ocean" in b:
        return (45, 115, 205)
    if "ocean" in b or "river" in b:
        return (70, 165, 235)
    if "taiga" in b or "spruce" in b:
        return (90, 180, 145)
    return (145, 225, 130)


def normalize_minecraft_packet(
    state: dict[str, Any],
    adapter_priority: int = 45,
    config: dict[str, Any] | None = None,
    now: float | None = None,
) -> NormalizedState:
    now = time.monotonic() if now is None else now
    toggles = (config or {}).get("event_toggles", {}) if isinstance((config or {}).get("event_toggles"), dict) else {}

    def on(eid: str) -> bool:
        return bool(toggles.get(eid, True))
    if not state or not state.get("in_game", False):
        return NormalizedState(
            game="minecraft",
            display_name="Minecraft",
            active=False,
            priority=adapter_priority,
            ambient=AmbientState(period="idle", label="Waiting for Minecraft"),
            raw=dict(state or {}),
            timestamp=now,
        )

    dim = str(state.get("dimension", "overworld")).lower()
    biome = str(state.get("biome", "")).lower()
    biome_label = biome.split(":")[-1].replace("_", " ").title() if biome else ""
    ticks = int(state.get("time", 6000))
    time_hours = _mc_time_hours(ticks)
    raining = bool(state.get("raining", False))
    thundering = bool(state.get("thundering", False))
    health_pct = float(state.get("health_pct", 1.0))

    rgb_hint = _mc_biome_rgb(biome, dim)
    bri_hint = 0.95
    period = "day"
    if "nether" in dim:
        bri_hint = 0.85
        period = "nether"
        label = f"Minecraft • {biome_label}" if biome_label else "Minecraft • The Nether"
    elif "end" in dim:
        bri_hint = 0.72
        period = "end"
        label = "Minecraft • The End"
    else:
        if 6.5 <= time_hours < 17.5:
            bri_hint, period = 1.0, "day"
        elif 17.5 <= time_hours < 20.0 or 4.5 <= time_hours < 6.5:
            rgb_hint, bri_hint, period = (255, 145, 75), 0.72, "dusk"
        else:
            rgb_hint, bri_hint, period = (45, 70, 155), 0.42, "night"
        label = f"Minecraft • {biome_label or 'Overworld'} {period.title()}"

    weather = "storm" if thundering else ("rain" if raining else "clear")
    ambient = AmbientState(
        period=period,
        time_hours=time_hours,
        theme=dim,
        weather=weather,
        weather_intensity=0.85 if thundering else (0.55 if raining else 0.0),
        rgb_hint=rgb_hint,
        brightness_hint=bri_hint,
        label=label,
    )

    alerts: list[Alert] = []
    events: list[Event] = []

    if on("mc_death") and state.get("is_dead"):
        alerts.append(Alert(id="mc_death", priority=100, kind="death", label="You Died!", color_key="death", animated=True))
    if on("mc_damage") and state.get("took_damage"):
        events.append(Event(id="mc_damage", priority=95, duration_s=0.38, color_key="damage_flash", label="Hurt!", timestamp=now))
    if on("mc_fire") and state.get("on_fire"):
        alerts.append(Alert(id="mc_fire", priority=90, kind="flicker", label="On Fire!", color_key="on_fire", animated=True))
    if on("mc_low_hp") and health_pct <= 0.30:
        alerts.append(Alert(id="mc_low_hp", priority=80, kind="heartbeat", label=f"Low Health ({int(health_pct * 100)}%)", color_key="low_health", speed=2.6, intensity=1.0 - health_pct / 0.30, animated=True))
    if on("mc_underwater") and state.get("underwater"):
        alerts.append(Alert(id="mc_underwater", priority=74, kind="pulse", label="Underwater", rgb=(40, 165, 255), intensity=0.82, speed=1.3, animated=True))
    if on("mc_poison") and state.get("poisoned"):
        alerts.append(Alert(id="mc_poison", priority=62, kind="pulse", label="Poisoned / Withered", rgb=(100, 225, 45), intensity=0.80, speed=1.6, animated=True))
    if on("mc_storm") and thundering and "overworld" in dim:
        alerts.append(Alert(id="mc_storm", priority=42, kind="storm", label="Thunderstorm", color_key="storm", intensity=0.85, metadata={"lightning_chance_per_sec": 0.12}, animated=True))

    return NormalizedState(
        game="minecraft",
        display_name="Minecraft",
        active=True,
        priority=adapter_priority,
        ambient=ambient,
        alerts=alerts,
        events=events,
        raw=dict(state),
        timestamp=now,
    )


class MinecraftAdapter(GameAdapter):
    """Listens for client-side Minecraft mod UDP packets on 127.0.0.1:47722."""

    game_id = "minecraft"
    display_name = "Minecraft"
    priority = 45

    def __init__(self, config: dict[str, Any], bus: EventBus) -> None:
        super().__init__(config, bus)
        adapters_cfg = config.get("adapters") if isinstance(config.get("adapters"), dict) else {}
        mc_cfg = adapters_cfg.get("minecraft") if isinstance(adapters_cfg.get("minecraft"), dict) else {}

        self.enabled = bool(mc_cfg.get("enabled", False))
        self.priority = int(mc_cfg.get("priority", 45))
        self.udp_host = str(mc_cfg.get("udp_host", "127.0.0.1"))
        self.udp_port = int(mc_cfg.get("udp_port", 47722))

        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._packets_received = 0
        self._last_packet_at = 0.0

    def start(self) -> None:
        if not self.enabled:
            return
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.bind((self.udp_host, self.udp_port))
        self._sock.settimeout(0.5)
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="adapter-minecraft", daemon=True)
        self._thread.start()
        log.info("Minecraft adapter listening on UDP %s:%d", self.udp_host, self.udp_port)

    def stop(self) -> None:
        self._stop.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None

    def _loop(self) -> None:
        while not self._stop.is_set() and self._sock is not None:
            try:
                raw, _ = self._sock.recvfrom(8192)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                payload = json.loads(raw.decode("utf-8"))
                if isinstance(payload, dict):
                    self._packets_received += 1
                    self._last_packet_at = time.monotonic()
                    self.simulate(payload)
            except Exception:
                continue

    def simulate(self, payload: dict[str, Any]) -> None:
        self.bus.publish(normalize_minecraft_packet(payload, adapter_priority=self.priority, config=self.config))

    def get_scenarios(self) -> list[dict[str, Any]]:
        return MINECRAFT_SCENARIOS

    def get_events(self) -> list[dict[str, str]]:
        return MINECRAFT_EVENTS

    def status(self) -> dict[str, Any]:
        base = super().status()
        base.update(
            {
                "endpoint": f"udp://{self.udp_host}:{self.udp_port}",
                "packets_received": self._packets_received,
                "last_packet_age_s": round(time.monotonic() - self._last_packet_at, 2) if self._last_packet_at else None,
            }
        )
        return base
