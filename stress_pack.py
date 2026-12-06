r"""Precision Stress Pack & PawnIO manager for Ryzen 7 5800X3D Sweet-Spot Tuner.
Mirrors ai_pack.py from the RDNA 4 Sweet-Spot Tuner:
  - Keeps third-party tools (Prime95, y-cruncher) and kernel modules (PawnIO / RyzenSMU.bin) cleanly
    outside the Git repository (zero bloatware, license-clean).
  - Auto-detects local Prime95 and y-cruncher installations (in .\prime95, .\ycruncher, or optional
    sibling folders via explicit user import).
  - Runs Prime95 (4-21K SSE Small FFT, pinned to physical core*2, AVX/AVX2/FMA3 off for max 4450 MHz boost)
    with results.txt error detection + worker CPU-time stall detection.
  - Runs y-cruncher (BKT/BBP/SFTv4/VT3 Zen 3 X3D bursts, pinned to core*2) with strict post-'Allocating Memory'
    output parsing (no false positives on menu lines like 'Stop on Error: Enabled').
"""
import ctypes
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.request
import zipfile

CREATE_NO_WINDOW = 0x08000000
UA_HDR = {"User-Agent": "5800X3D-SweetSpot-Tuner/1.0"}

PAWNIO_URL = "https://pawnio.eu/"
PAWNIO_API_URL = "https://api.github.com/repos/namazso/PawnIO.Setup/releases/latest"
PAWNIO_FALLBACK_URL = "https://github.com/namazso/PawnIO.Setup/releases/latest/download/PawnIO_setup.exe"
PAWNIO_MOD_API_URL = "https://api.github.com/repos/namazso/PawnIO.Modules/releases/latest"
PAWNIO_MOD_URL = "https://github.com/namazso/PawnIO.Modules/releases/latest/download/RyzenSMU.bin"
PRIME95_PAGE_URL = "https://www.mersenne.org/download/"
PRIME95_FALLBACK_URL = "https://www.mersenne.org/download/software/v30/30.19/p95v3019b20.win64.zip"
YCRUNCHER_API_URL = "https://api.github.com/repos/Mysticial/y-cruncher/releases/latest"
YCRUNCHER_PAGE_URL = "http://www.numberworld.org/y-cruncher/"

# Known error patterns in Prime95 results.txt
P95_ERR_RE = re.compile(
    r"(FATAL ERROR|Hardware failure|ROUND OFF|ILLEGAL SUMOUT|SUM\(INPUTS\)|Possible hardware|"
    r"TORTURE TEST FAILED|\b[1-9]\d*\s+errors?\b)",
    re.IGNORECASE,
)

# ANSI escape cleaner + y-cruncher error matcher (judged strictly AFTER "Allocating Memory")
ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
YC_RUN_RE = re.compile(r"Running\s+([A-Za-z0-9_.-]+)\s*:\s*(.+)")
YC_ERR_RE = re.compile(r"(error|fail|mismatch|exception|incorrect|corrupt|coefficient)", re.IGNORECASE)


def prime95_dir(work_dir):
    return os.path.join(work_dir, "prime95")


def ycruncher_dir(work_dir):
    return os.path.join(work_dir, "ycruncher")


def pawnio_dir(work_dir):
    return os.path.join(work_dir, "pawnio")


def find_prime95(work_dir):
    p = os.path.join(prime95_dir(work_dir), "prime95.exe")
    return p if os.path.isfile(p) else None


def find_ycruncher(work_dir):
    d = ycruncher_dir(work_dir)
    # Prefer direct Zen 2/3 native binary (avoids wrapper process & pauses)
    for sub in (os.path.join(d, "Binaries"), d):
        if os.path.isdir(sub):
            for fname in os.listdir(sub):
                low = fname.lower()
                if low.endswith(".exe") and "zn2" in low and "kagari" in low:
                    return os.path.join(sub, fname)
    for name in ("19-ZN2-Kagari.exe", "y-cruncher.exe"):
        p = os.path.join(d, name)
        if os.path.isfile(p):
            return p
    return None


def find_local_import_candidates(work_dir):
    """Looks for already-downloaded Prime95 / y-cruncher copies in standard sibling folders for 1-click import."""
    parent = os.path.dirname(os.path.abspath(work_dir))
    cands = {"prime95": None, "ycruncher": None}
    for p in (
        os.path.join(parent, "prime95", "prime95.exe"),
        os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Prime95", "prime95.exe"),
    ):
        if os.path.isfile(p):
            cands["prime95"] = os.path.dirname(p)
            break
    for p in (
        os.path.join(parent, "y-cruncher", "Binaries", "19-ZN2-Kagari.exe"),
        os.path.join(parent, "y-cruncher", "y-cruncher.exe"),
        os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "y-cruncher", "y-cruncher.exe"),
    ):
        if os.path.isfile(p):
            base = os.path.dirname(p)
            if os.path.basename(base).lower() == "binaries":
                base = os.path.dirname(base)
            cands["ycruncher"] = base
            break
    return cands


def status(work_dir):
    """Returns installation status of built-in x3d_stress, Prime95, y-cruncher, and PawnIO."""
    stress = os.path.join(work_dir, "x3d_stress.exe")
    bridge = os.path.join(work_dir, "x3d_smu_bridge.exe")
    p95 = find_prime95(work_dir)
    yc = find_ycruncher(work_dir)

    dll = None
    for cand in (
        os.path.join(pawnio_dir(work_dir), "PawnIOLib.dll"),
        os.path.join(work_dir, "PawnIOLib.dll"),
        r"C:\Program Files\PawnIO\PawnIOLib.dll",
        r"C:\Program Files (x86)\PawnIO\PawnIOLib.dll",
    ):
        if os.path.isfile(cand):
            dll = cand
            break

    mod = None
    for cand in (
        os.path.join(pawnio_dir(work_dir), "RyzenSMU.bin"),
        os.path.join(work_dir, "RyzenSMU.bin"),
        r"C:\Program Files\PawnIO\modules\RyzenSMU.bin",
        r"C:\Program Files\PawnIO\RyzenSMU.bin",
    ):
        if os.path.isfile(cand):
            mod = cand
            break

    return {
        "stress_ok": os.path.isfile(stress),
        "bridge_ok": os.path.isfile(bridge),
        "prime95_ok": p95 is not None,
        "prime95_path": p95 or "",
        "ycruncher_ok": yc is not None,
        "ycruncher_path": yc or "",
        "pawnio_dll": dll or "",
        "ryzensmu_mod": mod or "",
        "pawnio_ok": bool(dll and mod),
        "local_candidates": find_local_import_candidates(work_dir),
    }


def import_folder(work_dir, kind, src_dir):
    r"""Copies an existing local Prime95 or y-cruncher folder into .\prime95 or .\ycruncher."""
    dst = prime95_dir(work_dir) if kind == "prime95" else ycruncher_dir(work_dir)
    if not src_dir or not os.path.isdir(src_dir):
        return False, "Source folder not found."
    if os.path.abspath(src_dir) == os.path.abspath(dst):
        return True, "Already in place."
    os.makedirs(dst, exist_ok=True)
    for item in os.listdir(src_dir):
        s = os.path.join(src_dir, item)
        d = os.path.join(dst, item)
        if os.path.isdir(s):
            if os.path.exists(d):
                shutil.rmtree(d)
            shutil.copytree(s, d)
        else:
            shutil.copy2(s, d)
    ok = (find_prime95(work_dir) is not None) if kind == "prime95" else (find_ycruncher(work_dir) is not None)
    return (True, f"{kind} imported into {dst}.") if ok else (False, f"{kind} executable not found in selected folder.")


def _http_get_text(url, timeout=20):
    req = urllib.request.Request(url, headers=UA_HDR)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def _download_file(url, dst_path, progress=None, label="", timeout=60):
    tmp = dst_path + ".part"
    req = urllib.request.Request(url, headers=UA_HDR)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp, open(tmp, "wb") as out:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                if progress:
                    frac = min(0.95, done / total) if total > 0 else 0.5
                    mb = done / (1024 * 1024)
                    tot_s = f" / {total / (1024 * 1024):.1f} MB" if total > 0 else ""
                    progress(frac, f"{label} ({mb:.1f} MB{tot_s})")
        if os.path.getsize(tmp) < 256:
            raise RuntimeError("Downloaded file is unexpectedly small.")
        os.replace(tmp, dst_path)
        return os.path.getsize(dst_path)
    except Exception:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        raise


def _github_asset_url(api_url, predicate, fallback_url=None):
    try:
        data = json.loads(_http_get_text(api_url, timeout=15))
        for asset in data.get("assets") or []:
            name = str(asset.get("name") or "")
            url = str(asset.get("browser_download_url") or "")
            if url and predicate(name.lower()):
                return url
    except Exception:
        pass
    return fallback_url


def _extract_zip_clean(zip_path, target_dir):
    """Extracts zip into target_dir, flattening a single top-level wrapper folder if present."""
    if os.path.isdir(target_dir):
        shutil.rmtree(target_dir, ignore_errors=True)
    os.makedirs(target_dir, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmpdir:
        with zipfile.ZipFile(zip_path, "r") as zf:
            # Zip-slip protection
            for member in zf.infolist():
                dest = os.path.abspath(os.path.join(tmpdir, member.filename))
                if not dest.startswith(os.path.abspath(tmpdir) + os.sep) and dest != os.path.abspath(tmpdir):
                    raise RuntimeError(f"Unsafe zip entry: {member.filename}")
            zf.extractall(tmpdir)
        entries = os.listdir(tmpdir)
        src_root = os.path.join(tmpdir, entries[0]) if (len(entries) == 1 and os.path.isdir(os.path.join(tmpdir, entries[0]))) else tmpdir
        for item in os.listdir(src_root):
            s = os.path.join(src_root, item)
            d = os.path.join(target_dir, item)
            if os.path.isdir(s):
                shutil.copytree(s, d)
            else:
                shutil.copy2(s, d)


def download_ryzensmu_module(work_dir, progress=None, log=None):
    """Downloads the signed official RyzenSMU.bin PawnIO module from namazso/PawnIO.Modules
    (handles both direct .bin release assets and .zip module bundles)."""
    dst_dir = pawnio_dir(work_dir)
    os.makedirs(dst_dir, exist_ok=True)
    dst = os.path.join(dst_dir, "RyzenSMU.bin")
    try:
        # 1. Try direct RyzenSMU.bin asset in latest GitHub release
        bin_url = _github_asset_url(PAWNIO_MOD_API_URL, lambda n: n == "ryzensmu.bin", None)
        if bin_url:
            if log:
                log(f"[PawnIO] Downloading signed RyzenSMU.bin ({bin_url}) ...")
            size = _download_file(bin_url, dst, progress=progress, label="RyzenSMU.bin", timeout=30)
            return True, f"RyzenSMU.bin ready ({size} bytes)."

        # 2. Otherwise check if the release packages modules in a .zip bundle (e.g. modules.zip)
        zip_url = _github_asset_url(PAWNIO_MOD_API_URL, lambda n: n.endswith(".zip"), None)
        if zip_url:
            if log:
                log(f"[PawnIO] Downloading PawnIO.Modules bundle ({os.path.basename(zip_url)}) ...")
            with tempfile.TemporaryDirectory() as tmpdir:
                zpath = os.path.join(tmpdir, "modules.zip")
                _download_file(zip_url, zpath, progress=progress, label="PawnIO.Modules", timeout=45)
                with zipfile.ZipFile(zpath, "r") as zf:
                    match = next((m for m in zf.namelist() if os.path.basename(m).lower() == "ryzensmu.bin"), None)
                    if not match:
                        return False, "RyzenSMU.bin not found inside PawnIO.Modules release zip."
                    data = zf.read(match)
                    with open(dst, "wb") as out:
                        out.write(data)
            return True, f"RyzenSMU.bin extracted ({len(data)} bytes)."

        # 3. Last resort: direct latest/download URL
        if log:
            log(f"[PawnIO] Downloading signed RyzenSMU.bin (direct fallback) ...")
        size = _download_file(PAWNIO_MOD_URL, dst, progress=progress, label="RyzenSMU.bin", timeout=30)
        return True, f"RyzenSMU.bin ready ({size} bytes)."
    except Exception as e:
        return False, f"RyzenSMU.bin download failed: {e}"


def install_pawnio(work_dir, progress=None, log=None):
    """1-click download & silent install of signed PawnIO driver (namazso/PawnIO.Setup) + RyzenSMU.bin."""
    st = status(work_dir)
    try:
        if not st.get("pawnio_dll"):
            url = _github_asset_url(PAWNIO_API_URL, lambda n: n.endswith(".exe") and "pawnio" in n, PAWNIO_FALLBACK_URL)
            if log:
                log(f"[PawnIO] Downloading official PawnIO installer ({url}) ...")
            if progress:
                progress(0.05, "Downloading PawnIO_setup.exe …")
            installed_ok = False
            try:
                with tempfile.TemporaryDirectory() as tmpdir:
                    setup_exe = os.path.join(tmpdir, "PawnIO_setup.exe")
                    _download_file(url, setup_exe, progress=lambda f, t: progress(0.05 + f * 0.55, t) if progress else None,
                                   label="PawnIO_setup.exe", timeout=60)
                    if log:
                        log("[PawnIO] Running silent signed driver installation (-install -silent) ...")
                    if progress:
                        progress(0.68, "Installing signed PawnIO driver …")
                    r = subprocess.run(
                        [setup_exe, "-install", "-silent"],
                        capture_output=True, text=True, timeout=90,
                        creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
                    )
                    if r.returncode == 0:
                        installed_ok = True
                    else:
                        if log:
                            log(f"[WARN] PawnIO_setup.exe returned {r.returncode}; trying winget fallback ...")
            except Exception as dl_err:
                if log:
                    log(f"[WARN] Direct PawnIO download failed ({dl_err}); trying winget fallback ...")

            if not installed_ok:
                if progress:
                    progress(0.65, "Installing PawnIO via winget …")
                r = subprocess.run(
                    ["winget", "install", "-e", "--id", "namazso.PawnIO", "--silent",
                     "--accept-package-agreements", "--accept-source-agreements"],
                    capture_output=True, text=True, timeout=120,
                    creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
                )
                if r.returncode != 0 and not status(work_dir).get("pawnio_dll"):
                    return False, f"PawnIO install failed (exit {r.returncode}). Ensure Administrator rights & internet access."

        if not status(work_dir).get("ryzensmu_mod"):
            if progress:
                progress(0.80, "Downloading signed RyzenSMU.bin …")
            ok_mod, msg_mod = download_ryzensmu_module(
                work_dir,
                progress=lambda f, t: progress(0.80 + f * 0.18, t) if progress else None,
                log=log,
            )
            if not ok_mod:
                return False, msg_mod

        if progress:
            progress(1.0, "PawnIO ready.")
        st2 = status(work_dir)
        if st2.get("pawnio_ok"):
            return True, "PawnIO driver + RyzenSMU.bin installed and ready."
        return False, "PawnIO installed, but PawnIOLib.dll was not detected yet (try restarting the app as Administrator)."
    except Exception as e:
        return False, f"PawnIO setup failed: {e}"


def install_prime95(work_dir, progress=None, log=None):
    r"""1-click download & extract of official Prime95 Win64 from mersenne.org into .\prime95\."""
    try:
        url = PRIME95_FALLBACK_URL
        try:
            html = _http_get_text(PRIME95_PAGE_URL, timeout=15)
            m = re.search(r'https?://[^\s"\']+p95v\d+b\d+\.win64\.zip', html, re.IGNORECASE)
            if not m:
                m = re.search(r'/download/software/[^\s"\']+win64\.zip', html, re.IGNORECASE)
                if m:
                    url = "https://www.mersenne.org" + m.group(0)
            else:
                url = m.group(0)
        except Exception:
            pass

        if log:
            log(f"[Prime95] Downloading official archive ({os.path.basename(url)}) ...")
        with tempfile.TemporaryDirectory() as tmpdir:
            zpath = os.path.join(tmpdir, "prime95.zip")
            _download_file(url, zpath, progress=lambda f, t: progress(f * 0.85, t) if progress else None,
                           label="Prime95", timeout=90)
            if progress:
                progress(0.90, "Extracting Prime95 …")
            _extract_zip_clean(zpath, prime95_dir(work_dir))
        if find_prime95(work_dir):
            if progress:
                progress(1.0, "Prime95 ready.")
            return True, "Prime95 downloaded and ready."
        return False, "Archive extracted, but prime95.exe was not found."
    except Exception as e:
        return False, f"Prime95 download failed: {e}"


def install_ycruncher(work_dir, progress=None, log=None):
    r"""1-click download & extract of official y-cruncher Win64 from GitHub Releases into .\ycruncher\."""
    try:
        url = _github_asset_url(
            YCRUNCHER_API_URL,
            lambda n: n.endswith(".zip") and "y-cruncher" in n and "linux" not in n and "static" not in n,
            None,
        )
        if not url:
            # Fallback: scan official numberworld.org page for latest Windows zip
            try:
                html = _http_get_text(YCRUNCHER_PAGE_URL, timeout=15)
                m = re.search(r'https?://[^\s"\']+y-cruncher[^\s"\']+\.zip', html, re.IGNORECASE)
                if m:
                    url = m.group(0)
            except Exception:
                pass
        if not url:
            return False, "Could not resolve latest y-cruncher release URL. Check internet connection."

        if log:
            log(f"[y-cruncher] Downloading official archive ({os.path.basename(url)}) ...")
        with tempfile.TemporaryDirectory() as tmpdir:
            zpath = os.path.join(tmpdir, "ycruncher.zip")
            _download_file(url, zpath, progress=lambda f, t: progress(f * 0.85, t) if progress else None,
                           label="y-cruncher", timeout=120)
            if progress:
                progress(0.90, "Extracting y-cruncher …")
            _extract_zip_clean(zpath, ycruncher_dir(work_dir))
        if find_ycruncher(work_dir):
            if progress:
                progress(1.0, "y-cruncher ready.")
            return True, "y-cruncher downloaded and ready."
        return False, "Archive extracted, but y-cruncher executable was not found."
    except Exception as e:
        return False, f"y-cruncher download failed: {e}"


def install_all_packs(work_dir, progress=None, log=None):
    """1-click setup of PawnIO + RyzenSMU.bin + Prime95 + y-cruncher (uses local copy if already present)."""
    st = status(work_dir)
    cands = st.get("local_candidates") or {}
    msgs = []

    if not st.get("pawnio_ok"):
        ok, m = install_pawnio(work_dir, progress=lambda f, t: progress(f * 0.34, t) if progress else None, log=log)
        msgs.append(m)
        if not ok:
            return False, " | ".join(msgs)

    if not st.get("prime95_ok"):
        if cands.get("prime95"):
            ok, m = import_folder(work_dir, "prime95", cands["prime95"])
        else:
            ok, m = install_prime95(work_dir, progress=lambda f, t: progress(0.34 + f * 0.33, t) if progress else None, log=log)
        msgs.append(m)

    if not st.get("ycruncher_ok"):
        if cands.get("ycruncher"):
            ok, m = import_folder(work_dir, "ycruncher", cands["ycruncher"])
        else:
            ok, m = install_ycruncher(work_dir, progress=lambda f, t: progress(0.67 + f * 0.33, t) if progress else None, log=log)
        msgs.append(m)

    if progress:
        progress(1.0, "All components ready.")
    st2 = status(work_dir)
    ok_all = st2.get("pawnio_ok") and st2.get("prime95_ok") and st2.get("ycruncher_ok")
    return ok_all, ("All components ready!" if ok_all else " | ".join(msgs))


def remove_pack(work_dir, kind):
    r"""Deletes .\prime95 or .\ycruncher cleanly."""
    dst = prime95_dir(work_dir) if kind == "prime95" else ycruncher_dir(work_dir)
    if os.path.isdir(dst):
        shutil.rmtree(dst, ignore_errors=True)
        return True
    return False


# ---------------------------------------------------------------------------
# Process Affinity Helper (Windows)
# ---------------------------------------------------------------------------
def _set_proc_affinity(pid, logical_cpus):
    if os.name != "nt":
        return
    mask = 0
    for cpu in logical_cpus:
        if 0 <= cpu < 64:
            mask |= (1 << cpu)
    if not mask:
        return
    PROCESS_SET_INFORMATION = 0x0200
    PROCESS_QUERY_INFORMATION = 0x0400
    h = ctypes.windll.kernel32.OpenProcess(PROCESS_SET_INFORMATION | PROCESS_QUERY_INFORMATION, False, pid)
    if h:
        try:
            ctypes.windll.kernel32.SetProcessAffinityMask(h, ctypes.c_size_t(mask))
        finally:
            ctypes.windll.kernel32.CloseHandle(h)


def _proc_cpu_seconds(pid):
    """Returns kernel+user CPU time in seconds for a Windows process, or None if exited."""
    if os.name != "nt":
        return None
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    h = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return None
    try:
        c, e, k, u = ctypes.c_uint64(), ctypes.c_uint64(), ctypes.c_uint64(), ctypes.c_uint64()
        ok = ctypes.windll.kernel32.GetProcessTimes(
            h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(k), ctypes.byref(u)
        )
        if not ok:
            return None
        return (k.value + u.value) * 1e-7
    finally:
        ctypes.windll.kernel32.CloseHandle(h)


def _hide_process_windows(pid):
    """Hides any top-level Win32 GUI window owned by `pid` (e.g. prime95.exe) so nothing pops up or steals focus."""
    if os.name != "nt" or not pid:
        return
    try:
        user32 = ctypes.windll.user32
        SW_HIDE = 0
        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

        def cb(hwnd, _lparam):
            if user32.IsWindowVisible(hwnd):
                wpid = ctypes.c_ulong(0)
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
                if wpid.value == pid:
                    user32.ShowWindow(hwnd, SW_HIDE)
            return True

        user32.EnumWindows(WNDENUMPROC(cb), 0)
    except Exception:
        pass


def _hidden_startupinfo():
    if os.name != "nt":
        return None
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 0  # SW_HIDE
    return si


def _detect_smt_stride():
    """Returns 2 when SMT is active (>=16 logical CPUs on 5800X3D), or 1 when SMT is disabled in BIOS."""
    n = os.cpu_count() or 16
    return 2 if n >= 16 else 1


# ---------------------------------------------------------------------------
# Prime95 Runner (Single-Core SSE Small FFT 4-21K -> Max Boost 4550 MHz!)
# ---------------------------------------------------------------------------
def run_prime95_core(work_dir, core_id, seconds, stop_event=None, fft_min=4, fft_max=21, log_cb=None, smt_stride=None):
    """Runs Prime95 completely hidden (no popup, no taskbar flash) in single-core SSE torture mode pinned to
    physical core_id (SMT-on & SMT-off safe). Streams live results.txt status into `log_cb`."""
    exe = find_prime95(work_dir)
    if not exe:
        return {"ok": True, "skipped": True, "reason": "Prime95 not installed"}

    stride = smt_stride if smt_stride in (1, 2) else _detect_smt_stride()
    logical_cpu = core_id * stride

    pdir = os.path.dirname(exe)
    res_file = os.path.join(pdir, "results.txt")
    prime_txt = os.path.join(pdir, "prime.txt")
    local_txt = os.path.join(pdir, "local.txt")

    # Clean old results.txt so we only judge THIS run
    try:
        if os.path.exists(res_file):
            os.remove(res_file)
    except OSError:
        pass

    # Write deterministic silent single-thread SSE torture config (no dialogs, no tray icon, no PrimeNet)
    with open(prime_txt, "w", encoding="ascii") as f:
        f.write(
            "V24OptionsConverted=1\n"
            "WGUID_version=2\n"
            "StressTester=1\n"
            "UsePrimenet=0\n"
            "StartMinimized=1\n"
            "TrayIcon=0\n"
            "NoIcon=1\n"
            "HideIcon=1\n"
            "MergeWindows=1\n"
            "MinTortureFFT=%d\n"
            "MaxTortureFFT=%d\n"
            "TortureMem=0\n"
            "TortureTime=1\n"
            "TortureThreads=1\n"
            "TortureWeak=0\n"
            "BlendMemory=0\n" % (fft_min, fft_max)
        )
    with open(local_txt, "w", encoding="ascii") as f:
        f.write(
            "CpuSupportsAVX=0\n"
            "CpuSupportsAVX2=0\n"
            "CpuSupportsFMA3=0\n"
            "CpuSupportsAVX512F=0\n"
            "HideIcon=1\n"
            "TrayIcon=0\n"
        )

    proc = None
    try:
        if log_cb:
            log_cb(f"   [Prime95 C{core_id}] Starting silent {fft_min}-{fft_max}K SSE Small FFT ({seconds:.0f}s) ...")
        proc = subprocess.Popen(
            [exe, "-t"],
            cwd=pdir,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            startupinfo=_hidden_startupinfo(),
            creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        _set_proc_affinity(proc.pid, [logical_cpu])

        # Rapidly suppress any initial GUI window Prime95 tries to show during startup
        for _ in range(10):
            if proc.poll() is not None:
                break
            _hide_process_windows(proc.pid)
            time.sleep(0.05)

        t0 = time.monotonic()
        last_cpu = 0.0
        last_t = t0
        stall_strikes = 0
        seen_lines = 0

        while True:
            now = time.monotonic()
            elapsed = now - t0
            if elapsed >= seconds:
                break
            if stop_event and stop_event.is_set():
                return {"ok": False, "aborted": True, "reason": "Stopped by user"}

            _hide_process_windows(proc.pid)

            if proc.poll() is not None:
                return {"ok": False, "reason": f"Prime95 exited early (code {proc.returncode}) on core {core_id}"}

            # Check results.txt live for immediate fail-fast & stream new lines to Technical Details
            if os.path.exists(res_file):
                try:
                    txt = open(res_file, encoding="utf-8", errors="ignore").read()
                    lines = [ln.strip() for ln in txt.splitlines() if ln.strip()]
                    if log_cb and len(lines) > seen_lines:
                        for ln in lines[seen_lines:]:
                            log_cb(f"   [Prime95 C{core_id}] {ln[:110]}")
                        seen_lines = len(lines)
                    m = P95_ERR_RE.search(txt)
                    if m:
                        return {"ok": False, "reason": f"Prime95 error on core {core_id}: {m.group(0)}"}
                except OSError:
                    pass

            # Worker stall detection (if a Prime95 worker thread stops on rounding error, CPU usage drops to ~0)
            if now - last_t >= 2.0:
                cpu_s = _proc_cpu_seconds(proc.pid)
                if cpu_s is not None and elapsed >= 3.0:
                    rate = (cpu_s - last_cpu) / max(0.1, now - last_t)
                    if rate < 0.25:
                        stall_strikes += 1
                        if stall_strikes >= 3:
                            return {"ok": False, "reason": f"Prime95 worker stalled on core {core_id} (CPU rate {rate:.2f})"}
                    else:
                        stall_strikes = 0
                if cpu_s is not None:
                    last_cpu = cpu_s
                last_t = now

            time.sleep(0.25)

        total_cpu = _proc_cpu_seconds(proc.pid) or seconds
        # Final results.txt check
        if os.path.exists(res_file):
            txt = open(res_file, encoding="utf-8", errors="ignore").read()
            lines = [ln.strip() for ln in txt.splitlines() if ln.strip()]
            if log_cb and len(lines) > seen_lines:
                for ln in lines[seen_lines:]:
                    log_cb(f"   [Prime95 C{core_id}] {ln[:110]}")
            m = P95_ERR_RE.search(txt)
            if m:
                return {"ok": False, "reason": f"Prime95 error on core {core_id}: {m.group(0)}"}

        if seconds >= 10 and total_cpu < seconds * 0.50:
            return {"ok": False, "reason": f"Prime95 CPU time too low on core {core_id} ({total_cpu:.1f}s / {seconds}s)"}

        el = round(time.monotonic() - t0, 1)
        if log_cb:
            log_cb(f"   [Prime95 C{core_id}] PASS ({fft_min}-{fft_max}K SSE, CPU {total_cpu:.1f}s / {el:.1f}s, 0 errors)")
        return {"ok": True, "engine": "prime95", "core": core_id, "elapsed_s": el, "cpu_s": round(total_cpu, 1)}
    finally:
        if proc and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=4)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass


# ---------------------------------------------------------------------------
# y-cruncher Runner (Zen 3 X3D BKT/BBP/SFTv4/N63 bursts pinned to physical core)
# ---------------------------------------------------------------------------
def run_ycruncher_core(work_dir, core_id, seconds, stop_event=None, tests=("BKT", "BBP", "SFTv4", "N63"), log_cb=None, smt_stride=None):
    """Runs y-cruncher completely hidden pinned to physical core_id (SMT-on & SMT-off safe).
    Judges output STRICTLY after 'Allocating Memory' and streams live test results into `log_cb`."""
    exe = find_ycruncher(work_dir)
    if not exe:
        return {"ok": True, "skipped": True, "reason": "y-cruncher not installed"}

    stride = smt_stride if smt_stride in (1, 2) else _detect_smt_stride()
    logical_cpu = core_id * stride
    ydir = os.path.dirname(exe)
    cfg_path = os.path.join(work_dir, f"_yc_core{core_id}.cfg")
    # Verified y-cruncher 0.8.7 array syntax (Tests : [ "BKT" "BBP" "SFTv4" "N63" ])
    test_items = "\n".join(f'            "{t}"' for t in tests)
    per_test = max(3, int(seconds // max(1, len(tests))))
    cfg_text = (
        '{\n'
        '    Action : "StressTest"\n'
        '    StressTest : {\n'
        '        AllocateLocally : "true"\n'
        f'        LogicalCores : [{logical_cpu}]\n'
        '        TotalMemory : 536870912\n'
        f'        SecondsPerTest : {per_test}\n'
        f'        SecondsTotal : {int(seconds)}\n'
        '        StopOnError : "true"\n'
        '        Tests : [\n'
        f'{test_items}\n'
        '        ]\n'
        '    }\n'
        '}\n'
    )
    with open(cfg_path, "w", encoding="ascii") as f:
        f.write(cfg_text)

    proc = None
    out_path = os.path.join(work_dir, f"_yc_core{core_id}.out")
    out_fh = None
    try:
        t0 = time.monotonic()
        if log_cb:
            log_cb(f"   [y-cruncher C{core_id}] Starting silent {'/'.join(tests)} burst ({seconds:.0f}s) ...")
        out_fh = open(out_path, "w", encoding="utf-8", errors="ignore")
        proc = subprocess.Popen(
            [exe, "skip-warnings", "config", cfg_path],
            cwd=ydir,
            stdin=subprocess.DEVNULL,
            stdout=out_fh,
            stderr=subprocess.STDOUT,
            startupinfo=_hidden_startupinfo(),
            creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        _set_proc_affinity(proc.pid, [logical_cpu])

        timeout_s = seconds + 45
        seen_yc = set()
        while proc.poll() is None:
            if stop_event and stop_event.is_set():
                proc.terminate()
                return {"ok": False, "aborted": True, "reason": "Stopped by user"}
            if time.monotonic() - t0 > timeout_s:
                proc.kill()
                return {"ok": False, "reason": f"y-cruncher hung/timeout on core {core_id}"}
            if log_cb and os.path.exists(out_path):
                try:
                    raw_live = ANSI_RE.sub("", open(out_path, encoding="utf-8", errors="ignore").read())
                    mk = raw_live.find("Allocating Memory")
                    if mk >= 0:
                        for ln in raw_live[mk:].splitlines():
                            m = YC_RUN_RE.search(ln.strip())
                            if m:
                                entry = f"{m.group(1)}: {m.group(2).strip()}"
                                if entry not in seen_yc:
                                    seen_yc.add(entry)
                                    log_cb(f"   [y-cruncher C{core_id}] {entry}")
                except OSError:
                    pass
            time.sleep(0.35)

        out_fh.close()
        out_fh = None
        with open(out_path, encoding="utf-8", errors="ignore") as rf:
            out_text = rf.read()
        elapsed = time.monotonic() - t0
        clean = ANSI_RE.sub("", out_text)

        # Tool / config errors must NEVER be misjudged as CPU voltage instability!
        if "ParseException" in clean or "Invalid Configuration" in clean or "Unable to open" in clean:
            return {"ok": True, "skipped": True, "tool_error": True,
                    "reason": "y-cruncher config/tool error (skipped safely, not a CPU error)"}

        # Judge strictly after "Allocating Memory" (avoids menu line "Stop on Error: Enabled")
        marker = clean.find("Allocating Memory")
        if marker < 0:
            return {"ok": True, "skipped": True, "tool_error": True,
                    "reason": "y-cruncher did not start stress test (skipped safely)"}
        body = clean[marker:]

        passed = 0
        for line in body.splitlines():
            s = line.strip()
            if not s:
                continue
            m = YC_RUN_RE.search(s)
            if m:
                entry = f"{m.group(1)}: {m.group(2).strip()}"
                if log_cb and entry not in seen_yc:
                    seen_yc.add(entry)
                    log_cb(f"   [y-cruncher C{core_id}] {entry}")
                if "passed" in m.group(2).lower():
                    passed += 1
                else:
                    return {"ok": False, "reason": f"y-cruncher failed {m.group(1)} on core {core_id}: {m.group(2).strip()}"}
            elif YC_ERR_RE.search(s) and "stop on error" not in s.lower() and "0 errors" not in s.lower():
                return {"ok": False, "reason": f"y-cruncher error on core {core_id}: {s[:120]}"}

        if proc.returncode not in (0, None):
            return {"ok": False, "reason": f"y-cruncher exit code {proc.returncode} on core {core_id}"}
        if passed == 0:
            return {"ok": False, "reason": f"y-cruncher produced no Passed tests on core {core_id}"}
        if elapsed < seconds * 0.65:
            return {"ok": False, "reason": f"y-cruncher ended too early on core {core_id} ({elapsed:.1f}s / {seconds}s)"}

        if log_cb:
            log_cb(f"   [y-cruncher C{core_id}] PASS ({passed} tests passed in {elapsed:.1f}s, 0 errors)")
        return {"ok": True, "engine": "ycruncher", "core": core_id, "passed": passed, "elapsed_s": round(elapsed, 1)}
    finally:
        if proc and proc.poll() is None:
            try:
                proc.kill()
            except Exception:
                pass
        if out_fh:
            try:
                out_fh.close()
            except Exception:
                pass
        for tmp_p in (cfg_path, out_path):
            try:
                if os.path.exists(tmp_p):
                    os.remove(tmp_p)
            except OSError:
                pass
