"""Animal Crossing (Dolphin Emulator) adapter.

Connects to a running Dolphin process via the optional `dolphin-memory-engine`
package (`pip install dolphin-memory-engine`) to read live town time/weather for
Animal Crossing (GameCube NTSC-U `GAFE01`), with full simulator support.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

from core.bus import EventBus
from core.schema import Alert, AmbientState, Event, NormalizedState

from .base import GameAdapter

log = logging.getLogger("lightsync")

AC_EVENTS: list[dict[str, str]] = [
    {"id": "ac_fish_bite", "label": "AC: Fish Bite Flash"},
    {"id": "ac_storm", "label": "AC: Thunderstorm"},
    {"id": "ac_kk", "label": "AC: K.K. Slider"},
]

AC_SCENARIOS: list[dict[str, Any]] = [
    {"id": "ac_morning", "label": "Sunny Morning", "danger": False, "payload": {"in_game": True, "hour": 9, "minute": 30, "weather": "clear", "season": "spring"}},
    {"id": "ac_golden", "label": "Golden Hour", "danger": False, "payload": {"in_game": True, "hour": 17, "minute": 45, "weather": "clear", "season": "summer"}},
    {"id": "ac_night", "label": "Starlight Night", "danger": False, "payload": {"in_game": True, "hour": 23, "minute": 15, "weather": "clear", "season": "summer"}},
    {"id": "ac_blossom", "label": "Cherry Blossom", "danger": False, "payload": {"in_game": True, "hour": 14, "minute": 0, "weather": "cherry_blossom", "season": "spring"}},
    {"id": "ac_rain", "label": "Rainy Day", "danger": False, "payload": {"in_game": True, "hour": 13, "minute": 0, "weather": "rain", "season": "spring"}},
    {"id": "ac_snow", "label": "Snowfall", "danger": False, "payload": {"in_game": True, "hour": 15, "minute": 0, "weather": "snow", "season": "winter"}},
    {"id": "ac_storm", "label": "Thunderstorm", "danger": False, "payload": {"in_game": True, "hour": 16, "minute": 30, "weather": "storm", "season": "summer"}},
    {"id": "ac_kk", "label": "K.K. Slider", "danger": False, "payload": {"in_game": True, "hour": 20, "minute": 30, "weather": "clear", "event": "kk_slider", "season": "spring"}},
    {"id": "ac_fish_bite", "label": "Fish Bite!", "danger": True, "payload": {"in_game": True, "hour": 11, "minute": 16, "season": "winter", "fish_bite": True}},
]

# US GameCube Animal Crossing (GAFE01) and Animal Crossing Deluxe (GADEXX) RTC addresses.
GAME_ID_ADDR = 0x80000000
GAFE01_HOUR_ADDR = 0x8127F1F3
GAFE01_MINUTE_ADDR = 0x8127F1F2
GAFE01_MONTH_ADDR = 0x8127F1F5

# Verified live on GADEXX: lbRTC_time_t = [sec, min, hour, weekday, day, month, year_hi, year_lo]
GADEXX_RTC_ADDR = 0x80E510EC
# Verified live on GADEXX: 0=floating, 1=nibble, 9=real bite!
GADEXX_FISH_BITE_ADDR = 0x80EC269F


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _lerp_rgb(c1: tuple[int, int, int], c2: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        max(0, min(255, int(round(_lerp(c1[0], c2[0], t))))),
        max(0, min(255, int(round(_lerp(c1[1], c2[1], t))))),
        max(0, min(255, int(round(_lerp(c1[2], c2[2], t))))),
    )


def _season_for_month(month: int) -> str:
    if month in (3, 4, 5):
        return "spring"
    if month in (6, 7, 8):
        return "summer"
    if month in (9, 10, 11):
        return "autumn"
    return "winter"


def normalize_ac_dolphin_state(
    payload: dict[str, Any],
    adapter_priority: int = 30,
    config: dict[str, Any] | None = None,
    now: float | None = None,
) -> NormalizedState:
    now = time.monotonic() if now is None else now
    toggles = (config or {}).get("event_toggles", {}) if isinstance((config or {}).get("event_toggles"), dict) else {}

    def on(eid: str) -> bool:
        return bool(toggles.get(eid, True))
    if not payload or not payload.get("in_game", False):
        return NormalizedState(
            game="animal_crossing",
            display_name="Animal Crossing (Dolphin)",
            active=False,
            priority=adapter_priority,
            ambient=AmbientState(period="idle", label="Waiting for Dolphin"),
            raw=dict(payload or {}),
            timestamp=now,
        )

    hour = int(payload.get("hour", 12)) % 24
    minute = int(payload.get("minute", 0)) % 60
    time_hours = hour + minute / 60.0
    season = str(payload.get("season", "spring")).lower()
    weather_raw = str(payload.get("weather", "clear")).lower()
    event = str(payload.get("event", "")).lower()

    season_day = {
        "spring": (195, 240, 210),
        "summer": (255, 232, 165),
        "autumn": (255, 198, 125),
        "winter": (195, 226, 255),
    }.get(season, (255, 235, 185))

    if 5.0 <= time_hours < 8.0:
        t = (time_hours - 5.0) / 3.0
        rgb_hint, bri_hint, period = _lerp_rgb((255, 200, 170), season_day, t), _lerp(0.45, 0.90, t), "dawn"
    elif 8.0 <= time_hours < 16.0:
        rgb_hint, bri_hint, period = season_day, 0.95, "day"
    elif 16.0 <= time_hours < 19.0:
        t = (time_hours - 16.0) / 3.0
        rgb_hint, bri_hint, period = _lerp_rgb(season_day, (255, 152, 95), t), _lerp(0.92, 0.72, t), "dusk"
    elif 19.0 <= time_hours < 22.0:
        t = (time_hours - 19.0) / 3.0
        rgb_hint, bri_hint, period = _lerp_rgb((255, 152, 95), (135, 118, 205), t), _lerp(0.70, 0.45, t), "dusk"
    else:
        rgb_hint, bri_hint, period = (48, 72, 148), 0.35, "night"

    weather = "clear"
    weather_intensity = 0.0
    alerts: list[Alert] = []
    events: list[Event] = []
    extra = ""
    if on("ac_fish_bite") and payload.get("fish_bite"):
        events.append(
            Event(
                id="fish_bite",
                priority=95,
                duration_s=0.65,
                rgb=(255, 0, 15),
                label="Fish Bite!",
                timestamp=now,
            )
        )
    if weather_raw == "cherry_blossom":
        rgb_hint, bri_hint, extra = (255, 178, 204), 0.85, " • Cherry Blossom"
    elif weather_raw == "rain":
        weather, weather_intensity, extra = "rain", 0.65, " • Rain"
    elif weather_raw == "snow":
        weather, weather_intensity, extra = "snow", 0.70, " • Snow"
    elif weather_raw == "storm":
        weather, weather_intensity, extra = "storm", 0.85, " • Storm"
        if on("ac_storm"):
            alerts.append(Alert(id="ac_storm", priority=40, kind="storm", label=f"Town Thunderstorm ({hour:02d}:{minute:02d})", color_key="storm", intensity=0.85, metadata={"lightning_chance_per_sec": 0.10}, animated=True))

    if on("ac_kk") and event == "kk_slider":
        alerts.append(Alert(id="ac_kk", priority=38, kind="pulse", label="K.K. Slider Concert", rgb=(235, 130, 195), intensity=0.72, speed=1.1, animated=True))

    return NormalizedState(
        game="animal_crossing",
        display_name="Animal Crossing (Dolphin)",
        active=True,
        priority=adapter_priority,
        ambient=AmbientState(
            period=period,
            time_hours=time_hours,
            theme=season,
            weather=weather,
            weather_intensity=weather_intensity,
            rgb_hint=rgb_hint,
            brightness_hint=bri_hint,
            label=f"Animal Crossing • {season.title()} {period.title()} ({hour:02d}:{minute:02d}){extra}",
        ),
        alerts=alerts,
        events=events,
        raw=dict(payload),
        timestamp=now,
    )


class AnimalCrossingDolphinAdapter(GameAdapter):
    """Hooks Dolphin Emulator memory when `dolphin-memory-engine` is installed."""

    game_id = "animal_crossing"
    display_name = "Animal Crossing (Dolphin)"
    priority = 30

    def __init__(self, config: dict[str, Any], bus: EventBus) -> None:
        super().__init__(config, bus)
        adapters_cfg = config.get("adapters") if isinstance(config.get("adapters"), dict) else {}
        ac_cfg = adapters_cfg.get("animal_crossing") if isinstance(adapters_cfg.get("animal_crossing"), dict) else {}

        self.enabled = bool(ac_cfg.get("enabled", False))
        self.priority = int(ac_cfg.get("priority", 30))
        self.poll_seconds = max(0.5, float(ac_cfg.get("poll_seconds", 2.0)))

        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._dme_available = False
        self._hooked = False
        self._was_fish_bite = False

    def start(self) -> None:
        if not self.enabled:
            return
        try:
            import dolphin_memory_engine  # type: ignore  # noqa: F401
            self._dme_available = True
        except ImportError:
            self._dme_available = False
            log.info("Animal Crossing adapter enabled without `dolphin-memory-engine` (simulator buttons still work).")
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="adapter-ac-dolphin", daemon=True)
        self._thread.start()
        log.info("Animal Crossing (Dolphin) adapter watching for Dolphin Emulator...")

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        import dolphin_memory_engine as dme  # type: ignore

        last_rtc_publish = 0.0
        while not self._stop.is_set():
            sleep_s = self.poll_seconds
            try:
                if not dme.is_hooked():
                    dme.hook()
                    self._hooked = dme.is_hooked()
                if dme.is_hooked():
                    game_id = bytes(dme.read_bytes(GAME_ID_ADDR, 6)).decode("ascii", errors="ignore")
                    if game_id.startswith("GADE"):
                        # Poll fish-bite flag at 50 Hz (1-byte read, near-zero CPU) for instant response.
                        # Trigger on >= 2 (real bite = 9) so small nibbles (1) do not false-trigger.
                        sleep_s = 0.02
                        fish_bite_now = int(dme.read_byte(GADEXX_FISH_BITE_ADDR)) >= 2
                        fish_bite_edge = fish_bite_now and not self._was_fish_bite
                        self._was_fish_bite = fish_bite_now

                        now_m = time.monotonic()
                        if fish_bite_edge or (now_m - last_rtc_publish) >= self.poll_seconds:
                            last_rtc_publish = now_m
                            rtc = bytes(dme.read_bytes(GADEXX_RTC_ADDR, 8))
                            if any(rtc):
                                minute = int(rtc[1]) % 60
                                hour = int(rtc[2]) % 24
                                month = max(1, min(12, int(rtc[5])))
                                self.simulate(
                                    {
                                        "in_game": True,
                                        "hour": hour,
                                        "minute": minute,
                                        "season": _season_for_month(month),
                                        "weather": "clear",
                                        "fish_bite": fish_bite_edge,
                                    }
                                )
                    elif game_id == "GAFE01":
                        hour = int(dme.read_byte(GAFE01_HOUR_ADDR)) % 24
                        minute = int(dme.read_byte(GAFE01_MINUTE_ADDR)) % 60
                        month = max(1, min(12, int(dme.read_byte(GAFE01_MONTH_ADDR))))
                        if month >= 1 and (hour or minute):
                            self.simulate(
                                {
                                    "in_game": True,
                                    "hour": hour,
                                    "minute": minute,
                                    "season": _season_for_month(month),
                                    "weather": "clear",
                                }
                            )
            except Exception:
                self._hooked = False
            self._stop.wait(sleep_s)

    def simulate(self, payload: dict[str, Any]) -> None:
        self.bus.publish(normalize_ac_dolphin_state(payload, adapter_priority=self.priority, config=self.config))

    def get_scenarios(self) -> list[dict[str, Any]]:
        return AC_SCENARIOS

    def get_events(self) -> list[dict[str, str]]:
        return AC_EVENTS

    def status(self) -> dict[str, Any]:
        base = super().status()
        ep = "Dolphin RAM (connected)" if self._hooked else ("Dolphin RAM (waiting)" if self._dme_available else "Dolphin (install dolphin-memory-engine)")
        base.update({"endpoint": ep})
        return base
