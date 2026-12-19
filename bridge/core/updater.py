"""GitHub Releases update checker for shareable app & adapter updates."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any

from .version import APP_VERSION


def parse_version(tag: str) -> tuple[int, ...]:
    """Convert a version tag like 'v1.2.3' into a comparable integer tuple."""
    nums = re.findall(r"\d+", str(tag))
    return tuple(int(n) for n in nums[:4]) if nums else (0,)


def is_newer_version(latest: str, current: str = APP_VERSION) -> bool:
    lv = parse_version(latest)
    cv = parse_version(current)
    max_len = max(len(lv), len(cv))
    lv_pad = lv + (0,) * (max_len - len(lv))
    cv_pad = cv + (0,) * (max_len - len(cv))
    return lv_pad > cv_pad


def check_for_updates(github_repo: str, current_version: str = APP_VERSION, timeout_s: float = 6.0) -> dict[str, Any]:
    """Check GitHub Releases API (`owner/repo`) for a newer release."""
    repo = (github_repo or "").strip().strip("/")
    if not repo or "/" not in repo:
        return {
            "ok": False,
            "configured": False,
            "current_version": current_version,
            "error": "No GitHub repo configured yet. Set it in Settings (e.g. yourname/game-light-sync).",
        }

    url = f"https://api.github.com/repos/{repo}/releases/latest"
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"GameLightSync/{current_version}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return {
            "ok": False,
            "configured": True,
            "current_version": current_version,
            "error": f"GitHub returned HTTP {exc.code}. Make sure the repo is public and has a published release.",
        }
    except Exception as exc:
        return {
            "ok": False,
            "configured": True,
            "current_version": current_version,
            "error": f"Could not check for updates: {exc}",
        }

    latest_tag = str(data.get("tag_name") or "").strip()
    html_url = str(data.get("html_url") or "")
    notes = str(data.get("body") or "")[:600]

    # Prefer a Windows zip/exe asset if attached.
    download_url = html_url
    asset_name = ""
    for asset in data.get("assets") or []:
        name = str(asset.get("name") or "")
        if name.lower().endswith((".exe", ".zip", ".msi")):
            download_url = str(asset.get("browser_download_url") or html_url)
            asset_name = name
            break

    return {
        "ok": True,
        "configured": True,
        "current_version": current_version,
        "latest_version": latest_tag,
        "update_available": is_newer_version(latest_tag, current_version),
        "release_url": html_url,
        "download_url": download_url,
        "asset_name": asset_name,
        "notes": notes,
    }


def open_or_download_update(download_url: str, asset_name: str = "") -> dict[str, Any]:
    """Download a release installer/zip to Downloads (or open release page in browser)."""
    if not download_url:
        return {"ok": False, "error": "No update URL provided."}

    if asset_name and download_url.lower().endswith((".exe", ".zip", ".msi")):
        try:
            downloads_dir = Path.home() / "Downloads"
            downloads_dir.mkdir(parents=True, exist_ok=True)
            dest = downloads_dir / asset_name
            urllib.request.urlretrieve(download_url, dest)
            return {"ok": True, "downloaded_to": str(dest)}
        except Exception:
            pass

    webbrowser.open(download_url)
    return {"ok": True, "opened_browser": True}
