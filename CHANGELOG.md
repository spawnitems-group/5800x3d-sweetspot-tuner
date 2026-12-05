# Changelog – Ryzen 7 5800X3D Sweet-Spot Tuner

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
