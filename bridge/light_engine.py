"""Game-agnostic priority-based lighting effect engine."""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass
from typing import Any

from core.schema import Alert, AmbientState, Event, NormalizedState


@dataclass
class LightCommand:
    r: int
    g: int
    b: int
    brightness: int  # 0..100
    state_name: str
    reason: str
    priority: int
    animated: bool = False
    instant: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "r": self.r,
            "g": self.g,
            "b": self.b,
            "hex": f"#{self.r:02x}{self.g:02x}{self.b:02x}",
            "brightness": self.brightness,
            "state": self.state_name,
            "reason": self.reason,
            "priority": self.priority,
        }


def _clamp_byte(v: float) -> int:
    return max(0, min(255, int(round(v))))


def _clamp_int(v: float, lo: int, hi: int) -> int:
    return max(lo, min(hi, int(round(v))))


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _lerp_rgb(
    c1: list[int] | tuple[int, int, int],
    c2: list[int] | tuple[int, int, int],
    t: float,
) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        _clamp_byte(_lerp(c1[0], c2[0], t)),
        _clamp_byte(_lerp(c1[1], c2[1], t)),
        _clamp_byte(_lerp(c1[2], c2[2], t)),
    )


class LightEngine:
    """Evaluates normalized game states into LightCommands."""

    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config
        self.palette = config.get("palette", {})
        self.effects = config.get("effects", {})
        self.max_brightness = int(config.get("max_brightness", 100))
        self.min_brightness = int(config.get("min_brightness", 8))

        self._active_events: list[tuple[float, Event]] = []
        self._lightning_until = 0.0
        self._death_started_at = 0.0
        self._was_death_active = False
        self._last_tick = time.monotonic()

        self.last_normalized: NormalizedState | None = None
        self.last_state: dict[str, Any] = {"in_game": False}
        self.last_packet_time = 0.0

    def _bri(self, pct: float) -> int:
        pct = max(0.0, min(1.0, pct))
        if pct <= 0.0:
            return 0
        return _clamp_int(
            _lerp(self.min_brightness, self.max_brightness, pct),
            self.min_brightness,
            self.max_brightness,
        )

    def _color(self, key: str | None, fallback: tuple[int, int, int]) -> tuple[int, int, int]:
        if key:
            c = self.palette.get(key)
            if isinstance(c, (list, tuple)) and len(c) == 3:
                return (int(c[0]), int(c[1]), int(c[2]))
        return fallback

    def update_normalized(
        self,
        state: NormalizedState | None,
        events: list[Event] | None = None,
        now: float | None = None,
    ) -> None:
        """Accept the winning NormalizedState and newly drained one-shot events from EventBus."""
        now = time.monotonic() if now is None else now
        self.last_normalized = state
        self.last_state = dict(state.raw) if state and state.raw else {"in_game": bool(state and state.active)}
        if state is not None:
            self.last_packet_time = now

        if events:
            for ev in events:
                until = now + max(0.05, float(ev.duration_s))
                self._active_events.append((until, ev))

        # Prune expired events.
        self._active_events = [(u, e) for (u, e) in self._active_events if u > now]

        has_death = bool(state and any(a.kind == "death" for a in state.alerts))
        if has_death and not self._was_death_active:
            self._death_started_at = now
        elif not has_death:
            self._death_started_at = 0.0
        self._was_death_active = has_death

    def update_state(self, state: dict[str, Any], now: float | None = None) -> None:
        """Legacy helper: accepts a raw 7D2D packet dict and normalizes it automatically."""
        from adapters.seven_days import normalize_7d2d_packet

        now = time.monotonic() if now is None else now
        norm = normalize_7d2d_packet(state, config=self.config, now=now)
        self.update_normalized(norm, norm.events, now=now)

    def evaluate(self, now: float | None = None) -> LightCommand:
        now = time.monotonic() if now is None else now
        dt = max(0.0, min(0.5, now - self._last_tick))
        self._last_tick = now

        state = self.last_normalized
        if state is None or not state.active:
            c = self._color("menu", (90, 110, 140))
            return LightCommand(c[0], c[1], c[2], self._bri(0.28), "menu", "Waiting for game...", 0)

        # Prune expired one-shot events on every tick.
        self._active_events = [(u, e) for (u, e) in self._active_events if u > now]

        # Build competing candidates from active alerts + active one-shot events.
        top_alert: Alert | None = max(state.alerts, key=lambda a: a.priority) if state.alerts else None
        top_event: Event | None = (
            max((e for (_, e) in self._active_events), key=lambda e: e.priority)
            if self._active_events
            else None
        )

        # If a one-shot event outranks (or ties) the top alert, render it immediately.
        if top_event is not None and (top_alert is None or top_event.priority >= top_alert.priority):
            c = top_event.rgb or self._color(top_event.color_key, (255, 10, 10))
            return LightCommand(
                c[0],
                c[1],
                c[2],
                self.max_brightness,
                top_event.id,
                top_event.label or top_event.id,
                top_event.priority,
                animated=False,
                instant=True,
            )

        if top_alert is not None:
            return self._render_alert(top_alert, state.ambient, now, dt)

        # Fallback: ambient theme / time / weather.
        return self._render_ambient(state.ambient, state.raw)

    def _render_alert(self, alert: Alert, ambient: AmbientState, now: float, dt: float) -> LightCommand:
        kind = alert.kind
        base = self._ambient_rgb(ambient)

        if kind == "death":
            c = alert.rgb or self._color(alert.color_key or "death", (120, 0, 0))
            elapsed = now - (self._death_started_at or now)
            pulse = 0.15 + 0.20 * (0.5 + 0.5 * math.sin(now * 1.4))
            fade = max(0.18, 1.0 - min(1.0, elapsed / 6.0) * 0.75)
            return LightCommand(c[0], c[1], c[2], self._bri(pulse * fade), alert.id, alert.label or "You Died", alert.priority, animated=True)

        if kind == "flicker":
            flicker = 0.5 + 0.5 * math.sin(now * 14.0) * math.cos(now * 7.3)
            c = _lerp_rgb((255, 55, 0), alert.rgb or self._color(alert.color_key or "on_fire", (255, 120, 0)), flicker)
            return LightCommand(c[0], c[1], c[2], self._bri(0.75 + 0.25 * flicker), alert.id, alert.label or "On Fire!", alert.priority, animated=True)

        if kind == "blood_moon":
            speed = alert.speed or float(self.effects.get("blood_moon_pulse_speed", 2.4))
            targeted = int(alert.metadata.get("zombies_targeted", 0))
            wave = 0.5 + 0.5 * math.sin(now * (speed * 1.9 if targeted > 0 else speed))
            c = _lerp_rgb((110, 0, 10), alert.rgb or self._color(alert.color_key or "blood_moon", (255, 0, 15)), wave)
            bri = 0.45 + 0.55 * wave
            return LightCommand(c[0], c[1], c[2], self._bri(bri), alert.id, alert.label or "BLOOD MOON ACTIVE", alert.priority, animated=True)

        if kind == "heartbeat":
            speed = alert.speed or float(self.effects.get("heartbeat_speed", 3.8))
            phase = (now * speed) % (2.0 * math.pi)
            beat = max(0.0, math.sin(phase)) ** 4 + 0.55 * max(0.0, math.sin(phase - 0.55)) ** 6
            beat = min(1.0, beat)
            c = alert.rgb or self._color(alert.color_key or "low_health", (255, 15, 25))
            severity = max(0.0, min(1.0, alert.intensity))
            bri = 0.25 + 0.70 * beat * (0.65 + 0.35 * severity)
            return LightCommand(c[0], c[1], c[2], self._bri(bri), alert.id, alert.label or "Low Health", alert.priority, animated=True)

        if kind == "aggro":
            intensity = max(0.0, min(1.0, alert.intensity))
            pulse = 0.5 + 0.5 * math.sin(now * (alert.speed or 2.2))
            aggro = alert.rgb or self._color(alert.color_key or "aggro", (255, 45, 0))
            aggro_low = (115, 16, 0)
            c = _lerp_rgb(aggro_low, aggro, 0.25 + 0.75 * pulse)
            bri_lo = 0.18 + 0.06 * intensity
            bri_hi = 0.85 + 0.15 * intensity
            bri = _lerp(bri_lo, bri_hi, pulse)
            return LightCommand(c[0], c[1], c[2], self._bri(bri), alert.id, alert.label or "Aggro", alert.priority, animated=True)

        if kind == "bleeding":
            wave = 0.5 + 0.5 * math.sin(now * (alert.speed or 2.8))
            c = _lerp_rgb(base, alert.rgb or self._color(alert.color_key or "bleeding", (190, 10, 20)), 0.45 + 0.35 * wave)
            return LightCommand(c[0], c[1], c[2], self._bri(0.42 + 0.30 * wave), alert.id, alert.label or "Bleeding", alert.priority, animated=True)

        if kind == "warning_amber":
            ramp = max(0.0, min(1.0, alert.intensity))
            pulse = 0.5 + 0.5 * math.sin(now * (alert.speed or (0.95 + ramp * 0.75)))
            warn = alert.rgb or self._color(alert.color_key or "blood_moon_warning", (255, 120, 0))
            warn_low = (95, 38, 0)
            c = _lerp_rgb(warn_low, warn, 0.25 + 0.75 * pulse)
            bri_lo = 0.22 + 0.06 * ramp
            bri_hi = 0.80 + 0.20 * ramp
            bri = _lerp(bri_lo, bri_hi, pulse)
            return LightCommand(c[0], c[1], c[2], self._bri(bri), alert.id, alert.label or "Warning", alert.priority, animated=True)

        if kind == "infected":
            inf_pct = max(0.15, alert.intensity)
            pulse = 0.5 + 0.5 * math.sin(now * (alert.speed or 1.1))
            c = _lerp_rgb(base, alert.rgb or self._color(alert.color_key or "infected", (110, 220, 40)), 0.35 + 0.45 * min(1.0, inf_pct + 0.25 * pulse))
            return LightCommand(c[0], c[1], c[2], self._bri(0.45 + 0.20 * pulse), alert.id, alert.label or "Infected", alert.priority, animated=True)

        if kind == "storm":
            chance = float(alert.metadata.get("lightning_chance_per_sec", self.effects.get("lightning_chance_per_sec", 0.14)))
            if now >= self._lightning_until and random.random() < chance * dt:
                self._lightning_until = now + 0.16
            if now < self._lightning_until:
                c = self._color("lightning", (235, 245, 255))
                return LightCommand(c[0], c[1], c[2], self.max_brightness, "lightning", "Storm Lightning!", max(45, alert.priority + 5), animated=False, instant=True)
            storm_c = alert.rgb or self._color(alert.color_key or "storm", (70, 115, 185))
            wave = 0.5 + 0.5 * math.sin(now * 1.7)
            return LightCommand(storm_c[0], storm_c[1], storm_c[2], self._bri(0.28 + 0.18 * wave), alert.id, alert.label or "Storm", alert.priority, animated=True)

        # Generic pulse / solid state for future adapters (Discord calls, AC events, MC raids, etc.)
        c = alert.rgb or self._color(alert.color_key, base)
        if kind == "pulse":
            wave = 0.5 + 0.5 * math.sin(now * (alert.speed or 1.8))
            bri = _lerp(0.25, max(0.35, min(1.0, alert.intensity)), wave)
            return LightCommand(c[0], c[1], c[2], self._bri(bri), alert.id, alert.label or alert.id, alert.priority, animated=True)
        return LightCommand(c[0], c[1], c[2], self._bri(max(0.1, min(1.0, alert.intensity))), alert.id, alert.label or alert.id, alert.priority, animated=alert.animated)

    def _render_ambient(self, ambient: AmbientState, raw: dict[str, Any]) -> LightCommand:
        c = self._ambient_rgb(ambient)
        bri_pct = ambient.brightness_hint if ambient.brightness_hint is not None else self._time_brightness(ambient.time_hours)

        if ambient.weather == "snow" and ambient.weather_intensity > 0.2:
            c = _lerp_rgb(c, self._color("snow", (175, 220, 255)), min(0.55, ambient.weather_intensity * 0.65))
        elif ambient.weather == "rain" and ambient.weather_intensity > 0.2:
            c = _lerp_rgb(c, self._color("rain", (90, 140, 200)), min(0.55, ambient.weather_intensity * 0.65))
            bri_pct *= 0.85

        if int(raw.get("zombies_alerted", 0)) > 0:
            c = _lerp_rgb(c, (255, 95, 25), 0.50)

        period = ambient.period or "day"
        label = ambient.label or f"{ambient.theme.replace('_', ' ').title()} • {period.title()}"
        return LightCommand(
            c[0],
            c[1],
            c[2],
            self._bri(bri_pct),
            f"ambient_{period.lower()}",
            label,
            10,
            animated=False,
        )

    def _ambient_rgb(self, ambient: AmbientState) -> tuple[int, int, int]:
        if ambient.rgb_hint is not None:
            base_t = ambient.rgb_hint
        else:
            biomes = self.palette.get("biomes", {})
            base = biomes.get(ambient.theme) or biomes.get("unknown") or [255, 220, 175]
            base_t = (int(base[0]), int(base[1]), int(base[2]))

        time_hours = ambient.time_hours
        dawn = (255, 165, 95)
        dusk = (245, 115, 65)
        night = (35, 52, 115)

        if 6.5 <= time_hours < 18.5:
            return base_t
        if 18.5 <= time_hours < 20.5:
            return _lerp_rgb(base_t, dusk, (time_hours - 18.5) / 2.0)
        if 20.5 <= time_hours < 22.0:
            return _lerp_rgb(dusk, night, (time_hours - 20.5) / 1.5)
        if 4.0 <= time_hours < 6.5:
            t = (time_hours - 4.0) / 2.5
            if t < 0.5:
                return _lerp_rgb(night, dawn, t * 2.0)
            return _lerp_rgb(dawn, base_t, (t - 0.5) * 2.0)
        return night

    @staticmethod
    def _time_brightness(time_hours: float) -> float:
        if 7.0 <= time_hours < 18.5:
            return 0.78
        if 18.5 <= time_hours < 22.0:
            return _lerp(0.78, 0.24, (time_hours - 18.5) / 3.5)
        if 4.0 <= time_hours < 7.0:
            return _lerp(0.24, 0.78, (time_hours - 4.0) / 3.0)
        return 0.22
