"""Hardware controller, persistent BridgeDaemon, native Win32 WHEA parser, BIOS table exporter, and
Windows logon/resume auto-apply manager (with Crash Canary + per-core WHEA self-healing + state sync)
for Ryzen 7 5800X3D Sweet-Spot Tuner."""
import atexit
import ctypes
import datetime
import json
import os
import re
import subprocess
import sys
import threading
import time

import smart_engine
import stress_pack

CREATE_NO_WINDOW = 0x08000000
WORK_DIR = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
BRIDGE_EXE = os.path.join(WORK_DIR, "x3d_smu_bridge.exe")
STRESS_EXE = os.path.join(WORK_DIR, "x3d_stress.exe")
LOG_FILE = os.path.join(WORK_DIR, "tuner_debug.log")
STATE_FILE = os.path.join(WORK_DIR, "tuner_state.json")
VALUES_FILE = os.path.join(WORK_DIR, "sweetspot_values.json")
BIOS_EXPORT_FILE = os.path.join(WORK_DIR, "BIOS_Manuelle_Werte.txt")
APPLY_PS1 = os.path.join(WORK_DIR, "apply_sweetspot.ps1")
APPLY_BAT = os.path.join(WORK_DIR, "apply_sweetspot.bat")
TASK_NAME = "SpawnItems_5800X3D_SweetSpot_Apply"

APIC_RE = re.compile(r"APIC\s*ID\s*:\s*(\d+)", re.IGNORECASE)


def is_admin():
    if os.name != "nt":
        return os.geteuid() == 0
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def run_bridge(args, timeout=10):
    """Calls x3d_smu_bridge.exe and parses its single-line JSON output."""
    if not os.path.isfile(BRIDGE_EXE):
        return {"ok": False, "error": "x3d_smu_bridge.exe missing next to the program"}
    cmd = [BRIDGE_EXE] + [str(a) for a in args]
    try:
        p = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout,
            creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        lines = [l.strip() for l in (p.stdout or "").splitlines() if l.strip().startswith("{")]
        if lines:
            return json.loads(lines[-1])
        return {"ok": False, "error": (p.stderr or f"no JSON response (exit {p.returncode})").strip()[:240]}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def detect_cpu_info():
    return run_bridge(["--info"], timeout=8)


class BridgeDaemon:
    """Persistent x3d_smu_bridge.exe --daemon client: loads PawnIO + RyzenSMU.bin ONCE and executes
    SMU commands, fast PM-table polls (<2 ms) and native Win32 WHEA queries (<3 ms) with zero process churn."""

    def __init__(self):
        self._lock = threading.Lock()
        self._proc = None
        self._ready = False

    def _start_unlocked(self):
        self._close_unlocked()
        if not os.path.isfile(BRIDGE_EXE):
            return False
        try:
            self._proc = subprocess.Popen(
                [BRIDGE_EXE, "--daemon"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                bufsize=1,
                creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            line = self._proc.stdout.readline() if self._proc.stdout else ""
            if line and line.strip().startswith("{"):
                resp = json.loads(line.strip())
                if resp.get("ok") and resp.get("daemon"):
                    self._ready = True
                    return True
        except Exception:
            pass
        self._close_unlocked()
        return False

    def _close_unlocked(self):
        p = self._proc
        self._proc = None
        self._ready = False
        if p is not None:
            try:
                if p.poll() is None and p.stdin:
                    p.stdin.write("quit\n")
                    p.stdin.flush()
                    p.wait(timeout=1.5)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass

    def close(self):
        with self._lock:
            self._close_unlocked()

    def request(self, cmd_line, fallback_args=None):
        """Sends a command line to the persistent daemon; auto-restarts once on pipe EOF, else falls back."""
        with self._lock:
            for _attempt in range(2):
                if not self._ready or self._proc is None or self._proc.poll() is not None:
                    if not self._start_unlocked():
                        break
                try:
                    self._proc.stdin.write(cmd_line.strip() + "\n")
                    self._proc.stdin.flush()
                    line = self._proc.stdout.readline()
                    if line and line.strip().startswith("{"):
                        return json.loads(line.strip())
                except Exception:
                    pass
                self._close_unlocked()
        if fallback_args is not None:
            return run_bridge(fallback_args)
        return {"ok": False, "error": "BridgeDaemon unavailable"}


_SHARED_DAEMON = BridgeDaemon()
atexit.register(_SHARED_DAEMON.close)


def get_shared_daemon():
    return _SHARED_DAEMON


def _iso_utc_ms(epoch_ts):
    dt = datetime.datetime.fromtimestamp(float(epoch_ts), tz=datetime.timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


def query_whea_since(epoch_ts, smt_stride=None, daemon=None):
    """Queries Windows System Event Log for WHEA-Logger Event ID 18 (fatal MCE) and 19 (corrected hardware error)
    since epoch_ts using native Win32 wevtapi.dll (<3 ms, millisecond UTC precision, zero PowerShell overhead!)."""
    if os.name != "nt":
        return []
    iso_utc = _iso_utc_ms(epoch_ts)
    r = None
    if daemon is not None:
        r = daemon.request(f"whea_since {iso_utc}", fallback_args=["--whea-since", iso_utc])
    elif os.path.isfile(BRIDGE_EXE):
        r = run_bridge(["--whea-since", iso_utc], timeout=6)
    if isinstance(r, dict) and r.get("ok") and r.get("native"):
        return r.get("whea") or []

    # Fallback: PowerShell Get-WinEvent if native wevtapi query is unavailable
    iso = datetime.datetime.fromtimestamp(epoch_ts).strftime("%Y-%m-%dT%H:%M:%S")
    ps = (
        f"$s=[datetime]::Parse('{iso}'); "
        "$ev=Get-WinEvent -FilterHashtable @{LogName='System';ProviderName='Microsoft-Windows-WHEA-Logger';Id=18,19;StartTime=$s} "
        "-ErrorAction SilentlyContinue; "
        "foreach($e in $ev){ $m=($e.Message -replace \"`r|`n\",' '); Write-Output \"$($e.Id)|$m\" }"
    )
    try:
        p = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True, text=True, timeout=12,
            creationflags=CREATE_NO_WINDOW,
        )
    except Exception:
        return []
    stride = smt_stride if smt_stride in (1, 2) else (2 if (os.cpu_count() or 16) >= 16 else 1)
    hits = []
    for line in (p.stdout or "").splitlines():
        if "|" not in line:
            continue
        eid, msg = line.split("|", 1)
        m = APIC_RE.search(msg)
        apic = int(m.group(1)) if m else -1
        phys_core = (apic // stride) if 0 <= apic < 8 * stride else -1
        hits.append({
            "id": int(eid) if eid.isdigit() else 18,
            "apic_id": apic,
            "core": phys_core,
            "summary": f"WHEA ID {eid}" + (f" Core {phys_core} (APIC {apic})" if phys_core >= 0 else ""),
            "message": msg[:260],
        })
    return hits


def write_bios_manual_file(result, path=BIOS_EXPORT_FILE):
    """Generates a clean human-readable BIOS manual entry guide (MSI / ASUS / Gigabyte / ASRock)."""
    co = result["co"]
    lim = result["limits"]
    ranked = {c["id"]: c for c in result.get("weak_cores") or []}
    lines = [
        "======================================================================",
        "  Ryzen 7 5800X3D Sweet-Spot Tuner – Verified Manual BIOS Values",
        f"  Generated: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  |  SpawnItems",
        "======================================================================",
        "",
        "  PER-CORE CURVE OPTIMIZER (All Negative)",
        "  --------------------------------------------------------------------",
    ]
    for i, v in enumerate(co):
        info = ranked.get(i, {})
        tier = info.get("tier", "")
        cppc = info.get("cppc_rank")
        cppc_str = f"CPPC {cppc}" if cppc is not None else f"ΔVID +{info.get('delta_vid_mv', 0.0):4.1f} mV"
        lines.append(
            f"    Core {i}:  Negative  {abs(v):2d}   (CO {v:3d})   "
            f"[{tier:6s} | {cppc_str}]"
        )
    lines += [
        "",
        "  POWER LIMITS (PBO Limits -> Manual)",
        "  --------------------------------------------------------------------",
        f"    PPT Limit :  {lim['ppt_w']} W",
        f"    TDC Limit :  {lim['tdc_a']} A",
        f"    EDC Limit :  {lim['edc_a']} A",
        "",
        "  HOW TO ENTER IN BIOS (OPTIONAL – REPLACES WINDOWS AUTO-APPLY)",
        "  --------------------------------------------------------------------",
        "  * MSI (AGESA 1.2.0.7+):",
        "      OC -> Advanced CPU Configuration -> AMD Overclocking ->",
        "      Precision Boost Overdrive -> Advanced -> Curve Optimizer -> Per Core",
        "      (Disable 'Kombo Strike' if using exact per-core values above!)",
        "  * ASUS:",
        "      Advanced -> AMD Overclocking -> Precision Boost Overdrive ->",
        "      Curve Optimizer -> Per Core -> Negative + Magnitude per core",
        "  * Gigabyte / ASRock:",
        "      Settings / Advanced -> AMD Overclocking -> PBO -> Advanced ->",
        "      Curve Optimizer -> Per Core -> Negative + Magnitude per core",
        "",
        "  Note: If you enter these values directly in BIOS, click 'Back to factory'",
        "  in the app afterwards so Windows does not apply them twice.",
        "======================================================================",
    ]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return path


def install_autostart(result, work_dir=WORK_DIR):
    """Writes sweetspot_values.json, apply_sweetspot.ps1 (with 15s crash canary + per-core WHEA self-healing),
    apply_sweetspot.bat, and registers a silent elevated Task Scheduler job on Logon AND Resume from Sleep."""
    vals = {
        "cpu": "AMD Ryzen 7 5800X3D",
        "co": result["co"],
        "limits": result["limits"],
        "preset": result.get("preset", "balanced"),
        "goal": result.get("goal", "balanced"),
        "heal_step": 2,
        "heals": 0,
        "last_apply": datetime.datetime.now().isoformat(),
    }
    smart_engine.atomic_write_json(VALUES_FILE, vals)

    ps_dir = work_dir.replace("'", "''")
    ps1 = f"""# Ryzen 7 5800X3D Sweet-Spot Tuner – silent logon & sleep-resume apply with Crash Canary + WHEA Self-Healing
$dir = '{ps_dir}'
$bridge = Join-Path $dir 'x3d_smu_bridge.exe'
$valsFile = Join-Path $dir 'sweetspot_values.json'
$stateFile = Join-Path $dir 'tuner_state.json'
$biosFile = Join-Path $dir 'BIOS_Manuelle_Werte.txt'
$canary = Join-Path $dir 'boot_canary.lock'
$log = Join-Path $dir 'watchdog.log'
function Note($m) {{ Add-Content -Path $log -Value ("[" + (Get-Date -Format s) + "] " + $m) }}

if (Test-Path $canary) {{
    & $bridge --reset | Out-Null
    Remove-Item $canary -Force -ErrorAction SilentlyContinue
    Note 'Previous boot/resume crashed right after applying -> factory values restored.'
    exit 1
}}
if (-not (Test-Path $valsFile)) {{ exit 0 }}
$v = Get-Content $valsFile -Raw | ConvertFrom-Json
$healed = $false
$healMsg = ''
$stride = if ([Environment]::ProcessorCount -ge 16) {{ 2 }} else {{ 1 }}

# Self-healing: check WHEA-Logger Event ID 18/19 since last apply and back off the exact failing physical core!
try {{
    $since = [datetime]::Parse($v.last_apply)
    $ev = @(Get-WinEvent -FilterHashtable @{{LogName='System';ProviderName='Microsoft-Windows-WHEA-Logger';Id=18,19;StartTime=$since}} -ErrorAction SilentlyContinue)
    if ($ev.Count -gt 0) {{
        $step = [int]($v.heal_step)
        if ($step -lt 1) {{ $step = 2 }}
        $touched = @()
        foreach ($e in $ev) {{
            if ($e.Message -match 'APIC\\s*ID\\s*:\\s*(\\d+)') {{
                $core = [math]::Floor([int]$Matches[1] / $stride)
                if ($core -ge 0 -and $core -lt 8 -and ($touched -notcontains $core)) {{
                    $v.co[$core] = [math]::Min(0, [int]$v.co[$core] + $step)
                    $touched += $core
                }}
            }}
        }}
        if ($touched.Count -eq 0) {{
            for ($i = 0; $i -lt 8; $i++) {{ $v.co[$i] = [math]::Min(0, [int]$v.co[$i] + $step) }}
            $healMsg = 'all cores +' + $step
        }} else {{
            $healMsg = 'Core(s) ' + ($touched -join ', ') + ' +' + $step
        }}
        $v.heals = [int]$v.heals + 1
        $healed = $true
        Note ("WHEA 18/19 detected (" + $ev.Count + "x) -> self-healed " + $healMsg + " -> CO [" + ($v.co -join ',') + "]")
    }}
}} catch {{ Note ("WHEA check failed: " + $_) }}

New-Item -ItemType File -Path $canary -Force | Out-Null
$coCsv = ($v.co -join ',')
& $bridge --set-co-all $coCsv | Out-Null
& $bridge --set-limits $v.limits.ppt_w $v.limits.tdc_a $v.limits.edc_a | Out-Null
$v.last_apply = (Get-Date).ToString('o')
$v | ConvertTo-Json -Depth 4 | Set-Content -Path $valsFile -Encoding UTF8

# Keep UI state (tuner_state.json) and manual BIOS table in sync after WHEA self-healing
if ($healed) {{
    try {{
        if (Test-Path $stateFile) {{
            $st = Get-Content $stateFile -Raw | ConvertFrom-Json
            if ($st.result_plain -and $st.result_plain.co) {{
                $st.result_plain.co = $v.co
                $st | ConvertTo-Json -Depth 8 | Set-Content -Path $stateFile -Encoding UTF8
            }}
        }}
        if (Test-Path $biosFile) {{
            $btxt = Get-Content $biosFile -Raw
            for ($i = 0; $i -lt 8; $i++) {{
                $absV = [math]::Abs([int]$v.co[$i])
                $coS = ("{{0,3}}" -f [int]$v.co[$i])
                $absS = ("{{0,2}}" -f $absV)
                $btxt = [regex]::Replace($btxt, "Core $i:\\s+Negative\\s+\\d+\\s+\\(CO\\s+-?\\d+\\)", "Core $i:  Negative  $absS   (CO $coS)")
            }}
            Set-Content -Path $biosFile -Value $btxt -Encoding UTF8
        }}
    }} catch {{ Note ("State sync note: " + $_) }}
}}

# Wait 15s and clear crash canary BEFORE showing any UI popup so a reboot never falsely trips the canary!
Start-Sleep -Seconds 15
Remove-Item $canary -Force -ErrorAction SilentlyContinue

if ($healed) {{
    Add-Type -AssemblyName System.Windows.Forms
    [System.Windows.Forms.MessageBox]::Show("Windows recorded a WHEA CPU error since the last start.`n`nThe 5800X3D Sweet-Spot Tuner automatically applied a safer Curve Optimizer (" + $healMsg + "):`nCO: " + $coCsv + "`n`nBoth the app view and BIOS_Manuelle_Werte.txt have been updated automatically.", 'Ryzen 7 5800X3D Sweet-Spot Tuner') | Out-Null
}}
"""
    with open(APPLY_PS1, "w", encoding="utf-8") as f:
        f.write(ps1)
    with open(APPLY_BAT, "w", encoding="ascii") as f:
        f.write(f'@echo off\r\npowershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{APPLY_PS1}"\r\n')

    if os.name != "nt":
        return True

    # Register Windows Scheduled Task: triggers on Logon AND Resume from Sleep (Power-Troubleshooter Event 1)
    xml_task = f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.4" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>SpawnItems Ryzen 7 5800X3D Sweet-Spot Tuner auto-apply (Logon + Sleep Resume)</Description></RegistrationInfo>
  <Triggers>
    <LogonTrigger><Enabled>true</Enabled><Delay>PT5S</Delay></LogonTrigger>
    <EventTrigger>
      <Enabled>true</Enabled>
      <Subscription>&lt;QueryList&gt;&lt;Query Id="0" Path="System"&gt;&lt;Select Path="System"&gt;*[System[Provider[@Name='Microsoft-Windows-Power-Troubleshooter'] and EventID=1]]&lt;/Select&gt;&lt;/Query&gt;&lt;/QueryList&gt;</Subscription>
      <Delay>PT3S</Delay>
    </EventTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author"><LogonType>InteractiveToken</LogonType><RunLevel>HighestAvailable</RunLevel></Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <ExecutionTimeLimit>PT2M</ExecutionTimeLimit>
    <Enabled>true</Enabled>
    <Hidden>true</Hidden>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>powershell.exe</Command>
      <Arguments>-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{APPLY_PS1}"</Arguments>
    </Exec>
  </Actions>
</Task>
"""
    xml_path = os.path.join(work_dir, "_task_import.xml")
    try:
        with open(xml_path, "w", encoding="utf-16") as f:
            f.write(xml_task)
        r = subprocess.run(
            ["schtasks", "/Create", "/TN", TASK_NAME, "/XML", xml_path, "/F"],
            capture_output=True, text=True, creationflags=CREATE_NO_WINDOW,
        )
        return r.returncode == 0
    except Exception:
        return False
    finally:
        try:
            if os.path.exists(xml_path):
                os.remove(xml_path)
        except OSError:
            pass


def remove_autostart():
    """Removes the scheduled task and active values file cleanly."""
    if os.name == "nt":
        try:
            subprocess.run(
                ["schtasks", "/Delete", "/TN", TASK_NAME, "/F"],
                capture_output=True, text=True, creationflags=CREATE_NO_WINDOW,
            )
        except Exception:
            pass
    for p in (os.path.join(WORK_DIR, "boot_canary.lock"), STATE_FILE):
        try:
            if os.path.exists(p):
                os.remove(p)
        except OSError:
            pass


class X3DAutoTuner:
    """Real-hardware adapter connecting SmartEngine to x3d_smu_bridge.exe, x3d_stress.exe, and stress_pack."""

    def __init__(
        self,
        log_callback=None,
        telemetry_callback=None,
        core_callback=None,
        progress_callback=None,
        preset="balanced",
        goal="balanced",
        co_floor=-30,
        thermal_cap_c=88.0,
        power_mode="auto",
        manual_limits=None,
        autostart=True,
        use_prime95=True,
        use_ycruncher=True,
        weak_first=True,
    ):
        self.stop_event = threading.Event()
        self._log_cb = log_callback
        self._tele_cb = telemetry_callback
        self._core_cb = core_callback
        self._prog_cb = progress_callback
        self.preset = preset
        self.goal = goal
        self.co_floor = co_floor
        self.thermal_cap_c = thermal_cap_c
        self.power_mode = power_mode
        self.manual_limits = manual_limits or smart_engine.STOCK_LIMITS
        self.autostart = autostart
        self.use_prime95 = use_prime95
        self.use_ycruncher = use_ycruncher
        self.weak_first = weak_first
        self.cppc_ranks = None
        self.smt_stride = 2 if (os.cpu_count() or 16) >= 16 else 1
        self._daemon = get_shared_daemon()
        self.result_plain = None

    def get_cppc_ranks(self):
        return list(self.cppc_ranks) if self.cppc_ranks else None

    # ------------------------------------------------------------------ SmartEngine hardware interface
    def log(self, msg):
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] {msg}"
        try:
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
        if self._log_cb:
            self._log_cb(msg)

    def core_update(self, state_dict):
        if self._core_cb:
            self._core_cb(state_dict)

    def progress(self, frac, stage, rem_s):
        if self._prog_cb:
            self._prog_cb(frac, stage, rem_s)

    def reset(self):
        r = self._daemon.request("reset", fallback_args=["--reset"])
        if not r.get("ok"):
            self.log(f"[ERROR] SMU reset failed: {r.get('error') or r}")
            return False
        self.log(f"[i] SMU reset OK (CO path: {r.get('co_path', '?')}, limits_ok: {r.get('limits_ok', True)}).")
        return True

    def get_co(self):
        r = self._daemon.request("get_co", fallback_args=["--get-co"])
        if not r.get("ok"):
            self.log(f"[WARN] SMU get_co failed: {r.get('error') or r}")
            return None
        if r.get("readback_supported") is False:
            self.log(f"[i] SMU firmware does not expose CO readback ({r.get('note', '')}) – using V/F voltage drop check instead.")
            return [0] * 8
        if r.get("path"):
            self.log(f"[i] SMU CO readback path: {r.get('path')} -> {r.get('co')}")
        return r.get("co")

    def apply_co_all(self, vec):
        csv = ",".join(str(int(v)) for v in vec)
        r = self._daemon.request(f"set_co_all {csv}", fallback_args=["--set-co-all", csv])
        if not r.get("ok"):
            self.log(f"[ERROR] SMU set-co-all({csv}) failed: {r.get('error') or r}")
            return False
        return True

    def set_limits(self, ppt_w, tdc_a, edc_a):
        r = self._daemon.request(
            f"set_limits {int(ppt_w)} {int(tdc_a)} {int(edc_a)}",
            fallback_args=["--set-limits", int(ppt_w), int(tdc_a), int(edc_a)],
        )
        if not r.get("ok"):
            self.log(f"[WARN] SMU set-limits({ppt_w}/{tdc_a}/{edc_a}) note: {r.get('error') or r}")
            return False
        return True

    def status(self, fast=True):
        cmd = "status_fast" if fast else "status"
        fb = ["--status-fast"] if fast else ["--status"]
        r = self._daemon.request(cmd, fallback_args=fb)
        if r.get("ok") and self._tele_cb:
            self._tele_cb(r)
        return r

    def check_whea_since(self, epoch_ts):
        return query_whea_since(epoch_ts, smt_stride=self.smt_stride, daemon=self._daemon)

    def cooldown(self, target_c=65.0, max_s=20):
        t0 = time.monotonic()
        while time.monotonic() - t0 < max_s:
            if self.stop_event.is_set():
                return
            st = self.status(fast=True)
            if st.get("pm_ok") and float(st.get("tdie_c") or 99.0) <= target_c:
                return
            time.sleep(1.0)

    def run_stress(self, mode="full", core=0, seconds=15.0, smt=False, threads=None, sample_cb=None):
        """Runs x3d_stress.exe while polling ultra-light PM-table telemetry (~2 ms, zero clock-wake distortion)."""
        if not os.path.isfile(STRESS_EXE):
            return {"ok": False, "reason": "x3d_stress.exe missing"}
        cmd = [STRESS_EXE, "--mode", str(mode), "--seconds", f"{float(seconds):.1f}"]
        if threads is not None and int(threads) > 0:
            cmd += ["--threads", str(int(threads))]
        elif core < 0:
            cmd.append("--all")
        else:
            cmd += ["--core", str(int(core))]
        if smt:
            cmd.append("--smt")

        proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        t0 = time.monotonic()
        while proc.poll() is None:
            if self.stop_event.is_set():
                proc.terminate()
                return {"ok": False, "aborted": True, "reason": "Stopped by user"}
            if time.monotonic() - t0 > float(seconds) + 45.0:
                proc.kill()
                return {"ok": False, "reason": "x3d_stress timeout/hang"}
            st = self.status(fast=True)
            if sample_cb and st.get("ok"):
                sample_cb(st)
            time.sleep(0.8)

        out = proc.stdout.read() if proc.stdout else ""
        lines = [l.strip() for l in out.splitlines() if l.strip().startswith("{")]
        if lines:
            try:
                res = json.loads(lines[-1])
                if res.get("eff_mhz", 0) > 1000 and self._tele_cb:
                    self._tele_cb({"max_mhz": res["eff_mhz"]})
                return res
            except Exception:
                pass
        return {"ok": False, "reason": f"x3d_stress exit {proc.returncode}"}

    def run_prime95(self, core_id, seconds):
        return stress_pack.run_prime95_core(
            WORK_DIR, core_id, seconds, stop_event=self.stop_event,
            log_cb=self.log, smt_stride=self.smt_stride,
        )

    def run_ycruncher(self, core_id, seconds):
        return stress_pack.run_ycruncher_core(
            WORK_DIR, core_id, seconds, stop_event=self.stop_event,
            log_cb=self.log, smt_stride=self.smt_stride,
        )

    # ------------------------------------------------------------------ Public actions
    def run_tuning(self):
        try:
            with open(LOG_FILE, "w", encoding="utf-8") as f:
                f.write(f"=== Ryzen 7 5800X3D Sweet-Spot Tuner v1.5.0 ({datetime.datetime.now().isoformat()}) ===\n")
        except OSError:
            pass

        info = detect_cpu_info()
        if not info.get("is_5800x3d"):
            raise RuntimeError(f"Unsupported CPU: {info.get('brand', 'unknown')}. Built exclusively for Ryzen 7 5800X3D.")
        if not info.get("pawnio_ready"):
            raise RuntimeError(info.get("pawnio_error") or "PawnIO driver / RyzenSMU.bin not ready.")
        self.smt_stride = int(info.get("smt_stride") or (2 if int(info.get("logical_cpus") or 16) >= 16 else 1))
        if info.get("cppc_ok") and isinstance(info.get("cppc_ranks"), list) and len(info["cppc_ranks"]) == 8:
            self.cppc_ranks = [int(x) for x in info["cppc_ranks"]]
        self.log(
            f"[i] CPU: {info.get('brand')} | SMU: {info.get('smu_version')} | "
            f"PM Table: {info.get('pm_version')} (pm_ok={info.get('pm_ok')}, SMT={'ON' if self.smt_stride == 2 else 'OFF'})"
            + (f" | AMD CPPC: {self.cppc_ranks}" if self.cppc_ranks else "")
        )

        eng = smart_engine.SmartEngine(
            hw=self,
            work_dir=WORK_DIR,
            preset=self.preset,
            goal=self.goal,
            co_floor=self.co_floor,
            thermal_cap_c=self.thermal_cap_c,
            power_mode=self.power_mode,
            manual_limits=self.manual_limits,
            use_prime95=self.use_prime95,
            use_ycruncher=self.use_ycruncher,
            weak_first=self.weak_first,
        )
        res = eng.search()
        self.result_plain = res

        if res.get("ok") and res.get("stable"):
            bios_path = write_bios_manual_file(res)
            self.log(f"[OK] Saved manual BIOS values table -> {os.path.basename(bios_path)}")
            if self.autostart:
                ok_task = install_autostart(res, WORK_DIR)
                self.log("[OK] Registered silent Windows logon & sleep-resume task (with Crash Canary + WHEA Self-Healing)." if ok_task
                         else "[WARN] Could not register Windows Task Scheduler entry (run as Administrator).")
            else:
                smart_engine.atomic_write_json(VALUES_FILE, {
                    "cpu": "AMD Ryzen 7 5800X3D", "co": res["co"], "limits": res["limits"],
                    "preset": self.preset, "goal": self.goal, "last_apply": datetime.datetime.now().isoformat(),
                })
            smart_engine.atomic_write_json(STATE_FILE, {
                "phase": "completed", "result_plain": res, "saved_at": datetime.datetime.now().isoformat(),
            })
        return res

    def run_check(self, mode="stock", custom_co=None, custom_limits=None, minutes=5):
        """Standalone stability check (stock / tuned / custom per-core CO) without altering active values."""
        info = detect_cpu_info()
        if not info.get("is_5800x3d"):
            raise RuntimeError(f"Unsupported CPU: {info.get('brand', 'unknown')}. Built exclusively for Ryzen 7 5800X3D.")
        self.smt_stride = int(info.get("smt_stride") or (2 if int(info.get("logical_cpus") or 16) >= 16 else 1))
        self.log(f"=== Stability Check ({mode}, {minutes} min) ===")

        # Snapshot active CO and active power limits so we NEVER silently wipe a running Sweet-Spot!
        st_now = self.status(fast=False) or {}
        prev_limits = (
            int(round(float(st_now.get("ppt_limit_w") or smart_engine.STOCK_LIMITS[0]))),
            int(round(float(st_now.get("tdc_limit_a") or smart_engine.STOCK_LIMITS[1]))),
            int(round(float(st_now.get("edc_limit_a") or smart_engine.STOCK_LIMITS[2]))),
        )
        rb_info = self._daemon.request("get_co", fallback_args=["--get-co"])
        if rb_info.get("ok") and rb_info.get("readback_supported") and isinstance(rb_info.get("co"), list):
            prev_co = [int(x) for x in rb_info["co"]]
        else:
            prev_co = [0] * 8
            try:
                saved = json.load(open(VALUES_FILE, encoding="utf-8"))
                if isinstance(saved.get("co"), list) and len(saved["co"]) == 8:
                    prev_co = [int(x) for x in saved["co"]]
            except Exception:
                pass

        target_co = [0] * 8
        target_lim = smart_engine.STOCK_LIMITS

        if mode == "tuned":
            try:
                v = json.load(open(VALUES_FILE, encoding="utf-8"))
                target_co = [int(x) for x in v["co"]]
                lim = v["limits"]
                target_lim = (int(lim["ppt_w"]), int(lim["tdc_a"]), int(lim["edc_a"]))
            except Exception:
                self.result_plain = {"ok": None, "check": True, "mode": mode, "why": "No saved tuned values found."}
                return self.result_plain
        elif mode == "custom":
            target_co = list(custom_co or [0] * 8)
            target_lim = tuple(custom_limits or smart_engine.STOCK_LIMITS)

        self.apply_co_all(target_co)
        self.set_limits(*target_lim)
        self.log(f"[CHECK] Testing CO {target_co} | PPT {target_lim[0]} W / TDC {target_lim[1]} A / EDC {target_lim[2]} A ...")

        total_s = max(60, int(minutes) * 60)
        per_core_s = max(8, int((total_s * 0.45) / 8))
        hop_s = max(12, int(total_s * 0.20))
        all_core_s = max(15, int(total_s * 0.35))
        t0 = time.time()
        max_temp = 0.0
        why = ""
        ok = True

        try:
            for c in range(8):
                if self.stop_event.is_set():
                    ok, why = None, "Stopped by user"
                    break
                self.progress((c / 11.0), "hardening", max(0, total_s - int(time.time() - t0)))
                self.core_update({"id": c, "co": target_co[c], "status": "testing"})
                samples = []
                r = self.run_stress(mode="full", core=c, seconds=per_core_s, sample_cb=lambda s: samples.append(s))
                for s in samples:
                    max_temp = max(max_temp, float(s.get("tdie_c") or 0.0))
                if not r.get("ok"):
                    ok, why = False, f"Core {c} failed {r.get('failed_stage') or r.get('reason')}"
                    self.core_update({"id": c, "co": target_co[c], "status": "adjusted"})
                    break
                whea = self.check_whea_since(t0)
                if whea:
                    ok, why = False, whea[0]["summary"]
                    break
                self.core_update({"id": c, "co": target_co[c], "status": "done"})

            if ok:
                self.progress(0.75, "hardening", max(0, total_s - int(time.time() - t0)))
                self.log(f"[CHECK] Dynamic Core-Hopping C6 boost check ({hop_s}s) ...")
                r_hop = self.run_stress(mode="core_hop", core=-1, seconds=hop_s)
                if not r_hop.get("ok"):
                    ok, why = False, f"Core-Hopping failed: {r_hop.get('failed_stage') or r_hop.get('reason')}"
                elif self.check_whea_since(t0):
                    ok, why = False, self.check_whea_since(t0)[0]["summary"]

            if ok:
                self.progress(0.88, "hardening", max(0, total_s - int(time.time() - t0)))
                samples = []
                r_all = self.run_stress(mode="full", core=-1, seconds=all_core_s, smt=True, sample_cb=lambda s: samples.append(s))
                for s in samples:
                    max_temp = max(max_temp, float(s.get("tdie_c") or 0.0))
                if not r_all.get("ok"):
                    ok, why = False, f"All-core check failed: {r_all.get('failed_stage') or r_all.get('reason')}"
                elif self.check_whea_since(t0):
                    ok, why = False, self.check_whea_since(t0)[0]["summary"]
        finally:
            if mode == "tuned" and ok:
                # Keep active tuned values intact when verifying tuned mode!
                self.apply_co_all(target_co)
                self.set_limits(*target_lim)
            else:
                self.apply_co_all(prev_co)
                self.set_limits(*prev_limits)

        self.progress(1.0 if ok else 0.0, "completed" if ok else "baseline", 0)
        self.result_plain = {
            "ok": ok,
            "check": True,
            "mode": mode,
            "minutes": minutes,
            "co": target_co,
            "limits": {"ppt_w": target_lim[0], "tdc_a": target_lim[1], "edc_a": target_lim[2]},
            "max_temp": round(max_temp, 1),
            "why": why,
        }
        return self.result_plain

    def keep_checked_values(self):
        r = self.result_plain
        if not r or not r.get("ok"):
            return False
        self.apply_co_all(r["co"])
        lim = r["limits"]
        self.set_limits(lim["ppt_w"], lim["tdc_a"], lim["edc_a"])
        if self.autostart:
            install_autostart(r, WORK_DIR)
        write_bios_manual_file(r)
        return True
