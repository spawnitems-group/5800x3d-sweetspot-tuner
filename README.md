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
| **Micro-Transients** | Rapid work/sleep cycles forcing sharp C6 idle → max-boost Vdroop transitions (desktop & game menu crashes) |
| **SSE2 Radix-2 FFT** | Small 4K–16K L1-hot FP64 FFT (Prime95-style single-core max-boost math with bit-exact checksum verification) |
| **3D V-Cache Thrasher** | Full 96 MB stacked L3 stride & cache-line integrity check |
| **AVX2 + FMA3 Vector** | Heavy vector dot-product & FMA chains exposing droop under wide execution |
| **VRM Resonance Sweep** | 5–500 Hz load modulation sweep exciting power-delivery droop resonance |
| **Prime95 SSE (1-click optional)** | Downloaded into `.\prime95\`: single-core 4–21K SSE FFT with worker-stall & `results.txt` error detection |
| **y-cruncher (1-click optional)** | Downloaded into `.\ycruncher\`: Zen 3 `19-ZN2 ~ Kagari` `BKT` / `BBP` / `SFTv4` bursts with strict output verification |

---

## How the 5-Phase SmartEngine v3 Works (~5–9 min on Standard)

1. **Hardware Verification & Thermal-Equalized Baseline:** Resets CO to `0`, verifies SMU V/F curve response (`CO 0` vs `CO -20`), runs optional Prime95 / y-cruncher sanity checks at CO `0`, and measures a clean 16-thread factory baseline (`GOPS`, true live `MHz`, `W`, `°C`).
2. **Hardware CPPC & Silicon Quality Profiler:** Reads AMD's factory-fused CPPC core ranks and runs a per-core health & SVI2 Vcore scan, grading all 8 cores cleanly into **Gold / Silver / Bronze** in the live 8-Core Matrix (`C0`–`C7`).
3. **CPPC-Guided Anchor Search & Continuous Curve Shaping:**
   * Probes **Anchor 1 (Best Gold)** directly at `-25 → -30` and **Anchor 2 (Weakest Bronze)** at `gold_edge + 10`, then interpolates all remaining 6 cores along AMD's CPPC silicon curve with exact 1-step bisection.
   * **Continuous CPPC Curve Shaping:** If cores pass all the way to the `-30` hardware floor, safety margin is distributed smoothly along each core's real CPPC rank (e.g. Gold `-28`, Silver `-27..-24`, Bronze `-23..-22`) instead of a crude flat offset. If a core hits a real failure edge above `-30`, that exact measured wall is used directly.
4. **Sweet-Spot Knee Power Optimizer (PPT / TDC / EDC):** Evaluates the 16-thread all-core efficiency curve with strict performance-loss guards so Eco never falls off a cliff:
   * **Max Gaming:** `142 W / 95 A / 140 A` — turns undervolt headroom directly into higher sustained boost clocks.
   * **Balanced:** Energy-delay optimum (`speed² / watt`, max **2.5 %** loss).
   * **Quiet & cool:** Efficiency optimum (`speed / watt`, strict max **5 %** loss — lands right on the `75–85 W` Sweet-Spot knee for dramatically lower temperatures with virtually zero speed loss).
5. **Risk-Weighted Multi-Pattern Hardening & Cold-Boost Soak:** All 8 cores pass C6 boost-transients + 16-thread all-core `full` soak + cold-boost transient check, while Prime95 SSE & y-cruncher focus deepest on Bronze & low-margin cores (or all 8 cores on **Safest**). Any error or **WHEA-Logger Event ID 18/19** APIC ID automatically backs off the exact failing core by `+2` and re-verifies.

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
