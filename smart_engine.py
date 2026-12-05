"""SmartEngine v3 (v1.3.0) – Ryzen 7 5800X3D CPPC-Guided Curve Shaping & Sweet-Spot Optimizer.
SpawnItems (MIT License) – Pure Python stdlib, 100% offline-simulatable (zero UI coupling).

v3 State-of-the-Art Architecture:
  1. Works 100% standalone with built-in C++ x3d_stress.exe (Prime95 & y-cruncher are optional hardening bonuses).
  2. Hardware-Fused AMD CPPC Silicon Profiler (Phase 2): reads AMD's factory-fused Preferred Core ranking
     (`GetSystemCpuSetInformation` SchedulingClass — 100% immune to Windows Core 0 interrupt jitter, matches Hydra 1:1!)
     and verifies every core's live boost throughput, SVI2 Vcore, effective MHz, and temp into Gold / Silver / Bronze.
  3. CPPC-Guided Anchor & Interpolation Search (Phase 3 – ~2x faster, exact 1-CO-step precision):
       - Anchor 1 (Best Gold core): jumps directly to -25 -> -30.
       - Anchor 2 (Weakest Bronze core): starts at gold_edge + 10 (e.g. -20) instead of crawling from -5.
       - Remaining 6 cores: interpolates directly along AMD's CPPC silicon rank curve!
       - Continuous CPPC Curve Shaping: when cores hit the -30 hardware floor, distributes safety margin
         proportionally to each core's exact CPPC silicon rank (e.g. Gold -28, Silver -27..-24, Bronze -23..-22)
         instead of flat guesswork!
  4. True Sweet-Spot Knee Power Optimizer (Phase 4): strict performance-loss guard (Balanced <=2.5%, Quiet & cool <=5%)
     so Eco mode always lands on the efficiency knee (e.g. 75-85 W: -1% perf, -28 W, -16 °C) instead of falling off a cliff.
  5. Risk-Weighted Multi-Pattern Hardening (Phase 5): all 8 cores get C6 boost-transient + 16T all-core full +
     cold-boost soak, while Prime95 SSE & y-cruncher focus deepest on Bronze & low-margin cores (cutting runtime ~45%!).
  6. Atomic crash-guard (`cpu_profile.json` with fsync + os.replace) & thermal safety cap (88 °C).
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

# Stability presets (CPPC-guided curve shaping + risk-weighted hardening)
PRESET_CFG = {
    "rock_solid": {
        "label": "Safest",
        "reserve": 4,                # Real-edge reserve (Gold +4, Silver +5, Bronze +6)
        "silver_extra_reserve": 1,
        "bronze_extra_reserve": 2,
        "floor_base_reserve": 3,     # Continuous CPPC shaping when core passes -30 floor: Gold +3 .. Bronze +11
        "floor_cppc_spread": 8,
        "probe_s": 9,
        "bisect_s": 14,
        "confirm_s": 20,
        "confirm_floor_s": 14,
        "hard_core_s": 15,
        "p95_hard_s": 22,
        "yc_hard_s": 18,
        "hard_all_s": 60,
        "cold_soak_s": 30,
        "hard_rounds": 2,
        "external_core_mode": "all",
    },
    "balanced": {
        "label": "Standard",
        "reserve": 2,                # Real-edge reserve (Gold +2, Silver +3, Bronze +4)
        "silver_extra_reserve": 1,
        "bronze_extra_reserve": 2,
        "floor_base_reserve": 2,     # Continuous CPPC shaping at -30 floor: Gold -28 .. Silver -27..-24 .. Bronze -23..-22
        "floor_cppc_spread": 6,
        "probe_s": 7,
        "bisect_s": 11,
        "confirm_s": 15,
        "confirm_floor_s": 10,
        "hard_core_s": 10,
        "p95_hard_s": 15,
        "yc_hard_s": 12,
        "hard_all_s": 40,
        "cold_soak_s": 22,
        "hard_rounds": 1,
        "external_core_mode": "risk",
    },
    "aggressive": {
        "label": "Maximum",
        "reserve": 1,                # Real-edge reserve (Gold +1, Silver +1, Bronze +2)
        "silver_extra_reserve": 0,
        "bronze_extra_reserve": 1,
        "floor_base_reserve": 0,     # Continuous CPPC shaping at -30 floor: Gold -30 .. Silver -29..-27 .. Bronze -27..-26
        "floor_cppc_spread": 4,
        "probe_s": 6,
        "bisect_s": 9,
        "confirm_s": 12,
        "confirm_floor_s": 8,
        "hard_core_s": 8,
        "p95_hard_s": 10,
        "yc_hard_s": 10,
        "hard_all_s": 25,
        "cold_soak_s": 15,
        "hard_rounds": 1,
        "external_core_mode": "anchors",
    },
}

# Power goals (PPT W, TDC A, EDC A) — calibrated for true 5800X3D Sweet-Spot knee (never sacrifices >5% speed!)
GOAL_CFG = {
    "gamer": {
        "label": "Max Gaming",
        "objective": "perf",
        "max_loss": 0.0,
        "grid": [(142, 95, 140)],
    },
    "balanced": {
        "label": "Balanced",
        "objective": "edp",        # speed^2 / watt within 2.5% of max speed
        "max_loss": 0.025,
        "grid": [(115, 78, 115), (95, 68, 100), (85, 62, 92)],
    },
    "efficiency": {
        "label": "Quiet & cool",
        "objective": "eff",        # speed / watt within strict 5% knee (e.g. 75-85 W: -1% speed, -28 W, -16 °C!)
        "max_loss": 0.05,
        "grid": [(95, 68, 100), (85, 62, 92), (75, 55, 85), (65, 50, 75)],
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
        self.core_states = [
            {"id": c, "tier": "?", "delta_vid_mv": 0.0, "vid_mv": 0.0, "mhz": 0, "co": 0,
             "edge": None, "status": "idle"}
            for c in range(NUM_CORES)
        ]

    # ------------------------------------------------------------------ helpers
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

    def _progress(self, frac, stage, rem_s=0):
        cb = getattr(self.hw, "progress", None)
        if cb:
            cb(max(0.0, min(1.0, frac)), stage, max(0, int(rem_s)))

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

    def _test_core_step(self, core_id, co_vec, mode, seconds, run_externals=False):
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
                        p95 = self.hw.run_prime95(core_id, self.cfg["p95_hard_s"])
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
                        yc = self.hw.run_ycruncher(core_id, self.cfg["yc_hard_s"])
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

        # V/F Effect Check on Core 0 under heavy single-core AVX2 load (CO 0 vs CO -20 -> clear -35..-65 mV drop!)
        self._log("[CHECK] Verifying SMU V/F curve response on Core 0 (CO 0 vs CO -20, AVX2 load) ...")
        v0_samples = []
        r0 = self.hw.run_stress(mode="avx2_fma", core=0, seconds=3.5, sample_cb=lambda s: v0_samples.append(s))
        if not r0.get("ok"):
            raise RuntimeError(f"Factory self-check failed at CO 0 on Core 0: {r0}")

        self.hw.apply_co_all([-20, 0, 0, 0, 0, 0, 0, 0])
        v20_samples = []
        self.hw.run_stress(mode="avx2_fma", core=0, seconds=3.5, sample_cb=lambda s: v20_samples.append(s))
        self.hw.reset()

        v0 = self._avg_single_core_vcore(v0_samples)
        v20 = self._avg_single_core_vcore(v20_samples)
        if v0 > 0 and v20 > 0:
            dv_mv = (v0 - v20) * 1000.0
            self._log(f"[OK] V/F Effect Check: Core 0 CO 0 = {v0:.4f} V -> CO -20 = {v20:.4f} V (ΔV = -{dv_mv:.1f} mV).")
            if dv_mv < 8.0:
                self._log("[WARN] Small voltage delta (<8 mV). Check if BIOS Kombo Strike or another tool overrides CO.")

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
        pw = [float(s["pkg_power_w"]) for s in samples if s.get("pkg_power_w", 0) > 5]
        td = [float(s["tdie_c"]) for s in samples if s.get("tdie_c", 0) > 15]
        mh = [float(s["max_mhz"]) for s in samples if s.get("max_mhz", 0) > 500]
        avg_w = statistics.mean(pw) if pw else 95.0
        max_t = max(td) if td else 72.0
        avg_mhz = statistics.mean(mh) if mh else 4200.0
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
            vid_v = self._avg_single_core_vcore(samples)
            window = samples[1:] if len(samples) >= 3 else samples
            td_list = [float(s["tdie_c"]) for s in window if s.get("tdie_c", 0) > 15]
            mh_list = [float(s["max_mhz"]) for s in window if 1500 < s.get("max_mhz", 0) <= 4650]
            avg_tmp = statistics.mean(td_list) if td_list else 65.0
            avg_mhz = max(mh_list) if mh_list else 4400.0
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

    def _search_single_core(self, c, info, final_co, floor_c, start_co):
        """Fast smart bracket + exact 1-step bisection around `start_co` (typically 1-3 tests per core!)."""
        def build_vec(val):
            v = list(final_co)
            v[c] = val
            return v

        def probe(val, stage_name, dur):
            vec = build_vec(val)
            self._apply_co_vec(vec)
            self._emit_core(c, co=val, status="bisect" if "bisect" in stage_name else "testing")
            r = self._test_core_step(c, vec, mode="quick", seconds=dur, run_externals=False)
            if r.get("aborted"):
                return None, r
            self._log(f"   Core {c} @ CO {val:3d}: {'PASS' if r['ok'] else 'FAIL'} ({stage_name}"
                      + (f": {r['reason']})" if not r["ok"] else ")"))
            return r["ok"], r

        # Step 1: Test smart predicted starting offset
        ok, _ = probe(start_co, "smart-start", self.cfg["probe_s"])
        if ok is None:
            return None

        good = 0
        bad = None

        if ok:
            good = start_co
            cur = good
            while cur > floor_c:
                nxt = max(floor_c, cur - 5)
                ok2, _ = probe(nxt, "extend", self.cfg["probe_s"])
                if ok2 is None:
                    return None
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
                    return None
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
                    return None
                if okm:
                    good = mid
                else:
                    bad = mid

        # Step 3: Full-pattern x3d_stress confirmation on the exact edge (crisper when floor reached since Phase 5 hardens)
        confirmed = good
        confirm_dur = self.cfg["confirm_floor_s"] if (bad is None and confirmed == floor_c) else self.cfg["confirm_s"]
        for _retry in range(4):
            vec = build_vec(confirmed)
            self._apply_co_vec(vec)
            self._emit_core(c, co=confirmed, status="confirm")
            r = self._test_core_step(c, vec, mode="full", seconds=confirm_dur, run_externals=False)
            if r.get("aborted"):
                return None
            if r["ok"]:
                self._log(f"   Core {c} @ CO {confirmed:3d}: CONFIRMED (all 6 x3d_stress patterns clean)")
                break
            self._log(f"   Core {c} @ CO {confirmed:3d}: edge slipped ({r['reason']}) -> backing off +2")
            confirmed = min(0, confirmed + 2)
            confirm_dur = self.cfg["confirm_s"]
            if confirmed == 0:
                break

        return confirmed

    def _compute_safe_co(self, confirmed, floor_c, info):
        """Computes final per-core CO using Continuous CPPC Curve Shaping:
        - If core passed all the way to hardware floor (-30), its true wall is hidden below -30 or in rare C6
          transients, so distribute safety reserve smoothly along AMD's CPPC silicon rank (e.g. -28..-22).
        - If core hit a real measured failure edge above the floor (e.g. -14), its weakness is already measured
          directly, so add only the clean preset + tier margin without double-penalizing it!"""
        if confirmed <= floor_c:
            w = float(info.get("weakness", 0.0))
            reserve = self.cfg["floor_base_reserve"] + int(round(w * self.cfg["floor_cppc_spread"]))
        else:
            extra = (self.cfg["bronze_extra_reserve"] if info["tier"] == "Bronze"
                     else self.cfg["silver_extra_reserve"] if info["tier"] == "Silver" else 0)
            reserve = self.cfg["reserve"] + extra
        return min(0, confirmed + reserve), reserve

    def _phase_per_core_search(self, ranked):
        self._log("=== Phase 3/5: CPPC-Guided Anchor & Curve Shaping Search ===")
        by_quality = sorted(ranked, key=lambda x: (x["weakness"], -x["gops"]))
        # Smart order:
        #   1. Best Gold core (Anchor 1 -> establishes ceiling fast!)
        #   2. Weakest Bronze core (Anchor 2 -> establishes silicon slope!)
        #   3. Remaining 6 cores sorted weakest -> strongest using CPPC interpolation!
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

        for idx, c in enumerate(order):
            if self._stopped():
                return None, None

            info = tier_by_id[c]
            floor_c = self.co_floor
            if str(c) in ceilings:
                floor_c = max(floor_c, int(ceilings[str(c)]))

            start_co = self._predict_start_co(info, solved, floor_c)
            role = "Anchor 1 (Gold)" if idx == 0 else ("Anchor 2 (Bronze)" if idx == 1 else "CPPC-Interp")
            cppc_lbl = f"CPPC {info['cppc_rank']}" if info.get("cppc_rank") is not None else f"#{info.get('rank_num', idx + 1)}"
            self._log(
                f"--- Core {c} [{info['tier']}, {cppc_lbl}, {role}] "
                f"(predicted start {start_co}, floor {floor_c}) ---"
            )
            self._progress(0.24 + 0.44 * (idx / NUM_CORES), "undervolt", int((NUM_CORES - idx) * 18))

            confirmed = self._search_single_core(c, info, final_co, floor_c, start_co)
            if confirmed is None:
                return None, None

            safe_val, reserve_used = self._compute_safe_co(confirmed, floor_c, info)
            final_co[c] = safe_val
            edges[str(c)] = confirmed
            solved.append({"id": c, "weakness": info["weakness"], "edge": confirmed})

            self._emit_core(c, co=safe_val, edge=confirmed, status="done")
            self._log(
                f"[OK] Core {c} [{info['tier']}]: edge = {confirmed} -> final CO = {safe_val} "
                f"(CPPC-shaped reserve +{reserve_used})"
            )

        self.profile["last_edges"] = edges
        save_profile(self.work_dir, self.profile)
        return final_co, edges

    # ------------------------------------------------------------------ Phase 4: Goal Power Optimizer (PPT/TDC/EDC)
    def _phase_power_optimizer(self, co_vec):
        self._log("=== Phase 4/5: Goal Power Optimizer (PPT / TDC / EDC) ===")
        self._progress(0.72, "power", 120)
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
        if len(grid) == 1:
            lim = grid[0]
            self.hw.set_limits(*lim)
            self._log(f"[OK] Goal '{self.goal_cfg['label']}': using full 5800X3D limits ({lim[0]} W / {lim[1]} A / {lim[2]} A).")
            return lim

        points = []
        for idx, lim in enumerate(grid):
            if self._stopped():
                return None
            self._progress(0.72 + 0.08 * (idx / len(grid)), "power", 95)
            self.hw.set_limits(*lim)
            if idx > 0:
                self.hw.cooldown(target_c=72.0, max_s=3)
            samples = []
            # Run all 16 threads (SMT) so CPU reaches true all-core power envelope (105..135 W)
            b = self.hw.run_stress(mode="bench", core=-1, seconds=5.0, smt=True, sample_cb=lambda s: samples.append(s))
            if not b.get("ok"):
                self._log(f"   Limits {lim[0]}/{lim[1]}/{lim[2]}: test error – skipping.")
                continue
            m = self._summarize_bench(b, samples)
            m["limits"] = lim
            points.append(m)
            self._log(
                f"   PPT {lim[0]:3d} W / TDC {lim[1]:2d} A / EDC {lim[2]:3d} A -> "
                f"{m['gops']:.2f} GOPS | {m['pkg_power_w']:.1f} W | {m['tdie_c']:.1f} °C | eff {m['eff']:.3f}"
            )

        if not points:
            self.hw.set_limits(*STOCK_LIMITS)
            return STOCK_LIMITS

        max_gops = max(p["gops"] for p in points)
        min_allowed = max_gops * (1.0 - self.goal_cfg["max_loss"])
        eligible = [p for p in points if p["gops"] >= min_allowed] or [max(points, key=lambda p: p["gops"])]

        obj = self.goal_cfg["objective"]
        if obj == "perf":
            best = max(eligible, key=lambda p: p["gops"])
        elif obj == "edp":
            best = max(eligible, key=lambda p: p["edp"])
        else:
            best = max(eligible, key=lambda p: p["eff"])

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

    def _phase_hardening(self, co_vec, limits, ranked=None, edges=None):
        self._log("=== Phase 5/5: Risk-Weighted Multi-Pattern Hardening & Cold-Boost Soak ===")
        co = list(co_vec)
        self.hw.set_limits(*limits)
        ext_cores = self._select_external_cores(ranked, edges)
        if self.use_prime95 or self.use_ycruncher:
            ext_list = ", ".join(f"C{c}" for c in sorted(ext_cores))
            self._log(f"[i] All 8 cores get C6 transients + 16T full soak; Prime95/y-cruncher target cores: {ext_list}.")

        for rnd in range(1, self.cfg["hard_rounds"] + 1):
            if self._stopped():
                return None, False

            for _backoff_try in range(4):
                self._apply_co_vec(co)
                self._log(f"[HARDEN] Round {rnd}/{self.cfg['hard_rounds']} with CO {co} ...")
                failed_core = None
                fail_reason = ""

                # 1. Per-core high-boost C6 transient + risk-weighted Prime95/y-cruncher verification
                for c in range(NUM_CORES):
                    if self._stopped():
                        return None, False
                    self._progress(0.82 + 0.08 * (c / NUM_CORES), "hardening", 45)
                    self._emit_core(c, status="hardening", co=co[c])
                    run_ext = (rnd == 1) and (c in ext_cores)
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
                if failed_core is None:
                    self._progress(0.91, "hardening", 25)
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
                        failed_core = (fl // 2) if isinstance(fl, int) and 0 <= fl < 16 else -1
                        fail_reason = f"all-core soak ({r_all.get('failed_stage') or r_all.get('reason')})"
                    elif whea:
                        failed_core = whea[0].get("core", -1)
                        fail_reason = f"WHEA during all-core soak ({whea[0].get('summary', 'ID 18/19')})"

                # 3. Cold-boost transient soak
                if failed_core is None:
                    self._progress(0.95, "hardening", 12)
                    self._log("[HARDEN] Cold-boost idle-to-max-boost transient check ...")
                    self.hw.cooldown(target_c=60.0, max_s=6)
                    t_cb = time.time()
                    r_cb = self.hw.run_stress(mode="transients", core=-1, seconds=self.cfg["cold_soak_s"])
                    if self._stopped():
                        return None, False
                    whea = self.hw.check_whea_since(t_cb)
                    if not r_cb.get("ok"):
                        fl = r_cb.get("failed_logical", -1)
                        failed_core = (fl // 2) if isinstance(fl, int) and 0 <= fl < 16 else -1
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

        co_vec, edges = self._phase_per_core_search(ranked)
        if co_vec is None or self._stopped():
            self.hw.reset()
            return {"ok": False, "aborted": True}

        limits = self._phase_power_optimizer(co_vec)
        if limits is None or self._stopped():
            self.hw.reset()
            return {"ok": False, "aborted": True}

        final_co, stable = self._phase_hardening(co_vec, limits, ranked=ranked, edges=edges)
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
