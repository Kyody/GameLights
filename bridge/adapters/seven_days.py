"""7 Days to Die UDP telemetry adapter (preserves all 11 original priority effects)."""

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

SEVEN_DAYS_SCENARIOS: list[dict[str, Any]] = [
    {"id": "forest_day", "label": "Pine Forest Day", "danger": False, "payload": {"in_game": True, "day": 3, "hour": 11, "minute": 30, "biome": "pine_forest", "health_pct": 1.0}},
    {"id": "dusk", "label": "Dusk", "danger": False, "payload": {"in_game": True, "day": 3, "hour": 19, "minute": 45, "biome": "pine_forest", "health_pct": 1.0}},
    {"id": "night", "label": "Night", "danger": False, "payload": {"in_game": True, "day": 3, "hour": 23, "minute": 15, "biome": "pine_forest", "health_pct": 1.0}},
    {"id": "desert", "label": "Desert Day", "danger": False, "payload": {"in_game": True, "day": 4, "hour": 13, "minute": 0, "biome": "desert", "health_pct": 1.0}},
    {"id": "snow", "label": "Snow Biome", "danger": False, "payload": {"in_game": True, "day": 5, "hour": 12, "minute": 0, "biome": "snow", "snowfall": 0.65, "health_pct": 1.0}},
    {"id": "burnt", "label": "Burnt Forest", "danger": False, "payload": {"in_game": True, "day": 6, "hour": 14, "minute": 0, "biome": "burnt_forest", "health_pct": 1.0}},
    {"id": "wasteland", "label": "Wasteland", "danger": False, "payload": {"in_game": True, "day": 6, "hour": 15, "minute": 0, "biome": "wasteland", "health_pct": 1.0}},
    {"id": "storm", "label": "Storm + Lightning", "danger": False, "payload": {"in_game": True, "day": 5, "hour": 15, "minute": 20, "biome": "pine_forest", "is_storm": True, "rainfall": 0.85, "health_pct": 1.0}},
    {"id": "bm_warning", "label": "Horde Warning", "danger": True, "payload": {"in_game": True, "day": 7, "hour": 20, "minute": 30, "biome": "pine_forest", "is_blood_moon_day": True, "health_pct": 1.0}},
    {"id": "blood_moon", "label": "Blood Moon!", "danger": True, "payload": {"in_game": True, "day": 7, "hour": 22, "minute": 45, "biome": "pine_forest", "is_blood_moon_day": True, "is_blood_moon": True, "zombies_targeted": 3, "health_pct": 0.72}},
    {"id": "aggro", "label": "Zombie Aggro", "danger": True, "payload": {"in_game": True, "day": 3, "hour": 18, "minute": 0, "biome": "pine_forest", "zombies_targeted": 2, "zombies_alerted": 3, "health_pct": 0.85}},
    {"id": "damage", "label": "Damage Flash", "danger": True, "payload": {"in_game": True, "day": 3, "hour": 18, "minute": 0, "biome": "pine_forest", "took_damage": True, "damage_amount": 18, "health_pct": 0.68}},
    {"id": "low_hp", "label": "Low Health", "danger": True, "payload": {"in_game": True, "day": 3, "hour": 21, "minute": 0, "biome": "pine_forest", "health_pct": 0.19}},
    {"id": "infected", "label": "Infected", "danger": False, "payload": {"in_game": True, "day": 4, "hour": 10, "minute": 0, "biome": "pine_forest", "infected": True, "infection_pct": 0.32, "health_pct": 0.88}},
    {"id": "bleeding", "label": "Bleeding", "danger": True, "payload": {"in_game": True, "day": 4, "hour": 16, "minute": 0, "biome": "desert", "bleeding": True, "health_pct": 0.62}},
    {"id": "death", "label": "Death Screen", "danger": True, "payload": {"in_game": True, "day": 7, "hour": 23, "minute": 12, "biome": "pine_forest", "is_dead": True, "health_pct": 0.0}},
]


def _normalize_biome(raw: str | None) -> str:
    if not raw:
        return "unknown"
    b = raw.strip().lower()
    if "burnt" in b:
        return "burnt_forest"
    if "pine" in b or "forest" in b:
        return "pine_forest"
    if "desert" in b:
        return "desert"
    if "snow" in b or "winter" in b:
        return "snow"
    if "waste" in b:
        return "wasteland"
    return "unknown"


def _time_period(time_hours: float) -> str:
    if time_hours < 4.5 or time_hours >= 22.0:
        return "night"
    if time_hours < 6.5:
        return "dawn"
    if time_hours >= 19.5:
        return "dusk"
    return "day"


def normalize_7d2d_packet(
    state: dict[str, Any],
    config: dict[str, Any] | None = None,
    adapter_priority: int = 50,
    now: float | None = None,
) -> NormalizedState:
    """Convert a raw 7D2D mod UDP JSON packet into a game-agnostic NormalizedState."""
    now = time.monotonic() if now is None else now
    effects = (config or {}).get("effects", {})

    if not state or not state.get("in_game", False):
        return NormalizedState(
            game="7d2d",
            display_name="7 Days to Die",
            active=False,
            priority=adapter_priority,
            ambient=AmbientState(period="idle", label="Waiting for 7 Days to Die"),
            raw=dict(state or {}),
            timestamp=now,
        )

    day = int(state.get("day", 1))
    hour = int(state.get("hour", 12))
    minute = int(state.get("minute", 0))
    time_hours = hour + minute / 60.0
    biome = _normalize_biome(state.get("biome"))
    period = _time_period(time_hours)

    rainfall = float(state.get("rainfall", 0.0))
    snowfall = float(state.get("snowfall", 0.0))
    is_storm = bool(state.get("is_storm", False))

    weather = "clear"
    weather_intensity = 0.0
    if is_storm:
        weather = "storm"
        weather_intensity = max(0.7, rainfall)
    elif snowfall > 0.2:
        weather = "snow"
        weather_intensity = snowfall
    elif rainfall > 0.2:
        weather = "rain"
        weather_intensity = rainfall

    biome_label = biome.replace("_", " ").title()
    ambient = AmbientState(
        period=period,
        time_hours=time_hours,
        day=day,
        theme=biome,
        weather=weather,
        weather_intensity=weather_intensity,
        label=f"{biome_label} • {period.title()} (Day {day}, {hour:02d}:{minute:02d})",
    )

    alerts: list[Alert] = []
    events: list[Event] = []

    # 1. Death screen (priority 100)
    if state.get("is_dead"):
        alerts.append(
            Alert(
                id="death",
                priority=100,
                kind="death",
                label="You Died",
                color_key="death",
                animated=True,
            )
        )

    # 2. One-shot damage hit flash (priority 95)
    if state.get("took_damage"):
        dur = float(effects.get("damage_flash_seconds", 0.45))
        events.append(
            Event(
                id="damage_flash",
                priority=95,
                duration_s=dur,
                color_key="damage_flash",
                label="Taking Damage!",
                timestamp=now,
            )
        )

    # 3. On fire (priority 90)
    if state.get("on_fire"):
        alerts.append(
            Alert(
                id="on_fire",
                priority=90,
                kind="flicker",
                label="On Fire!",
                color_key="on_fire",
                animated=True,
            )
        )

    health_pct = float(state.get("health_pct", 1.0))
    low_hp_thresh = float(effects.get("low_health_threshold", 0.35))
    is_blood_moon = bool(state.get("is_blood_moon", False))
    is_blood_moon_day = bool(state.get("is_blood_moon_day", False))
    zombies_targeted = int(state.get("zombies_targeted", 0))
    zombies_alerted = int(state.get("zombies_alerted", 0))
    infected = bool(state.get("infected", False))
    bleeding = bool(state.get("bleeding", False))

    # 4. Blood Moon Horde Night active (priority 85)
    if is_blood_moon:
        speed = float(effects.get("blood_moon_pulse_speed", 2.4))
        reason = f"BLOOD MOON ({zombies_targeted} targeting)" if zombies_targeted > 0 else "BLOOD MOON ACTIVE"
        alerts.append(
            Alert(
                id="blood_moon",
                priority=85,
                kind="blood_moon",
                label=reason,
                color_key="blood_moon",
                speed=speed,
                intensity=1.0 if zombies_targeted > 0 else 0.7,
                metadata={"zombies_targeted": zombies_targeted},
                animated=True,
            )
        )

    # 5. Low health heartbeat (priority 80)
    if health_pct <= low_hp_thresh:
        speed = float(effects.get("heartbeat_speed", 3.8))
        severity = 1.0 - (health_pct / max(0.01, low_hp_thresh))
        alerts.append(
            Alert(
                id="low_health",
                priority=80,
                kind="heartbeat",
                label=f"Low Health ({int(health_pct * 100)}%)",
                color_key="low_health",
                speed=speed,
                intensity=max(0.0, min(1.0, severity)),
                metadata={"health_pct": health_pct},
                animated=True,
            )
        )

    # 6. Zombie aggro (priority 70)
    if zombies_targeted > 0:
        intensity = min(1.0, 0.55 + zombies_targeted * 0.18)
        alerts.append(
            Alert(
                id="aggro",
                priority=70,
                kind="aggro",
                label=f"Zombie Aggro ({zombies_targeted})",
                color_key="aggro",
                intensity=intensity,
                # Keep pulse cadence Feit/Tuya-friendly so each trough/peak renders clearly.
                speed=1.9 + min(1.3, (zombies_targeted - 1) * 0.35),
                metadata={"zombies_targeted": zombies_targeted},
                animated=True,
            )
        )

    # 7. Bleeding drip pulse (priority 65)
    if bleeding:
        alerts.append(
            Alert(
                id="bleeding",
                priority=65,
                kind="bleeding",
                label="Bleeding",
                color_key="bleeding",
                speed=2.8,
                animated=True,
            )
        )

    # 8. Blood Moon Day approaching — amber pulsing alert (priority 60)
    warn_hour = float(effects.get("blood_moon_warning_hour", 16))
    if is_blood_moon_day and warn_hour <= time_hours < 22.5:
        ramp = max(0.0, min(1.0, (time_hours - warn_hour) / max(0.5, 22.0 - warn_hour)))
        alerts.append(
            Alert(
                id="blood_moon_warning",
                priority=60,
                kind="warning_amber",
                label=f"Horde Night Approaching ({hour:02d}:{minute:02d})",
                color_key="blood_moon_warning",
                intensity=ramp,
                speed=0.95 + ramp * 0.75,
                animated=True,
            )
        )

    # 9. Infection toxic tint (priority 50)
    if infected:
        inf_pct = max(0.15, float(state.get("infection_pct", 0.25)))
        alerts.append(
            Alert(
                id="infected",
                priority=50,
                kind="infected",
                label="Infected",
                color_key="infected",
                intensity=inf_pct,
                speed=1.1,
                animated=True,
            )
        )

    # 10. Storm / lightning (priority 40; lightning event hits 45 inside engine)
    if is_storm:
        alerts.append(
            Alert(
                id="storm",
                priority=40,
                kind="storm",
                label=f"Storm ({biome})",
                color_key="storm",
                intensity=weather_intensity,
                metadata={"lightning_chance_per_sec": float(effects.get("lightning_chance_per_sec", 0.14))},
                animated=True,
            )
        )

    raw_copy = dict(state)
    raw_copy["zombies_alerted"] = zombies_alerted
    return NormalizedState(
        game="7d2d",
        display_name="7 Days to Die",
        active=True,
        priority=adapter_priority,
        ambient=ambient,
        alerts=alerts,
        events=events,
        raw=raw_copy,
        timestamp=now,
    )


class SevenDaysAdapter(GameAdapter):
    """Listens for 7D2D mod UDP packets on 127.0.0.1:47720 and publishes NormalizedState."""

    game_id = "7d2d"
    display_name = "7 Days to Die"
    priority = 50

    def __init__(self, config: dict[str, Any], bus: EventBus) -> None:
        super().__init__(config, bus)
        adapters_cfg = config.get("adapters") if isinstance(config.get("adapters"), dict) else {}
        sd_cfg = adapters_cfg.get("7d2d") if isinstance(adapters_cfg.get("7d2d"), dict) else {}

        self.enabled = bool(sd_cfg.get("enabled", True))
        self.priority = int(sd_cfg.get("priority", 50))
        self.udp_host = str(sd_cfg.get("udp_host", config.get("udp_host", "127.0.0.1")))
        self.udp_port = int(sd_cfg.get("udp_port", config.get("udp_port", 47720)))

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
        self._thread = threading.Thread(target=self._loop, name="adapter-7d2d", daemon=True)
        self._thread.start()
        log.info("7D2D adapter listening on UDP %s:%d", self.udp_host, self.udp_port)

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
        norm = normalize_7d2d_packet(payload, config=self.config, adapter_priority=self.priority)
        self.bus.publish(norm)

    def get_scenarios(self) -> list[dict[str, Any]]:
        return SEVEN_DAYS_SCENARIOS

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
