"""Windows per-user Start-with-Windows registry toggle (no admin required)."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from .paths import is_frozen
from .version import APP_SLUG

RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _launch_command() -> str:
    if is_frozen():
        return f'"{Path(sys.executable).resolve()}" --minimized'
    script = Path(__file__).resolve().parent.parent / "desktop_app.py"
    return f'"{Path(sys.executable).resolve()}" "{script}" --minimized'


def is_autostart_enabled() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, APP_SLUG)
            return bool(val)
    except OSError:
        return False


def set_autostart_enabled(enabled: bool) -> dict[str, Any]:
    if sys.platform != "win32":
        return {"ok": False, "error": "Start with Windows is only supported on Windows."}
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, APP_SLUG, 0, winreg.REG_SZ, _launch_command())
            else:
                try:
                    winreg.DeleteValue(key, APP_SLUG)
                except FileNotFoundError:
                    pass
        return {"ok": True, "enabled": enabled}
    except OSError as exc:
        return {"ok": False, "error": str(exc)}
