# Ryzen 7 5800X3D Sweet-Spot Tuner

**SpawnItems** · [spawnitems-group.gitlab.io](https://spawnitems-group.gitlab.io) · MIT License

Automatic **AMD CPPC Core Profiling (Gold / Silver / Bronze)**, **Per-Core Curve Optimizer with Continuous CPPC Curve Shaping**, and **Sweet-Spot Knee Power Optimization (PPT / TDC / EDC)** built exclusively for **AMD Ryzen 7 5800X3D (Zen 3 · 3D V-Cache)**.

Same clean philosophy and visual design system as the **RDNA 4 Sweet-Spot Tuner**: start, pick Goal & Stability, click **Start** — zero bloatware, no Hydra, no WinRing0 antivirus alarms, Dark Mode default + Light Mode toggle, and **10 UI languages** out of the box.

---

## Why a dedicated 5800X3D tuner?

* **Every 5800X3D has stronger (Gold) and weaker (Bronze) cores.** A blanket all-core offset (like MSI Kombo Strike 2/3 or flat `-25`) is always bottlenecked by your single weakest core.
* **Reads AMD's factory-fused CPPC silicon ranking directly.** Uses Win32 `GetSystemCpuSetInformation` (`SchedulingClass`) to read AMD's hardware-fused Preferred Core order with zero OS-interrupt jitter — grading all 8 cores accurately into **Gold / Silver / Bronze** (`★#1·C6` down to `#8·C0`).
* **AMD locked Ryzen Master for the 5800X3D.** This tool talks directly to the Vermeer RSMU/MP1 mailbox via **PawnIO** (the modern, WHQL-signed, open-source replacement for WinRing0) and enforces hard hardware safety clamps (`CO ∈ [-30, 0]`, `PPT ≤ 142 W`, `TDC ≤ 95 A`, `EDC ≤ 140 A`).
* **Counts wrong bits instead of waiting for crashes.** Its built-in zero-dependency C++17 engine `x3d_stress.exe` verifies deterministic checksums bit-for-bit across all 6 real-world Zen 3 X3D failure modes — catching instability long before a game or desktop crash.
* **True effective boost clock sensor.** Measures live physical core clock via a 7 ms 1-cycle ALU dependency probe — 100 % immune to AGESA PM-table offset shifts and clock stretching.

---

## Built-in Stress Engine (`x3d_stress.exe`) + 1-Click Prime95 & y-cruncher

| Workload | What it catches on Ryzen 7 5800X3D |
|---|---|
| **Boost Trap** | Light scalar/SSE FP64 chain keeping a single core pinned at max 4450 MHz boost — where Zen 3 CO fails first |
| **Micro-Transients (C6 WHEA Killer)** | Alternates rapid micro-stutters and deep 90–165 ms CC6 power-gating sleeps immediately followed by 4550 MHz boost / FFT / AVX2 wake spikes |
| **Dynamic Core-Hopping (`core_hop`)** | Single peak-boost worker migrating across all 8 cores with 75–125 ms CC6 sleeps — catches real-world desktop & gaming thread-migration WHEA 18 crashes |
| **Variable 4K–64K SSE2 FFT Sweep** | Sweeps 5 deterministic Radix-2 FP64 FFT sizes (4 KB–64 KB, L1D → L2 hot) with bit-exact triple-reference verification |
| **3D V-Cache Thrasher** | Full 96 MB stacked L3 stride & cache-line integrity check |
| **AVX2 + FMA3 Vector** | Heavy vector dot-product & FMA chains exposing droop under wide execution |
| **VRM Resonance Sweep** | 5–500 Hz load modulation sweep exciting power-delivery droop resonance |
| **Prime95 SSE (1-click optional)** | Downloaded into `.\prime95\`: 100 % hidden single-core 4–21K SSE FFT with worker-stall, `results.txt` error detection & live UI streaming |
| **y-cruncher (1-click optional)** | Downloaded into `.\ycruncher\`: 100 % hidden Zen 3 `19-ZN2 ~ Kagari` `BKT` / `BBP` / `SFTv4` / `N63` bursts with live UI streaming |

---

## How the 5-Phase SmartEngine v5 Works (~8–11 min on Standard)

1. **Hardware Verification & Thermal-Equalized Baseline:** Persistent `x3d_smu_bridge.exe --daemon` loads PawnIO once (`< 2 ms` polls, native Win32 `wevtapi.dll` WHEA checks `< 3 ms`), verifies SMU V/F curve response (`CO 0` vs safe `CO -15`), checks optional Prime95/y-cruncher at CO `0`, and measures a clean 16-thread baseline (`GOPS`, interleaved under-load `eff_mhz`, `W`, `°C`).
2. **Hardware CPPC & Silicon Quality Profiler:** Reads AMD's factory-fused CPPC core ranks (SMT-on & SMT-off safe) and runs a per-core health & SVI2 Vcore scan, grading all 8 cores cleanly into **Gold / Silver / Bronze** in the live 8-Core Matrix (`C0`–`C7`).
3. **Deep-Proven CPPC Curve Shaping & A-B-A Clock-Stretching Guard:**
   * Probes **Anchor 1 (Best Gold)** directly at `-25 → -30` and **Anchor 2 (Weakest Bronze)** at `gold_edge + 10`, then interpolates all remaining 6 cores along AMD's CPPC curve with exact 1-step bisection and APIC-aware neighbor WHEA attribution.
   * **Deep Edge Proof:** Proves lower-CPPC / Bronze cores directly at the edge with C6 Idle-to-Boost spikes + silent Prime95 SSE + y-cruncher, unlocking tighter verified reserves (`Standard`: Gold `-30`, Silver `-29..-27`, Bronze `-26..-25`).
   * **A-B-A Clock-Stretching Guard:** Compares each core's interleaved under-load `eff_mhz` & `GOPS` at edge vs. `edge + 6` with an A-B-A confirmation pass (zero OS-jitter false positives) and separates soft stretch walls (`+1..+2`) from hard error walls (`+2..+5`).
4. **2-Stage Precision PPT + TDC / Gaming-EDC Power Optimizer:**
   * **Stage 4A (Coarse Knee):** Evaluates generous-headroom PPT points (`Max Gaming` also checks `142 / 120 / 105 / 95 W` because cooler `105–120 W` often boosts higher than thermally throttled `142 W`!).
   * **Stage 4B–4C (±5 W Fine Bracket + 6T Gaming EDC Headroom):** Brackets `±5 W` around the winning knee and verifies `+15 A EDC` headroom with a 6-thread gaming burst so gaming 1 % lows stay unchoked at peak boost.
5. **Risk-Weighted Multi-Pattern Hardening, Core-Hopping & Cold-Boost Soak:** All 8 cores pass C6 Idle-to-Boost transients + 16-thread all-core `full` soak + **Dynamic Core-Hopping (`core_hop`)** + cold-boost check (plus silent Prime95/y-cruncher on any unproven risk cores). Any error or **WHEA-Logger Event ID 18/19** APIC ID automatically backs off the exact failing core by `+2` and re-verifies.

---

## Safety Nets After Tuning

* **Atomic Crash Guard (`cpu_profile.json`):** Written with `fsync` + `os.replace` before every single test. If a sudden reboot occurs mid-test, the next start learns that exact core + CO ceiling and stays safely away from it.
* **Silent Logon + Sleep-Resume Apply:** Windows Task Scheduler job re-applies your verified CO & limits silently at boot **and** after waking from sleep (`Power-Troubleshooter` Event ID 1).
* **15 s Crash Canary:** If Windows crashes within 15 seconds of applying, the next boot restores factory defaults automatically.
* **Per-Core WHEA Self-Healing:** If Windows records a WHEA-Logger Event ID 18/19 in daily use, the next start parses the APIC ID, backs off the exact failing core by `+2`, and notifies you.
* **Manual BIOS Table (`BIOS_Manuelle_Werte.txt`):** Prefer pure BIOS settings with zero background tasks? Every finished run exports your exact per-core CO table (with Gold / Silver / Bronze & CPPC ranks) plus MSI / ASUS / Gigabyte / ASRock BIOS instructions.

---

## Quick Start

1. Extract the release ZIP (or clone the repo) and run **`5800X3D_SweetSpot_Tuner.exe`** (or `Start_Tuner.bat`) **as Administrator**.
2. Open **Stress Pack & PawnIO → Set up …** and click **1-Click Setup All** — downloads & silently installs signed **PawnIO** + `RyzenSMU.bin` plus optional **Prime95** & **y-cruncher** directly from official sources (no browser needed).
3. Pick **Goal** and **Stability**, then click **Start**.

---

## Building from Source & Offline Verification

No 5800X3D or PawnIO required to run the full 5-suite offline simulation (tests CPPC grading under Core 0 OS jitter, continuous curve shaping, 75/85 W knee selection, crash-guard recovery, WHEA self-healing, 10-language i18n coverage, and native C++ binaries):

```sh
python -W error tests/run_sim.py
```

To compile both C++17 engines (`x3d_stress.exe`, `x3d_smu_bridge.exe`) and the standalone Windows build:

```bat
Build_Windows.bat
```

## Files

| File | Purpose |
|---|---|
| `app_ui.py` | Windows desktop UI (pure tkinter, Dark/Light mode, 8-Core Live CPPC Matrix) |
| `smart_engine.py` | SmartEngine v3: 5-phase CPPC-guided search, curve shaping, crash guard & power optimizer |
| `autotuner.py` | Hardware adapter, WHEA 18/19 APIC parser, BIOS exporter & logon/sleep task |
| `stress_pack.py` | 1-click official downloader for PawnIO, RyzenSMU.bin, Prime95 SSE & y-cruncher |
| `preflight.py` | Competing tuner & heavy background process scanner / clean process-tree closer |
| `x3d_stress.cpp` | Standalone C++17 bit-exact CPU stress engine (`x3d_stress.exe`) |
| `x3d_smu_bridge.cpp` | Standalone C++17 PawnIO Vermeer SMU bridge + CPPC reader + 1-cycle ALU clock sensor |
| `i18n.py` + `i18n_*.py` | 10 UI languages (EN, DE, ES, FR, PT, UK, ZH, JA, HI, AR) |
| `tests/run_sim.py` | Realistic offline 5800X3D silicon simulation & verification suite |
