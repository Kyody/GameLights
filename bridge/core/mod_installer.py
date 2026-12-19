"""One-click 7 Days to Die mod detector & installer (works for source & frozen app)."""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

from .paths import repo_root, resource_root

MOD_FOLDER_NAME = "LightSyncMod"
MOD_FILES = ("LightSyncMod.dll", "ModInfo.xml")


def _candidate_game_dirs() -> list[Path]:
    dirs = [
        Path(r"C:\Program Files (x86)\Steam\steamapps\common\7 Days To Die"),
        Path(r"C:\Program Files\Steam\steamapps\common\7 Days To Die"),
        Path(r"D:\SteamLibrary\steamapps\common\7 Days To Die"),
        Path(r"E:\SteamLibrary\steamapps\common\7 Days To Die"),
    ]
    vdf_candidates = [
        Path(r"C:\Program Files (x86)\Steam\steamapps\libraryfolders.vdf"),
        Path(r"C:\Program Files\Steam\steamapps\libraryfolders.vdf"),
    ]
    for vdf in vdf_candidates:
        if not vdf.exists():
            continue
        try:
            text = vdf.read_text(encoding="utf-8", errors="ignore")
            for match in re.findall(r'"path"\s+"([^"]+)"', text):
                lib = Path(match.replace("\\\\", "\\"))
                dirs.append(lib / "steamapps" / "common" / "7 Days To Die")
        except OSError:
            continue

    seen: set[str] = set()
    unique: list[Path] = []
    for d in dirs:
        key = str(d).lower()
        if key not in seen:
            seen.add(key)
            unique.append(d)
    return unique


def find_7d2d_dir() -> Path | None:
    for d in _candidate_game_dirs():
        if d.exists() and (d / "7DaysToDie_Data").exists():
            return d
    return None


def find_bundled_mod_files() -> dict[str, Path]:
    """Locate LightSyncMod.dll and ModInfo.xml in bundled resources or source build output."""
    search_bases = [
        resource_root() / "7d2d-mod",
        repo_root() / "7d2d-mod",
    ]
    result: dict[str, Path] = {}
    for base in search_bases:
        dll_candidates = [base / "LightSyncMod.dll", base / "bin" / "Release" / "LightSyncMod.dll"]
        xml_path = base / "ModInfo.xml"
        for dll in dll_candidates:
            if dll.exists() and xml_path.exists():
                result["LightSyncMod.dll"] = dll
                result["ModInfo.xml"] = xml_path
                return result
    return result


def get_7d2d_mod_status() -> dict[str, Any]:
    game_dir = find_7d2d_dir()
    bundled = find_bundled_mod_files()
    installed = False
    target_dir = None
    if game_dir is not None:
        target = game_dir / "Mods" / MOD_FOLDER_NAME
        target_dir = str(target)
        installed = all((target / f).exists() for f in MOD_FILES)
    return {
        "game_found": game_dir is not None,
        "game_dir": str(game_dir) if game_dir else None,
        "mod_target_dir": target_dir,
        "installed": installed,
        "files_available": len(bundled) == len(MOD_FILES),
    }


def install_7d2d_mod(game_dir_override: str | None = None) -> dict[str, Any]:
    game_dir = Path(game_dir_override) if game_dir_override else find_7d2d_dir()
    if game_dir is None or not game_dir.exists():
        return {"ok": False, "error": "7 Days to Die folder not found. Select it manually or make sure it's installed via Steam."}

    bundled = find_bundled_mod_files()
    if len(bundled) != len(MOD_FILES):
        return {"ok": False, "error": "Bundled LightSyncMod.dll / ModInfo.xml not found."}

    target = game_dir / "Mods" / MOD_FOLDER_NAME
    try:
        target.mkdir(parents=True, exist_ok=True)
        for name, src in bundled.items():
            shutil.copy2(src, target / name)
        return {"ok": True, "installed_to": str(target)}
    except OSError as exc:
        return {"ok": False, "error": str(exc)}
