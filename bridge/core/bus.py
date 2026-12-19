"""Thread-safe EventBus with active-adapter priority and stale fallback."""

from __future__ import annotations

import threading
import time
from typing import Any

from .schema import Event, NormalizedState


class EventBus:
    """Collects NormalizedState updates from adapters and selects the winning state."""

    def __init__(self, stale_timeout_s: float = 10.0) -> None:
        self.stale_timeout_s = max(1.0, float(stale_timeout_s))
        self._lock = threading.Lock()
        self._states: dict[str, NormalizedState] = {}
        self._pending_events: list[tuple[str, Event]] = []
        self._manual_override: str | None = None

    def publish(self, state: NormalizedState) -> None:
        """Record the latest NormalizedState from an adapter and queue its one-shot events."""
        now = state.timestamp if state.timestamp > 0 else time.monotonic()
        state.timestamp = now
        with self._lock:
            self._states[state.game] = state
            for ev in state.events:
                if ev.timestamp <= 0:
                    ev.timestamp = now
                self._pending_events.append((state.game, ev))

    def clear_adapter(self, game_id: str) -> None:
        """Mark an adapter inactive / remove its cached state."""
        with self._lock:
            self._states.pop(game_id, None)
            self._pending_events = [(g, e) for (g, e) in self._pending_events if g != game_id]

    def set_manual_override(self, game_id: str | None) -> None:
        """Optional manual pin to a specific adapter (None returns to auto priority)."""
        with self._lock:
            self._manual_override = game_id

    def get_active_state(self, now: float | None = None) -> tuple[NormalizedState | None, list[Event]]:
        """Return (winning NormalizedState or None, events drained for that adapter)."""
        now = time.monotonic() if now is None else now
        with self._lock:
            candidates: list[NormalizedState] = []
            for st in self._states.values():
                age = now - st.timestamp
                if not st.active or age > self.stale_timeout_s:
                    continue
                candidates.append(st)

            winner: NormalizedState | None = None
            if self._manual_override:
                for st in candidates:
                    if st.game == self._manual_override:
                        winner = st
                        break

            if winner is None and candidates:
                # Highest adapter priority wins; break ties by most recent timestamp.
                candidates.sort(key=lambda s: (s.priority, s.timestamp), reverse=True)
                winner = candidates[0]

            if winner is None:
                self._pending_events.clear()
                return None, []

            events = [ev for (g, ev) in self._pending_events if g == winner.game]
            self._pending_events.clear()
            return winner, events

    def get_adapter_statuses(self, now: float | None = None) -> list[dict[str, Any]]:
        """Return summary status for every adapter that has published to the bus."""
        now = time.monotonic() if now is None else now
        winner, _ = self._peek_winner(now)
        winner_id = winner.game if winner else None

        with self._lock:
            out: list[dict[str, Any]] = []
            for game_id, st in sorted(self._states.items()):
                age = max(0.0, now - st.timestamp)
                stale = age > self.stale_timeout_s
                out.append(
                    {
                        "game": game_id,
                        "display_name": st.display_name or game_id,
                        "active": bool(st.active and not stale),
                        "stale": stale,
                        "priority": st.priority,
                        "is_winner": game_id == winner_id,
                        "age_s": round(age, 2),
                        "alerts": len(st.alerts),
                    }
                )
            return out

    def _peek_winner(self, now: float) -> tuple[NormalizedState | None, str | None]:
        with self._lock:
            candidates = [
                st
                for st in self._states.values()
                if st.active and (now - st.timestamp) <= self.stale_timeout_s
            ]
            if self._manual_override:
                for st in candidates:
                    if st.game == self._manual_override:
                        return st, st.game
            if not candidates:
                return None, None
            candidates.sort(key=lambda s: (s.priority, s.timestamp), reverse=True)
            return candidates[0], candidates[0].game
