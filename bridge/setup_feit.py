"""Interactive Feit Electric (Tuya local) discovery & config setup helper."""

from __future__ import annotations

import json
from pathlib import Path

CONFIG_PATH = Path(__file__).parent / "config.json"


def main() -> None:
    try:
        import tinytuya  # type: ignore
    except ImportError:
        print("tinytuya is not installed yet.")
        print("Run: pip install -r bridge/requirements.txt")
        return

    print("=== Feit Electric Smart Bulb Setup (Local Tuya LAN) ===")
    print("Feit Electric Wi-Fi bulbs use the Tuya protocol under the hood.")
    print("To get each bulb's local_key for fast zero-cloud LAN control:")
    print("  1. Pair your Feit bulb(s) in the Smart Life or Tuya Smart app (or note them if already paired).")
    print("  2. Run: python -m tinytuya wizard")
    print("     (tinytuya will save devices.json with your bulb IDs, IPs, and local_keys)")
    print()

    devices_json = Path.cwd() / "devices.json"
    if not devices_json.exists():
        devices_json = Path(__file__).parent / "devices.json"

    if devices_json.exists():
        print(f"Found {devices_json}! Importing bulbs into config.json...")
        devices = json.loads(devices_json.read_text(encoding="utf-8"))
        bulbs = []
        for d in devices:
            dev_id = str(d.get("id", "")).strip()
            local_key = str(d.get("key", "")).strip()
            if not dev_id or not local_key:
                continue
            bulbs.append(
                {
                    "name": d.get("name") or dev_id,
                    "id": dev_id,
                    "ip": d.get("ip") or "Auto",
                    "local_key": local_key,
                    "version": float(d.get("version") or 3.3),
                    "enabled": True,
                }
            )
        if bulbs:
            cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            cfg["feit_bulbs"] = bulbs
            CONFIG_PATH.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
            print(f"Saved {len(bulbs)} bulb(s) to {CONFIG_PATH}!")
            for b in bulbs:
                print(f"  - {b['name']} (id={b['id']}, ip={b['ip']}, v{b['version']})")
            return
        print("No valid bulbs with id + key found in devices.json.")

    print("Scanning local Wi-Fi network for Tuya/Feit devices (takes ~15s)...")
    found = tinytuya.deviceScan(False, 12)
    if not found:
        print("No Tuya/Feit devices responded on the local network.")
        print("Make sure your PC and bulbs are on the same 2.4 GHz Wi-Fi network / LAN.")
        return

    print(f"\nDiscovered {len(found)} device(s):")
    for ip, info in found.items():
        print(
            f"  IP: {ip:<15}  ID: {info.get('gwId', ''):<24}  Version: {info.get('version', '')}"
        )
    print("\nNow run `python -m tinytuya wizard` in this folder to fetch their local_keys,")
    print("then re-run `python bridge/setup_feit.py` to import them automatically into config.json.")


if __name__ == "__main__":
    main()
