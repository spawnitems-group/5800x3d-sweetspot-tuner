# Ryzen 7 5800X3D Sweet-Spot Tuner v1.4.1

### What's New in v1.4.1 — Zero-Popup Silent Background Execution + Live Technical Stream
- **Zero Popups During Tuning (Completely Hidden Prime95 & y-cruncher):** `prime95.exe` now runs completely invisible (`StartMinimized=1` / `HideIcon=1` / `TrayIcon=0` + Win32 `STARTUPINFO` `SW_HIDE` + active `EnumWindows` window suppression) — no window popups, no taskbar flashes, and no focus stealing at any point during tuning.
- **Live Prime95 & y-cruncher Output in Technical Details:** All live worker progress and test results (`[Prime95 C#] 4–21K SSE`, `results.txt` self-tests, CPU time, and `[y-cruncher C#] BKT / BBP / SFTv4: Passed`) stream directly into the app's collapsible **Show technical details** view and `tuner_debug.log` (with color highlighting for `[Prime95]`, `[y-cruncher]`, and `[STRETCH]`).
- Includes all **v1.4.0** upgrades: Automatic Silent Clock-Stretching Guard (`eff_mhz` + `GOPS`), Deep-Proven CPPC Curve Shaping (`-30..-24` on Standard), 2-Stage `±5 W` PPT + EDC Fine Optimizer, C6 Idle-to-Boost WHEA Killer (90–165 ms CC6 sleeps), Variable 4K–64K FFT Sweep, and strict Ryzen 7 5800X3D hardware lock.

### Checksums & VirusTotal
- **VirusTotal:** `<add VirusTotal link>`
- **SHA-256:**
```text
39d326e9c01a2b3b54fc6bcf54268d647557d1ef913372564d24c630a5068f45  5800X3D_SweetSpot_Tuner.exe
4675f1ebd675b080886948decee92fb47e06fd31e92d6fc611f47cf7521cdef1  x3d_smu_bridge.exe
93c015bce7fc647416b24defd03ee6fc04fa7d3c0dfcf0529c029df3c6a3d8cd  x3d_stress.exe
cae387c8ac81c356ef84e6e3f62dc17b680566fd772e2e4cddc3324ede7eff20  5800X3D-SweetSpot-Tuner-v1.4.1-windows.zip
```
