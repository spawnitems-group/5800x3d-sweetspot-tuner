# Ryzen 7 5800X3D Sweet-Spot Tuner v1.4.0

### What's New in v1.4.0 — Maximum Precision & Stability
- **Automatic Silent Clock-Stretching Detection (`eff_mhz` + `GOPS` Guard):** `x3d_stress.exe` v1.4.0 now measures true physical effective clock (`eff_mhz`) directly on each pinned core via a 6 ms 1-cycle ALU dependency chain (~0.2 % precision). SmartEngine v4 compares every core's edge against `CO + 6` and automatically backs off `+2` if silent Zen 3 clock stretching drops effective MHz (> 45 MHz) or throughput (> 1.5 %).
- **Deep-Proven Edge & Tighter CPPC Curve Shaping (`-30` to `-25` on Standard):** Weak/Bronze cores are now proven directly at their edge with C6 Idle-to-Boost spikes + Prime95 SSE + y-cruncher, unlocking full `-30` on proven Gold cores and tighter, truly verified `-29..-25` shaping on Silver/Bronze cores instead of leaving excess reserve on the table.
- **2-Stage Precision PPT + TDC / EDC Optimizer (±5 W + EDC Headroom):** Stage 4A probes the coarse PPT knee with generous TDC/EDC headroom (even *Max Gaming* checks `142 / 120 / 105 / 95 W` because cooler `105–120 W` frequently boosts higher than thermally throttled `142 W`), Stage 4B brackets `±5 W` around the knee, and Stage 4C tests `+15 A EDC` headroom for unchoked 4450 MHz gaming boosts.
- **C6 Idle-to-Boost WHEA Killer & Variable 4K–64K FFT Sweep:** Upgraded `x3d_stress.exe` cycles 5 deterministic Radix-2 FFT sizes (4 KB–64 KB, spanning L1D → L2) and mixes deep 90–165 ms CC6 power-gating sleeps with sudden 4450 MHz boost/FFT/AVX2 wake bursts.
- **Hardened 5800X3D Hardware Lock & Clean PE Metadata:** Enforces `Vermeer Family 19h Model 21h` + `8 physical cores` + `5800X3D` across bridge, backend, and UI (disabling Start/Check/Reset on other CPUs), plus full Windows `VS_VERSION_INFO` resources and stripped symbols (`-s`) in all 3 executables.

### Checksums & VirusTotal
- **VirusTotal:** `<add VirusTotal link>`
- **SHA-256:**
```text
db05b4044893366a3252109ef79197930ca8268c0e8fa311af7193f4fe148452  5800X3D_SweetSpot_Tuner.exe
ec8b775fcbfb40e1caaa029efdfccdea0d46a3829941371677f638df1247c163  x3d_smu_bridge.exe
f070ce192cc4babe45a37b92c8bef501889c7dd964d8368dc261f5052993af18  x3d_stress.exe
af514dcbfd09b90d0ddf80ec2ded3226425b0106b4e9e4910d496532510d6675  5800X3D-SweetSpot-Tuner-v1.4.0-windows.zip
```
