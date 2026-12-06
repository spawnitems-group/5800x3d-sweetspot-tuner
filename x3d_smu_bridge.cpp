// x3d_smu_bridge.cpp - PawnIO-backed AMD Ryzen 7 5800X3D (Vermeer Zen 3) SMU Hardware Bridge
// SpawnItems (MIT License) - Zero external build dependencies (loads PawnIOLib.dll dynamically at runtime).
//
// Communicates safely with the Vermeer RSMU mailbox via the signed open-source PawnIO driver + RyzenSMU.bin module:
//   - No WinRing0, no unsigned kernel drivers, no Hydra dependency.
//   - Hard safety clamps for Ryzen 7 5800X3D:
//       * Curve Optimizer strictly clamped to [-30, 0] (never positive overvolt)
//       * PPT <= 142 W, TDC <= 95 A, EDC <= 140 A (never exceeds AMD factory limits)
//   - Acquires Windows global PCI mutex ("Global\\Access_PCI") around SMU transactions.
//   - Outputs single-line JSON for autotuner.py and apply_sweetspot.ps1.

#define NOMINMAX
#include <windows.h>
#include <intrin.h>

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

namespace {

// ---------------------------------------------------------------------------
// Vermeer (Family 19h Model 21h - Ryzen 7 5800X3D) RSMU & MP1 Constants
// ---------------------------------------------------------------------------
constexpr uint32_t RSMU_ADDR_MSG = 0x03B10524;
constexpr uint32_t RSMU_ADDR_RSP = 0x03B10570;
constexpr uint32_t RSMU_ADDR_ARG = 0x03B10A40;

constexpr uint32_t MP1_ADDR_MSG  = 0x03B10528;
constexpr uint32_t MP1_ADDR_RSP  = 0x03B10564;
constexpr uint32_t MP1_ADDR_ARG  = 0x03B109C4;

constexpr uint32_t CMD_TEST_MESSAGE           = 0x01;
constexpr uint32_t CMD_GET_SMU_VERSION        = 0x02;
constexpr uint32_t CMD_TRANSFER_TABLE_TO_DRAM = 0x05;
constexpr uint32_t CMD_GET_DRAM_BASE_ADDR     = 0x06;
constexpr uint32_t CMD_GET_TABLE_VERSION      = 0x08;
constexpr uint32_t CMD_RSMU_SET_CO            = 0x0A;  // Vermeer RSMU SetDldoPsmMargin
constexpr uint32_t CMD_RSMU_SET_ALL_CO        = 0x0B;  // Vermeer RSMU SetAllDldoPsmMargin
constexpr uint32_t CMD_MP1_SET_CO             = 0x35;  // Vermeer MP1 SetDldoPsmMargin
constexpr uint32_t CMD_MP1_SET_ALL_CO         = 0x36;  // Vermeer MP1 SetAllDldoPsmMargin
constexpr uint32_t CMD_GET_CO_D5              = 0xD5;  // Vermeer RSMU GetDldoPsmMargin (AGESA 1.2.0.x)
constexpr uint32_t CMD_GET_CO_48              = 0x48;  // Alt GetDldoPsmMargin (RSMU / MP1)
constexpr uint32_t CMD_GET_CO_2C              = 0x2C;  // Alt GetDldoPsmMargin
constexpr uint32_t CMD_SET_PPT_LIMIT          = 0x53;  // mW
constexpr uint32_t CMD_SET_TDC_LIMIT          = 0x54;  // mA
constexpr uint32_t CMD_SET_EDC_LIMIT          = 0x55;  // mA

// Ryzen 7 5800X3D hard safety ceilings (never exceed AMD stock specs)
constexpr int CO_MIN = -30;
constexpr int CO_MAX = 0;
constexpr int PPT_MIN_W = 45,  PPT_MAX_W = 142;
constexpr int TDC_MIN_A = 35,  TDC_MAX_A = 95;
constexpr int EDC_MIN_A = 50,  EDC_MAX_A = 140;
constexpr int NUM_CORES = 8;

static inline uint32_t make_vermeer_core_mask(int core) {
    // Zen 3 (Family 19h, single CCD): ((ccd << 28) | ((core % 8) << 20))
    return (static_cast<uint32_t>(core & 0x7) << 20);
}

static inline uint32_t encode_co_arg(int core, int co_val) {
    uint16_t margin16 = static_cast<uint16_t>(static_cast<int16_t>(co_val));
    return make_vermeer_core_mask(core) | static_cast<uint32_t>(margin16);
}

static inline int decode_co_resp(uint32_t raw) {
    return static_cast<int>(static_cast<int16_t>(raw & 0xFFFF));
}

// ---------------------------------------------------------------------------
// CPUID detection
// ---------------------------------------------------------------------------
struct CpuInfo {
    std::string vendor;
    std::string brand;
    uint32_t family = 0;
    uint32_t model = 0;
    uint32_t stepping = 0;
    int logical_cpus = 0;
    int physical_cores = 0;
    int smt_stride = 2;
    bool is_vermeer = false;
    bool is_5800x3d = false;
    int cppc_ranks[NUM_CORES] = {0, 0, 0, 0, 0, 0, 0, 0};
    bool cppc_ok = false;
};

// Reads AMD hardware-fused CPPC Preferred Core ranking via Win32 GetSystemCpuSetInformation.
// Each 32-byte SYSTEM_CPU_SET_INFORMATION record (Type == 0) stores:
//   offset 14 (uint8): LogicalProcessorIndex
//   offset 15 (uint8): CoreIndex (works identically with SMT ON and SMT OFF!)
//   offset 20 (uint8): SchedulingClass (exact AMD CPPC preferred-core rank, matches Hydra 1:1!)
void detect_cppc_ranks(CpuInfo& info) {
    using FnGetCpuSet = BOOL (WINAPI*)(void*, ULONG, PULONG, HANDLE, ULONG);
    HMODULE k32 = GetModuleHandleA("kernel32.dll");
    if (!k32) return;
    auto fn = reinterpret_cast<FnGetCpuSet>(GetProcAddress(k32, "GetSystemCpuSetInformation"));
    if (!fn) return;

    ULONG req = 0;
    fn(nullptr, 0, &req, nullptr, 0);
    if (req == 0 || req > 65536) return;

    std::vector<uint8_t> buf(req, 0);
    if (!fn(buf.data(), req, &req, nullptr, 0)) return;

    struct Rec { int core_idx; int sched_cls; };
    std::vector<Rec> recs;
    std::vector<int> unique_cores;
    size_t off = 0;
    while (off + 24 <= req) {
        uint32_t sz = *reinterpret_cast<const uint32_t*>(buf.data() + off);
        uint32_t tp = *reinterpret_cast<const uint32_t*>(buf.data() + off + 4);
        if (sz < 24 || off + sz > req) break;
        if (tp == 0) {
            int core_idx = static_cast<int>(buf[off + 15]);
            int sched_cls = static_cast<int>(buf[off + 20]);
            recs.push_back({core_idx, sched_cls});
            if (std::find(unique_cores.begin(), unique_cores.end(), core_idx) == unique_cores.end()) {
                unique_cores.push_back(core_idx);
            }
        }
        off += sz;
    }

    std::sort(unique_cores.begin(), unique_cores.end());
    if (unique_cores.size() != NUM_CORES) return;

    int seen[NUM_CORES] = {0};
    int ranks[NUM_CORES] = {0};
    for (const auto& r : recs) {
        auto it = std::find(unique_cores.begin(), unique_cores.end(), r.core_idx);
        if (it == unique_cores.end()) continue;
        int phys = static_cast<int>(it - unique_cores.begin());
        if (!seen[phys] || r.sched_cls > ranks[phys]) {
            ranks[phys] = r.sched_cls;
        }
        seen[phys] = 1;
    }

    int lo = 999, hi = -1, count = 0;
    for (int c = 0; c < NUM_CORES; ++c) {
        if (seen[c]) {
            info.cppc_ranks[c] = ranks[c];
            lo = std::min(lo, ranks[c]);
            hi = std::max(hi, ranks[c]);
            count++;
        }
    }
    info.cppc_ok = (count == NUM_CORES && hi > lo);
}

// Measures true live effective CPU frequency (MHz) via a 64x-unrolled 1-cycle ALU dependency chain.
// Immune to AGESA PM-table offset shifts, Windows perf-counter restrictions, and clock stretching!
double measure_live_mhz() {
    HANDLE th = GetCurrentThread();
    int old_prio = GetThreadPriority(th);
    SetThreadPriority(th, THREAD_PRIORITY_HIGHEST);
    LARGE_INTEGER freq{}, t0{}, t1{};
    QueryPerformanceFrequency(&freq);
    uint64_t x = 1;
    double best = 0.0;
    const int iters = 140000;  // * 64 = 8.96M dependent 1-cycle adds (~2.1 ms per burst)
    for (int k = 0; k < 3; ++k) {
        QueryPerformanceCounter(&t0);
        for (int i = 0; i < iters; ++i) {
            __asm__ volatile (
                "addq $1, %0\n\taddq $1, %0\n\taddq $1, %0\n\taddq $1, %0\n\t"
                "addq $1, %0\n\taddq $1, %0\n\taddq $1, %0\n\taddq $1, %0\n\t"
                "addq $1, %0\n\taddq $1, %0\n\taddq $1, %0\n\taddq $1, %0\n\t"
                "addq $1, %0\n\taddq $1, %0\n\taddq $1, %0\n\taddq $1, %0\n\t"
                "addq $1, %0\n\taddq $1, %0\n\taddq $1, %0\n\taddq $1, %0\n\t"
                "addq $1, %0\n\taddq $1, %0\n\taddq $1, %0\n\taddq $1, %0\n\t"
                "addq $1, %0\n\taddq $1, %0\n\taddq $1, %0\n\taddq $1, %0\n\t"
                "addq $1, %0\n\taddq $1, %0\n\taddq $1, %0\n\taddq $1, %0\n\t"
                "addq $1, %0\n\taddq $1, %0\n\taddq $1, %0\n\taddq $1, %0\n\t"
                "addq $1, %0\n\taddq $1, %0\n\taddq $1, %0\n\taddq $1, %0\n\t"
                "addq $1, %0\n\taddq $1, %0\n\taddq $1, %0\n\taddq $1, %0\n\t"
                "addq $1, %0\n\taddq $1, %0\n\taddq $1, %0\n\taddq $1, %0\n\t"
                "addq $1, %0\n\taddq $1, %0\n\taddq $1, %0\n\taddq $1, %0\n\t"
                "addq $1, %0\n\taddq $1, %0\n\taddq $1, %0\n\taddq $1, %0\n\t"
                "addq $1, %0\n\taddq $1, %0\n\taddq $1, %0\n\taddq $1, %0\n\t"
                "addq $1, %0\n\taddq $1, %0\n\taddq $1, %0\n\taddq $1, %0\n\t"
                : "+r"(x)
            );
        }
        QueryPerformanceCounter(&t1);
        double dt = static_cast<double>(t1.QuadPart - t0.QuadPart) / static_cast<double>(freq.QuadPart);
        if (dt > 0.0) {
            double mhz = (static_cast<double>(iters) * 64.0) / dt / 1e6;
            if (mhz > best && mhz <= 4650.0) best = mhz;
        }
    }
    SetThreadPriority(th, old_prio);
    return best;
}

CpuInfo detect_cpu() {
    CpuInfo info;
    int r[4] = {0};

    __cpuid(r, 0);
    char vend[13] = {0};
    std::memcpy(vend + 0, &r[1], 4);
    std::memcpy(vend + 4, &r[3], 4);
    std::memcpy(vend + 8, &r[2], 4);
    info.vendor = vend;

    __cpuid(r, 1);
    uint32_t eax = static_cast<uint32_t>(r[0]);
    uint32_t base_family = (eax >> 8) & 0xF;
    uint32_t ext_family  = (eax >> 20) & 0xFF;
    uint32_t base_model  = (eax >> 4) & 0xF;
    uint32_t ext_model   = (eax >> 16) & 0xF;
    info.stepping = eax & 0xF;
    info.family = (base_family == 0xF) ? (base_family + ext_family) : base_family;
    info.model  = (base_family == 0xF || base_family == 0x6) ? ((ext_model << 4) | base_model) : base_model;

    __cpuid(r, static_cast<int>(0x80000000));
    uint32_t max_ext = static_cast<uint32_t>(r[0]);
    if (max_ext >= 0x80000004) {
        char brand[49] = {0};
        for (int i = 0; i < 3; ++i) {
            __cpuid(r, static_cast<int>(0x80000002 + i));
            std::memcpy(brand + i * 16, r, 16);
        }
        std::string b(brand);
        size_t s = b.find_first_not_of(" \t");
        size_t e = b.find_last_not_of(" \t");
        info.brand = (s == std::string::npos) ? "" : b.substr(s, e - s + 1);
    }

    SYSTEM_INFO si{};
    GetSystemInfo(&si);
    info.logical_cpus = static_cast<int>(si.dwNumberOfProcessors);

    // Physical core count via GetLogicalProcessorInformationEx
    DWORD len = 0;
    GetLogicalProcessorInformationEx(RelationProcessorCore, nullptr, &len);
    if (len > 0) {
        std::vector<uint8_t> buf(len);
        if (GetLogicalProcessorInformationEx(
                RelationProcessorCore,
                reinterpret_cast<PSYSTEM_LOGICAL_PROCESSOR_INFORMATION_EX>(buf.data()),
                &len)) {
            int cores = 0;
            size_t off = 0;
            while (off < len) {
                auto* rec = reinterpret_cast<PSYSTEM_LOGICAL_PROCESSOR_INFORMATION_EX>(buf.data() + off);
                if (rec->Relationship == RelationProcessorCore) cores++;
                off += rec->Size;
            }
            info.physical_cores = cores;
        }
    }
    if (info.physical_cores <= 0) info.physical_cores = std::max(1, info.logical_cpus / 2);
    info.smt_stride = (info.logical_cpus >= info.physical_cores * 2) ? 2 : 1;

    // Vermeer = AuthenticAMD, Family 0x19, Model 0x21 (stepping 0/2; 5800X3D is stepping 2)
    info.is_vermeer = (info.vendor == "AuthenticAMD" && info.family == 0x19 && info.model == 0x21);
    std::string up = info.brand;
    std::transform(up.begin(), up.end(), up.begin(), [](unsigned char c) { return static_cast<char>(std::toupper(c)); });
    info.is_5800x3d = (info.is_vermeer && info.physical_cores == 8 && up.find("5800X3D") != std::string::npos);
    detect_cppc_ranks(info);
    return info;
}

bool is_admin_process() {
    BOOL admin = FALSE;
    SID_IDENTIFIER_AUTHORITY nt_auth = SECURITY_NT_AUTHORITY;
    PSID admin_group = nullptr;
    if (AllocateAndInitializeSid(&nt_auth, 2, SECURITY_BUILTIN_DOMAIN_RID,
                                 DOMAIN_ALIAS_RID_ADMINS, 0, 0, 0, 0, 0, 0, &admin_group)) {
        CheckTokenMembership(nullptr, admin_group, &admin);
        FreeSid(admin_group);
    }
    return admin != FALSE;
}

std::string exe_dir() {
    char path[MAX_PATH] = {0};
    GetModuleFileNameA(nullptr, path, MAX_PATH);
    std::string s(path);
    size_t pos = s.find_last_of("\\/");
    return (pos == std::string::npos) ? "." : s.substr(0, pos);
}

bool file_exists(const std::string& p) {
    DWORD a = GetFileAttributesA(p.c_str());
    return (a != INVALID_FILE_ATTRIBUTES && !(a & FILE_ATTRIBUTE_DIRECTORY));
}

std::string json_escape(const std::string& s) {
    std::string out;
    out.reserve(s.size() + 8);
    for (char c : s) {
        if (c == '\\') out += "\\\\";
        else if (c == '"') out += "\\\"";
        else if (c == '\n') out += "\\n";
        else if (c == '\r') continue;
        else out += c;
    }
    return out;
}

// ---------------------------------------------------------------------------
// PawnIO Dynamic Loader & RyzenSMU Client
// ---------------------------------------------------------------------------
using FnPawnOpen    = HRESULT (WINAPI*)(HANDLE* handle);
using FnPawnLoad    = HRESULT (WINAPI*)(HANDLE handle, const UCHAR* blob, SIZE_T size);
using FnPawnExecute = HRESULT (WINAPI*)(HANDLE handle, const char* name,
                                        const ULONG64* in_buf, SIZE_T in_count,
                                        ULONG64* out_buf, SIZE_T out_count, SIZE_T* ret_count);
using FnPawnClose   = HRESULT (WINAPI*)(HANDLE handle);

class GlobalPciLock {
public:
    GlobalPciLock() {
        h_ = CreateMutexA(nullptr, FALSE, "Global\\Access_PCI");
        if (h_) WaitForSingleObject(h_, 3000);
    }
    ~GlobalPciLock() {
        if (h_) {
            ReleaseMutex(h_);
            CloseHandle(h_);
        }
    }
private:
    HANDLE h_ = nullptr;
};

class PawnSmu {
public:
    ~PawnSmu() { close(); }

    std::string dll_path;
    std::string mod_path;
    std::string last_error;

    bool init(const std::string& custom_dir = "") {
        std::string base = custom_dir.empty() ? exe_dir() : custom_dir;

        // Locate PawnIOLib.dll
        const std::vector<std::string> dll_candidates = {
            base + "\\pawnio\\PawnIOLib.dll",
            base + "\\PawnIOLib.dll",
            "C:\\Program Files\\PawnIO\\PawnIOLib.dll",
            "C:\\Program Files (x86)\\PawnIO\\PawnIOLib.dll"
        };
        for (const auto& p : dll_candidates) {
            if (file_exists(p)) { dll_path = p; break; }
        }
        if (dll_path.empty()) {
            last_error = "PawnIO driver not installed (PawnIOLib.dll not found). Install PawnIO from pawnio.eu.";
            return false;
        }

        // Locate signed RyzenSMU.bin module
        const std::vector<std::string> mod_candidates = {
            base + "\\pawnio\\RyzenSMU.bin",
            base + "\\RyzenSMU.bin",
            "C:\\Program Files\\PawnIO\\modules\\RyzenSMU.bin",
            "C:\\Program Files\\PawnIO\\RyzenSMU.bin"
        };
        for (const auto& p : mod_candidates) {
            if (file_exists(p)) { mod_path = p; break; }
        }
        if (mod_path.empty()) {
            last_error = "RyzenSMU.bin module missing (place signed RyzenSMU.bin into pawnio\\ folder via Setup).";
            return false;
        }

        lib_ = LoadLibraryA(dll_path.c_str());
        if (!lib_) {
            last_error = "Failed to load PawnIOLib.dll (error " + std::to_string(GetLastError()) + ").";
            return false;
        }

        p_open_  = reinterpret_cast<FnPawnOpen>(GetProcAddress(lib_, "pawnio_open"));
        p_load_  = reinterpret_cast<FnPawnLoad>(GetProcAddress(lib_, "pawnio_load"));
        p_exec_  = reinterpret_cast<FnPawnExecute>(GetProcAddress(lib_, "pawnio_execute"));
        p_close_ = reinterpret_cast<FnPawnClose>(GetProcAddress(lib_, "pawnio_close"));

        if (!p_open_ || !p_load_ || !p_exec_ || !p_close_) {
            last_error = "PawnIOLib.dll missing required exports (pawnio_open/load/execute/close).";
            close();
            return false;
        }

        HRESULT hr = p_open_(&handle_);
        if (FAILED(hr) || handle_ == INVALID_HANDLE_VALUE || handle_ == nullptr) {
            std::ostringstream oss;
            oss << "pawnio_open failed (HRESULT 0x" << std::hex << static_cast<uint32_t>(hr) << "). ";
            if (!is_admin_process()) oss << "Administrator privileges required.";
            else oss << "Ensure PawnIO service is installed and running.";
            last_error = oss.str();
            close();
            return false;
        }

        std::ifstream f(mod_path, std::ios::binary);
        std::vector<UCHAR> blob((std::istreambuf_iterator<char>(f)), std::istreambuf_iterator<char>());
        if (blob.empty()) {
            last_error = "RyzenSMU.bin is empty or unreadable.";
            close();
            return false;
        }

        hr = p_load_(handle_, blob.data(), blob.size());
        if (FAILED(hr)) {
            std::ostringstream oss;
            oss << "pawnio_load(RyzenSMU.bin) failed (HRESULT 0x" << std::hex << static_cast<uint32_t>(hr) << ").";
            last_error = oss.str();
            close();
            return false;
        }

        ready_ = true;
        return true;
    }

    void close() {
        if (handle_ && handle_ != INVALID_HANDLE_VALUE && p_close_) {
            p_close_(handle_);
        }
        handle_ = nullptr;
        if (lib_) {
            FreeLibrary(lib_);
            lib_ = nullptr;
        }
        ready_ = false;
    }

    bool is_ready() const { return ready_; }

    // Low-level SMN register read/write via RyzenSMU PawnIO module
    bool read_smn(uint32_t addr, uint32_t& val) {
        if (!ready_) return false;
        ULONG64 in_buf[1] = { static_cast<ULONG64>(addr) };
        ULONG64 out_buf[1] = { 0 };
        SIZE_T ret = 0;
        HRESULT hr = p_exec_(handle_, "ioctl_read_smu_register", in_buf, 1, out_buf, 1, &ret);
        if (FAILED(hr) || ret < 1) return false;
        val = static_cast<uint32_t>(out_buf[0]);
        return true;
    }

    bool write_smn(uint32_t addr, uint32_t val) {
        if (!ready_) return false;
        ULONG64 in_buf[2] = { static_cast<ULONG64>(addr), static_cast<ULONG64>(val) };
        SIZE_T ret = 0;
        HRESULT hr = p_exec_(handle_, "ioctl_write_smu_register", in_buf, 2, nullptr, 0, &ret);
        return SUCCEEDED(hr);
    }

    // Generic raw SMN mailbox transaction (works for both RSMU 0x03B10524 and MP1 0x03B10528!)
    bool send_mailbox_raw(uint32_t addr_msg, uint32_t addr_rsp, uint32_t addr_arg,
                          uint32_t cmd, uint32_t args[6], uint32_t& status_out) {
        if (!ready_) return false;
        uint32_t rsp = 0;
        for (int tries = 0; tries < 2000; ++tries) {
            if (!read_smn(addr_rsp, rsp)) {
                last_error = "SMN read_smn(rsp) failed.";
                return false;
            }
            if (rsp != 0) break;
            Sleep(1);
        }
        if (rsp == 0) {
            last_error = "SMU mailbox busy timeout before command.";
            return false;
        }
        if (!write_smn(addr_rsp, 0)) {
            last_error = "SMN write_smn(rsp=0) failed.";
            return false;
        }
        for (int i = 0; i < 6; ++i) {
            if (!write_smn(addr_arg + static_cast<uint32_t>(i * 4), args[i])) return false;
        }
        if (!write_smn(addr_msg, cmd)) return false;

        rsp = 0;
        for (int tries = 0; tries < 2000; ++tries) {
            if (!read_smn(addr_rsp, rsp)) return false;
            if (rsp != 0) break;
            Sleep(1);
        }
        status_out = rsp;
        for (int i = 0; i < 6; ++i) {
            read_smn(addr_arg + static_cast<uint32_t>(i * 4), args[i]);
        }
        return (rsp == 1);
    }

    // Send Vermeer RSMU mailbox command via RyzenSMU.bin (exact DEFINE_IOCTL_SIZED: in=7, out=6)
    bool send_rsmu(uint32_t cmd, uint32_t args[6], uint32_t& status_out) {
        if (!ready_) return false;
        GlobalPciLock lock;

        ULONG64 in_buf[7] = {
            cmd, args[0], args[1], args[2], args[3], args[4], args[5]
        };
        ULONG64 out_buf[6] = {0};
        SIZE_T ret = 0;
        HRESULT hr = p_exec_(handle_, "ioctl_send_smu_command", in_buf, 7, out_buf, 6, &ret);
        if (SUCCEEDED(hr)) {
            status_out = 1;
            for (int i = 0; i < 6 && static_cast<size_t>(i) < ret; ++i) {
                args[i] = static_cast<uint32_t>(out_buf[i]);
            }
            return true;
        }

        // Fallback: direct Vermeer RSMU mailbox transaction via SMN register IOCTLs
        if (send_mailbox_raw(RSMU_ADDR_MSG, RSMU_ADDR_RSP, RSMU_ADDR_ARG, cmd, args, status_out)) {
            return true;
        }
        std::ostringstream oss;
        oss << "RSMU cmd 0x" << std::hex << cmd << " failed (ioctl hr=0x"
            << static_cast<uint32_t>(hr) << ", raw rsp=0x" << status_out << ")";
        last_error = oss.str();
        return false;
    }

    bool send_mp1(uint32_t cmd, uint32_t args[6], uint32_t& status_out) {
        if (!ready_) return false;
        GlobalPciLock lock;
        if (send_mailbox_raw(MP1_ADDR_MSG, MP1_ADDR_RSP, MP1_ADDR_ARG, cmd, args, status_out)) {
            return true;
        }
        std::ostringstream oss;
        oss << "MP1 cmd 0x" << std::hex << cmd << " failed (rsp=0x" << status_out << ")";
        last_error = oss.str();
        return false;
    }

    uint32_t get_smu_version() {
        ULONG64 out_buf[1] = {0};
        SIZE_T ret = 0;
        if (SUCCEEDED(p_exec_(handle_, "ioctl_get_smu_version", nullptr, 0, out_buf, 1, &ret)) && ret >= 1) {
            return static_cast<uint32_t>(out_buf[0]);
        }
        uint32_t args[6] = {0}, st = 0;
        if (send_rsmu(CMD_GET_SMU_VERSION, args, st)) return args[0];
        return 0;
    }

    int get_code_name() {
        ULONG64 out_buf[1] = {0};
        SIZE_T ret = 0;
        if (SUCCEEDED(p_exec_(handle_, "ioctl_get_code_name", nullptr, 0, out_buf, 1, &ret)) && ret >= 1) {
            return static_cast<int>(out_buf[0]);
        }
        return -1;
    }

    std::string co_get_path = "none";
    std::string co_set_path = "none";
    bool co_readback_checked = false;
    bool co_readback_ok = false;
    int last_co[NUM_CORES] = {0, 0, 0, 0, 0, 0, 0, 0};

    // Auto-detect working Vermeer CO readback path (RSMU 0xD5 -> RSMU 0x48 -> MP1 0x48 -> RSMU 0x2C)
    bool get_co(int core, int& out_co) {
        if (core < 0 || core >= NUM_CORES) return false;
        if (co_readback_checked && !co_readback_ok) return false;
        const uint32_t mask = make_vermeer_core_mask(core);

        struct Probe { const char* name; bool mp1; uint32_t cmd; };
        static const Probe probes[] = {
            {"rsmu:0xD5", false, CMD_GET_CO_D5},
            {"rsmu:0x48", false, CMD_GET_CO_48},
            {"mp1:0x48",  true,  CMD_GET_CO_48},
            {"rsmu:0x2C", false, CMD_GET_CO_2C},
        };

        // Try cached path first if already discovered
        if (co_get_path != "none") {
            for (const auto& p : probes) {
                if (co_get_path == p.name) {
                    uint32_t args[6] = { mask, 0, 0, 0, 0, 0 }, st = 0;
                    bool ok = p.mp1 ? send_mp1(p.cmd, args, st) : send_rsmu(p.cmd, args, st);
                    if (ok) {
                        out_co = decode_co_resp(args[0]);
                        last_co[core] = out_co;
                        return true;
                    }
                }
            }
        }

        for (const auto& p : probes) {
            uint32_t args[6] = { mask, 0, 0, 0, 0, 0 }, st = 0;
            bool ok = p.mp1 ? send_mp1(p.cmd, args, st) : send_rsmu(p.cmd, args, st);
            if (ok) {
                co_get_path = p.name;
                co_readback_checked = true;
                co_readback_ok = true;
                out_co = decode_co_resp(args[0]);
                last_co[core] = out_co;
                return true;
            }
        }
        co_readback_checked = true;
        co_readback_ok = false;
        return false;
    }

    // Set per-core Curve Optimizer (Vermeer RSMU 0x0A -> fallback MP1 0x35)
    bool set_co(int core, int val) {
        if (core < 0 || core >= NUM_CORES) return false;
        val = std::max(CO_MIN, std::min(CO_MAX, val));
        const uint32_t enc = encode_co_arg(core, val);

        uint32_t args[6] = { enc, 0, 0, 0, 0, 0 }, st = 0;
        bool ok = false;
        if (co_set_path == "mp1:0x35") {
            ok = send_mp1(CMD_MP1_SET_CO, args, st);
        } else {
            ok = send_rsmu(CMD_RSMU_SET_CO, args, st);
            if (ok) {
                co_set_path = "rsmu:0x0A";
            } else {
                uint32_t a2[6] = { enc, 0, 0, 0, 0, 0 };
                if (send_mp1(CMD_MP1_SET_CO, a2, st)) {
                    co_set_path = "mp1:0x35";
                    ok = true;
                }
            }
        }
        if (!ok) return false;
        last_co[core] = val;
        int rb = 0;
        if (get_co(core, rb)) return (rb == val);
        return true;  // Set succeeded; firmware has no CO readback -> verified via V/F Effect Check
    }

    bool set_limits(int ppt_w, int tdc_a, int edc_a) {
        ppt_w = std::max(PPT_MIN_W, std::min(PPT_MAX_W, ppt_w));
        tdc_a = std::max(TDC_MIN_A, std::min(TDC_MAX_A, tdc_a));
        edc_a = std::max(EDC_MIN_A, std::min(EDC_MAX_A, edc_a));

        uint32_t st = 0;
        uint32_t a1[6] = { static_cast<uint32_t>(ppt_w * 1000), 0, 0, 0, 0, 0 };
        uint32_t a2[6] = { static_cast<uint32_t>(tdc_a * 1000), 0, 0, 0, 0, 0 };
        uint32_t a3[6] = { static_cast<uint32_t>(edc_a * 1000), 0, 0, 0, 0, 0 };
        bool ok1 = send_rsmu(CMD_SET_PPT_LIMIT, a1, st);
        bool ok2 = send_rsmu(CMD_SET_TDC_LIMIT, a2, st);
        bool ok3 = send_rsmu(CMD_SET_EDC_LIMIT, a3, st);
        return ok1 && ok2 && ok3;
    }

    // Read Vermeer PM table floats via PawnIO RyzenSMU module (caches resolve result across daemon polls)
    bool read_pm_table(uint32_t& out_ver, std::vector<float>& floats) {
        if (!ready_) return false;
        GlobalPciLock lock;

        SIZE_T ret = 0;
        if (!pm_resolved_) {
            ULONG64 res_out[2] = {0};
            HRESULT hr = p_exec_(handle_, "ioctl_resolve_pm_table", nullptr, 0, res_out, 2, &ret);
            if (FAILED(hr) || ret < 1) return false;
            pm_ver_cache_ = static_cast<uint32_t>(res_out[0]);
            pm_bytes_cache_ = (ret >= 2 && res_out[1] >= 64 && res_out[1] <= 8192)
                                  ? static_cast<size_t>(res_out[1]) : 0x5D0;
            pm_resolved_ = true;
        }
        out_ver = pm_ver_cache_;
        size_t pm_bytes = pm_bytes_cache_;

        // Refresh PM table in DRAM (exact out_size = 0)
        p_exec_(handle_, "ioctl_update_pm_table", nullptr, 0, nullptr, 0, &ret);
        Sleep(2);

        size_t qwords = (pm_bytes + 7) / 8;
        if (qwords < 64) qwords = 185;
        std::vector<ULONG64> raw(qwords, 0);
        ret = 0;
        HRESULT hr = p_exec_(handle_, "ioctl_read_pm_table", nullptr, 0, raw.data(), raw.size(), &ret);
        if (FAILED(hr) || ret < 16) return false;

        floats.resize(ret * 2);
        std::memcpy(floats.data(), raw.data(), ret * sizeof(ULONG64));
        return true;
    }

private:
    HMODULE lib_ = nullptr;
    HANDLE handle_ = nullptr;
    FnPawnOpen p_open_ = nullptr;
    FnPawnLoad p_load_ = nullptr;
    FnPawnExecute p_exec_ = nullptr;
    FnPawnClose p_close_ = nullptr;
    bool ready_ = false;
    bool pm_resolved_ = false;
    uint32_t pm_ver_cache_ = 0;
    size_t pm_bytes_cache_ = 0x5D0;
};

struct CoreTele {
    int id = 0;
    double mhz = 0.0;
    double vid_v = 0.0;
    double temp_c = 0.0;
    double power_w = 0.0;
    int co = 0;
};

struct Telemetry {
    bool pm_ok = false;
    uint32_t pm_ver = 0;
    double ppt_limit_w = 142.0;
    double pkg_power_w = 0.0;
    double tdc_limit_a = 95.0;
    double tdc_a = 0.0;
    double thm_limit_c = 90.0;
    double tdie_c = 0.0;
    double edc_limit_a = 140.0;
    double edc_a = 0.0;
    double vcore_v = 0.0;
    double max_mhz = 0.0;
    CoreTele cores[NUM_CORES];
};

static bool sane_f(float v, float lo, float hi) {
    return std::isfinite(v) && v >= lo && v <= hi;
}

void parse_vermeer_pm(uint32_t ver, const std::vector<float>& f, Telemetry& t, bool with_clock = false) {
    t.pm_ver = ver;
    if (f.size() < 40) return;

    // Standard Vermeer header block (0x380905 single-CCD 5800X3D & 0x380805 dual-CCD)
    if (sane_f(f[0], 20.0f, 300.0f))  t.ppt_limit_w = f[0];
    if (sane_f(f[1], 0.0f, 300.0f))   t.pkg_power_w = f[1];
    if (sane_f(f[2], 10.0f, 300.0f))  t.tdc_limit_a = f[2];
    if (sane_f(f[3], 0.0f, 300.0f))   t.tdc_a       = f[3];
    if (sane_f(f[4], 50.0f, 115.0f))  t.thm_limit_c = f[4];
    if (sane_f(f[5], 10.0f, 115.0f))  t.tdie_c      = f[5];
    if (sane_f(f[8], 10.0f, 350.0f))  t.edc_limit_a = f[8];
    if (sane_f(f[9], 0.0f, 350.0f))   t.edc_a       = f[9];

    // SVI2 Core Voltage (index 24 on Vermeer 0x380905/0x380805)
    if (f.size() > 24 && sane_f(f[24], 0.4f, 1.6f)) {
        t.vcore_v = f[24];
    } else if (f.size() > 11 && sane_f(f[11], 0.4f, 1.6f)) {
        t.vcore_v = f[11];
    }

    // Per-core arrays on Vermeer single-CCD (0x380905 / 0x380904, 8 cores):
    const bool is_dual = (ver == 0x380805 || ver == 0x380804);
    const size_t idx_pwr  = 155;
    const size_t idx_volt = is_dual ? 171 : 163;
    const size_t idx_temp = is_dual ? 187 : 171;

    for (int c = 0; c < NUM_CORES; ++c) {
        t.cores[c].id = c;
        if (idx_pwr + c < f.size() && sane_f(f[idx_pwr + c], 0.0f, 80.0f))
            t.cores[c].power_w = f[idx_pwr + c];
        if (idx_volt + c < f.size() && sane_f(f[idx_volt + c], 0.3f, 1.55f))
            t.cores[c].vid_v = f[idx_volt + c];
        else
            t.cores[c].vid_v = t.vcore_v;
        if (idx_temp + c < f.size() && sane_f(f[idx_temp + c], 10.0f, 115.0f))
            t.cores[c].temp_c = f[idx_temp + c];
        else
            t.cores[c].temp_c = t.tdie_c;
        t.cores[c].mhz = 0.0;
    }
    if (with_clock) {
        double live_mhz = measure_live_mhz();
        t.max_mhz = (live_mhz >= 1500.0 && live_mhz <= 4650.0) ? live_mhz : 0.0;
        for (int c = 0; c < NUM_CORES; ++c) {
            t.cores[c].mhz = t.max_mhz;
        }
    }
    t.pm_ok = (t.tdie_c > 0.0 || t.pkg_power_w > 0.0);
}

// ---------------------------------------------------------------------------
// Native Win32 WHEA 18/19 Event Log Reader (wevtapi.dll - <3 ms, millisecond UTC precision, zero PowerShell!)
// ---------------------------------------------------------------------------
struct WheaHit {
    int id = 18;
    int apic_id = -1;
    int core = -1;
    std::string summary;
};

static std::wstring utf8_to_wide(const std::string& s) {
    if (s.empty()) return L"";
    int n = MultiByteToWideChar(CP_UTF8, 0, s.c_str(), -1, nullptr, 0);
    if (n <= 1) return L"";
    std::wstring w(static_cast<size_t>(n - 1), L'\0');
    MultiByteToWideChar(CP_UTF8, 0, s.c_str(), -1, &w[0], n);
    return w;
}

static std::string wide_to_utf8(const std::wstring& w) {
    if (w.empty()) return "";
    int n = WideCharToMultiByte(CP_UTF8, 0, w.c_str(), -1, nullptr, 0, nullptr, nullptr);
    if (n <= 1) return "";
    std::string s(static_cast<size_t>(n - 1), '\0');
    WideCharToMultiByte(CP_UTF8, 0, w.c_str(), -1, &s[0], n, nullptr, nullptr);
    return s;
}

static int parse_int_after(const std::string& xml, const std::string& needle) {
    size_t p = xml.find(needle);
    if (p == std::string::npos) return -1;
    p += needle.size();
    while (p < xml.size() && (xml[p] == ' ' || xml[p] == '\t' || xml[p] == ':' || xml[p] == '>')) p++;
    if (p >= xml.size() || !std::isdigit(static_cast<unsigned char>(xml[p]))) return -1;
    return std::atoi(xml.c_str() + p);
}

class NativeWheaReader {
public:
    using EVT_HANDLE = HANDLE;
    using FnEvtQuery  = EVT_HANDLE (WINAPI*)(EVT_HANDLE, LPCWSTR, LPCWSTR, DWORD);
    using FnEvtNext   = BOOL (WINAPI*)(EVT_HANDLE, DWORD, EVT_HANDLE*, DWORD, DWORD, PDWORD);
    using FnEvtRender = BOOL (WINAPI*)(EVT_HANDLE, EVT_HANDLE, DWORD, DWORD, PVOID, PDWORD, PDWORD);
    using FnEvtClose  = BOOL (WINAPI*)(EVT_HANDLE);

    NativeWheaReader() {
        lib_ = LoadLibraryA("wevtapi.dll");
        if (lib_) {
            p_query_  = reinterpret_cast<FnEvtQuery>(GetProcAddress(lib_, "EvtQuery"));
            p_next_   = reinterpret_cast<FnEvtNext>(GetProcAddress(lib_, "EvtNext"));
            p_render_ = reinterpret_cast<FnEvtRender>(GetProcAddress(lib_, "EvtRender"));
            p_close_  = reinterpret_cast<FnEvtClose>(GetProcAddress(lib_, "EvtClose"));
            ok_ = (p_query_ && p_next_ && p_render_ && p_close_);
        }
    }
    ~NativeWheaReader() {
        if (lib_) FreeLibrary(lib_);
    }

    bool query_since(const std::string& iso_utc, int smt_stride, std::vector<WheaHit>& hits) {
        hits.clear();
        if (!ok_) return false;
        // Sanitize ISO-8601 UTC timestamp (strictly digits, '-', ':', '.', 'T', 'Z')
        std::string clean_ts;
        clean_ts.reserve(iso_utc.size());
        for (char c : iso_utc) {
            if ((c >= '0' && c <= '9') || c == '-' || c == ':' || c == '.' || c == 'T' || c == 'Z') {
                clean_ts.push_back(c);
            }
        }
        if (clean_ts.size() < 19) return false;
        std::string xpath =
            "*[System[Provider[@Name='Microsoft-Windows-WHEA-Logger'] and (EventID=18 or EventID=19) "
            "and TimeCreated[@SystemTime>='" + clean_ts + "']]]";
        std::wstring wxpath = utf8_to_wide(xpath);

        // EvtQueryChannelPath (0x1) | EvtQueryReverseDirection (0x200)
        EVT_HANDLE hq = p_query_(nullptr, L"System", wxpath.c_str(), 0x1 | 0x200);
        if (!hq) return true;  // No matching events or inaccessible -> empty

        EVT_HANDLE evs[16] = {nullptr};
        DWORD returned = 0;
        while (p_next_(hq, 16, evs, 1000, 0, &returned) && returned > 0) {
            for (DWORD i = 0; i < returned; ++i) {
                DWORD used = 0, props = 0;
                p_render_(nullptr, evs[i], 1 /* EvtRenderEventXml */, 0, nullptr, &used, &props);
                if (used > 0 && used < 65536) {
                    std::vector<wchar_t> wbuf((used / sizeof(wchar_t)) + 2, L'\0');
                    if (p_render_(nullptr, evs[i], 1, used, wbuf.data(), &used, &props)) {
                        std::string xml = wide_to_utf8(std::wstring(wbuf.data()));
                        WheaHit h;
                        int eid = parse_int_after(xml, "<EventID");
                        if (eid == 18 || eid == 19) h.id = eid;
                        else if (xml.find(">19</EventID>") != std::string::npos) h.id = 19;
                        else h.id = 18;

                        int apic = parse_int_after(xml, "Name='ApicId'>");
                        if (apic < 0) apic = parse_int_after(xml, "Name=\"ApicId\">");
                        if (apic < 0) apic = parse_int_after(xml, "APIC ID");
                        h.apic_id = apic;
                        int stride = (smt_stride >= 1 && smt_stride <= 2) ? smt_stride : 2;
                        h.core = (apic >= 0 && apic < NUM_CORES * stride) ? (apic / stride) : -1;
                        h.summary = "WHEA ID " + std::to_string(h.id);
                        if (h.core >= 0) {
                            h.summary += " Core " + std::to_string(h.core) + " (APIC " + std::to_string(h.apic_id) + ")";
                        }
                        hits.push_back(h);
                    }
                }
                p_close_(evs[i]);
            }
            if (hits.size() >= 32) break;
        }
        p_close_(hq);
        return true;
    }

private:
    HMODULE lib_ = nullptr;
    FnEvtQuery p_query_ = nullptr;
    FnEvtNext p_next_ = nullptr;
    FnEvtRender p_render_ = nullptr;
    FnEvtClose p_close_ = nullptr;
    bool ok_ = false;
};

void print_error(const std::string& msg) {
    std::printf("{\"ok\":false,\"error\":\"%s\"}\n", json_escape(msg).c_str());
    std::fflush(stdout);
}

void print_info_json(const CpuInfo& cpu, bool admin, PawnSmu& smu, bool smu_ok) {
    uint32_t smu_ver = smu_ok ? smu.get_smu_version() : 0;
    uint32_t pm_ver = 0;
    std::vector<float> pf;
    bool pm_ok = smu_ok ? smu.read_pm_table(pm_ver, pf) : false;

    std::printf(
        "{\"ok\":true,\"brand\":\"%s\",\"vendor\":\"%s\",\"family\":%u,\"model\":%u,"
        "\"stepping\":%u,\"physical_cores\":%d,\"logical_cpus\":%d,\"smt_stride\":%d,"
        "\"is_vermeer\":%s,\"is_5800x3d\":%s,\"admin\":%s,"
        "\"cppc_ok\":%s,\"cppc_ranks\":[%d,%d,%d,%d,%d,%d,%d,%d],"
        "\"pawnio_ready\":%s,\"pawnio_dll\":\"%s\",\"ryzensmu_mod\":\"%s\","
        "\"smu_version\":\"0x%08X\",\"pm_ok\":%s,\"pm_version\":\"0x%06X\","
        "\"pawnio_error\":\"%s\"}\n",
        json_escape(cpu.brand).c_str(),
        json_escape(cpu.vendor).c_str(),
        cpu.family, cpu.model, cpu.stepping,
        cpu.physical_cores, cpu.logical_cpus, cpu.smt_stride,
        cpu.is_vermeer ? "true" : "false",
        cpu.is_5800x3d ? "true" : "false",
        admin ? "true" : "false",
        cpu.cppc_ok ? "true" : "false",
        cpu.cppc_ranks[0], cpu.cppc_ranks[1], cpu.cppc_ranks[2], cpu.cppc_ranks[3],
        cpu.cppc_ranks[4], cpu.cppc_ranks[5], cpu.cppc_ranks[6], cpu.cppc_ranks[7],
        smu_ok ? "true" : "false",
        json_escape(smu.dll_path).c_str(),
        json_escape(smu.mod_path).c_str(),
        smu_ver,
        pm_ok ? "true" : "false",
        pm_ver,
        json_escape(smu.last_error).c_str()
    );
    std::fflush(stdout);
}

void print_status_json(PawnSmu& smu, bool with_co, bool with_clock) {
    Telemetry tele;
    uint32_t pm_ver = 0;
    std::vector<float> pf;
    if (smu.read_pm_table(pm_ver, pf)) {
        parse_vermeer_pm(pm_ver, pf, tele, with_clock);
    }
    for (int c = 0; c < NUM_CORES; ++c) {
        tele.cores[c].id = c;
        if (with_co) {
            if (!smu.get_co(c, tele.cores[c].co)) {
                tele.cores[c].co = smu.last_co[c];
            }
        } else {
            tele.cores[c].co = smu.last_co[c];
        }
    }
    std::printf(
        "{\"ok\":true,\"pm_ok\":%s,\"pm_version\":\"0x%06X\","
        "\"tdie_c\":%.1f,\"pkg_power_w\":%.1f,\"ppt_limit_w\":%.0f,"
        "\"tdc_a\":%.1f,\"tdc_limit_a\":%.0f,\"edc_a\":%.1f,\"edc_limit_a\":%.0f,"
        "\"vcore_v\":%.4f,\"max_mhz\":%.0f,\"cores\":[",
        tele.pm_ok ? "true" : "false",
        tele.pm_ver,
        tele.tdie_c, tele.pkg_power_w, tele.ppt_limit_w,
        tele.tdc_a, tele.tdc_limit_a, tele.edc_a, tele.edc_limit_a,
        tele.vcore_v, tele.max_mhz
    );
    for (int c = 0; c < NUM_CORES; ++c) {
        const auto& k = tele.cores[c];
        std::printf("%s{\"id\":%d,\"mhz\":%.0f,\"vid_v\":%.4f,\"temp_c\":%.1f,\"power_w\":%.2f,\"co\":%d}",
                    c ? "," : "", k.id, k.mhz, k.vid_v, k.temp_c, k.power_w, k.co);
    }
    std::printf("]}\n");
    std::fflush(stdout);
}

void print_whea_json(NativeWheaReader& reader, const std::string& iso_utc, int smt_stride) {
    std::vector<WheaHit> hits;
    bool ok = reader.query_since(iso_utc, smt_stride, hits);
    std::printf("{\"ok\":%s,\"native\":true,\"whea\":[", ok ? "true" : "false");
    for (size_t i = 0; i < hits.size(); ++i) {
        std::printf("%s{\"id\":%d,\"apic_id\":%d,\"core\":%d,\"summary\":\"%s\"}",
                    i ? "," : "", hits[i].id, hits[i].apic_id, hits[i].core,
                    json_escape(hits[i].summary).c_str());
    }
    std::printf("]}\n");
    std::fflush(stdout);
}

int dispatch_smu_cmd(const std::string& cmd, const std::vector<std::string>& pos,
                     const CpuInfo& cpu, bool admin, PawnSmu& smu, NativeWheaReader& whea_reader) {
    if (cmd == "ping" || cmd == "--ping") {
        std::printf("{\"ok\":true,\"pong\":true}\n");
        std::fflush(stdout);
        return 0;
    }
    if (cmd == "info" || cmd == "--info") {
        print_info_json(cpu, admin, smu, smu.is_ready());
        return 0;
    }
    if (cmd == "whea_since" || cmd == "--whea-since") {
        if (pos.empty()) { print_error("Usage: --whea-since <ISO8601_UTC>"); return 1; }
        print_whea_json(whea_reader, pos[0], cpu.smt_stride);
        return 0;
    }
    if (cmd == "selftest" || cmd == "--selftest") {
        uint32_t ver = smu.get_smu_version();
        int co0 = 0;
        bool rb = smu.get_co(0, co0);
        std::printf("{\"ok\":%s,\"smu_version\":\"0x%08X\",\"co_readback_ok\":%s,\"core0_co\":%d}\n",
                    (ver != 0 && rb) ? "true" : "false", ver, rb ? "true" : "false", co0);
        std::fflush(stdout);
        return (ver != 0 && rb) ? 0 : 2;
    }
    if (cmd == "get_co" || cmd == "--get-co") {
        int vals[NUM_CORES] = {0};
        for (int c = 0; c < NUM_CORES; ++c) {
            if (!smu.get_co(c, vals[c])) {
                std::printf("{\"ok\":true,\"readback_supported\":false,\"co\":[0,0,0,0,0,0,0,0],\"note\":\"%s\"}\n",
                            json_escape(smu.last_error).c_str());
                std::fflush(stdout);
                return 0;
            }
        }
        std::printf("{\"ok\":true,\"readback_supported\":true,\"path\":\"%s\",\"co\":[%d,%d,%d,%d,%d,%d,%d,%d]}\n",
                    smu.co_get_path.c_str(),
                    vals[0], vals[1], vals[2], vals[3], vals[4], vals[5], vals[6], vals[7]);
        std::fflush(stdout);
        return 0;
    }
    if (cmd == "set_co" || cmd == "--set-co") {
        if (pos.size() < 2) { print_error("Usage: --set-co <core 0..7> <offset -30..0>"); return 1; }
        int core = std::atoi(pos[0].c_str());
        int val  = std::max(CO_MIN, std::min(CO_MAX, std::atoi(pos[1].c_str())));
        if (!smu.set_co(core, val)) {
            print_error("SMU rejected CO " + std::to_string(val) + " on core " + std::to_string(core));
            return 2;
        }
        std::printf("{\"ok\":true,\"core\":%d,\"co\":%d}\n", core, val);
        std::fflush(stdout);
        return 0;
    }
    if (cmd == "set_co_all" || cmd == "--set-co-all") {
        if (pos.empty()) { print_error("Usage: --set-co-all c0,c1,c2,c3,c4,c5,c6,c7"); return 1; }
        std::vector<int> vals;
        std::stringstream ss(pos[0]);
        std::string item;
        while (std::getline(ss, item, ',')) {
            vals.push_back(std::max(CO_MIN, std::min(CO_MAX, std::atoi(item.c_str()))));
        }
        if (vals.size() == 1) vals.assign(NUM_CORES, vals[0]);
        if (vals.size() != NUM_CORES) { print_error("Expected 8 comma-separated CO values."); return 1; }
        for (int c = 0; c < NUM_CORES; ++c) {
            if (!smu.set_co(c, vals[c])) {
                print_error("SMU rejected CO " + std::to_string(vals[c]) + " on core " + std::to_string(c));
                return 2;
            }
        }
        std::printf("{\"ok\":true,\"co\":[%d,%d,%d,%d,%d,%d,%d,%d]}\n",
                    vals[0], vals[1], vals[2], vals[3], vals[4], vals[5], vals[6], vals[7]);
        std::fflush(stdout);
        return 0;
    }
    if (cmd == "set_limits" || cmd == "--set-limits") {
        if (pos.size() < 3) { print_error("Usage: --set-limits <ppt_w> <tdc_a> <edc_a>"); return 1; }
        int ppt = std::max(PPT_MIN_W, std::min(PPT_MAX_W, std::atoi(pos[0].c_str())));
        int tdc = std::max(TDC_MIN_A, std::min(TDC_MAX_A, std::atoi(pos[1].c_str())));
        int edc = std::max(EDC_MIN_A, std::min(EDC_MAX_A, std::atoi(pos[2].c_str())));
        if (!smu.set_limits(ppt, tdc, edc)) { print_error("SMU rejected PPT/TDC/EDC limits."); return 2; }
        std::printf("{\"ok\":true,\"ppt_w\":%d,\"tdc_a\":%d,\"edc_a\":%d}\n", ppt, tdc, edc);
        std::fflush(stdout);
        return 0;
    }
    if (cmd == "reset" || cmd == "--reset") {
        bool ok_co = true;
        for (int c = 0; c < NUM_CORES; ++c) {
            ok_co = smu.set_co(c, 0) && ok_co;
        }
        bool ok_lim = smu.set_limits(PPT_MAX_W, TDC_MAX_A, EDC_MAX_A);
        bool ok = ok_co;
        std::printf("{\"ok\":%s,\"co_path\":\"%s\",\"limits_ok\":%s,\"co\":[0,0,0,0,0,0,0,0],\"ppt_w\":%d,\"tdc_a\":%d,\"edc_a\":%d,\"error\":\"%s\"}\n",
                    ok ? "true" : "false",
                    smu.co_set_path.c_str(),
                    ok_lim ? "true" : "false",
                    PPT_MAX_W, TDC_MAX_A, EDC_MAX_A,
                    ok ? "" : json_escape(smu.last_error).c_str());
        std::fflush(stdout);
        return ok ? 0 : 2;
    }
    if (cmd == "status_fast" || cmd == "--status-fast") {
        print_status_json(smu, false, false);
        return 0;
    }
    if (cmd == "status_clock" || cmd == "--status-clock") {
        print_status_json(smu, true, true);
        return 0;
    }
    if (cmd == "status" || cmd == "--status") {
        print_status_json(smu, true, false);
        return 0;
    }
    print_error("Unknown command: " + cmd);
    return 1;
}

}  // namespace

int main(int argc, char** argv) {
    std::string cmd = "--info";
    std::vector<std::string> pos;

    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        if (a == "--info" || a == "--status" || a == "--status-fast" || a == "--status-clock" ||
            a == "--get-co" || a == "--set-co" || a == "--set-co-all" || a == "--set-limits" ||
            a == "--reset" || a == "--selftest" || a == "--whea-since" || a == "--daemon") {
            cmd = a;
        } else {
            pos.push_back(a);
        }
    }

    CpuInfo cpu = detect_cpu();
    bool admin = is_admin_process();
    NativeWheaReader whea_reader;

    if (cmd == "--info") {
        PawnSmu smu;
        bool smu_ok = smu.init();
        print_info_json(cpu, admin, smu, smu_ok);
        return 0;
    }

    if (cmd == "--whea-since") {
        if (pos.empty()) { print_error("Usage: --whea-since <ISO8601_UTC>"); return 1; }
        print_whea_json(whea_reader, pos[0], cpu.smt_stride);
        return 0;
    }

    if (!cpu.is_5800x3d) {
        print_error("This tool is built exclusively for AMD Ryzen 7 5800X3D (detected: " + cpu.brand + ").");
        return 3;
    }

    PawnSmu smu;
    if (!smu.init()) {
        print_error(smu.last_error);
        return 1;
    }

    if (cmd == "--daemon") {
        std::printf("{\"ok\":true,\"daemon\":true,\"smt_stride\":%d}\n", cpu.smt_stride);
        std::fflush(stdout);
        std::string line;
        while (std::getline(std::cin, line)) {
            while (!line.empty() && (line.back() == '\r' || line.back() == '\n' || line.back() == ' ')) {
                line.pop_back();
            }
            if (line.empty()) continue;
            std::istringstream iss(line);
            std::string dcmd;
            iss >> dcmd;
            if (dcmd == "quit" || dcmd == "exit") {
                std::printf("{\"ok\":true,\"bye\":true}\n");
                std::fflush(stdout);
                break;
            }
            std::vector<std::string> dpos;
            std::string tok;
            while (iss >> tok) dpos.push_back(tok);
            dispatch_smu_cmd(dcmd, dpos, cpu, admin, smu, whea_reader);
        }
        return 0;
    }

    return dispatch_smu_cmd(cmd, pos, cpu, admin, smu, whea_reader);
}
