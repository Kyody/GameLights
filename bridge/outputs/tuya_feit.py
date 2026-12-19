"""Local LAN controller for Feit Electric (Tuya-based) RGB bulbs."""

from __future__ import annotations

import colorsys
import logging
import threading
import time
from typing import TYPE_CHECKING, Any

from .base import BaseController

if TYPE_CHECKING:
    from light_engine import LightCommand

log = logging.getLogger("lightsync")


class TuyaFeitBulbController(BaseController):
    """Local LAN controller for a single Feit Electric (Tuya-based) RGB bulb."""

    def __init__(self, bulb_cfg: dict[str, Any]) -> None:
        try:
            import tinytuya  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "tinytuya is not installed. Run: pip install -r bridge/requirements.txt"
            ) from exc

        self.name = bulb_cfg.get("name", "Feit Bulb")
        self.device_id = bulb_cfg["id"].strip()
        self.ip = bulb_cfg.get("ip", "Auto").strip() or "Auto"
        self.local_key = bulb_cfg["local_key"].strip()
        self.version = float(bulb_cfg.get("version", 3.3))

        self.device = tinytuya.BulbDevice(
            dev_id=self.device_id,
            address=self.ip,
            local_key=self.local_key,
        )
        self.device.set_version(self.version)
        self.device.set_socketPersistent(True)
        self.device.set_socketTimeout(1.5)
        self.device.set_socketRetryLimit(1)
        self._is_on = False
        self._in_colour_mode = False
        self._colour_dp = "24"
        self._mode_dp = "21"
        self._switch_dp = "20"
        self._sync_device_state()

        self._lock = threading.Lock()
        self._cv = threading.Condition(self._lock)
        self._pending: LightCommand | None = None
        self._stop = False
        self._worker = threading.Thread(target=self._loop, name=f"tuya-{self.name}", daemon=True)
        self._worker.start()
        self._last_err_time = 0.0
        log.info("Initialized Feit bulb '%s' (%s @ %s, v%s)", self.name, self.device_id, self.ip, self.version)

    def status(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "type": "tuya_feit",
            "ip": self.ip,
            "version": self.version,
            "is_on": self._is_on,
            "colour_mode": self._in_colour_mode,
        }

    def _sync_device_state(self) -> None:
        try:
            # Query status once so tinytuya auto-detects v2 DPs (20..24) before nowait commands.
            st = self.device.status()
            if self.device.bulb_type not in ("A", "B", "C"):
                self.device.set_bulb_type("B")
            dps = st.get("dps", {}) if isinstance(st, dict) else {}
            dpset = getattr(self.device, "dpset", {}) or {}
            self._switch_dp = str(dpset.get("switch") or "20")
            self._mode_dp = str(dpset.get("mode") or "21")
            self._colour_dp = str(dpset.get("colour") or "24")
            self._is_on = bool(dps.get(self._switch_dp, False))
            self._in_colour_mode = dps.get(self._mode_dp) == self.device.DPS_MODE_COLOUR
        except Exception:
            self.device.set_bulb_type("B")
            self._is_on = False
            self._in_colour_mode = False

    def _drain_socket(self) -> None:
        """Discard queued ACK frames from persistent TCP socket so the bulb never stalls."""
        sock = getattr(self.device, "socket", None)
        if sock is None:
            return
        try:
            prev_timeout = sock.gettimeout()
            sock.setblocking(False)
            try:
                while True:
                    data = sock.recv(4096)
                    if not data:
                        break
            except (BlockingIOError, OSError):
                pass
            finally:
                sock.settimeout(prev_timeout)
        except Exception:
            pass

    def apply(self, cmd: LightCommand) -> None:
        with self._cv:
            self._pending = cmd
            self._cv.notify()

    def _loop(self) -> None:
        while True:
            with self._cv:
                while self._pending is None and not self._stop:
                    self._cv.wait(timeout=0.5)
                if self._stop:
                    return
                cmd = self._pending
                self._pending = None

            if cmd is None:
                continue

            try:
                self._drain_socket()
                if cmd.brightness <= 0:
                    self.device.turn_off(nowait=True)
                    self._is_on = False
                else:
                    # Use native HSV (0..1000 v2 precision) on Type B bulbs for smoother dimming.
                    bri_pct = max(0.05, min(1.0, cmd.brightness / 100.0))
                    if self.device.bulb_type == "B":
                        h, s, v = colorsys.rgb_to_hsv(cmd.r / 255.0, cmd.g / 255.0, cmd.b / 255.0)
                        hex_val = self.device.hsv_to_hexvalue(
                            h, s, v * bri_pct, self.device.dpset["value_hexformat"]
                        )
                        if self._is_on and self._in_colour_mode:
                            # Already on in colour mode: send only the colour DP for lower latency.
                            self.device.set_value(self._colour_dp, hex_val, nowait=True)
                        else:
                            self.device.set_multiple_values(
                                {
                                    self._colour_dp: hex_val,
                                    self._mode_dp: self.device.DPS_MODE_COLOUR,
                                    self._switch_dp: True,
                                },
                                nowait=True,
                            )
                            self._is_on = True
                            self._in_colour_mode = True
                    else:
                        r = int(round(cmd.r * bri_pct))
                        g = int(round(cmd.g * bri_pct))
                        b = int(round(cmd.b * bri_pct))
                        self.device.set_colour(r, g, b, nowait=True)
                        self._is_on = True
                        self._in_colour_mode = True
            except Exception as exc:
                # Force mode/switch resend after reconnect or error.
                self._is_on = False
                self._in_colour_mode = False
                now = time.monotonic()
                if now - self._last_err_time > 5.0:
                    self._last_err_time = now
                    log.warning("Failed updating bulb '%s': %s", self.name, exc)

    def close(self) -> None:
        with self._cv:
            self._stop = True
            self._cv.notify()
