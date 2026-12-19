# Game Event → Room Hardware Light Sync Hub

A pluggable smart-lighting hub that turns live game events into smooth room lighting on **Feit Electric** (Tuya local LAN) smart bulbs — starting with full **7 Days to Die V3.4.0** support.

## Architecture

```text
Lights/
├── 7d2d-mod/                  # C# mod for 7 Days to Die V3.4.0 (UDP 127.0.0.1:47720)
├── tinytuya.json              # Tuya setup credentials (never modified by the hub)
└── bridge/
    ├── main.py                # Hub entry point (EventBus + adapters + outputs + dashboard)
    ├── config.json            # Global hardware settings + per-adapter sections
    ├── setup_feit.py          # Feit Electric / Tuya LAN discovery & import helper
    ├── light_engine.py        # Game-agnostic priority effect engine
    ├── web_preview.py         # Unified dashboard & tester (http://127.0.0.1:47721)
    ├── controllers.py         # Backwards-compatibility shim re-exporting from outputs/
    ├── core/
    │   ├── schema.py          # NormalizedState, AmbientState, Alert, Event
    │   └── bus.py             # Thread-safe EventBus (priority arbitration + stale fallback)
    ├── adapters/
    │   ├── base.py            # GameAdapter base interface
    │   └── seven_days.py      # 7 Days to Die UDP adapter (all 11 priority effects)
    └── outputs/
        ├── base.py            # BaseController output interface
        ├── console_sim.py     # Terminal truecolor simulator output
        ├── tuya_feit.py       # Local LAN Feit/Tuya controller (v2 HSV + socket draining)
        └── registry.py        # MultiOutput (mute + brightness cap) & factory
```

## Quick Start

### Simulator Mode (no live bulbs touched)
```powershell
python bridge/main.py --simulator
```
Open **http://127.0.0.1:47721** to see the unified dashboard:
- **Active adapter** status cards (`ACTIVE (winning)`, `ACTIVE`, `STALE`, `IDLE`) + **Pin / Auto** override.
- **Mute / Unmute Output** toggle and **Brightness Cap** slider (`10%–100%`).
- Dynamic per-adapter scenario test buttons.

### Live Feit Electric Bulb Mode
```powershell
python bridge/main.py
```
If your Feit bulbs aren't configured yet, run:
```powershell
pip install -r bridge/requirements.txt
python -m tinytuya wizard
python bridge/setup_feit.py
```

## 7 Days to Die Mod (all 11 priority effects)

1. **Death Screen** (`P100`) — slow fading deep red pulse
2. **Damage Flash** (`P95`) — instant bright crimson flash when hit
3. **On Fire** (`P90`) — flickering orange flame
4. **Blood Moon Active** (`P85`) — intense pulsing blood red (faster when targeted)
5. **Low Health (<35%)** (`P80`) — double-beat red heartbeat pulse
6. **Zombie Aggro** (`P70`) — warm orange-red flare scaling with zombie count
7. **Bleeding** (`P65`) — pulsing crimson drip
8. **Blood Moon Warning** (`P60`) — pulsing amber alert starting at 16:00
9. **Infection** (`P50`) — sickly green pulse
10. **Storms** (`P40` / lightning `P45`) — cool blue with occasional white lightning flashes
11. **Ambient Biome + Time of Day** (`P10`) — Pine Forest, Desert, Snow, Burnt Forest, Wasteland blended with Dawn/Day/Dusk/Night & rain/snow tints

To rebuild/reinstall the mod after a game update:
```powershell
dotnet build "7d2d-mod\LightSyncMod.csproj" -c Release
powershell -ExecutionPolicy Bypass -File "7d2d-mod\install_mod.ps1"
```

> **Multiplayer note:** Works in Steam friend co-op as a client-side-only mod (friends don't need to install it). Disable Easy Anti-Cheat (EAC) on the host for custom DLL mods.

## Adding a New Game / App Adapter

1. Create `bridge/adapters/<name>.py` subclassing `GameAdapter` from `adapters/base.py`.
2. In your listener/poller, publish a `NormalizedState` (with `ambient`, `alerts`, and optional one-shot `events`) to `self.bus.publish(...)`.
3. Implement `get_scenarios()` so its test buttons appear automatically in the dashboard.
4. Register it in `build_adapters()` inside `bridge/main.py` and toggle it via `adapters.<name>.enabled` in `bridge/config.json`.
