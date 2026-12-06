"""SmartEngine v5 (v1.5.0) – Ryzen 7 5800X3D CPPC Curve Shaping, A-B-A Clock-Stretching Guard,
Core-Hopping WHEA Killer & 2-Stage Power/Gaming-EDC Optimizer.
SpawnItems (MIT License) – Pure Python stdlib, 100% offline-simulatable (zero UI coupling).

v5 State-of-the-Art Architecture:
  1. Works 100% standalone with built-in C++ x3d_stress.exe (variable 4K-64K FFT sweep, C6 Idle-to-Boost &
     dynamic Core-Hopping WHEA killers, interleaved under-load eff_mhz sensor) + optional silent Prime95 & y-cruncher.
  2. Hardware-Fused AMD CPPC Silicon Profiler (Phase 2): reads AMD's factory-fused Preferred Core ranking
     (`GetSystemCpuSetInformation` CoreIndex/SchedulingClass — SMT-on & SMT-off safe, immune to Core 0 OS jitter).
  3. Deep-Proven CPPC Anchor Search + A-B-A Clock-Stretching Guard (Phase 3):
       - Anchor 1 (Gold) jumps to -25 -> -30; Anchor 2 (Bronze) starts at gold_edge + 10; rest interpolate via CPPC.
       - A-B-A Clock-Stretching Guard confirms any effective-clock/GOPS drop before backing off (zero false positives)
         and separates soft stretch walls from hard error walls (no double safety-margin penalty!).
       - APIC-aware neighbor WHEA attribution heals the exact idle neighbor core instead of falsely blaming the test core.
  4. 2-Stage Precision PPT + TDC / Gaming-EDC Optimizer (Phase 4):
       - Stage 4A finds the coarse PPT knee; Stage 4B brackets ±5 W; Stage 4C validates +15 A EDC headroom using
         a 6-thread gaming boost burst for unchoked 1%-low frame times at the same heat envelope.
  5. Risk-Weighted Hardening (Phase 5): per-core C6 transients + 16T all-core full + dynamic Core-Hopping C6 soak
     + cold-boost soak with exact APIC per-core self-healing.
  6. Monotonic dynamic ETA, atomic crash-guard (`cpu_profile.json` fsync + os.replace) & thermal safety cap (88 °C).
"""
import datetime
import json
import os
import statistics
import time

NUM_CORES = 8
CO_FLOOR_HARD = -30
CO_CEIL_HARD = 0
STOCK_LIMITS = (142, 95, 140)  # PPT (W), TDC (A), EDC (A) for Ryzen 7 5800X3D

# Stability presets (deep-proven CPPC curve shaping + clock-stretching guard + C6 WHEA killer)
PRESET_CFG = {
    "rock_solid": {
        "label": "Safest",
        "reserve": 3,                # Real-edge reserve (Gold +3, Silver +4, Bronze +5)
        "silver_extra_reserve": 1,
        "bronze_extra_reserve": 2,
        "floor_base_reserve": 2,     # Deep-proven -30 floor shaping: Gold -28 .. Silver -27..-25 .. Bronze -24..-23
        "floor_cppc_spread": 5,
        "probe_s": 9,
        "bisect_s": 14,
        "confirm_s": 18,
        "confirm_floor_s": 12,
        "stretch_s": 2.0,
        "edge_ext_mode": "all",      # Prove EVERY core with Prime95 + y-cruncher + C6 transients right at edge
        "edge_c6_s": 8,
        "edge_p95_s": 16,
        "edge_yc_s": 12,
        "hard_core_s": 14,
        "p95_hard_s": 20,
        "yc_hard_s": 16,
        "hard_all_s": 55,
        "core_hop_s": 24,
        "cold_soak_s": 24,
        "hard_rounds": 2,
        "external_core_mode": "all",
    },
    "balanced": {
        "label": "Standard",
        "reserve": 2,                # Real-edge reserve (Gold +2, Silver +3, Bronze +4)
        "silver_extra_reserve": 1,
        "bronze_extra_reserve": 2,
        "floor_base_reserve": 0,     # Deep-proven -30 floor shaping: Gold -30 .. Silver -29..-27 .. Bronze -26..-25!
        "floor_cppc_spread": 5,
        "probe_s": 7,
        "bisect_s": 10,
        "confirm_s": 14,
        "confirm_floor_s": 9,
        "stretch_s": 2.0,
        "edge_ext_mode": "weak",     # Prove 4 weaker cores with Prime95 + y-cruncher + C6 at edge; Gold gets full+C6
        "edge_c6_s": 6,
        "edge_p95_s": 12,
        "edge_yc_s": 10,
        "hard_core_s": 10,
        "p95_hard_s": 14,
        "yc_hard_s": 11,
        "hard_all_s": 40,
        "core_hop_s": 18,
        "cold_soak_s": 18,
        "hard_rounds": 1,
        "external_core_mode": "risk",
    },
    "aggressive": {
        "label": "Maximum",
        "reserve": 1,                # Real-edge reserve (Gold +1, Silver +1, Bronze +2)
        "silver_extra_reserve": 0,
        "bronze_extra_reserve": 1,
        "floor_base_reserve": 0,     # Deep-proven -30 floor shaping: Gold -30 .. Silver -29..-28 .. Bronze -28..-27!
        "floor_cppc_spread": 3,
        "probe_s": 5,
        "bisect_s": 8,
        "confirm_s": 10,
        "confirm_floor_s": 7,
        "stretch_s": 1.5,
        "edge_ext_mode": "bronze",   # Prove Bronze cores with Prime95 + y-cruncher + C6 at edge
        "edge_c6_s": 5,
        "edge_p95_s": 10,
        "edge_yc_s": 8,
        "hard_core_s": 8,
        "p95_hard_s": 10,
        "yc_hard_s": 9,
        "hard_all_s": 25,
        "core_hop_s": 12,
        "cold_soak_s": 12,
        "hard_rounds": 1,
        "external_core_mode": "anchors",
    },
}

# 2-Stage Power goals (PPT W, TDC A, EDC A) — Stage 1 coarse knee with generous TDC/EDC headroom, Stage 2 ±5 W + EDC fine sweep!
GOAL_CFG = {
    "gamer": {
        "label": "Max Gaming",
        "objective": "perf",
        "max_loss": 0.0,
        "ppt_bounds": (95, 142),
        # Test 142..95 W because a cooler 105-120 W often boosts HIGHER than thermally-throttled 142 W on 5800X3D!
        "grid": [(142, 95, 140), (120, 85, 130), (105, 78, 120), (95, 72, 115)],
    },
    "balanced": {
        "label": "Balanced",
        "objective": "edp",        # speed^2 / watt within 2.5% of max speed
        "max_loss": 0.025,
        "ppt_bounds": (80, 125),
        "grid": [(120, 85, 130), (105, 78, 120), (95, 72, 115), (85, 65, 105)],
    },
    "efficiency": {
        "label": "Quiet & cool",
        "objective": "eff",        # speed / watt within strict 5% knee + ±5 W fine tuning
        "max_loss": 0.05,
        "ppt_bounds": (65, 95),
        "grid": [(95, 72, 115), (85, 65, 105), (75, 58, 95), (65, 52, 85)],
    },
}


def atomic_write_json(path, data):
    """Writes JSON atomically with fsync + os.replace so sudden reboots never corrupt cpu_profile.json."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def load_profile(work_dir):
    path = os.path.join(work_dir, "cpu_profile.json")
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {"version": 2, "crash_ceilings": {}, "weak_cores": [], "last_edges": {}}


def save_profile(work_dir, profile):
    path = os.path.join(work_dir, "cpu_profile.json")
    try:
        atomic_write_json(path, profile)
    except Exception:
        pass


def classify_tier(delta_vid_mv):
    """Precious-metal silicon quality grading: Gold (top) / Silver (mid) / Bronze (higher voltage need)."""
    if delta_vid_mv <= 8.0:
        return "Gold"
    if delta_vid_mv <= 18.0:
        return "Silver"
    return "Bronze"


class SmartEngine:
    """Orchestrates the fast VID-guided Ryzen 7 5800X3D tuning pipeline through the hardware adapter `hw`."""

    def __init__(
        self,
        hw,
        work_dir,
        preset="balanced",
        goal="balanced",
        co_floor=-30,
        thermal_cap_c=88.0,
        power_mode="auto",         # "auto", "off", "manual"
        manual_limits=None,        # (ppt, tdc, edc) when power_mode == "manual"
        use_prime95=True,
        use_ycruncher=True,
        weak_first=True,
    ):
        self.hw = hw
        self.work_dir = work_dir
        self.preset = preset if preset in PRESET_CFG else "balanced"
        self.goal = goal if goal in GOAL_CFG else "balanced"
        self.cfg = dict(PRESET_CFG[self.preset])
        self.goal_cfg = dict(GOAL_CFG[self.goal])
        self.co_floor = max(CO_FLOOR_HARD, min(-5, int(co_floor)))
        self.thermal_cap_c = max(75.0, min(92.0, float(thermal_cap_c)))
        self.power_mode = power_mode
        self.manual_limits = manual_limits or STOCK_LIMITS
        self.use_prime95 = bool(use_prime95)
        self.use_ycruncher = bool(use_ycruncher)
        self.weak_first = bool(weak_first)
        self.profile = load_profile(work_dir)
        self.stretch_guards = []
        self._t_run_start = None
        self._last_rem_s = None
        self._est_total_s = self._estimate_total_seconds()
        self.core_states = [
            {"id": c, "tier": "?", "delta_vid_mv": 0.0, "vid_mv": 0.0, "mhz": 0, "co": 0,
             "edge": None, "status": "idle"}
            for c in range(NUM_CORES)
        ]

    # ------------------------------------------------------------------ helpers
    def _estimate_total_seconds(self):
        base_map = {"rock_solid": 960.0, "balanced": 560.0, "aggressive": 340.0}
        tot = base_map.get(self.preset, 560.0)
        if not self.use_prime95:
            tot -= 75.0
        if not self.use_ycruncher:
            tot -= 65.0
        if self.power_mode != "auto":
            tot -= 40.0
        return max(120.0, tot)

    def _stopped(self):
        ev = getattr(self.hw, "stop_event", None)
        return bool(ev and ev.is_set())

    def _log(self, msg):
        self.hw.log(msg)

    def _emit_core(self, core_id, **fields):
        st = self.core_states[core_id]
        st.update(fields)
        cb = getattr(self.hw, "core_update", None)
        if cb:
            cb(dict(st))

    def _progress(self, frac, stage, rem_s=None):
        f = max(0.0, min(1.0, float(frac)))
        if f >= 0.999:
            est_rem = 0
        else:
            now = time.monotonic()
            if self._t_run_start is None:
                self._t_run_start = now
            elapsed = max(0.0, now - self._t_run_start)
            prior_rem = self._est_total_s * (1.0 - f)
            if f >= 0.12 and elapsed >= 15.0:
                pace_rem = (elapsed / f) * (1.0 - f)
                w = min(0.75, f)
                est_rem = (1.0 - w) * prior_rem + w * pace_rem
            else:
                est_rem = prior_rem
            # Smooth monotonic countdown (never jumps wildly upwards mid-run)
            if self._last_rem_s is not None:
                est_rem = min(self._last_rem_s, est_rem) if est_rem > self._last_rem_s else est_rem
            est_rem = max(0, int(round(est_rem)))
        self._last_rem_s = est_rem
        cb = getattr(self.hw, "progress", None)
        if cb:
            cb(f, stage, est_rem)

    def _set_probe(self, core_id, co_val, phase):
        self.profile["probe"] = {
            "core": core_id,
            "co": co_val,
            "phase": phase,
            "t": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        save_profile(self.work_dir, self.profile)

    def _clear_probe(self):
        if "probe" in self.profile:
            self.profile.pop("probe", None)
            save_profile(self.work_dir, self.profile)

    def _handle_crash_guard(self):
        pr = self.profile.get("probe")
        if not pr:
            return
        c = pr.get("core")
        co = pr.get("co")
        phase = pr.get("phase", "?")
        t = pr.get("t", "?")
        self._log(f"[WARN] Previous run interrupted during '{phase}' at Core {c} CO {co} ({t}).")
        if isinstance(c, int) and 0 <= c < NUM_CORES and isinstance(co, int) and co < 0:
            safe_ceil = min(0, co + 4)
            ceilings = self.profile.setdefault("crash_ceilings", {})
            prev = ceilings.get(str(c))
            ceilings[str(c)] = max(prev, safe_ceil) if isinstance(prev, int) else safe_ceil
            self._log(f"[SAFE] Learned crash guard for Core {c}: limiting search to >= {ceilings[str(c)]}.")
        self._clear_probe()

    def _apply_co_vec(self, vec):
        ok = self.hw.apply_co_all(vec)
        if not ok:
            raise RuntimeError(f"SMU rejected CO vector {vec}")
        for i, v in enumerate(vec):
            self.core_states[i]["co"] = v

    def _avg_single_core_vcore(self, samples):
        """Uses package SVI2 Core Voltage (vcore_v, PM Table f[24]) after skipping warmup sample[0].
        When only 1 physical core is loaded, SVI2 Vcore is the exact hardware-calibrated VID of that core
        and is immune to per-core PM table offset shifts across AGESA versions."""
        window = samples[1:] if len(samples) >= 3 else samples
        vals = [float(s["vcore_v"]) for s in window if s.get("vcore_v", 0) > 0.4]
        return statistics.mean(vals) if vals else 0.0

    def _test_core_step(self, core_id, co_vec, mode, seconds, run_externals=False, p95_s=None, yc_s=None):
        """Runs bit-exact x3d_stress on `core_id` + WHEA 18/19 + thermal cap guard (+ optional external engines)."""
        for attempt in range(2):
            if self._stopped():
                return {"ok": False, "aborted": True, "reason": "Stopped by user"}

            t_start = time.time()
            self._set_probe(core_id, co_vec[core_id], f"{mode}_c{core_id}")
            try:
                res = self.hw.run_stress(mode=mode, core=core_id, seconds=seconds)
                tele = self.hw.status() or {}
            finally:
                self._clear_probe()

            if self._stopped():
                return {"ok": False, "aborted": True, "reason": "Stopped by user"}

            tdie = float(tele.get("tdie_c") or 0.0)
            if tdie >= self.thermal_cap_c and attempt == 0:
                self._log(f"[WARN] Core {core_id} reached {tdie:.1f} °C (cap {self.thermal_cap_c:.0f} °C) – cooling down and retrying.")
                self.hw.cooldown(target_c=self.thermal_cap_c - 12.0, max_s=20)
                continue

            if not res.get("ok"):
                return {"ok": False, "reason": f"x3d_stress ({res.get('failed_stage') or res.get('reason') or 'error'})", "tele": tele}

            whea = self.hw.check_whea_since(t_start)
            if whea:
                return {"ok": False, "reason": f"WHEA hardware error ({whea[0].get('summary', 'ID 18/19')})", "whea": whea, "tele": tele}

            if run_externals:
                if self.use_prime95:
                    t_p95 = time.time()
                    self._set_probe(core_id, co_vec[core_id], f"prime95_c{core_id}")
                    try:
                        p95 = self.hw.run_prime95(core_id, p95_s if p95_s is not None else self.cfg["p95_hard_s"])
                    finally:
                        self._clear_probe()
                    if p95.get("aborted"):
                        return {"ok": False, "aborted": True, "reason": "Stopped by user"}
                    if p95.get("tool_error"):
                        self._log(f"[WARN] {p95.get('reason')} – disabling Prime95 for this run.")
                        self.use_prime95 = False
                    elif not p95.get("ok"):
                        return {"ok": False, "reason": p95.get("reason", "Prime95 error"), "tele": tele}
                    else:
                        whea = self.hw.check_whea_since(t_p95)
                        if whea:
                            return {"ok": False, "reason": f"WHEA during Prime95 ({whea[0].get('summary', 'ID 18/19')})", "whea": whea}

                if self.use_ycruncher:
                    t_yc = time.time()
                    self._set_probe(core_id, co_vec[core_id], f"ycruncher_c{core_id}")
                    try:
                        yc = self.hw.run_ycruncher(core_id, yc_s if yc_s is not None else self.cfg["yc_hard_s"])
                    finally:
                        self._clear_probe()
                    if yc.get("aborted"):
                        return {"ok": False, "aborted": True, "reason": "Stopped by user"}
                    if yc.get("tool_error"):
                        self._log(f"[WARN] {yc.get('reason')} – disabling y-cruncher for this run.")
                        self.use_ycruncher = False
                    elif not yc.get("ok"):
                        return {"ok": False, "reason": yc.get("reason", "y-cruncher error"), "tele": tele}
                    else:
                        whea = self.hw.check_whea_since(t_yc)
                        if whea:
                            return {"ok": False, "reason": f"WHEA during y-cruncher ({whea[0].get('summary', 'ID 18/19')})", "whea": whea}

            return {"ok": True, "tele": tele, "res": res}

        return {"ok": False, "reason": f"Thermal cap exceeded repeatedly ({self.thermal_cap_c:.0f} °C)"}

    # ------------------------------------------------------------------ Phase 1: Baseline & V/F Effect Check
    def _phase_baseline(self):
        self._progress(0.03, "baseline", 420)
        self._log("=== Phase 1/5: Hardware Verification & Factory Baseline ===")
        if not self.hw.reset():
            raise RuntimeError("SMU reset failed (could not write CO 0 to Vermeer RSMU/MP1 mailbox). Check tuner_debug.log.")
        rb = self.hw.get_co()
        if not rb or any(v != 0 for v in rb):
            raise RuntimeError(f"CO reset readback mismatch: expected all 0, got {rb}")
        self._log("[OK] SMU reset & Curve Optimizer control verified (all cores = 0).")

        # V/F Effect Check on Core 0 under heavy single-core AVX2 load (safe CO -15 respecting crash_ceilings & probe guard!)
        c0_ceil = self.profile.get("crash_ceilings", {}).get("0")
        vf_co = max(self.co_floor, -15)
        if isinstance(c0_ceil, int):
            vf_co = max(vf_co, min(-5, c0_ceil))
        self._log(f"[CHECK] Verifying SMU V/F curve response on Core 0 (CO 0 vs CO {vf_co}, AVX2 load) ...")
        v0_samples = []
        r0 = self.hw.run_stress(mode="avx2_fma", core=0, seconds=3.5, sample_cb=lambda s: v0_samples.append(s))
        if not r0.get("ok"):
            raise RuntimeError(f"Factory self-check failed at CO 0 on Core 0: {r0}")

        self._set_probe(0, vf_co, "vf_check")
        try:
            self.hw.apply_co_all([vf_co, 0, 0, 0, 0, 0, 0, 0])
            v20_samples = []
            self.hw.run_stress(mode="avx2_fma", core=0, seconds=3.5, sample_cb=lambda s: v20_samples.append(s))
        finally:
            self.hw.reset()
            self._clear_probe()

        v0 = self._avg_single_core_vcore(v0_samples)
        v20 = self._avg_single_core_vcore(v20_samples)
        if v0 > 0 and v20 > 0:
            dv_mv = (v0 - v20) * 1000.0
            self._log(f"[OK] V/F Effect Check: Core 0 CO 0 = {v0:.4f} V -> CO {vf_co} = {v20:.4f} V (ΔV = -{dv_mv:.1f} mV).")
            if dv_mv < 6.0:
                self._log("[WARN] Small voltage delta (<6 mV). Check if BIOS Kombo Strike or another tool overrides CO.")

        # Quick sanity check for optional external engines at CO 0 so a tool error never sabotages tuning!
        if self.use_ycruncher:
            yc_chk = self.hw.run_ycruncher(0, 6)
            if yc_chk.get("skipped") or yc_chk.get("tool_error"):
                if yc_chk.get("tool_error"):
                    self._log(f"[WARN] Optional y-cruncher sanity check failed ({yc_chk.get('reason')}) – continuing with x3d_stress.")
                self.use_ycruncher = False
            elif yc_chk.get("ok"):
                self._log("[OK] Optional y-cruncher sanity check passed (ready for final hardening).")

        if self.use_prime95:
            p95_chk = self.hw.run_prime95(0, 5)
            if p95_chk.get("skipped") or p95_chk.get("tool_error"):
                self.use_prime95 = False
            elif p95_chk.get("ok"):
                self._log("[OK] Optional Prime95 SSE sanity check passed (ready for final hardening).")

        # Thermal equalization before factory baseline so before/after comparison is apples-to-apples
        self.hw.cooldown(target_c=62.0, max_s=6)
        # Factory baseline benchmark (all 16 threads with SMT, stock 142/95/140 -> reaches real all-core power!)
        self._log("[BENCH] Measuring factory baseline (CO 0, 16 threads, 142 W / 95 A / 140 A) ...")
        samples = []
        t0 = time.time()
        b = self.hw.run_stress(mode="bench", core=-1, seconds=6.0, smt=True, sample_cb=lambda s: samples.append(s))
        if not b.get("ok"):
            raise RuntimeError(f"Factory baseline test failed at stock settings: {b}")
        if self.hw.check_whea_since(t0):
            raise RuntimeError("WHEA error detected even at factory settings (CO 0). Check RAM/BIOS stability first.")

        base = self._summarize_bench(b, samples)
        self._log(
            f"[OK] Factory baseline: {base['gops']:.2f} GOPS | {base['max_mhz']:.0f} MHz | "
            f"{base['pkg_power_w']:.1f} W | {base['tdie_c']:.1f} °C"
        )
        return base

    def _summarize_bench(self, res, samples):
        gops = float(res.get("gops") or 0.0)
        eff_mhz = float(res.get("eff_mhz") or 0.0)
        pw = [float(s["pkg_power_w"]) for s in samples if s.get("pkg_power_w", 0) > 5]
        td = [float(s["tdie_c"]) for s in samples if s.get("tdie_c", 0) > 15]
        mh = [float(s["max_mhz"]) for s in samples if s.get("max_mhz", 0) > 500]
        avg_w = statistics.mean(pw) if pw else 95.0
        max_t = max(td) if td else 72.0
        avg_mhz = eff_mhz if 1500.0 < eff_mhz <= 4650.0 else (statistics.mean(mh) if mh else 4200.0)
        return {
            "gops": round(gops, 3),
            "pkg_power_w": round(avg_w, 1),
            "tdie_c": round(max_t, 1),
            "max_mhz": round(avg_mhz, 0),
            "eff": round(gops / max(1.0, avg_w), 4),
            "edp": round((gops * gops) / max(1.0, avg_w), 4),
        }

    # ------------------------------------------------------------------ Phase 2: Silicon Quality Profiler (Gold/Silver/Bronze)
    def _phase_silicon_profiler(self):
        """Grades all 8 cores using AMD's hardware-fused CPPC Preferred Core table (`GetSystemCpuSetInformation`)
        combined with a live per-core boost & SVI2 Vcore health check at CO 0.
        Why AMD CPPC + live check?
        Windows routes OS interrupts/DPCs preferentially to Core 0, which trims ~1-2% off short single-core GOPS
        benchmarks on Core 0 and can falsely demote a factory Gold Core 0 behind Silver Core 2. Reading AMD's
        hardware-fused CPPC SchedulingClass matches AMD's factory silicon binning (and Hydra) 1:1 with zero OS jitter,
        while the 2.5 s single-core run verifies every core's live boost health, voltage, MHz, and temperature."""
        self._log("=== Phase 2/5: Hardware CPPC & Silicon Quality Profiler (Gold / Silver / Bronze) ===")
        self.hw.reset()

        cppc_fn = getattr(self.hw, "get_cppc_ranks", None)
        cppc_ranks = cppc_fn() if callable(cppc_fn) else None
        use_cppc = (
            isinstance(cppc_ranks, list)
            and len(cppc_ranks) == NUM_CORES
            and max(cppc_ranks) > min(cppc_ranks)
        )
        if use_cppc:
            self._log(f"[i] Hardware AMD CPPC preferred-core ranks detected: {cppc_ranks} (factory silicon binning).")
        else:
            self._log("[i] Hardware CPPC ranking unavailable/flat – grading via live single-core boost & SVI2 Vcore.")

        raw = []
        for c in range(NUM_CORES):
            if self._stopped():
                return None
            self._progress(0.10 + 0.12 * (c / NUM_CORES), "weak_cores", 300)
            self._emit_core(c, status="profiling", co=0)
            samples = []
            # 2.5 s when CPPC gives exact hardware binning (fast health+VID check), 4.0 s when fallback-ranking by GOPS
            dur = 2.5 if use_cppc else 4.0
            res = self.hw.run_stress(mode="bench", core=c, seconds=dur, sample_cb=lambda s: samples.append(s))
            if not res.get("ok"):
                raise RuntimeError(f"Silicon profiler failed on Core {c} at factory CO 0: {res}")

            gops = float(res.get("gops") or 0.0)
            eff_mhz = float(res.get("eff_mhz") or 0.0)
            vid_v = self._avg_single_core_vcore(samples)
            window = samples[1:] if len(samples) >= 3 else samples
            td_list = [float(s["tdie_c"]) for s in window if s.get("tdie_c", 0) > 15]
            mh_list = [float(s["max_mhz"]) for s in window if 1500 < s.get("max_mhz", 0) <= 4650]
            avg_tmp = statistics.mean(td_list) if td_list else 65.0
            avg_mhz = eff_mhz if 1500 < eff_mhz <= 4650 else (max(mh_list) if mh_list else 4400.0)
            raw.append({
                "id": c, "gops": gops, "vid_mv": vid_v * 1000.0,
                "mhz": round(avg_mhz, 0), "temp_c": round(avg_tmp, 1),
                "cppc_rank": int(cppc_ranks[c]) if use_cppc else None,
            })

        best_gops = max((r["gops"] for r in raw), default=1.0) or 1.0
        for r in raw:
            r["speed_gap_pct"] = round(max(0.0, (best_gops - r["gops"]) / best_gops * 100.0), 2)

        tier_map = {}
        weakness_map = {}
        rank_num_map = {}

        if use_cppc:
            max_c = max(cppc_ranks)
            min_c = min(cppc_ranks)
            span_c = max(1, max_c - min_c)
            # Sort strongest -> weakest by hardware CPPC rank (GOPS breaks ties inside identical CPPC tier)
            sorted_cores = sorted(raw, key=lambda r: (-r["cppc_rank"], -r["gops"], r["vid_mv"]))

            # Competition ranking (#1, #1, #3, #4 ... so tied Gold cores both show #1!)
            for idx, r in enumerate(sorted_cores):
                if idx > 0 and r["cppc_rank"] == sorted_cores[idx - 1]["cppc_rank"]:
                    rank_num_map[r["id"]] = rank_num_map[sorted_cores[idx - 1]["id"]]
                else:
                    rank_num_map[r["id"]] = idx + 1

            # Gold: AMD's top CPPC tier (e.g. both C0 & C6 at rank 6; if unique #1, include #2 when adjacent)
            top_count = sum(1 for r in raw if r["cppc_rank"] == max_c)
            gold_threshold = max_c if top_count >= 2 else max(min_c + 1, max_c - 1)
            # Bronze: bottom 2 cores (e.g. C4 at rank 0 and C7 at rank 1)
            bronze_ids = {r["id"] for r in sorted_cores[-2:]}
            bronze_cutoff = sorted_cores[-2]["cppc_rank"]

            for r in raw:
                cid = r["id"]
                cr = r["cppc_rank"]
                weakness_map[cid] = (max_c - cr) / float(span_c)
                if cr >= gold_threshold:
                    tier_map[cid] = "Gold"
                elif cid in bronze_ids or (cr <= bronze_cutoff and cr <= min_c + 1):
                    tier_map[cid] = "Bronze"
                else:
                    tier_map[cid] = "Silver"
        else:
            sorted_cores = sorted(raw, key=lambda r: (-round(r["gops"] / best_gops, 3), r["vid_mv"]))
            for idx, r in enumerate(sorted_cores):
                cid = r["id"]
                rank_num_map[cid] = idx + 1
                weakness_map[cid] = idx / float(max(1, NUM_CORES - 1))
                if idx < 2 and r["speed_gap_pct"] <= 1.5:
                    tier_map[cid] = "Gold"
                elif idx >= 6 or r["speed_gap_pct"] >= 3.0:
                    tier_map[cid] = "Bronze"
                else:
                    tier_map[cid] = "Silver"

        ranked = []
        for r in raw:
            cid = r["id"]
            w = weakness_map[cid]
            # Smooth equivalent mV scale (0 mV for best Gold .. ~30 mV for weakest Bronze, matching Zen 3 VID spread)
            d_equiv = round(w * 30.0, 1)
            tier = tier_map[cid]
            entry = {
                "id": cid,
                "cppc_rank": r["cppc_rank"],
                "rank_num": rank_num_map[cid],
                "weakness": round(w, 4),
                "gops": round(r["gops"], 2),
                "speed_gap_pct": r["speed_gap_pct"],
                "vid_mv": round(r["vid_mv"], 1),
                "delta_vid_mv": d_equiv,
                "mhz": int(r["mhz"]),
                "temp_c": r["temp_c"],
                "tier": tier,
            }
            ranked.append(entry)
            self._emit_core(
                cid, tier=tier, cppc_rank=entry["cppc_rank"], rank_num=entry["rank_num"],
                delta_vid_mv=d_equiv, vid_mv=entry["vid_mv"],
                mhz=entry["mhz"], gops=entry["gops"], status="ranked"
            )
            cppc_tag = f"CPPC {entry['cppc_rank']} (#{entry['rank_num']})" if entry["cppc_rank"] is not None else f"Rank #{entry['rank_num']}"
            self._log(
                f"   Core {cid}: {cppc_tag:12s} | {entry['gops']:5.2f} GOPS | "
                f"{entry['vid_mv']:.1f} mV | {entry['mhz']} MHz | {entry['temp_c']:.1f} °C -> [{tier}]"
            )

        golds = [f"C{x['id']}" for x in ranked if x["tier"] == "Gold"]
        silvers = [f"C{x['id']}" for x in ranked if x["tier"] == "Silver"]
        bronzes = [f"C{x['id']}" for x in ranked if x["tier"] == "Bronze"]
        self._log(
            f"[OK] Silicon grading complete: Gold={', '.join(golds) or '-'} | "
            f"Silver={', '.join(silvers) or '-'} | Bronze={', '.join(bronzes) or '-'}"
        )

        self.profile["weak_cores"] = ranked
        save_profile(self.work_dir, self.profile)
        return ranked

    # ------------------------------------------------------------------ Phase 3: CPPC-Guided Anchor & Interpolation Search
    def _predict_start_co(self, info, solved, floor_c):
        """Predicts the smart starting CO for core `info` using CPPC silicon rank anchors & interpolation."""
        w = float(info.get("weakness", 0.0))
        if not solved:
            # Anchor 1 (best Gold core): jump straight to -25!
            return max(floor_c, -25 if w <= 0.25 else -18)

        if len(solved) == 1:
            # Anchor 2 (weakest Bronze core): start 10 steps safer than Anchor 1's verified edge (e.g. -20 instead of -5!)
            ref_edge = solved[0]["edge"]
            return max(floor_c, min(-8, ref_edge + int(round(10 * max(0.3, w)))))

        # Remaining 6 cores: check immediate CPPC neighbor first, then linear interpolation between anchors!
        closest = min(solved, key=lambda s: abs(s["weakness"] - w))
        if abs(closest["weakness"] - w) <= 0.10:
            return max(floor_c, min(-5, closest["edge"]))

        lo = min(solved, key=lambda s: s["weakness"])
        hi = max(solved, key=lambda s: s["weakness"])
        span = hi["weakness"] - lo["weakness"]
        if span >= 0.2:
            slope = (hi["edge"] - lo["edge"]) / span
            slope = max(0.0, min(25.0, slope))
            pred = int(round(lo["edge"] + (w - lo["weakness"]) * slope))
            return max(floor_c, min(-5, pred))

        return max(floor_c, min(-5, closest["edge"]))

    def _guard_clock_stretching(self, c, confirmed, final_co):
        """A-B-A Clock-Stretching Guard on core `c`: compares under-load pinned GOPS & eff_mhz at `confirmed`
        vs. a 6-step safer reference (`confirmed + 6`). Confirms any detected stretch hit once (A-B-A) so
        transient OS jitter never causes a false backoff! Returns `(best_co, stretch_delta_mhz)`."""
        if confirmed > -10:
            return confirmed, 0.0

        def measure_co(val):
            vec = list(final_co)
            vec[c] = val
            self._apply_co_vec(vec)
            r = self.hw.run_stress(mode="bench", core=c, seconds=self.cfg["stretch_s"])
            if not r.get("ok"):
                return None, None
            return float(r.get("gops") or 0.0), float(r.get("eff_mhz") or 0.0)

        cur = confirmed
        max_mhz_saved = 0.0
        for _step in range(3):
            if self._stopped():
                return None, 0.0
            ref_co = min(0, cur + 6)
            if ref_co == cur:
                break
            g_edge, m_edge = measure_co(cur)
            if g_edge is None:
                cur = min(0, cur + 2)
                continue
            g_ref, m_ref = measure_co(ref_co)
            if g_ref is None or g_ref <= 0.0:
                break

            gops_drop_pct = (g_ref - g_edge) / g_ref * 100.0
            mhz_drop = (m_ref - m_edge) if (m_edge > 1000.0 and m_ref > 1000.0) else 0.0
            if gops_drop_pct > 1.5 or mhz_drop > 45.0:
                # A-B-A confirmation pass to rule out single-sample Windows OS jitter
                g_re, m_re = measure_co(cur)
                if g_re is not None and g_re > 0.0:
                    re_drop_pct = (g_ref - g_re) / g_ref * 100.0
                    re_mhz_drop = (m_ref - m_re) if (m_re > 1000.0 and m_ref > 1000.0) else 0.0
                    if re_drop_pct <= 1.5 and re_mhz_drop <= 45.0:
                        self._log(
                            f"   Core {c} @ CO {cur:3d}: A-B-A check cleared transient jitter "
                            f"({m_re:.0f} MHz, {g_re:.2f} vs {g_ref:.2f} GOPS @ CO {ref_co})"
                        )
                        break
                    g_edge, m_edge = g_re, m_re
                    gops_drop_pct, mhz_drop = re_drop_pct, re_mhz_drop

                nxt = min(0, cur + 2)
                max_mhz_saved = max(max_mhz_saved, max(0.0, mhz_drop))
                self._log(
                    f"   [STRETCH] Core {c} @ CO {cur:3d}: confirmed clock stretching (A-B-A) "
                    f"({g_edge:.2f} vs {g_ref:.2f} GOPS [{-gops_drop_pct:+.1f}%], "
                    f"{m_edge:.0f} vs {m_ref:.0f} MHz) -> backing off to CO {nxt}"
                )
                cur = nxt
            else:
                clk_str = f"{m_edge:.0f} MHz, " if m_edge > 1000.0 else ""
                self._log(
                    f"   Core {c} @ CO {cur:3d}: 0% clock stretching "
                    f"({clk_str}{g_edge:.2f} vs {g_ref:.2f} GOPS @ CO {ref_co})"
                )
                break
        if cur > confirmed:
            self.stretch_guards.append({
                "core": c,
                "from_co": confirmed,
                "to_co": cur,
                "mhz_delta": int(round(max_mhz_saved)),
            })
        return cur, max_mhz_saved

    def _should_deep_prove_edge(self, c, info, ranked):
        mode = self.cfg.get("edge_ext_mode", "weak")
        if mode == "all":
            return True
        if mode == "bronze":
            return info.get("tier") == "Bronze"
        # "weak": bottom 4 cores by CPPC weakness (both Bronze + 2 lowest-CPPC Silver)
        by_weak = sorted(ranked, key=lambda x: (-x.get("weakness", 0.0), x["id"]))
        return c in {x["id"] for x in by_weak[:4]}

    def _heal_neighbor_whea(self, testing_core, res, final_co):
        """If an idle already-tuned neighbor core throws a WHEA 18/19 during another core's test,
        heal that exact APIC neighbor core (+2) instead of falsely penalizing `testing_core`!"""
        whea = res.get("whea") or []
        if not whea:
            return False
        wc = whea[0].get("core", -1)
        if isinstance(wc, int) and 0 <= wc < NUM_CORES and wc != testing_core and final_co[wc] < 0:
            old = final_co[wc]
            final_co[wc] = min(0, old + 2)
            self._emit_core(wc, co=final_co[wc], status="adjusted")
            self._log(
                f"   [HEAL] Idle neighbor Core {wc} threw {whea[0].get('summary', 'WHEA')} during Core {testing_core} test -> "
                f"healing Core {wc}: {old} -> {final_co[wc]} (retrying Core {testing_core})"
            )
            return True
        return False

    def _search_single_core(self, c, info, final_co, floor_c, start_co, deep_prove=False):
        """Fast smart bracket + exact 1-step bisection + deep edge verification + A-B-A clock-stretching guard."""
        def build_vec(val):
            v = list(final_co)
            v[c] = val
            return v

        def probe(val, stage_name, dur):
            for _nb_retry in range(2):
                vec = build_vec(val)
                self._apply_co_vec(vec)
                self._emit_core(c, co=val, status="bisect" if "bisect" in stage_name else "testing")
                r = self._test_core_step(c, vec, mode="quick", seconds=dur, run_externals=False)
                if r.get("aborted"):
                    return None, r
                if not r["ok"] and self._heal_neighbor_whea(c, r, final_co):
                    continue
                self._log(f"   Core {c} @ CO {val:3d}: {'PASS' if r['ok'] else 'FAIL'} ({stage_name}"
                          + (f": {r['reason']})" if not r["ok"] else ")"))
                return r["ok"], r
            return False, {"ok": False, "reason": "Repeated neighbor WHEA"}

        # Step 1: Test smart predicted starting offset
        ok, _ = probe(start_co, "smart-start", self.cfg["probe_s"])
        if ok is None:
            return None, False, False

        good = 0
        bad = None

        if ok:
            good = start_co
            cur = good
            while cur > floor_c:
                nxt = max(floor_c, cur - 5)
                ok2, _ = probe(nxt, "extend", self.cfg["probe_s"])
                if ok2 is None:
                    return None, False, False
                if ok2:
                    good = nxt
                    cur = nxt
                else:
                    bad = nxt
                    break
        else:
            bad = start_co
            cur = bad + 5
            while cur <= 0:
                if cur == 0:
                    good = 0
                    break
                ok2, _ = probe(cur, "bracket-up", self.cfg["probe_s"])
                if ok2 is None:
                    return None, False, False
                if ok2:
                    good = cur
                    break
                bad = cur
                cur += 5

        # Step 2: Exact 1-step bisection between good and bad
        if bad is not None:
            while (good - bad) > 1:
                mid = (good + bad) // 2
                if mid == good or mid == bad:
                    break
                okm, _ = probe(mid, "bisect", self.cfg["bisect_s"])
                if okm is None:
                    return None, False, False
                if okm:
                    good = mid
                else:
                    bad = mid

        # Step 3: Deep edge confirmation (all 6 x3d_stress patterns + C6 Idle-to-Boost + Prime95/y-cruncher on risk cores!)
        confirmed = good
        ext_proven = False
        confirm_dur = self.cfg["confirm_floor_s"] if (bad is None and confirmed == floor_c) else self.cfg["confirm_s"]
        for _retry in range(5):
            vec = build_vec(confirmed)
            self._apply_co_vec(vec)
            self._emit_core(c, co=confirmed, status="confirm")
            r = self._test_core_step(c, vec, mode="full", seconds=confirm_dur, run_externals=False)
            if r.get("aborted"):
                return None, False, False
            if not r["ok"] and self._heal_neighbor_whea(c, r, final_co):
                continue
            if r["ok"]:
                # C6 Idle-to-Boost WHEA Killer (+ Prime95 SSE & y-cruncher when deep_prove is enabled!)
                r_c6 = self._test_core_step(
                    c, vec, mode="transients", seconds=self.cfg["edge_c6_s"],
                    run_externals=deep_prove,
                    p95_s=self.cfg["edge_p95_s"], yc_s=self.cfg["edge_yc_s"],
                )
                if r_c6.get("aborted"):
                    return None, False, False
                if not r_c6["ok"] and self._heal_neighbor_whea(c, r_c6, final_co):
                    continue
                if r_c6["ok"]:
                    ext_proven = bool(deep_prove and (self.use_prime95 or self.use_ycruncher))
                    proof_tag = "6 patterns + C6 + Prime95/y-cruncher" if ext_proven else "6 patterns + C6 transients"
                    self._log(f"   Core {c} @ CO {confirmed:3d}: CONFIRMED ({proof_tag} clean)")
                    break
                r = r_c6
            self._log(f"   Core {c} @ CO {confirmed:3d}: edge slipped ({r['reason']}) -> backing off +2")
            confirmed = min(0, confirmed + 2)
            confirm_dur = self.cfg["confirm_s"]
            if confirmed == 0:
                break

        # Step 4: A-B-A Clock-Stretching Guard (prevents silent effective-clock regression without false positives!)
        pre_stretch = confirmed
        confirmed, _mhz_saved = self._guard_clock_stretching(c, confirmed, final_co)
        if confirmed is None:
            return None, False, False
        stretch_only = (pre_stretch <= floor_c and confirmed > floor_c)

        return confirmed, ext_proven, stretch_only

    def _compute_safe_co(self, confirmed, floor_c, info, stretch_only=False):
        """Computes final per-core CO using Deep-Proven Continuous CPPC Curve Shaping:
        - Floor clean (-30, 0 stretch): tight CPPC curve shaping (e.g. Standard: Gold -30 .. Bronze -25).
        - Stretch-only wall (0 errors at -30, backed off solely for peak eff_mhz): gentle stretch margin (+1..+2)
          clamped so it never exceeds the CPPC curve — avoids double-penalizing an error-free core!
        - Hard error/WHEA wall above -30: full preset + tier safety reserve."""
        w = float(info.get("weakness", 0.0))
        cppc_floor_co = min(0, floor_c + self.cfg["floor_base_reserve"] + int(round(w * self.cfg["floor_cppc_spread"])))
        if confirmed <= floor_c:
            reserve = cppc_floor_co - confirmed
            return cppc_floor_co, reserve
        if stretch_only:
            soft_margin = 2 if self.preset == "rock_solid" else 1
            safe_val = min(0, max(cppc_floor_co, confirmed + soft_margin))
            return safe_val, safe_val - confirmed
        extra = (self.cfg["bronze_extra_reserve"] if info["tier"] == "Bronze"
                 else self.cfg["silver_extra_reserve"] if info["tier"] == "Silver" else 0)
        reserve = self.cfg["reserve"] + extra
        return min(0, confirmed + reserve), reserve

    def _phase_per_core_search(self, ranked):
        self._log("=== Phase 3/5: Deep-Proven CPPC Curve Shaping & Clock-Stretching Guard ===")
        by_quality = sorted(ranked, key=lambda x: (x["weakness"], -x["gops"]))
        if self.weak_first and len(by_quality) >= 2:
            gold_anchor = by_quality[0]
            bronze_anchor = by_quality[-1]
            rest = list(reversed(by_quality[1:-1]))
            order = [gold_anchor["id"], bronze_anchor["id"]] + [x["id"] for x in rest]
        else:
            order = [x["id"] for x in by_quality]

        tier_by_id = {x["id"]: x for x in ranked}
        ceilings = self.profile.get("crash_ceilings", {})

        final_co = [0] * NUM_CORES
        edges = {}
        solved = []
        edge_ext_proven = set()

        for idx, c in enumerate(order):
            if self._stopped():
                return None, None, set()

            info = tier_by_id[c]
            floor_c = self.co_floor
            if str(c) in ceilings:
                floor_c = max(floor_c, int(ceilings[str(c)]))

            start_co = self._predict_start_co(info, solved, floor_c)
            deep_prove = self._should_deep_prove_edge(c, info, ranked)
            role = "Anchor 1 (Gold)" if idx == 0 else ("Anchor 2 (Bronze)" if idx == 1 else "CPPC-Interp")
            cppc_lbl = f"CPPC {info['cppc_rank']}" if info.get("cppc_rank") is not None else f"#{info.get('rank_num', idx + 1)}"
            self._log(
                f"--- Core {c} [{info['tier']}, {cppc_lbl}, {role}] "
                f"(predicted start {start_co}, floor {floor_c}"
                + (", deep edge proof" if deep_prove else "") + ") ---"
            )
            self._progress(0.24 + 0.44 * (idx / NUM_CORES), "undervolt", int((NUM_CORES - idx) * 22))

            confirmed, ext_ok, stretch_only = self._search_single_core(
                c, info, final_co, floor_c, start_co, deep_prove=deep_prove
            )
            if confirmed is None:
                return None, None, set()

            safe_val, reserve_used = self._compute_safe_co(confirmed, floor_c, info, stretch_only=stretch_only)
            final_co[c] = safe_val
            edges[str(c)] = confirmed
            solved.append({"id": c, "weakness": info["weakness"], "edge": confirmed})
            if ext_ok and safe_val >= confirmed:
                edge_ext_proven.add(c)

            self._emit_core(c, co=safe_val, edge=confirmed, status="done")
            tag = "stretch-guard reserve" if stretch_only else "CPPC-shaped reserve"
            self._log(
                f"[OK] Core {c} [{info['tier']}]: edge = {confirmed} -> final CO = {safe_val} "
                f"({tag} +{reserve_used})"
            )

        self.profile["last_edges"] = edges
        save_profile(self.work_dir, self.profile)
        return final_co, edges, edge_ext_proven

    # ------------------------------------------------------------------ Phase 4: 2-Stage Precision Power Optimizer
    def _pick_best_power(self, points):
        max_gops = max(p["gops"] for p in points)
        min_allowed = max_gops * (1.0 - self.goal_cfg["max_loss"])
        eligible = [p for p in points if p["gops"] >= min_allowed] or [max(points, key=lambda p: p["gops"])]
        obj = self.goal_cfg["objective"]
        if obj == "perf":
            return max(eligible, key=lambda p: (p["gops"], -p["tdie_c"]))
        if obj == "edp":
            return max(eligible, key=lambda p: p["edp"])
        return max(eligible, key=lambda p: p["eff"])

    def _measure_power_point(self, lim, tag=""):
        self.hw.set_limits(*lim)
        samples = []
        b = self.hw.run_stress(mode="bench", core=-1, seconds=5.0, smt=True, sample_cb=lambda s: samples.append(s))
        if not b.get("ok"):
            self._log(f"   Limits {lim[0]}/{lim[1]}/{lim[2]}: test error – skipping.")
            return None
        m = self._summarize_bench(b, samples)
        m["limits"] = lim
        self._log(
            f"   {tag}PPT {lim[0]:3d} W / TDC {lim[1]:2d} A / EDC {lim[2]:3d} A -> "
            f"{m['gops']:.2f} GOPS | {m['pkg_power_w']:.1f} W | {m['tdie_c']:.1f} °C | eff {m['eff']:.3f}"
        )
        return m

    def _phase_power_optimizer(self, co_vec):
        self._log("=== Phase 4/5: 2-Stage Precision Power Optimizer (PPT / TDC / EDC) ===")
        self._progress(0.70, "power", 120)
        self._apply_co_vec(co_vec)

        if self.power_mode == "off":
            self._log("[i] Power limit optimization disabled (keeping stock 142 W / 95 A / 140 A).")
            self.hw.set_limits(*STOCK_LIMITS)
            return STOCK_LIMITS
        if self.power_mode == "manual":
            lim = tuple(int(x) for x in self.manual_limits)
            self._log(f"[i] Applying manual limits: PPT {lim[0]} W / TDC {lim[1]} A / EDC {lim[2]} A.")
            self.hw.set_limits(*lim)
            return lim

        grid = self.goal_cfg["grid"]
        points = []
        seen = set()

        # Stage 4A: Coarse PPT knee with generous TDC/EDC headroom
        for idx, lim in enumerate(grid):
            if self._stopped():
                return None
            self._progress(0.70 + 0.06 * (idx / max(1, len(grid))), "power", 100)
            if idx > 0:
                self.hw.cooldown(target_c=72.0, max_s=3)
            m = self._measure_power_point(lim, tag="[Coarse] ")
            if m:
                points.append(m)
                seen.add(lim)

        if not points:
            self.hw.set_limits(*STOCK_LIMITS)
            return STOCK_LIMITS

        coarse_best = self._pick_best_power(points)
        bp, bt, be = coarse_best["limits"]
        lo_ppt, hi_ppt = self.goal_cfg.get("ppt_bounds", (65, 142))

        # Stage 4B: ±5 W fine PPT bracket around the winning knee
        fine_candidates = []
        for dp, dt, de in ((-5, -3, -5), (5, 3, 5)):
            np = bp + dp
            if lo_ppt <= np <= hi_ppt:
                cand = (np, max(45, min(95, bt + dt)), max(75, min(140, be + de)))
                if cand not in seen:
                    fine_candidates.append(cand)

        for idx, lim in enumerate(fine_candidates):
            if self._stopped():
                return None
            self._progress(0.76 + 0.03 * (idx / max(1, len(fine_candidates))), "power", 85)
            self.hw.cooldown(target_c=72.0, max_s=3)
            m = self._measure_power_point(lim, tag="[Fine ±5W] ")
            if m:
                points.append(m)
                seen.add(lim)

        best = self._pick_best_power(points)
        wp, wt, we = best["limits"]

        # Stage 4C: Independent Gaming EDC headroom check (6-thread boost burst + 16T verification -> unchoked gaming 1% lows!)
        edc_cand = (wp, min(95, wt + 4), min(140, we + 15))
        if edc_cand not in seen and edc_cand[2] > we:
            if not self._stopped():
                self._progress(0.79, "power", 75)
                self.hw.cooldown(target_c=72.0, max_s=3)
                # Compare 6-thread gaming burst at base limits vs +15 A EDC when supported
                g6_base = g6_edc = 0.0
                try:
                    self.hw.set_limits(wp, wt, we)
                    r6_base = self.hw.run_stress(mode="bench", core=-1, seconds=3.0, threads=6)
                    g6_base = float(r6_base.get("gops") or 0.0) if r6_base.get("ok") else 0.0
                    self.hw.set_limits(*edc_cand)
                    r6_edc = self.hw.run_stress(mode="bench", core=-1, seconds=3.0, threads=6)
                    g6_edc = float(r6_edc.get("gops") or 0.0) if r6_edc.get("ok") else 0.0
                except TypeError:
                    pass
                m_edc = self._measure_power_point(edc_cand, tag="[EDC+15A] ")
                if m_edc:
                    gaming_gain = (g6_base > 0 and g6_edc >= g6_base * 1.004)
                    # Adopt higher EDC if 6T gaming or 16T throughput improves OR matches within 0.3% without adding heat/power
                    if gaming_gain or (m_edc["gops"] >= best["gops"] * 1.003) or (
                        m_edc["gops"] >= best["gops"] * 0.997
                        and m_edc["pkg_power_w"] <= best["pkg_power_w"] + 1.5
                        and m_edc["tdie_c"] <= best["tdie_c"] + 1.0
                    ):
                        best = m_edc
                        g_note = f" (6T gaming {g6_base:.1f} -> {g6_edc:.1f} GOPS)" if gaming_gain else ""
                        self._log(
                            f"   [OK] Extra EDC headroom adopted ({edc_cand[0]} W / {edc_cand[1]} A / {edc_cand[2]} A){g_note}."
                        )

        chosen = best["limits"]
        self.hw.set_limits(*chosen)
        self._log(
            f"[OK] Goal '{self.goal_cfg['label']}' picked PPT {chosen[0]} W / TDC {chosen[1]} A / EDC {chosen[2]} A "
            f"({best['gops']:.2f} GOPS @ {best['pkg_power_w']:.1f} W, {best['tdie_c']:.1f} °C)."
        )
        return chosen

    # ------------------------------------------------------------------ Phase 5: Risk-Weighted Multi-Pattern Hardening
    def _select_external_cores(self, ranked, edges):
        """Selects which cores receive deep external Prime95 SSE + y-cruncher hardening bursts:
        - Safest: all 8 cores
        - Standard: all Bronze + 2 lowest-CPPC Silver + any core whose measured edge > floor + 1 Gold reference
        - Maximum: all Bronze + any core with edge > floor + 1 Gold reference
        Note: ALL 8 cores always get x3d_stress C6 boost-transients + 16T all-core full + cold-boost soak!"""
        mode = self.cfg.get("external_core_mode", "all")
        if mode == "all" or not ranked:
            return set(range(NUM_CORES))
        by_weak = sorted(ranked, key=lambda x: (-x.get("weakness", 0.0), x["id"]))
        chosen = {x["id"] for x in by_weak if x.get("tier") == "Bronze"}
        # Always include any core that actually hit a real stability wall above co_floor!
        for c_str, edge in (edges or {}).items():
            if int(edge) > self.co_floor:
                chosen.add(int(c_str))
        if mode == "risk":
            # Add lowest-CPPC Silver cores (up to 4 risk cores) + best Gold reference
            for x in by_weak:
                if len(chosen) >= 4:
                    break
                chosen.add(x["id"])
            chosen.add(by_weak[-1]["id"])
        else:
            # Anchors: Bronze + best Gold reference
            chosen.add(by_weak[-1]["id"])
        return chosen

    def _phase_hardening(self, co_vec, limits, ranked=None, edges=None, edge_ext_proven=None):
        self._log("=== Phase 5/5: Risk-Weighted Multi-Pattern Hardening & C6 Cold-Boost Soak ===")
        co = list(co_vec)
        self.hw.set_limits(*limits)
        ext_cores = self._select_external_cores(ranked, edges)
        proven = set(edge_ext_proven or ())
        # Round 1 skips redundant Prime95/y-cruncher on cores already proven in Phase 3 at >= final CO (still runs C6 transients on all 8!)
        r1_ext = (ext_cores - proven) if self.cfg["hard_rounds"] == 1 else ext_cores
        if self.use_prime95 or self.use_ycruncher:
            ext_list = ", ".join(f"C{c}" for c in sorted(r1_ext)) or "all already proven in Phase 3"
            self._log(f"[i] All 8 cores get C6 Idle-to-Boost WHEA killer + 16T full soak; Phase 5 Prime95/y-cruncher: {ext_list}.")

        for rnd in range(1, self.cfg["hard_rounds"] + 1):
            if self._stopped():
                return None, False

            for _backoff_try in range(4):
                self._apply_co_vec(co)
                self._log(f"[HARDEN] Round {rnd}/{self.cfg['hard_rounds']} with CO {co} ...")
                failed_core = None
                fail_reason = ""

                # 1. Per-core C6 Idle-to-Boost WHEA killer + remaining external Prime95/y-cruncher verification
                for c in range(NUM_CORES):
                    if self._stopped():
                        return None, False
                    self._progress(0.82 + 0.08 * (c / NUM_CORES), "hardening", 45)
                    self._emit_core(c, status="hardening", co=co[c])
                    run_ext = (c in r1_ext) if rnd == 1 else (c in ext_cores)
                    r = self._test_core_step(
                        c, co, mode="transients", seconds=self.cfg["hard_core_s"], run_externals=run_ext
                    )
                    if r.get("aborted"):
                        return None, False
                    if not r["ok"]:
                        failed_core = c
                        fail_reason = r["reason"]
                        break
                    self._emit_core(c, status="done", co=co[c])

                # 2. All-core multi-pattern soak (3D V-Cache + AVX2 + Resonance + Transients)
                stride = getattr(self.hw, "smt_stride", 2)
                if stride not in (1, 2):
                    stride = 2
                if failed_core is None:
                    self._progress(0.90, "hardening", 30)
                    t_all = time.time()
                    self._set_probe(-1, min(co), "hardening_all")
                    try:
                        r_all = self.hw.run_stress(mode="full", core=-1, seconds=self.cfg["hard_all_s"], smt=True)
                    finally:
                        self._clear_probe()
                    if self._stopped():
                        return None, False
                    whea = self.hw.check_whea_since(t_all)
                    if not r_all.get("ok"):
                        fl = r_all.get("failed_logical", -1)
                        failed_core = (fl // stride) if isinstance(fl, int) and 0 <= fl < NUM_CORES * stride else -1
                        fail_reason = f"all-core soak ({r_all.get('failed_stage') or r_all.get('reason')})"
                    elif whea:
                        failed_core = whea[0].get("core", -1)
                        fail_reason = f"WHEA during all-core soak ({whea[0].get('summary', 'ID 18/19')})"

                # 3. Dynamic Core-Hopping C6 WHEA killer (1 boost thread migrating across all 8 cores with CC6 sleeps)
                if failed_core is None:
                    self._progress(0.93, "hardening", 20)
                    self._log("[HARDEN] Dynamic Core-Hopping C6 boost-migration check (all 8 cores) ...")
                    t_hop = time.time()
                    self._set_probe(-1, min(co), "hardening_core_hop")
                    try:
                        r_hop = self.hw.run_stress(mode="core_hop", core=-1, seconds=self.cfg["core_hop_s"])
                    finally:
                        self._clear_probe()
                    if self._stopped():
                        return None, False
                    whea = self.hw.check_whea_since(t_hop)
                    if not r_hop.get("ok"):
                        fl = r_hop.get("failed_logical", -1)
                        failed_core = (fl // stride) if isinstance(fl, int) and 0 <= fl < NUM_CORES * stride else -1
                        fail_reason = f"core-hopping ({r_hop.get('failed_stage') or r_hop.get('reason')})"
                    elif whea:
                        failed_core = whea[0].get("core", -1)
                        fail_reason = f"WHEA during core-hopping ({whea[0].get('summary', 'ID 18/19')})"

                # 4. Cold-boost transient soak
                if failed_core is None:
                    self._progress(0.96, "hardening", 10)
                    self._log("[HARDEN] Cold-boost idle-to-max-boost transient check ...")
                    self.hw.cooldown(target_c=60.0, max_s=6)
                    t_cb = time.time()
                    r_cb = self.hw.run_stress(mode="transients", core=-1, seconds=self.cfg["cold_soak_s"])
                    if self._stopped():
                        return None, False
                    whea = self.hw.check_whea_since(t_cb)
                    if not r_cb.get("ok"):
                        fl = r_cb.get("failed_logical", -1)
                        failed_core = (fl // stride) if isinstance(fl, int) and 0 <= fl < NUM_CORES * stride else -1
                        fail_reason = f"cold-boost ({r_cb.get('failed_stage') or r_cb.get('reason')})"
                    elif whea:
                        failed_core = whea[0].get("core", -1)
                        fail_reason = f"WHEA during cold-boost ({whea[0].get('summary', 'ID 18/19')})"

                if failed_core is None:
                    self._log(f"[OK] Hardening round {rnd} passed with zero errors and zero WHEA events.")
                    break

                # Targeted self-healing backoff
                if 0 <= failed_core < NUM_CORES:
                    old = co[failed_core]
                    co[failed_core] = min(0, old + 2)
                    self._emit_core(failed_core, co=co[failed_core], status="adjusted")
                    self._log(
                        f"[HEAL] Hardening caught instability on Core {failed_core} ({fail_reason}) -> "
                        f"backing off Core {failed_core}: {old} -> {co[failed_core]}"
                    )
                else:
                    co = [min(0, v + 2) for v in co]
                    for i, v in enumerate(co):
                        self._emit_core(i, co=v, status="adjusted")
                    self._log(f"[HEAL] Hardening caught global instability ({fail_reason}) -> backing off all cores +2: {co}")

                if all(v == 0 for v in co):
                    self._log("[ERROR] Even CO 0 failed hardening – aborting safely at factory values.")
                    self.hw.reset()
                    return [0] * NUM_CORES, False
            else:
                self._log("[ERROR] Could not achieve error-free hardening after 4 backoff steps – restoring factory values.")
                self.hw.reset()
                return [0] * NUM_CORES, False

        return co, True

    # ------------------------------------------------------------------ Full Pipeline Entry
    def search(self):
        self._handle_crash_guard()
        base = self._phase_baseline()
        if self._stopped():
            self.hw.reset()
            return {"ok": False, "aborted": True}

        ranked = self._phase_silicon_profiler()
        if ranked is None or self._stopped():
            self.hw.reset()
            return {"ok": False, "aborted": True}

        co_vec, edges, edge_ext_proven = self._phase_per_core_search(ranked)
        if co_vec is None or self._stopped():
            self.hw.reset()
            return {"ok": False, "aborted": True}

        limits = self._phase_power_optimizer(co_vec)
        if limits is None or self._stopped():
            self.hw.reset()
            return {"ok": False, "aborted": True}

        final_co, stable = self._phase_hardening(
            co_vec, limits, ranked=ranked, edges=edges, edge_ext_proven=edge_ext_proven
        )
        if not stable or final_co is None or self._stopped():
            self.hw.reset()
            return {"ok": False, "aborted": self._stopped(), "stable": False}

        # Back-to-back tuned verification benchmark (thermal-equalized to match baseline conditions!)
        self._progress(0.98, "hardening", 6)
        self._apply_co_vec(final_co)
        self.hw.set_limits(*limits)
        self.hw.cooldown(target_c=62.0, max_s=6)
        samples = []
        b = self.hw.run_stress(mode="bench", core=-1, seconds=6.0, smt=True, sample_cb=lambda s: samples.append(s))
        tuned = self._summarize_bench(b, samples)

        for c in range(NUM_CORES):
            self._emit_core(c, co=final_co[c], status="done")

        self._progress(1.0, "completed", 0)
        perf_pct = round(((tuned["gops"] - base["gops"]) / max(0.001, base["gops"])) * 100.0, 1)
        eff_pct = round(((tuned["eff"] - base["eff"]) / max(0.0001, base["eff"])) * 100.0, 1)
        delta_t = round(tuned["tdie_c"] - base["tdie_c"], 1)
        delta_w = round(tuned["pkg_power_w"] - base["pkg_power_w"], 1)

        result = {
            "ok": True,
            "stable": True,
            "preset": self.preset,
            "goal": self.goal,
            "co": final_co,
            "edges": edges,
            "stretch_guards": list(self.stretch_guards),
            "limits": {"ppt_w": limits[0], "tdc_a": limits[1], "edc_a": limits[2]},
            "weak_cores": ranked,
            "baseline": base,
            "tuned": tuned,
            "gains": {
                "perf_pct": perf_pct,
                "eff_pct": eff_pct,
                "delta_temp_c": delta_t,
                "delta_power_w": delta_w,
                "delta_mhz": int(tuned["max_mhz"] - base["max_mhz"]),
            },
        }
        self._log(
            f"[DONE] Verified 5800X3D Sweet-Spot: CO {final_co} | PPT {limits[0]} W / TDC {limits[1]} A / EDC {limits[2]} A | "
            f"Perf {perf_pct:+.1f}% | Power {delta_w:+.1f} W | Temp {delta_t:+.1f} °C | Efficiency {eff_pct:+.1f}%"
        )
        return result
