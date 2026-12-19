"""Native desktop window (pywebview) + system tray (pystray) for Game Light Sync."""

from __future__ import annotations

import argparse
import logging
import sys
import threading
import webbrowser
from pathlib import Path

from core import APP_NAME, APP_VERSION
from hub import LightSyncHub

log = logging.getLogger("lightsync")


def _make_tray_icon_image():
    """Draw a clean glowing bulb icon in memory using Pillow (no external .ico needed)."""
    from PIL import Image, ImageDraw  # type: ignore

    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    # Outer soft halo
    draw.ellipse((6, 4, 58, 56), fill=(255, 88, 35, 90))
    # Main glowing orb
    draw.ellipse((12, 10, 52, 50), fill=(255, 110, 40, 255), outline=(255, 220, 175, 255), width=2)
    # Bulb highlight
    draw.ellipse((21, 17, 33, 29), fill=(255, 235, 200, 180))
    # Base screw
    draw.rounded_rectangle((23, 49, 41, 60), radius=4, fill=(170, 180, 195, 255))
    return img


def main() -> int:
    parser = argparse.ArgumentParser(description=f"{APP_NAME} Desktop App")
    parser.add_argument("--config", type=Path, default=None, help="Optional path to config.json")
    parser.add_argument("--simulator", action="store_true", help="Force simulator mode")
    parser.add_argument("--minimized", action="store_true", help="Start hidden in the system tray")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(message)s")

    hub = LightSyncHub(config_path=args.config, simulator=args.simulator, enable_web=True)
    hub.start()

    try:
        import webview  # type: ignore
    except ImportError:
        log.warning("pywebview is not installed — opening dashboard in your browser instead.")
        log.warning("Install desktop dependencies with: pip install -r bridge/requirements-desktop.txt")
        if not args.minimized:
            webbrowser.open(hub.dashboard_url)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass
        finally:
            hub.stop()
        return 0

    quitting = threading.Event()
    window = webview.create_window(
        f"{APP_NAME} v{APP_VERSION}",
        hub.dashboard_url,
        width=940,
        height=760,
        min_size=(680, 520),
        hidden=args.minimized,
    )

    def on_closing():
        if quitting.is_set():
            return True
        # Hide to tray instead of exiting so lights stay synced while gaming.
        if tray_started:
            window.hide()
            return False
        return True

    window.events.closing += on_closing

    tray_icon = None
    tray_started = False

    def show_window(icon=None, item=None):
        window.show()
        try:
            window.restore()
        except Exception:
            pass

    def toggle_mute(icon=None, item=None):
        hub.toggle_mute()

    def check_updates(icon=None, item=None):
        res = hub.handle_api("/api/updates/check", {})
        show_window()
        if res.get("update_available"):
            log.info("Update available: %s", res.get("latest_version"))

    def quit_app(icon=None, item=None):
        quitting.set()
        if tray_icon is not None:
            tray_icon.stop()
        window.destroy()

    try:
        import pystray  # type: ignore

        menu = pystray.Menu(
            pystray.MenuItem(f"Open {APP_NAME}", show_window, default=True),
            pystray.MenuItem(
                "Mute Lights",
                toggle_mute,
                checked=lambda item: bool(getattr(hub.controller, "muted", False)),
            ),
            pystray.MenuItem("Check for Updates", check_updates),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit", quit_app),
        )
        tray_icon = pystray.Icon(
            "GameLightSync",
            _make_tray_icon_image(),
            f"{APP_NAME} v{APP_VERSION}",
            menu,
        )
        threading.Thread(target=tray_icon.run, name="tray-icon", daemon=True).start()
        tray_started = True
    except ImportError:
        log.warning("pystray is not installed — running without system tray icon.")

    try:
        webview.start(debug=False)
    finally:
        quitting.set()
        if tray_icon is not None:
            try:
                tray_icon.stop()
            except Exception:
                pass
        hub.stop()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
