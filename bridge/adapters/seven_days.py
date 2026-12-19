"""7 Days to Die UDP telemetry adapter with per-event on/off toggles."""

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

# Master catalog of toggleable 7 Days to Die events (id, display label).
SEVEN_DAYS_EVENTS: list[dict[str, str]] = [
    {"id": "death", "label": "Death Screen"},
    {"id": "damage_flash", "label": "Damage Hit Flash"},
    {"id": "on_fire", "label": "On Fire"},
    {"id": "blood_moon", "label": "Blood Moon Active"},
    {"id": "low_health", "label": "Low Health Heartbeat"},
    {"id": "screamer", "label": "Screamer Nearby"},
    {"id": "radiated_feral", "label": "Radiated / Feral Nearby"},
    {"id": "aggro", "label": "Zombie Aggro"},
    {"id": "bleeding", "label": "Bleeding"},
    {"id": "blood_moon_warning", "label": "Horde Night Warning"},
    {"id": "injury", "label": "Broken Leg / Concussion"},
    {"id": "infected", "label": "Infection"},
    {"id": "freezing", "label": "Freezing"},
    {"id": "overheating", "label": "Overheating"},
    {"id": "supply_drop", "label": "Supply Drop Nearby"},
    {"id": "storm", "label": "Storm / Lightning"},
    {"id": "trader_closing", "label": "Trader Closing (21:40)"},
    {"id": "healing", "label": "Actively Healing"},
    {"id": "dehydrated", "label": "Dehydrated"},
    {"id": "starving", "label": "Starving"},
    {"id": "low_stamina", "label": "Low Stamina"},
    {"id": "encumbered", "label": "Encumbered"},
    {"id": "in_vehicle", "label": "Driving Vehicle"},
    {"id": "stealth", "label": "Stealth / Crouching"},
]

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
    {"id": "screamer", "label": "Screamer!", "danger": True, "payload": {"in_game": True, "day": 5, "hour": 18, "minute": 0, "biome": "pine_forest", "screamer_nearby": True, "health_pct": 0.9}},
    {"id": "radiated", "label": "Radiated / Feral", "danger": True, "payload": {"in_game": True, "day": 8, "hour": 15, "minute": 0, "biome": "wasteland", "radiated_nearby": True, "health_pct": 0.9}},
    {"id": "aggro", "label": "Zombie Aggro", "danger": True, "payload": {"in_game": True, "day": 3, "hour": 18, "minute": 0, "biome": "pine_forest", "zombies_targeted": 2, "zombies_alerted": 3, "health_pct": 0.85}},
    {"id": "damage", "label": "Damage Flash", "danger": True, "payload": {"in_game": True, "day": 3, "hour": 18, "minute": 0, "biome": "pine_forest", "took_damage": True, "damage_amount": 18, "health_pct": 0.68}},
    {"id": "low_hp", "label": "Low Health", "danger": True, "payload": {"in_game": True, "day": 3, "hour": 21, "minute": 0, "biome": "pine_forest", "health_pct": 0.19}},
    {"id": "injury", "label": "Broken Leg", "danger": True, "payload": {"in_game": True, "day": 3, "hour": 14, "minute": 0, "biome": "pine_forest", "injury": True, "health_pct": 0.7}},
    {"id": "infected", "label": "Infected", "danger": False, "payload": {"in_game": True, "day": 4, "hour": 10, "minute": 0, "biome": "pine_forest", "infected": True, "infection_pct": 0.32, "health_pct": 0.88}},
    {"id": "bleeding", "label": "Bleeding", "danger": True, "payload": {"in_game": True, "day": 4, "hour": 16, "minute": 0, "biome": "desert", "bleeding": True, "health_pct": 0.62}},
    {"id": "freezing", "label": "Freezing", "danger": False, "payload": {"in_game": True, "day": 4, "hour": 12, "minute": 0, "biome": "snow", "freezing": True, "health_pct": 0.85}},
    {"id": "overheating", "label": "Overheating", "danger": False, "payload": {"in_game": True, "day": 4, "hour": 12, "minute": 0, "biome": "desert", "overheating": True, "health_pct": 0.85}},
    {"id": "healing", "label": "Healing", "danger": False, "payload": {"in_game": True, "day": 4, "hour": 12, "minute": 0, "biome": "pine_forest", "healing": True, "health_pct": 0.75}},
    {"id": "supply_drop", "label": "Supply Drop", "danger": False, "payload": {"in_game": True, "day": 4, "hour": 12, "minute": 0, "biome": "pine_forest", "supply_drop": True, "health_pct": 1.0}},
    {"id": "trader_closing", "label": "Trader Closing", "danger": False, "payload": {"in_game": True, "day": 4, "hour": 21, "minute": 45, "biome": "pine_forest", "health_pct": 1.0}},
    {"id": "in_vehicle", "label": "Vehicle", "danger": False, "payload": {"in_game": True, "day": 4, "hour": 12, "minute": 0, "biome": "pine_forest", "in_vehicle": True, "health_pct": 1.0}},
    {"id": "stealth", "label": "Stealth", "danger": False, "payload": {"in_game": True, "day": 4, "hour": 20, "minute": 0, "biome": "pine_forest", "crouching": True, "health_pct": 1.0}},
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
    cfg = config or {}
    effects = cfg.get("effects", {})
    toggles = cfg.get("event_toggles", {}) if isinstance(cfg.get("event_toggles"), dict) else {}

    def on(event_id: str) -> bool:
        return bool(toggles.get(event_id, True))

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

    if on("death") and state.get("is_dead"):
        alerts.append(Alert(id="death", priority=100, kind="death", label="You Died", color_key="death", animated=True))

    if on("damage_flash") and state.get("took_damage"):
        dur = float(effects.get("damage_flash_seconds", 0.45))
        events.append(Event(id="damage_flash", priority=95, duration_s=dur, color_key="damage_flash", label="Taking Damage!", timestamp=now))

    if on("on_fire") and state.get("on_fire"):
        alerts.append(Alert(id="on_fire", priority=90, kind="flicker", label="On Fire!", color_key="on_fire", animated=True))

    health_pct = float(state.get("health_pct", 1.0))
    low_hp_thresh = float(effects.get("low_health_threshold", 0.35))
    is_blood_moon = bool(state.get("is_blood_moon", False))
    is_blood_moon_day = bool(state.get("is_blood_moon_day", False))
    zombies_targeted = int(state.get("zombies_targeted", 0))
    zombies_alerted = int(state.get("zombies_alerted", 0))
    infected = bool(state.get("infected", False))
    bleeding = bool(state.get("bleeding", False))

    if on("blood_moon") and is_blood_moon:
        speed = float(effects.get("blood_moon_pulse_speed", 2.4))
        reason = f"BLOOD MOON ({zombies_targeted} targeting)" if zombies_targeted > 0 else "BLOOD MOON ACTIVE"
        alerts.append(Alert(id="blood_moon", priority=85, kind="blood_moon", label=reason, color_key="blood_moon", speed=speed, intensity=1.0 if zombies_targeted > 0 else 0.7, metadata={"zombies_targeted": zombies_targeted}, animated=True))

    if on("low_health") and health_pct <= low_hp_thresh:
        speed = float(effects.get("heartbeat_speed", 3.8))
        severity = 1.0 - (health_pct / max(0.01, low_hp_thresh))
        alerts.append(Alert(id="low_health", priority=80, kind="heartbeat", label=f"Low Health ({int(health_pct * 100)}%)", color_key="low_health", speed=speed, intensity=max(0.0, min(1.0, severity)), metadata={"health_pct": health_pct}, animated=True))

    if on("screamer") and state.get("screamer_nearby"):
        alerts.append(Alert(id="screamer", priority=76, kind="pulse", label="Screamer Nearby!", rgb=(220, 40, 255), intensity=0.95, speed=2.6, animated=True))

    if on("radiated_feral") and (state.get("radiated_nearby") or state.get("feral_nearby")):
        label = "Radiated Zombie Nearby" if state.get("radiated_nearby") else "Feral Zombie Nearby"
        rgb = (135, 255, 25) if state.get("radiated_nearby") else (255, 55, 110)
        alerts.append(Alert(id="radiated_feral", priority=73, kind="pulse", label=label, rgb=rgb, intensity=0.9, speed=2.1, animated=True))

    if on("aggro") and zombies_targeted > 0:
        intensity = min(1.0, 0.55 + zombies_targeted * 0.18)
        alerts.append(Alert(id="aggro", priority=70, kind="aggro", label=f"Zombie Aggro ({zombies_targeted})", color_key="aggro", intensity=intensity, speed=1.9 + min(1.3, (zombies_targeted - 1) * 0.35), metadata={"zombies_targeted": zombies_targeted}, animated=True))

    if on("bleeding") and bleeding:
        alerts.append(Alert(id="bleeding", priority=65, kind="bleeding", label="Bleeding", color_key="bleeding", speed=2.8, animated=True))

    warn_hour = float(effects.get("blood_moon_warning_hour", 16))
    if on("blood_moon_warning") and is_blood_moon_day and warn_hour <= time_hours < 22.5:
        ramp = max(0.0, min(1.0, (time_hours - warn_hour) / max(0.5, 22.0 - warn_hour)))
        alerts.append(Alert(id="blood_moon_warning", priority=60, kind="warning_amber", label=f"Horde Night Approaching ({hour:02d}:{minute:02d})", color_key="blood_moon_warning", intensity=ramp, speed=0.95 + ramp * 0.75, animated=True))

    if on("injury") and state.get("injury"):
        alerts.append(Alert(id="injury", priority=56, kind="pulse", label="Injured (Broken/Concussion)", rgb=(225, 85, 35), intensity=0.72, speed=1.3, animated=True))

    # Ignore leftover cure/healing buffs when actual infection percentage is 0.
    raw_inf_pct = state.get("infection_pct")
    if on("infected") and infected and (raw_inf_pct is None or float(raw_inf_pct) > 0.001):
        inf_pct = max(0.15, float(raw_inf_pct) if raw_inf_pct is not None else 0.25)
        alerts.append(Alert(id="infected", priority=50, kind="infected", label="Infected", color_key="infected", intensity=inf_pct, speed=1.1, animated=True))

    if on("freezing") and state.get("freezing"):
        alerts.append(Alert(id="freezing", priority=48, kind="pulse", label="Freezing!", rgb=(80, 210, 255), intensity=0.85, speed=1.8, animated=True))

    if on("overheating") and state.get("overheating"):
        alerts.append(Alert(id="overheating", priority=47, kind="pulse", label="Overheating!", rgb=(255, 110, 20), intensity=0.85, speed=1.6, animated=True))

    if on("supply_drop") and state.get("supply_drop"):
        alerts.append(Alert(id="supply_drop", priority=44, kind="pulse", label="Supply Drop Nearby!", rgb=(70, 195, 255), intensity=0.9, speed=1.5, animated=True))

    if on("storm") and is_storm:
        alerts.append(Alert(id="storm", priority=40, kind="storm", label=f"Storm ({biome})", color_key="storm", intensity=weather_intensity, metadata={"lightning_chance_per_sec": float(effects.get("lightning_chance_per_sec", 0.14))}, animated=True))

    if on("trader_closing") and hour == 21 and 40 <= minute <= 55:
        alerts.append(Alert(id="trader_closing", priority=36, kind="pulse", label="Trader Closing Soon!", rgb=(255, 180, 45), intensity=0.78, speed=1.4, animated=True))

    if on("healing") and state.get("healing"):
        alerts.append(Alert(id="healing", priority=32, kind="pulse", label="Healing...", rgb=(45, 225, 175), intensity=0.75, speed=1.0, animated=True))

    water_pct = float(state.get("water_pct", 1.0))
    if on("dehydrated") and water_pct < 0.25:
        alerts.append(Alert(id="dehydrated", priority=28, kind="pulse", label=f"Dehydrated ({int(water_pct * 100)}%)", rgb=(210, 155, 45), intensity=0.68, speed=1.1, animated=True))

    food_pct = float(state.get("food_pct", 1.0))
    if on("starving") and food_pct < 0.25:
        alerts.append(Alert(id="starving", priority=27, kind="pulse", label=f"Starving ({int(food_pct * 100)}%)", rgb=(195, 145, 35), intensity=0.66, speed=1.0, animated=True))

    stamina_pct = float(state.get("stamina_pct", 1.0))
    if on("low_stamina") and stamina_pct < 0.15:
        alerts.append(Alert(id="low_stamina", priority=24, kind="pulse", label="Exhausted", rgb=(175, 175, 210), intensity=0.55, speed=2.2, animated=True))

    if on("encumbered") and state.get("encumbered"):
        alerts.append(Alert(id="encumbered", priority=20, kind="solid", label="Encumbered", rgb=(200, 145, 60), intensity=0.62, animated=False))

    if on("in_vehicle") and state.get("in_vehicle"):
        alerts.append(Alert(id="in_vehicle", priority=16, kind="solid", label="Driving Vehicle", rgb=(165, 225, 255), intensity=0.82, animated=False))

    if on("stealth") and state.get("crouching") and zombies_targeted == 0:
        alerts.append(Alert(id="stealth", priority=14, kind="solid", label="Stealth / Hidden", rgb=(65, 75, 185), intensity=0.52, animated=False))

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

    def get_events(self) -> list[dict[str, str]]:
        return SEVEN_DAYS_EVENTS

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
