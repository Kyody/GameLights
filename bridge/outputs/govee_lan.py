"""Local LAN UDP controller & auto-discovery for Govee Wi-Fi / RGBIC lights.

Uses Govee's official zero-key Local LAN API:
- Discovery multicast: 239.255.255.250:4001 (responses on UDP 4002)
- Device commands: UDP port 4003 (`turn`, `brightness`, `colorwc`)
"""

from __future__ import annotations

import json
import logging
import socket
import struct
import time
from typing import TYPE_CHECKING, Any

from .base import BaseController

if TYPE_CHECKING:
    from light_engine import LightCommand

log = logging.getLogger("lightsync")

GOVEE_MULTICAST_GROUP = "239.255.255.250"
GOVEE_SCAN_PORT = 4001
GOVEE_LISTEN_PORT = 4002
GOVEE_CMD_PORT = 4003


def build_turn_packet(on: bool) -> bytes:
    return json.dumps({"msg": {"cmd": "turn", "data": {"value": 1 if on else 0}}}).encode("utf-8")


def build_brightness_packet(brightness: int) -> bytes:
    val = max(1, min(100, int(brightness)))
    return json.dumps({"msg": {"cmd": "brightness", "data": {"value": val}}}).encode("utf-8")


def build_color_packet(r: int, g: int, b: int) -> bytes:
    return json.dumps(
        {
            "msg": {
                "cmd": "colorwc",
                "data": {
                    "color": {
                        "r": max(0, min(255, int(r))),
                        "g": max(0, min(255, int(g))),
                        "b": max(0, min(255, int(b))),
                    },
                    "colorTemInKelvin": 0,
                },
            }
        }
    ).encode("utf-8")


def discover_govee_lan(timeout_s: float = 2.5) -> list[dict[str, Any]]:
    """Broadcast a Govee LAN discovery scan and return found devices.

    Each returned item contains: {name, device_id, ip, model, enabled}.
    """
    scan_msg = json.dumps({"msg": {"cmd": "scan", "data": {"account_topic": "reserve"}}}).encode("utf-8")
    devices: dict[str, dict[str, Any]] = {}

    recv_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    send_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    try:
        recv_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        recv_sock.bind(("", GOVEE_LISTEN_PORT))
        mreq = struct.pack("4sl", socket.inet_aton(GOVEE_MULTICAST_GROUP), socket.INADDR_ANY)
        recv_sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
        recv_sock.settimeout(0.35)

        send_sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        send_sock.sendto(scan_msg, (GOVEE_MULTICAST_GROUP, GOVEE_SCAN_PORT))

        deadline = time.monotonic() + max(0.5, timeout_s)
        while time.monotonic() < deadline:
            try:
                raw, addr = recv_sock.recvfrom(4096)
            except socket.timeout:
                continue
            try:
                payload = json.loads(raw.decode("utf-8"))
                data = payload.get("msg", {}).get("data", {})
                ip = str(data.get("ip") or addr[0])
                dev_id = str(data.get("device") or ip)
                sku = str(data.get("sku") or "Govee Light")
                devices[dev_id] = {
                    "name": f"Govee {sku}",
                    "device_id": dev_id,
                    "ip": ip,
                    "model": sku,
                    "enabled": True,
                }
            except Exception:
                continue
    except OSError as exc:
        log.warning("Govee LAN discovery socket error: %s", exc)
    finally:
        for s in (recv_sock, send_sock):
            try:
                s.close()
            except OSError:
                pass

    return list(devices.values())


class GoveeLanController(BaseController):
    """Local UDP controller for a single Govee LAN-enabled lamp/bulb."""

    def __init__(self, lamp_cfg: dict[str, Any]) -> None:
        self.name = str(lamp_cfg.get("name") or lamp_cfg.get("model") or "Govee Light")
        self.device_id = str(lamp_cfg.get("device_id") or lamp_cfg.get("id") or "")
        self.ip = str(lamp_cfg["ip"]).strip()
        self.model = str(lamp_cfg.get("model") or "")
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._is_on = False
        self._last_bri = -1
        self._last_rgb: tuple[int, int, int] | None = None
        self._last_err_time = 0.0
        log.info("Initialized Govee LAN light '%s' (%s @ %s:%d)", self.name, self.model or self.device_id, self.ip, GOVEE_CMD_PORT)

    def _send(self, payload: bytes) -> None:
        self._sock.sendto(payload, (self.ip, GOVEE_CMD_PORT))

    def apply(self, cmd: LightCommand) -> None:
        try:
            if cmd.brightness <= 0:
                if self._is_on:
                    self._send(build_turn_packet(False))
                    self._is_on = False
                return

            if not self._is_on:
                self._send(build_turn_packet(True))
                self._is_on = True

            rgb = (cmd.r, cmd.g, cmd.b)
            if rgb != self._last_rgb:
                self._send(build_color_packet(cmd.r, cmd.g, cmd.b))
                self._last_rgb = rgb

            bri = max(1, min(100, int(cmd.brightness)))
            if bri != self._last_bri:
                self._send(build_brightness_packet(bri))
                self._last_bri = bri
        except OSError as exc:
            self._is_on = False
            now = time.monotonic()
            if now - self._last_err_time > 5.0:
                self._last_err_time = now
                log.warning("Failed updating Govee light '%s': %s", self.name, exc)

    def status(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "type": "govee_lan",
            "ip": self.ip,
            "model": self.model,
            "is_on": self._is_on,
        }

    def close(self) -> None:
        try:
            self._sock.close()
        except OSError:
            pass
