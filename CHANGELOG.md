# Changelog – Ryzen 7 5800X3D Sweet-Spot Tuner

## v1.5.0 (2026-12-06)
* **Persistenter Bridge-Daemon (`--daemon`) & Zero-Distortion Telemetry:**
  * `x3d_smu_bridge.exe --daemon` lädt `PawnIOLib.dll` + `RyzenSMU.bin` nur noch **einmal** statt ~800× pro Durchlauf und cached PM-Table- und CO-Pfade (`< 2 ms` pro Poll).
  * `measure_live_mhz()` wird im periodischen `--status-fast`-Polling nicht mehr ungepinnt ausgeführt – null Störung von Single-Core-4550-MHz-Boosts und 16T-Benchmarks.
* **Native Win32 WHEA-Abfrage (`wevtapi.dll` statt PowerShell):**
  * Millisekundengenaue UTC-Abfrage von `WHEA-Logger` Event ID 18/19 direkt in C++ (`< 3 ms`, null PowerShell-Cold-Starts).
* **A–B–A Clock-Stretching Guard ohne Doppel-Strafe + Under-Load `eff_mhz`:**
  * `x3d_stress.exe` (`v1.5.0`) misst `eff_mhz` jetzt direkt **während** heißer AVX2+FFT-Last (Median statt Post-Load-Idle).
  * SmartEngine v5 bestätigt Stretching per **A–B–A-Prüfung** (keine False-Positives durch OS-Spikes) und trennt weiche Stretching-Wände (`+1..+2` Reserve) von echten Fehlerwänden (`+2..+5`) – holt auf betroffenen Kernen stabil +2 bis +3 CO zurück!
* **Dynamic Core-Hopping C6 WHEA-Killer (`core_hop`) + y-cruncher `N63` + 6T-Gaming-EDC:**
  * Neues `core_hop`-Pattern in Phase 5 & Stability Check lässt einen Boost-Thread mit `75–125 ms` CC6-Sleeps über alle 8 Kerne springen.
  * y-cruncher erweitert um `N63` (3D-V-Cache & AVX2-Transitions); Phase 4C validiert `+15 A EDC` zusätzlich mit einem 6-Thread-Gaming-Burst.
* **APIC-Nachbarkern-Heilung, volle SMT-Off-Kompatibilität & Bugfixes:**
  * Idle-WHEA eines Nachbarkerns in Phase 3 heilt exakt den APIC-Nachbarkern statt den Testkern zu bestrafen.
  * Dynamischer `smt_stride` (`1` ohne SMT, `2` mit SMT) in CPPC-Ranking, Prime95, y-cruncher, WHEA und `apply_sweetspot.ps1`.
  * `apply_sweetspot.ps1` entfernt `boot_canary.lock` jetzt **vor** dem Self-Healing-Dialog und synchronisiert `tuner_state.json` + `BIOS_Manuelle_Werte.txt` automatisch; `run_check()` stellt vorherige Limits/CO sauber wieder her.
* **UX & Funnel Polish:**
  * Kontextueller 1-Klick-Button (**„Als Administrator neu starten“** / **„1-Klick-Setup (PawnIO)“**), Live-Idle-Kacheln direkt beim Start, monotone Echtzeit-ETA, aktualisierte UI-Texte in allen 10 Sprachen und Vorher→Nachher-Ergebniskarte inkl. Clock-Stretching-Guard-Hinweis.

## v1.4.1 (2026-12-06)
* **100 % unsichtbare Hintergrund-Engines (kein Prime95- oder Konsolen-Popup):**
  * `prime95.exe` startet jetzt mit `StartMinimized=1 / HideIcon=1 / TrayIcon=0`, Win32 `SW_HIDE` (`STARTUPINFO`) und automatischer `EnumWindows`-Fensterunterdrückung – null Popups, null Taskleisten-Flackern, null Fokus-Klau während des gesamten Tuning-Durchlaufs!
* **Live-Ausgaben von Prime95 & y-cruncher direkt in „Technische Details anzeigen“:**
  * Alle Live-Statusmeldungen (`[Prime95 C4] 4-21K SSE`, `results.txt`-Self-Test-Zeilen, CPU-Zeit sowie `[y-cruncher C4] BKT / BBP / SFTv4: Passed`) werden live in die aufklappbare Detail-Ansicht der App und ins `tuner_debug.log` gestreamt (inkl. farbiger Hervorhebung von `[Prime95]`, `[y-cruncher]` und `[STRETCH]`).

## v1.4.0 (2026-12-06)
* **Automatic Silent Clock-Stretching Detection (`eff_mhz` + `GOPS` Guard):**
  * `x3d_stress.exe` (`v1.4.0`) misst den realen physischen Effektivtakt (`eff_mhz`) direkt auf dem gepinnten Kern per 6-ms 1-Cycle-ALU-Messung (`4450,1 MHz` Boost auf 0,1 MHz genau!).
  * SmartEngine v4 vergleicht bei jedem Kern die gefundene CO-Kante gegen `CO + 6`: Bricht der Effektivtakt (`> 45 MHz`) oder Durchsatz (`> 1,5 %`) still ein (Zen-3-Clock-Stretching), regelt der Tuner automatisch um `+2` bis zum echten Peak-Effektivtakt zurück.
* **Deep-Proven Edge & knapperes CPPC Curve Shaping (`-30 .. -25` statt `-28 .. -22`):**
  * Schwache Bronze- und Silber-Kerne werden jetzt direkt an der Kante mit C6-Transienten + Prime95 SSE + y-cruncher bewiesen – dadurch können Gold-Kerne auf `Standard` das volle `-30`-Potenzial ausschöpfen und Bronze-Kerne landen präziser bei `-26..-25` (bei höherer geprüfter Stabilität!).
* **2-Stufen PPT + TDC / EDC Feinoptimierer (`±5 W` + EDC-Headroom):**
  * Stufe 4A sucht das grobe PPT-Knie mit großzügigem TDC/EDC-Spielraum (auch `Max Gaming` prüft `142 / 120 / 105 / 95 W`, weil ein kühleres `105–120 W` auf dem 5800X3D oft schneller boostet als thermisch drosselnde `142 W`!).
  * Stufe 4B testet `±5 W` um das Knie und prüft zusätzlich unabhängigen `+15 A EDC`-Headroom für ungedrosselte 4450-MHz-Gaming-Boosts.
* **C6 Idle-to-Boost WHEA-Killer & Variabler 4K–64K FFT-Sweep:**
  * `x3d_stress.exe` wechselt jetzt durch 5 FFT-Größen (4 KB–64 KB, L1D → L2) und tiefe `90–165 ms` CC6-Power-Gating-Pausen mit sofortigen 4450-MHz-Boost/FFT/AVX2-Spikes.
* **Strikter 5800X3D-Hardware-Lock & saubere Windows-PE-Metadaten:**
  * Prüft `Vermeer Family 19h Model 21h` + `8 Kerne` + `5800X3D` überall (`x3d_smu_bridge.exe`, `autotuner.py`, `app_ui.py`), inkl. `VS_VERSION_INFO` & gestrippter Symbole (`-s`) in allen 3 `.exe`-Dateien.

## v1.3.0 (2026-12-05)
* **Hardware-Fused AMD CPPC Core Ranking (`GetSystemCpuSetInformation`):**
  * Liest AMDs werkseitig im Silizium eingebrannte **CPPC Preferred-Core-Rangfolge** direkt aus Windows (`SchedulingClass`, 100 % immun gegen Core-0-OS-Interrupts, 1:1 identisch zu AMD/Hydra!).
  * `Gold / Silber / Bronze` sowie das CPPC-Badge (`★#1·C6` bis `#8·C0`) werden direkt in der 8-Kern-Matrix und in `BIOS_Manuelle_Werte.txt` angezeigt.
* **Continuous CPPC Curve Shaping (statt flacher Pauschal-Reserven):**
  * Erreichen alle Kerne die `-30`-Hardwaregrenze, verteilt SmartEngine v3 die Sicherheitsreserve proportional zur realen CPPC-Kernqualität (z. B. Gold `-28`, Silber `-27..-24`, Bronze `-23..-22`) – exakt entlang der physikalischen V/F-Kurve jedes Kerns.
* **Echter Live-Effektivtakt-Sensor (1-Cycle ALU Probe):**
  * Ersetzt unzuverlässige AGESA-PM-Table-Frequenz-Offsets (behebt falsche `1844 MHz`-Anzeige) durch eine 7-ms-1-Cycle-ALU-Messung des echten effektiven Takts unter Last (~`3560–4450 MHz`).
* **Sweet-Spot-Knie Power-Optimizer (`Leise & kühl` max. 5 % Verlust statt `-15,7 %`):**
  * Strikte 5-%-Verlustgrenze für `Leise & kühl` (und 2,5 % für `Ausgewogen`) sowie thermische Angleichung vor Baseline und Final-Verify – wählt das echte Effizienz-Knie (z. B. `75–85 W`: ~`-1 %` Speed bei `-21 bis -28 W` & `-11 bis -16 °C`!).
* **Risikogewichtete Härtung (~45 % schneller, ~5–8 Min. bei Standard):**
  * Alle 8 Kerne durchlaufen C6-Boost-Transienten + 16T-All-Core-Full + Cold-Boost; Prime95 SSE & y-cruncher fokussieren sich bei `Standard` gezielt auf die Bronze- und Risiko-Kerne (bei `Max. sicher` weiterhin alle 8 Kerne).

## v1.2.0 (2026-12-05)
* **All-Core 16-Thread Benchmark (SMT)** für Baseline, Power-Optimizer und Final-Verify + Eco-PPT-Raster (`85/75/65 W`) + Hard-Clamp für MHz (`<= 4650 MHz`).

## v1.1.0 (2026-12-05)
* **SmartEngine v2 – VID-Guided Anchor & Cluster Search (~3× schneller):**
  * Best-Core (Gold-Anker) startet direkt bei `-25` → `-30`, Bronze-Anker nutzt die reale `ΔVID` zur Start-Vorhersage, alle weiteren Kerne nutzen Chip-Steigung + VID-Cluster-Transfer (`±5 mV` Nachbarn starten direkt an deren Kante).
  * Optionale Langzeit-Engines (Prime95 / y-cruncher) laufen nach einem 0-CO-Sanity-Check gebündelt in Phase 5 statt 8× redundant in der Suche (~6–10 Min. bei Standard).
* **Edelmetall-Kernbewertung (`Gold / Silber / Bronze`)** statt „Schwach“-Labels, basierend auf realer Single-Core **SVI2-Vcore** (`PM Table f[24]`, 100 % exakt unabhängig von AGESA-Per-Core-Offsets).
* **y-cruncher 0.8.7 Fix:** Korrekte Array-Syntax `Tests : [ "BKT" "BBP" "SFTv4" ]` (behebt `ParseException`!) und strikte Trennung von Tool-/Config-Fehlern vs. echten CPU-Instabilitäten.
* **SMU Bridge & Pre-Flight:** Exakte `RyzenSMU.bin` IOCTL-Puffergrößen, RSMU+MP1-Auto-Probing, konsequentes Prozessbaum-Schließen (`/F /T /IM`) und 1-Klick-Downloads (PawnIO + RyzenSMU.bin + Prime95 + y-cruncher).

## v1.0.0 (2026-12-05)
* Initial portfolio release built exclusively for **AMD Ryzen 7 5800X3D (Zen 3 · 3D V-Cache)**.
* **C++ Engines (Zero Dependencies):**
  * `x3d_stress.exe`: 6 deterministic bit-exact workloads (`boost_trap`, `transients`, `sse_fft`, `vcache`, `avx2_fma`, `resonance`) with triple-modular reference verification.
  * `x3d_smu_bridge.exe`: PawnIO-backed Vermeer RSMU bridge (`SetDldoPsmMargin`, `GetDldoPsmMargin`, `SetPPT/TDC/EDC`, PM table `0x380905`/`0x380805` telemetry, global PCI mutex, strict hardware safety clamps).
* **Automatic Weak-Core Profiler:** Measures per-core VID & boost at CO 0, computes ΔVID vs. best core, ranks `Gold / Silver / Normal / Weak` live in the 8-core UI matrix, and tunes weak cores first with extra reserve.
* **Surgical Per-Core Edge Search:** Coarse `-5` steps → 1-step bisection → multi-pattern confirmation (`x3d_stress` + optional Prime95 SSE 4–21K + optional y-cruncher `BKT/BBP/SFTv4`) + WHEA 18/19 APIC-to-core tracking.
* **Goal Power Optimizer:** Pareto-optimal PPT/TDC/EDC selection (`Max Gaming`, `Balanced`, `Quiet & cool`).
* **Safety Nets:** Atomic `cpu_profile.json` crash guard, silent Windows Logon + Sleep-Resume task, 15 s crash canary, automatic per-core WHEA self-healing, and `BIOS_Manuelle_Werte.txt` exporter.
* **SpawnItems Design System:** Dark Mode default + Light Mode toggle with DWM titlebar sync, frameless splash banner, tooltips on every control, Stability Check popup, and 10 UI languages (`en`, `de`, `es`, `fr`, `pt`, `uk`, `zh`, `ja`, `hi`, `ar`).
