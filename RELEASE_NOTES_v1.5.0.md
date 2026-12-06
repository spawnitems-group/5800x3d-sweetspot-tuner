# Ryzen 7 5800X3D Sweet-Spot Tuner v1.5.0

**Precision & Zero-Overhead Release** — Exclusively for **AMD Ryzen 7 5800X3D** (Zen 3 · 3D V-Cache).

## Highlights in v1.5.0
- **Persistent `BridgeDaemon` (`--daemon`) & Zero-Distortion Telemetry:** Loads `PawnIOLib.dll` + `RyzenSMU.bin` once instead of ~800× per run (`< 2 ms` PM-table polls) and removes unpinned clock probing from `--status-fast` so 1T 4550 MHz boosts & 16T benchmarks stay 100 % undistorted.
- **Native Win32 WHEA 18/19 Event Log Reader (`wevtapi.dll`):** Millisecond-exact UTC Event Log queries directly in C++ (`< 3 ms`, zero PowerShell spawns).
- **A–B–A Clock-Stretching Guard without Double Penalty + Under-Load `eff_mhz`:** `x3d_stress.exe` (`v1.5.0`) measures effective clock directly *during* hot AVX2+FFT load; SmartEngine v5 verifies stretching via A–B–A re-check and separates soft stretch walls (`+1..+2`) from hard error walls (`+2..+5`).
- **Dynamic Core-Hopping C6 WHEA Killer (`core_hop`) + y-cruncher `N63` + 6T Gaming EDC:** New migrating 1-thread C6 wake-spike killer across all 8 cores, y-cruncher `BKT/BBP/SFTv4/N63`, and 6-thread gaming burst EDC headroom verification.
- **Full SMT-Off Support, APIC Neighbor WHEA Healing & Watchdog Hardening:** Works cleanly with SMT ON (16T) and SMT OFF (8T); `apply_sweetspot.ps1` clears `boot_canary.lock` before any dialog and syncs `tuner_state.json` + `BIOS_Manuelle_Werte.txt` automatically on WHEA self-heal.
- **Zero-Friction UX Funnel:** 1-click *Restart as Administrator* / *1-Click Setup (PawnIO)* CTA, live idle KPI tiles, monotonic real-time ETA, updated 10-language copy, and Before→After Result Card with Clock-Stretching Guard badge.

## SHA-256 Checksums
```text
fde4437904f7b2b1e2c17a3b94e638bbddbc9e103e3c889e1bc08d5780b4089a  5800X3D_SweetSpot_Tuner.exe
34083638a24437b3676eba6cb876dab35efb8bc3ebd1a86e5b7621be128fd3d2  x3d_smu_bridge.exe
6a7c2ecc1b64b4a201095c4c1dc6e9a994712f6ca0b7a5cbdc2f8948f1c66694  x3d_stress.exe
4bfc76f34519855b081c767089730a276f2130998a1d18827019ffcd77bab2af  5800X3D-SweetSpot-Tuner-v1.5.0-windows.zip
```
