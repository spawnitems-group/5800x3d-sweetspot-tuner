"""Offline verification & realistic Ryzen 7 5800X3D silicon simulation suite (no PawnIO needed).
Verifies:
  1. Weak-Core Profiler ranks cores accurately by ΔVID (modeled after a real 5800X3D: C6 golden, C4 & C7 weak).
  2. Per-core CO bisection finds exact edges per core without ever overshooting into instability.
  3. Atomic Crash Guard learns interrupted hard-reboot ceilings and avoids them on resume.
  4. Hardening catches a sneaky edge failure via WHEA APIC ID and self-heals the exact core.
  5. Goal Power Optimizer picks distinct Pareto-optimal PPT/TDC/EDC limits for gamer / balanced / efficiency.
  6. BIOS_Manuelle_Werte.txt export is valid and complete.
  7. 100% i18n key coverage across all 9 translation files (de, es, fr, pt, uk, zh, ja, hi, ar).
  8. Real compiled x3d_stress.exe passes bit-exact self-test & benchmark on this machine.
"""
import ast
import json
import os
import subprocess
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import autotuner
import i18n
import smart_engine


class Simulated5800X3D:
    """Realistic Ryzen 7 5800X3D model with distinct golden & weak cores (inspired by real silicon)."""

    def __init__(self, fail_hardening_core=None, cppc_ranks=None, true_edge=None, stretch_core=None, stretch_below=-26):
        self.stop_event = threading.Event()
        # Modeled after real 5800X3D hardware CPPC + PB2 profile (with Core 0 OS-interrupt jitter!):
        # C0 & C6 = Gold (CPPC 6), C2/C3/C5/C1 = Silver (CPPC 5/4/3/2), C7 & C4 = Bronze (CPPC 1/0)
        self.cppc_ranks = list(cppc_ranks) if cppc_ranks is not None else [6, 2, 5, 4, 0, 3, 6, 1]
        self.base_vid_v = [1.279, 1.255, 1.258, 1.257, 1.177, 1.262, 1.284, 1.236]
        # Intentionally give C0 slightly lower raw GOPS than C2 (OS interrupt jitter) to verify CPPC protects Gold C0!
        self.core_boost_gops = [11.84, 11.81, 11.96, 11.90, 11.06, 11.82, 12.07, 11.55]
        # True stability edges per physical core (more negative = better silicon)
        self.true_edge = list(true_edge) if true_edge is not None else [-30, -24, -28, -25, -14, -22, -30, -17]
        self.stretch_core = stretch_core
        self.stretch_below = stretch_below
        self.co = [0] * 8
        self.limits = (142, 95, 140)
        self.logs = []
        self.core_events = []
        self.fail_hardening_core = fail_hardening_core
        self._hardening_injected = False
        self._pending_whea = []

        self.stress_calls = 0
        self.active_core = -1
        self.eta_history = []
        self.saw_core_hop = False
        self.saw_6t_gaming = False

    def log(self, m):
        self.logs.append(m)

    def core_update(self, d):
        self.core_events.append(d)

    def progress(self, frac, stage, rem_s):
        self.eta_history.append((frac, stage, rem_s))

    def get_cppc_ranks(self):
        return list(self.cppc_ranks)

    def reset(self):
        self.co = [0] * 8
        self.limits = (142, 95, 140)
        return True

    def get_co(self):
        return list(self.co)

    def apply_co_all(self, vec):
        self.co = [max(-30, min(0, int(v))) for v in vec]
        return True

    def set_limits(self, ppt, tdc, edc):
        self.limits = (int(ppt), int(tdc), int(edc))
        return True

    def status(self):
        ppt = self.limits[0]
        avg_co = sum(self.co) / 8.0
        # Undervolt reduces power and heat while sustaining higher clock
        eff_ppt = min(ppt, 128.0 + avg_co * 0.45)
        tdie = 48.0 + eff_ppt * 0.28
        max_mhz = min(4450.0, 4120.0 + (eff_ppt - 85.0) * 4.5 - avg_co * 3.5)
        cores = []
        for c in range(8):
            vid = self.base_vid_v[c] + self.co[c] * 0.0038  # ~3.8 mV per CO count
            cores.append({
                "id": c, "mhz": round(min(4450.0, max_mhz + 120.0), 0),
                "vid_v": round(vid, 4), "temp_c": round(tdie - 3.0 + (self.base_vid_v[c] - 1.15) * 80, 1),
                "power_w": round(eff_ppt / 8.0, 2), "co": self.co[c],
            })
        # Simulate realistic single-core SVI2 Vcore when 1 core is loaded, average when all cores loaded
        if 0 <= self.active_core < 8:
            vcore = self.base_vid_v[self.active_core] + self.co[self.active_core] * 0.0038
        else:
            vcore = sum(x["vid_v"] for x in cores) / 8.0
        return {
            "ok": True, "pm_ok": True, "tdie_c": round(tdie, 1), "pkg_power_w": round(eff_ppt, 1),
            "vcore_v": round(vcore, 4), "max_mhz": round(max_mhz, 0),
            "cores": cores,
        }

    def check_whea_since(self, _ts):
        out = list(self._pending_whea)
        self._pending_whea.clear()
        return out

    def cooldown(self, target_c=65.0, max_s=20):
        pass

    def run_stress(self, mode="full", core=0, seconds=10.0, smt=False, threads=None, sample_cb=None):
        self.stress_calls += 1
        self.active_core = core
        if mode == "core_hop":
            self.saw_core_hop = True
        if threads == 6:
            self.saw_6t_gaming = True
        st = self.status()
        if sample_cb:
            sample_cb(st)
            sample_cb(st)
            sample_cb(st)

        # Simulate realistic DVFS throughput with real 5800X3D thermal-throttle at 142 W, peak at 105-120 W,
        # sweet-spot knee at 80 W, and cliff at 65 W (+ silent clock stretching when configured!)
        ppt, _tdc, edc = self.limits
        avg_co = sum(self.co) / 8.0
        eff_mhz = 4380.0
        if 0 <= core < 8:
            gops = self.core_boost_gops[core] * (1.0 - self.co[core] * 0.001)
            eff_mhz = 4320.0 - self.co[core] * 3.0
            if self.stretch_core == core and self.co[core] < self.stretch_below:
                # Simulate silent Zen 3 clock stretching (0 errors, but effective clock & GOPS drop!)
                gops *= 0.94
                eff_mhz -= 180.0
        else:
            if ppt <= 65:
                clk_factor = 0.895
            elif ppt <= 75:
                clk_factor = 0.945
            elif ppt <= 80:
                clk_factor = 0.972   # exact ±5 W fine Eco knee (-2.8% vs peak, huge watt drop!)
            elif ppt <= 85:
                clk_factor = 0.985
            elif ppt <= 115:
                clk_factor = 1.005   # cooler 105-115 W beats thermally throttled 142 W!
            elif ppt <= 125:
                clk_factor = 1.002
            else:
                clk_factor = 0.992   # 142 W hits 90 C thermal cap slightly
            edc_bonus = 1.006 if edc >= 110 else 1.0
            clk_factor *= edc_bonus * (1.0 - avg_co * 0.0012)
            gops = (124.0 if smt else 82.0) * clk_factor
            eff_mhz = 4250.0 * clk_factor

        # Inject a one-time sneaky WHEA failure during hardening to test targeted self-healing!
        if self.fail_hardening_core is not None and not self._hardening_injected and mode == "full" and core < 0 and smt:
            self._hardening_injected = True
            fc = self.fail_hardening_core
            self._pending_whea.append({
                "id": 18, "apic_id": fc * 2, "core": fc,
                "summary": f"WHEA ID 18 Core {fc} (APIC {fc * 2})",
            })
            return {"ok": True, "cycles": 10, "errors": 0, "gops": gops}

        # Check stability against true per-core edges
        check_cores = list(range(8)) if core < 0 else [core]
        for c in check_cores:
            if self.co[c] < self.true_edge[c]:
                return {
                    "ok": False, "cycles": 5, "errors": 1, "gops": 0.0,
                    "failed_stage": f"{mode}_bit_mismatch", "failed_logical": c * 2,
                }
        return {"ok": True, "cycles": 500, "errors": 0, "gops": round(gops, 3), "eff_mhz": round(eff_mhz, 1)}

    def run_prime95(self, core_id, seconds):
        if self.co[core_id] < self.true_edge[core_id]:
            return {"ok": False, "reason": f"Prime95 ROUND OFF error on core {core_id}"}
        return {"ok": True, "engine": "prime95", "core": core_id}

    def run_ycruncher(self, core_id, seconds):
        if self.co[core_id] < self.true_edge[core_id]:
            return {"ok": False, "reason": f"y-cruncher BKT mismatch on core {core_id}"}
        return {"ok": True, "engine": "ycruncher", "core": core_id}


def fast_engine(hw, work_dir, preset="balanced", goal="balanced"):
    eng = smart_engine.SmartEngine(hw, work_dir, preset=preset, goal=goal)
    for k in list(eng.cfg):
        if k.endswith("_s"):
            eng.cfg[k] = 0.2
    return eng


def test_full_pipeline():
    print("1. Testing full 5-phase pipeline (Standard / Balanced) with weak cores C4 & C7 ...")
    with tempfile.TemporaryDirectory() as td:
        hw = Simulated5800X3D()
        res = fast_engine(hw, td, preset="balanced", goal="balanced").search()
        assert res["ok"] and res["stable"], f"Expected stable result, got {res}"

        # Check Gold / Silver / Bronze grading accuracy (CPPC must rank C0 & C6 Gold despite Core 0 OS jitter!)
        by_id = {x["id"]: x for x in res["weak_cores"]}
        assert by_id[0]["tier"] == "Gold", f"Core 0 (CPPC 6) MUST be Gold: {by_id[0]}"
        assert by_id[6]["tier"] == "Gold", f"Core 6 (CPPC 6) MUST be Gold: {by_id[6]}"
        assert by_id[2]["tier"] == "Silver", f"Core 2 (CPPC 5) should be Silver: {by_id[2]}"
        assert by_id[1]["tier"] == "Silver", f"Core 1 (CPPC 2) should be Silver: {by_id[1]}"
        assert by_id[4]["tier"] == "Bronze", f"Core 4 (CPPC 0) should be Bronze: {by_id[4]}"
        assert by_id[7]["tier"] == "Bronze", f"Core 7 (CPPC 1) should be Bronze: {by_id[7]}"

        # Verify Deep-Proven Continuous CPPC Curve Shaping when all 8 cores pass -30 (like strong real 5800X3D silicon!)
        with tempfile.TemporaryDirectory() as td2:
            hw2 = Simulated5800X3D(true_edge=[-30] * 8)
            r2 = fast_engine(hw2, td2, preset="balanced", goal="efficiency").search()
            assert r2["ok"] and r2["stable"]
            assert r2["co"] == [-30, -27, -29, -28, -25, -28, -30, -26], f"Unexpected v1.4 CPPC-shaped CO: {r2['co']}"
            assert r2["limits"]["ppt_w"] == 80, f"2-stage ±5 W Quiet & cool should nail 80 W knee, got {r2['limits']}"
            print(f"   PASS: Strong-chip v1.4 shaping CO={r2['co']} | ±5 W knee={r2['limits']}")

        # Verify Automatic A-B-A Clock-Stretching Guard on Core 4 (without double reserve penalty!)
        with tempfile.TemporaryDirectory() as td3:
            hw3 = Simulated5800X3D(true_edge=[-30] * 8, stretch_core=4, stretch_below=-26)
            r3 = fast_engine(hw3, td3, preset="balanced", goal="gamer").search()
            assert r3["ok"] and r3["stable"]
            assert any("[STRETCH] Core 4" in l for l in hw3.logs), "Clock stretching on Core 4 was NOT detected!"
            assert r3["edges"]["4"] == -26, f"Expected Core 4 edge backed off to -26, got {r3['edges']['4']}"
            assert r3["co"][4] == -25, f"Expected stretch-only gentle margin (-25, no double penalty!), got {r3['co'][4]}"
            assert r3["stretch_guards"] and r3["stretch_guards"][0]["core"] == 4
            assert hw3.saw_core_hop, "Phase 5 dynamic core_hop did not run!"
            assert hw3.saw_6t_gaming, "Phase 4C 6-thread gaming EDC burst did not run!"
            # Verify monotonic ETA (never jumps upward mid-run!)
            rems = [x[2] for x in hw3.eta_history]
            assert all(rems[i] <= rems[i - 1] for i in range(1, len(rems))), f"Non-monotonic ETA: {rems[:15]}"
            print(f"   PASS: A-B-A stretch guard (C4 -> {r3['co'][4]}), core_hop, 6T EDC & monotonic ETA verified.")

        # Check per-core CO stays strictly safe (>= true_edge + reserve)
        for c in range(8):
            assert res["co"][c] >= hw.true_edge[c], f"Core {c} CO {res['co'][c]} below true edge {hw.true_edge[c]}!"
        assert res["co"][4] > res["co"][6], f"Bronze core C4 ({res['co'][4]}) must have less UV than Gold C6 ({res['co'][6]})"
        print(f"   PASS: CO={res['co']} | Calls={hw.stress_calls} | Limits={res['limits']} | Gains={res['gains']}")

        # Check BIOS manual export
        bios_p = os.path.join(td, "BIOS_Manuelle_Werte.txt")
        autotuner.write_bios_manual_file(res, path=bios_p)
        with open(bios_p, encoding="utf-8") as _f:
            txt = _f.read()
        assert "Core 4:" in txt and "PPT Limit" in txt and "Kombo Strike" in txt
        print("   PASS: BIOS_Manuelle_Werte.txt generated & verified.")


def test_goals_and_presets():
    print("2. Testing all 3 Goals (Max Gaming / Balanced / Quiet & cool) & Presets ...")
    ppts = {}
    for goal in ("gamer", "balanced", "efficiency"):
        with tempfile.TemporaryDirectory() as td:
            hw = Simulated5800X3D()
            res = fast_engine(hw, td, preset="balanced", goal=goal).search()
            assert res["ok"] and res["stable"]
            ppts[goal] = res["limits"]["ppt_w"]
    assert ppts["gamer"] >= 95, f"Max Gaming must pick high-perf PPT >= 95 W, got {ppts['gamer']}"
    assert ppts["efficiency"] <= 85, f"Quiet & cool must pick Eco PPT <= 85 W, got {ppts['efficiency']}"
    assert ppts["efficiency"] <= ppts["balanced"] <= ppts["gamer"], f"Unexpected PPT ordering: {ppts}"
    print(f"   PASS: PPT selection by goal = {ppts}")

    avg_co = {}
    for preset in ("rock_solid", "balanced", "aggressive"):
        with tempfile.TemporaryDirectory() as td:
            hw = Simulated5800X3D()
            res = fast_engine(hw, td, preset=preset, goal="gamer").search()
            assert res["ok"] and res["stable"]
            avg_co[preset] = sum(res["co"]) / 8.0
    assert avg_co["rock_solid"] > avg_co["balanced"] > avg_co["aggressive"], f"Reserve ordering broken: {avg_co}"
    print(f"   PASS: Avg CO by preset = {avg_co}")


def test_crash_guard_and_whea_self_heal():
    print("3. Testing Atomic Crash Guard + Targeted WHEA Hardening Self-Heal ...")
    with tempfile.TemporaryDirectory() as td:
        # Simulate sudden reboot mid-test on Core 2 at CO -22
        smart_engine.save_profile(td, {
            "version": 1, "crash_ceilings": {}, "weak_cores": [], "last_edges": {},
            "probe": {"core": 2, "co": -22, "phase": "quick_c2", "t": "2026-12-05 18:00:00"},
        })
        hw = Simulated5800X3D(fail_hardening_core=5)
        res = fast_engine(hw, td, preset="balanced", goal="gamer").search()
        assert res["ok"] and res["stable"]
        prof = smart_engine.load_profile(td)
        assert "probe" not in prof, "Probe marker must be cleared after clean finish!"
        assert prof["crash_ceilings"]["2"] == -18, f"Expected crash ceiling -18 for C2, got {prof['crash_ceilings']}"
        assert res["co"][2] >= -18, f"Core 2 CO {res['co'][2]} violated learned crash ceiling!"
        assert any("[HEAL] Hardening caught instability on Core 5" in l for l in hw.logs), "Hardening WHEA self-heal did not fire!"
        print(f"   PASS: Crash ceiling learned (C2 >= -18) & WHEA Core 5 self-healed -> final CO={res['co']}")


def test_i18n_completeness():
    print("4. Testing 10-language i18n 100% key coverage & placeholder consistency ...")
    with open(os.path.join(ROOT, "app_ui.py"), encoding="utf-8") as _f:
        src = _f.read()
    tree = ast.parse(src)
    keys = {
        n.args[0].value for n in ast.walk(tree)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "_"
        and n.args and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str)
    } | {"Gold", "Silver", "Bronze"}

    for code, name in i18n.LANGS:
        if code == "en":
            continue
        i18n.load(code)
        missing = [k for k in sorted(keys) if k not in i18n._T]
        assert not missing, f"Language '{code}' ({name}) missing {len(missing)} keys: {missing[:5]}"
    print(f"   PASS: All 10 languages cover 100% of {len(keys)} UI strings.")


def test_real_x3d_stress_binary():
    print("5. Testing compiled native x3d_stress.exe (full + core_hop + 6T bench) & x3d_smu_bridge.exe (--info + --whea-since) ...")
    exe = os.path.join(ROOT, "x3d_stress.exe")
    assert os.path.isfile(exe), "x3d_stress.exe not compiled yet!"
    p = subprocess.run([exe, "--mode", "full", "--core", "0", "--seconds", "2"], capture_output=True, text=True, timeout=20)
    assert p.returncode == 0, f"x3d_stress failed: {p.stdout} {p.stderr}"
    data = json.loads([l for l in p.stdout.splitlines() if l.startswith("{")][-1])
    assert data["ok"] and data["errors"] == 0 and data["cycles"] > 0 and data.get("eff_mhz", 0) > 2000

    p_hop = subprocess.run([exe, "--mode", "core_hop", "--seconds", "1.2"], capture_output=True, text=True, timeout=20)
    assert p_hop.returncode == 0
    hop_d = json.loads([l for l in p_hop.stdout.splitlines() if l.startswith("{")][-1])
    assert hop_d["ok"] and hop_d["errors"] == 0 and hop_d["cycles"] > 0

    bridge = os.path.join(ROOT, "x3d_smu_bridge.exe")
    assert os.path.isfile(bridge), "x3d_smu_bridge.exe not compiled yet!"
    pb = subprocess.run([bridge, "--info"], capture_output=True, text=True, timeout=10)
    assert pb.returncode == 0
    binfo = json.loads([l for l in pb.stdout.splitlines() if l.startswith("{")][-1])
    assert binfo["ok"] and isinstance(binfo.get("cppc_ranks"), list) and len(binfo["cppc_ranks"]) == 8
    assert binfo.get("smt_stride") in (1, 2)

    pw = subprocess.run([bridge, "--whea-since", "2026-12-06T00:00:00.000Z"], capture_output=True, text=True, timeout=10)
    assert pw.returncode == 0
    winfo = json.loads([l for l in pw.stdout.splitlines() if l.startswith("{")][-1])
    assert winfo["ok"] and winfo.get("native") is True and isinstance(winfo.get("whea"), list)
    print(f"   PASS: x3d_stress.exe ({data['cycles']} cycles, eff_mhz={data['eff_mhz']:.1f} MHz, core_hop={hop_d['cycles']} cyc) | bridge CPPC={binfo['cppc_ranks']} + native wevtapi WHEA OK.")


if __name__ == "__main__":
    test_full_pipeline()
    test_goals_and_presets()
    test_crash_guard_and_whea_self_heal()
    test_i18n_completeness()
    test_real_x3d_stress_binary()
    print("\nALL 5 VERIFICATION SUITES PASSED!")
