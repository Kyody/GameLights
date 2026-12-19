"""Reusable hub controller powering both the CLI (`main.py`) and native desktop app."""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Any

from adapters import GameAdapter, build_adapters
from adapters.seven_days import SEVEN_DAYS_EVENTS
from core import APP_VERSION, EventBus, load_or_init_config, save_user_config
from core.autostart import is_autostart_enabled, set_autostart_enabled
from core.mod_installer import get_7d2d_mod_status, install_7d2d_mod
from core.updater import check_for_updates, open_or_download_update
from light_engine import LightCommand, LightEngine
from outputs import build_controller, discover_govee_lan
from web_preview import WebPreviewServer

log = logging.getLogger("lightsync")


def should_send(
    prev: LightCommand | None,
    curr: LightCommand,
    elapsed_ms: float,
    min_interval_ms: float,
    min_color_delta: int,
) -> bool:
    if prev is None:
        return True
    if curr.state_name != prev.state_name:
        return True
    if elapsed_ms < min_interval_ms:
        return False
    delta = max(
        abs(curr.r - prev.r),
        abs(curr.g - prev.g),
        abs(curr.b - prev.b),
        abs(curr.brightness - prev.brightness) * 2,
    )
    return delta >= min_color_delta


class LightSyncHub:
    """Coordinates EventBus, dynamic adapters, LightEngine, outputs, and dashboard API."""

    def __init__(
        self,
        config_path: Path | None = None,
        simulator: bool = False,
        enable_web: bool = True,
    ) -> None:
        self.cfg, self.config_path = load_or_init_config(config_path)
        self.force_simulator = simulator
        if simulator:
            self.cfg["mode"] = "simulator"
            self.cfg.setdefault("outputs", {})["mode"] = "simulator"

        self.enable_web = enable_web and bool(self.cfg.get("web_preview", True))
        self.web_host = str(self.cfg.get("web_host", "127.0.0.1"))
        self.web_port = int(self.cfg.get("web_port", 47721))

        self.bus = EventBus(stale_timeout_s=float(self.cfg.get("stale_timeout_s", 10.0)))
        self.engine = LightEngine(self.cfg)
        self.controller, self.active_bulbs = build_controller(self.cfg)
        self.adapters: list[GameAdapter] = build_adapters(self.cfg, self.bus, include_disabled=False)
        self.all_adapters: list[GameAdapter] = build_adapters(self.cfg, self.bus, include_disabled=True)
        self.adapter_map = {a.game_id: a for a in self.adapters}

        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._loop_thread: threading.Thread | None = None
        self._web: WebPreviewServer | None = None
        self._latest_cmd = self.engine.evaluate()
        self._last_update_check: dict[str, Any] | None = None

    @property
    def dashboard_url(self) -> str:
        return f"http://{self.web_host}:{self.web_port}"

    def start(self) -> None:
        self._stop.clear()
        for adapter in self.adapters:
            try:
                adapter.start()
            except Exception as exc:
                log.error("Failed starting adapter '%s': %s", adapter.game_id, exc)

        if self.enable_web:
            self._web = WebPreviewServer(
                self.web_host,
                self.web_port,
                get_status=self.get_status,
                on_simulate=self.simulate,
                on_control=self.apply_control,
                on_api=self.handle_api,
            )
            self._web.start()
            log.info("Dashboard ready at %s", self.dashboard_url)

        if self.active_bulbs:
            log.info("Controlling light(s): %s", ", ".join(self.active_bulbs))
        else:
            log.info("Running in simulator mode (no physical lights configured).")

        self._loop_thread = threading.Thread(target=self._run_loop, name="hub-loop", daemon=True)
        self._loop_thread.start()

    def stop(self) -> None:
        self._stop.set()
        for adapter in self.adapters:
            try:
                adapter.stop()
            except Exception:
                pass
        if self._web is not None:
            try:
                self._web.stop()
            except Exception:
                pass
            self._web = None
        try:
            self.controller.close()
        except Exception:
            pass

    def toggle_mute(self) -> bool:
        with self._lock:
            muted = not bool(getattr(self.controller, "muted", False))
            if hasattr(self.controller, "muted"):
                self.controller.muted = muted
            return muted

    def reload_outputs(self) -> None:
        """Hot-reload output controllers after adding/removing lights in the setup wizard."""
        old_ctrl = self.controller
        old_muted = getattr(old_ctrl, "muted", False)
        old_bri = getattr(old_ctrl, "brightness_scale", 1.0)
        new_ctrl, new_names = build_controller(self.cfg)
        if hasattr(new_ctrl, "muted"):
            new_ctrl.muted = old_muted
        if hasattr(new_ctrl, "brightness_scale"):
            new_ctrl.brightness_scale = old_bri
        with self._lock:
            self.controller = new_ctrl
            self.active_bulbs = new_names
        try:
            old_ctrl.close()
        except Exception:
            pass

    def simulate(self, payload: dict[str, Any]) -> None:
        if not isinstance(payload, dict):
            return
        data = dict(payload)
        target_game = data.pop("_adapter", None)
        adapter = self.adapter_map.get(target_game) if target_game else (self.adapters[0] if self.adapters else None)
        if adapter is not None:
            adapter.simulate(data)

    def apply_control(self, payload: dict[str, Any]) -> None:
        if "muted" in payload and hasattr(self.controller, "muted"):
            self.controller.muted = bool(payload["muted"])
        if "brightness_scale" in payload and hasattr(self.controller, "brightness_scale"):
            self.controller.brightness_scale = max(0.0, min(1.0, float(payload["brightness_scale"])))
        if "pin_adapter" in payload:
            pin = payload["pin_adapter"]
            self.bus.set_manual_override(str(pin) if pin else None)

    def _safe_lights_summary(self) -> dict[str, Any]:
        """Return configured lights without exposing Tuya local_key secrets to the browser UI."""
        outputs_cfg = self.cfg.get("outputs", {})
        govee = [
            {
                "name": g.get("name", "Govee Light"),
                "device_id": g.get("device_id", ""),
                "ip": g.get("ip", ""),
                "model": g.get("model", ""),
                "enabled": bool(g.get("enabled", True)),
            }
            for g in outputs_cfg.get("govee_lan", [])
        ]
        feit_raw = outputs_cfg.get("feit_bulbs") or self.cfg.get("feit_bulbs", [])
        feit = [
            {
                "name": b.get("name", "Feit Bulb"),
                "ip": b.get("ip", ""),
                "version": b.get("version", 3.3),
                "enabled": bool(b.get("enabled", True)),
                "paired": bool(str(b.get("id", "")).strip() and str(b.get("local_key", "")).strip()),
            }
            for b in feit_raw
        ]
        return {"govee_lan": govee, "feit_bulbs": feit}

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            winner = self.engine.last_normalized
            return {
                "app_version": APP_VERSION,
                "config_path": str(self.config_path),
                "command": self._latest_cmd.as_dict(),
                "game": self.engine.last_state,
                "active_bulbs": list(self.active_bulbs),
                "active_adapter": winner.game if (winner and winner.active) else None,
                "adapters": self.bus.get_adapter_statuses(),
                "registered_adapters": [
                    {**a.status(), "scenarios": a.get_scenarios()} for a in self.adapters
                ],
                "all_adapters": [a.status() for a in self.all_adapters],
                "output": self.controller.status(),
                "lights": self._safe_lights_summary(),
                "mod_status": get_7d2d_mod_status(),
                "settings": {
                    "autostart": is_autostart_enabled(),
                    "github_repo": str(self.cfg.get("github_repo", "")),
                    "simulator_forced": self.force_simulator,
                },
                "event_toggles": [
                    {
                        "id": ev["id"],
                        "label": ev["label"],
                        "enabled": bool(self.cfg.get("event_toggles", {}).get(ev["id"], True)),
                    }
                    for adapter in self.all_adapters
                    for ev in adapter.get_events()
                ],
                "update_status": self._last_update_check,
            }

    def handle_api(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        if path == "/api/setup/scan_govee":
            timeout_s = float(payload.get("timeout_s", 2.5))
            found = discover_govee_lan(timeout_s=timeout_s)
            return {"ok": True, "devices": found}

        if path == "/api/setup/govee_save":
            action = str(payload.get("action", "upsert"))
            outputs_cfg = self.cfg.setdefault("outputs", {})
            govee_list: list[dict[str, Any]] = list(outputs_cfg.get("govee_lan", []))

            if action == "upsert":
                dev = payload.get("device") or {}
                ip = str(dev.get("ip", "")).strip()
                if not ip:
                    return {"ok": False, "error": "IP address is required."}
                dev_id = str(dev.get("device_id") or ip).strip()
                entry = {
                    "name": str(dev.get("name") or dev.get("model") or "Govee Light").strip(),
                    "device_id": dev_id,
                    "ip": ip,
                    "model": str(dev.get("model") or "").strip(),
                    "enabled": bool(dev.get("enabled", True)),
                }
                replaced = False
                for i, existing in enumerate(govee_list):
                    if existing.get("device_id") == dev_id or existing.get("ip") == ip:
                        govee_list[i] = entry
                        replaced = True
                        break
                if not replaced:
                    govee_list.append(entry)
            elif action == "remove":
                key = str(payload.get("device_id") or payload.get("ip") or "")
                govee_list = [g for g in govee_list if g.get("device_id") != key and g.get("ip") != key]
            elif action == "toggle":
                key = str(payload.get("device_id") or payload.get("ip") or "")
                enabled = bool(payload.get("enabled", True))
                for g in govee_list:
                    if g.get("device_id") == key or g.get("ip") == key:
                        g["enabled"] = enabled

            outputs_cfg["govee_lan"] = govee_list
            save_user_config(self.cfg, self.config_path)
            if not self.force_simulator:
                self.reload_outputs()
            return {"ok": True, "govee_lan": govee_list}

        if path == "/api/setup/feit_save":
            action = str(payload.get("action", "upsert"))
            outputs_cfg = self.cfg.setdefault("outputs", {})
            feit_list: list[dict[str, Any]] = list(outputs_cfg.get("feit_bulbs") or self.cfg.get("feit_bulbs") or [])

            if action == "upsert":
                dev = payload.get("device") or {}
                dev_id = str(dev.get("id", "")).strip()
                local_key = str(dev.get("local_key", "")).strip()
                if not dev_id or not local_key:
                    return {"ok": False, "error": "Device ID and Local Key are required."}
                entry = {
                    "name": str(dev.get("name") or "Feit Bulb").strip(),
                    "id": dev_id,
                    "ip": str(dev.get("ip") or "Auto").strip() or "Auto",
                    "local_key": local_key,
                    "version": float(dev.get("version") or 3.3),
                    "enabled": bool(dev.get("enabled", True)),
                }
                replaced = False
                for i, existing in enumerate(feit_list):
                    if existing.get("id") == dev_id:
                        feit_list[i] = entry
                        replaced = True
                        break
                if not replaced:
                    feit_list.append(entry)
            elif action == "remove":
                name_or_id = str(payload.get("id") or payload.get("name") or "")
                feit_list = [b for b in feit_list if b.get("id") != name_or_id and b.get("name") != name_or_id]
            elif action == "toggle":
                name_or_id = str(payload.get("id") or payload.get("name") or "")
                enabled = bool(payload.get("enabled", True))
                for b in feit_list:
                    if b.get("id") == name_or_id or b.get("name") == name_or_id:
                        b["enabled"] = enabled

            outputs_cfg["feit_bulbs"] = feit_list
            self.cfg["feit_bulbs"] = feit_list
            save_user_config(self.cfg, self.config_path)
            if not self.force_simulator:
                self.reload_outputs()
            return {"ok": True}

        if path == "/api/setup/install_mod":
            return install_7d2d_mod(payload.get("game_dir") or None)

        if path == "/api/settings/save":
            if "github_repo" in payload:
                self.cfg["github_repo"] = str(payload["github_repo"]).strip()
            if "autostart" in payload:
                res = set_autostart_enabled(bool(payload["autostart"]))
                if not res.get("ok"):
                    return res
            if "adapter_toggle" in payload and isinstance(payload["adapter_toggle"], dict):
                t = payload["adapter_toggle"]
                gid = str(t.get("game", ""))
                if gid:
                    acfg = self.cfg.setdefault("adapters", {}).setdefault(gid, {})
                    if "enabled" in t:
                        acfg["enabled"] = bool(t["enabled"])
                    if "priority" in t:
                        acfg["priority"] = int(t["priority"])
            if "event_toggle" in payload and isinstance(payload["event_toggle"], dict):
                et = payload["event_toggle"]
                eid = str(et.get("id", "")).strip()
                if eid:
                    self.cfg.setdefault("event_toggles", {})[eid] = bool(et.get("enabled", True))
                    save_user_config(self.cfg, self.config_path)
                    return {"ok": True, "id": eid, "enabled": bool(et.get("enabled", True))}
            save_user_config(self.cfg, self.config_path)
            return {"ok": True, "restart_note": "Adapter enable/priority changes apply after restart."}

        if path == "/api/updates/check":
            repo = str(payload.get("github_repo") or self.cfg.get("github_repo") or "")
            res = check_for_updates(repo, APP_VERSION)
            self._last_update_check = res
            return res

        if path == "/api/updates/download":
            return open_or_download_update(
                str(payload.get("download_url", "")),
                str(payload.get("asset_name", "")),
            )

        return {"ok": False, "error": f"Unknown API endpoint: {path}"}

    def _run_loop(self) -> None:
        tick_hz = max(2, int(self.cfg.get("tick_hz", 12)))
        min_interval_ms = float(self.cfg.get("min_send_interval_ms", 380))
        min_color_delta = int(self.cfg.get("min_color_delta", 8))
        smoothing_speed = float(self.cfg.get("smoothing_speed", 4.2))

        last_sent: LightCommand | None = None
        last_sent_time = 0.0
        last_tick_time = time.monotonic()
        smooth_r, smooth_g, smooth_b = float(self._latest_cmd.r), float(self._latest_cmd.g), float(self._latest_cmd.b)
        smooth_bri = float(self._latest_cmd.brightness)
        sleep_s = 1.0 / tick_hz

        while not self._stop.is_set():
            now = time.monotonic()
            dt = max(0.001, min(0.5, now - last_tick_time))
            last_tick_time = now

            winner, events = self.bus.get_active_state(now)
            with self._lock:
                self.engine.update_normalized(winner, events, now=now)
                target = self.engine.evaluate(now)

            if target.animated or target.instant or smoothing_speed <= 0:
                smooth_r, smooth_g, smooth_b = float(target.r), float(target.g), float(target.b)
                smooth_bri = float(target.brightness)
            else:
                alpha = 1.0 - (2.718281828 ** (-smoothing_speed * dt))
                smooth_r += (target.r - smooth_r) * alpha
                smooth_g += (target.g - smooth_g) * alpha
                smooth_b += (target.b - smooth_b) * alpha
                smooth_bri += (target.brightness - smooth_bri) * alpha

            cmd = LightCommand(
                r=max(0, min(255, int(round(smooth_r)))),
                g=max(0, min(255, int(round(smooth_g)))),
                b=max(0, min(255, int(round(smooth_b)))),
                brightness=max(0, min(100, int(round(smooth_bri)))),
                state_name=target.state_name,
                reason=target.reason,
                priority=target.priority,
                animated=target.animated,
                instant=target.instant,
            )

            with self._lock:
                self._latest_cmd = cmd
                ctrl = self.controller

            is_instant = cmd.instant and (last_sent is None or last_sent.state_name != cmd.state_name)
            if is_instant or should_send(last_sent, cmd, (now - last_sent_time) * 1000.0, min_interval_ms, min_color_delta):
                ctrl.apply(cmd)
                last_sent = cmd
                last_sent_time = now

            time.sleep(sleep_s)
