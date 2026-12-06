# Ryzen 7 5800X3D Sweet-Spot Tuner v1.3.0

### Highlights — Initial Public Release (SpawnItems Portfolio)
- **Built exclusively for AMD Ryzen 7 5800X3D (Zen 3 · 3D V-Cache):** Automatic per-core silicon profiling, per-core Curve Optimizer edge search, and PPT / TDC / EDC power optimization — zero bloatware, no Hydra, no WinRing0.
- **Hardware-Fused AMD CPPC Core Ranking (`GetSystemCpuSetInformation`):** Reads AMD's factory-binned Preferred Core table directly from Windows with zero OS-interrupt jitter, grading all 8 cores cleanly into **Gold / Silver / Bronze** (`★#1·C6` .. `#8·C0`) in the live 8-Core Matrix and in `BIOS_Manuelle_Werte.txt`.
- **SmartEngine v3 — Continuous CPPC Curve Shaping:** Fast CPPC-guided Anchor & Interpolation search (~5–9 min on *Standard*). When cores pass all the way to the `-30` hardware floor, safety reserves scale smoothly along each core's exact CPPC silicon rank (e.g. Gold `-28`, Silver `-27..-24`, Bronze `-23..-22`) instead of a crude flat offset.
- **True Sweet-Spot Knee Power Optimizer:** Strict performance-loss guards (*Balanced* max 2.5 %, *Quiet & cool* max 5 %) with thermal-equalized before/after verification — landing right on the `75–85 W` efficiency knee (faster than stock while running noticeably cooler & quieter).
- **Live 1-Cycle ALU Effective Clock Sensor:** Measures real physical effective MHz (~3560–4450 MHz) directly in `x3d_smu_bridge.exe`, 100 % immune to AGESA PM-table offset shifts.
- **Built-in Zero-Dependency C++17 Stress Engine (`x3d_stress.exe`) + 1-Click Packs:** 6 bit-exact Zen 3 X3D workloads out of the box, plus 1-click official setup for signed **PawnIO** + `RyzenSMU.bin` and optional **Prime95 SSE** & **y-cruncher** (`19-ZN2 ~ Kagari`).
- **Full Safety Nets:** Atomic `cpu_profile.json` crash guard, silent Logon + Sleep-Resume apply, 15 s Crash Canary, per-core WHEA 18/19 APIC self-healing, manual BIOS export (`BIOS_Manuelle_Werte.txt`), Dark/Light Mode, and 10 UI languages (`EN, DE, ES, FR, PT, UK, ZH, JA, HI, AR`).

### Checksums & VirusTotal
- **VirusTotal:** `<add VirusTotal link>`
- **SHA-256:**
```text
20ac0928c6a0a8b99917dcb41b25b73e3e0b1415740bebc9756d3c95e0979d1d  5800X3D_SweetSpot_Tuner.exe
46284adb081b41dfbbe56f9d51b7cc2f74fcbcf13e77d84184cf0e1e7656e137  x3d_smu_bridge.exe
0eb5d21512cee10148f647f6c1426f4ebb982c94917670809533797dce165cb3  x3d_stress.exe
895226abb4d5d196084e3a1c3569e664354146817cb6f008c262557e21dcff65  5800X3D-SweetSpot-Tuner-v1.3.0-windows.zip
```
