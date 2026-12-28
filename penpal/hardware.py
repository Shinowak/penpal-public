"""Find out what this computer can do: graphics card, memory, Apple chip, free disk.

Everything here is best effort. Whatever we can't detect, the user can
correct in the setup dialog, so nothing in here may ever raise.
"""

import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

GB = 1024 ** 3


def _run(cmd, timeout=8) -> str:
    try:
        kw = {}
        if sys.platform == "win32":
            kw["creationflags"] = 0x08000000  # CREATE_NO_WINDOW: no black console flashing up
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, **kw)
        return out.stdout
    except Exception:
        return ""


# ---------------------------------------------------------------- memory (RAM)

def _ram_bytes() -> int:
    try:
        if sys.platform == "win32":
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

            st = MEMORYSTATUSEX()
            st.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st))
            return int(st.ullTotalPhys)
        if sys.platform == "darwin":
            return int(_run(["sysctl", "-n", "hw.memsize"]).strip() or 0)
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    return int(line.split()[1]) * 1024
    except Exception:
        pass
    return 0


# ---------------------------------------------------------------- processor

def _cpu_name() -> str:
    try:
        if sys.platform == "win32":
            import winreg
            k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
            return winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
        if sys.platform == "darwin":
            return _run(["sysctl", "-n", "machdep.cpu.brand_string"]).strip()
        with open("/proc/cpuinfo") as f:
            for line in f:
                if line.startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except Exception:
        pass
    return platform.processor() or "Unknown processor"


# ---------------------------------------------------------------- graphics cards

def _vendor(name: str) -> str:
    n = name.lower()
    if "nvidia" in n or "geforce" in n or "rtx" in n or "quadro" in n:
        return "nvidia"
    if "amd" in n or "radeon" in n:
        return "amd"
    if "intel" in n or "arc" in n.split():
        return "intel"
    if "apple" in n:
        return "apple"
    return "other"


def _nvidia_smi() -> list[dict]:
    exe = shutil.which("nvidia-smi")
    if not exe and sys.platform == "win32":
        cand = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "nvidia-smi.exe"
        exe = str(cand) if cand.exists() else None
    if not exe:
        return []
    out = _run([exe, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"])
    gpus = []
    for line in out.strip().splitlines():
        try:
            name, mib = [x.strip() for x in line.rsplit(",", 1)]
            gpus.append({"name": name, "vram_gb": round(int(mib) / 1024, 1), "vendor": "nvidia"})
        except ValueError:
            continue
    return gpus


def _windows_gpus() -> list[dict]:
    """Read VRAM from the registry; WMI's AdapterRAM is capped at 4 GB and lies."""
    gpus = []
    try:
        import winreg
        base = r"SYSTEM\ControlSet001\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base)
        for i in range(64):
            try:
                sub = winreg.EnumKey(root, i)
            except OSError:
                break
            if not sub.isdigit():
                continue
            try:
                k = winreg.OpenKey(root, sub)
                name = winreg.QueryValueEx(k, "DriverDesc")[0]
            except OSError:
                continue
            vram = 0
            for val in ("HardwareInformation.qwMemorySize", "HardwareInformation.MemorySize"):
                try:
                    raw = winreg.QueryValueEx(k, val)[0]
                    vram = int.from_bytes(raw, "little") if isinstance(raw, bytes) else int(raw)
                    if vram:
                        break
                except OSError:
                    continue
            if "microsoft basic" in name.lower() or "virtual" in name.lower():
                continue
            gpus.append({"name": name, "vram_gb": round(vram / GB, 1), "vendor": _vendor(name)})
    except Exception:
        pass
    return gpus


def _linux_gpus() -> list[dict]:
    gpus = []
    for card in sorted(Path("/sys/class/drm").glob("card[0-9]*")):
        dev = card / "device"
        total = dev / "mem_info_vram_total"  # AMD
        if not total.exists():
            continue
        try:
            vram = int(total.read_text().strip())
        except (OSError, ValueError):
            continue
        name = "AMD graphics card"
        out = _run(["lspci", "-s", dev.resolve().name, "-mm"]) if shutil.which("lspci") else ""
        m = re.findall(r'"([^"]*)"', out)
        if len(m) >= 3:
            name = f"{m[1].replace('Advanced Micro Devices, Inc. [AMD/ATI]', 'AMD')} {m[2]}".strip()
        gpus.append({"name": name, "vram_gb": round(vram / GB, 1), "vendor": "amd"})
    return gpus


def _mac_gpu() -> list[dict]:
    out = _run(["system_profiler", "SPDisplaysDataType"], timeout=15)
    names = re.findall(r"Chipset Model:\s*(.+)", out)
    return [{"name": n.strip(), "vram_gb": 0, "vendor": _vendor(n)} for n in names]


def _classify(gpus: list[dict]) -> list[dict]:
    """Integrated graphics share normal memory and don't help much -> mark them."""
    for g in gpus:
        n = g["name"].lower()
        integrated = (
            g["vram_gb"] < 2.5
            or (g["vendor"] == "intel" and "arc" not in n)
            or ("radeon" in n and re.search(r"\b(vega|graphics)\b", n) and "rx" not in n and g["vram_gb"] < 4)
        )
        g["kind"] = "integrated" if integrated else "dedicated"
    return gpus


# ---------------------------------------------------------------- disk

def ollama_models_dir() -> Path:
    env = os.environ.get("OLLAMA_MODELS")
    if env:
        return Path(env)
    if sys.platform.startswith("linux") and Path("/usr/share/ollama").exists():  # official script's service
        return Path("/usr/share/ollama/.ollama/models")
    if sys.platform.startswith("linux") and Path("/var/lib/ollama").exists():  # distribution packages (Arch, Fedora)
        return Path("/var/lib/ollama")
    return Path.home() / ".ollama" / "models"


def free_disk_gb(path: Path | None = None) -> float:
    p = path or ollama_models_dir()
    while not p.exists() and p != p.parent:
        p = p.parent
    try:
        return round(shutil.disk_usage(p).free / GB, 1)
    except OSError:
        return 0.0


# ---------------------------------------------------------------- summary

def detect() -> dict:
    os_name = {"win32": "windows", "darwin": "mac"}.get(sys.platform, "linux")
    arch = platform.machine().lower()
    apple_silicon = os_name == "mac" and arch in ("arm64", "aarch64")

    gpus: list[dict] = []
    if os_name == "windows":
        nv = {g["name"]: g for g in _nvidia_smi()}
        for g in _windows_gpus():
            gpus.append(nv.pop(g["name"], g))
        gpus.extend(nv.values())
    elif os_name == "linux":
        gpus = _nvidia_smi() + _linux_gpus()
    elif not apple_silicon:
        gpus = _mac_gpu()
    gpus = _classify(gpus)

    ram_gb = round(_ram_bytes() / GB, 1)
    best = max((g for g in gpus if g["kind"] == "dedicated"), key=lambda g: g["vram_gb"], default=None)

    if apple_silicon:
        accel = "apple"
    elif best and best["vendor"] in ("nvidia", "amd"):
        accel = "gpu"
    elif best:
        accel = "gpu-maybe"   # e.g. Intel Arc: may or may not be used by Ollama
    else:
        accel = "cpu"

    return {
        "os": os_name,
        "os_pretty": f"{platform.system()} {platform.release()}",
        "arch": arch,
        "cpu": _cpu_name(),
        "cores": os.cpu_count() or 0,
        "ram_gb": ram_gb,
        "gpus": gpus,
        "best_gpu": best,
        "vram_gb": best["vram_gb"] if best else 0,
        "apple_silicon": apple_silicon,
        "accel": accel,
        "disk_free_gb": free_disk_gb(),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(detect(), indent=2))


# ---------------------------------------------------------------- live load (the meter in the top bar)
# Read every couple of seconds while the window is open, so: cheap, no extra library, never raises.

_CPU_PREV: dict = {}


def _cpu_times() -> tuple[int, int] | None:
    """(busy, total) since boot, in the system's own ticks."""
    try:
        if sys.platform == "win32":
            import ctypes
            idle, kern, user = (ctypes.c_ulonglong() for _ in range(3))
            if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kern), ctypes.byref(user)):
                return None
            total = kern.value + user.value  # kernel time includes idle time
            return total - idle.value, total
        if sys.platform.startswith("linux"):
            with open("/proc/stat") as f:
                v = [int(x) for x in f.readline().split()[1:]]
            idle = v[3] + (v[4] if len(v) > 4 else 0)  # idle + iowait
            total = sum(v[:8])  # without guest time, which is already in user
            return total - idle, total
    except Exception:
        pass
    return None


def _cpu_percent() -> float | None:
    now = _cpu_times()
    if now is None:
        if sys.platform == "darwin":  # no cheap tick counter without a library: load average per core
            try:
                return round(min(100.0, os.getloadavg()[0] / (os.cpu_count() or 1) * 100), 0)
            except OSError:
                return None
        return None
    prev, _CPU_PREV["t"] = _CPU_PREV.get("t"), now
    if not prev or now[1] <= prev[1]:
        return None  # first reading: the page asks again in a moment
    return round(100.0 * (now[0] - prev[0]) / (now[1] - prev[1]), 0)


def free_ram_gb() -> float:
    """Memory other programs leave free (0 if the system does not say)."""
    ram = _ram_used()
    return max(0.0, ram[1] - ram[0]) if ram else 0.0


def _ram_used() -> tuple[float, float] | None:
    """(used GB, total GB) – 'used' as the system counts it, i.e. without caches it gives back on demand."""
    try:
        if sys.platform.startswith("linux"):
            info = {}
            with open("/proc/meminfo") as f:
                for line in f:
                    k, _, rest = line.partition(":")
                    info[k] = int(rest.split()[0]) * 1024
            total, avail = info["MemTotal"], info.get("MemAvailable", info.get("MemFree", 0))
            return round((total - avail) / GB, 1), round(total / GB, 1)
        if sys.platform == "win32":
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong)] + \
                           [(n, ctypes.c_ulonglong) for n in ("a", "b", "c", "d", "e")]
            st = MS()
            st.dwLength = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st))
            return round((st.ullTotalPhys - st.ullAvailPhys) / GB, 1), round(st.ullTotalPhys / GB, 1)
        if sys.platform == "darwin":
            total = _ram_bytes()
            out = _run(["vm_stat"], timeout=3)
            page = int((re.search(r"page size of (\d+)", out) or [0, 4096])[1])
            pages = {k: int(v) for k, v in re.findall(r"Pages (active|wired down|occupied by compressor):\s+(\d+)", out)}
            if total and pages:
                return round(sum(pages.values()) * page / GB, 1), round(total / GB, 1)
    except Exception:
        pass
    return None


_GPU_CACHE: dict = {"at": 0.0, "val": None}


def _gpu_load() -> dict | None:
    """Busy % and memory of the first dedicated card (NVIDIA via nvidia-smi, AMD via sysfs); None when there is none."""
    import time
    if time.monotonic() - _GPU_CACHE["at"] < 4:  # nvidia-smi takes a moment – not on every tick
        return _GPU_CACHE["val"]
    val = None
    try:
        if shutil.which("nvidia-smi"):
            out = _run(["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total",
                        "--format=csv,noheader,nounits"], timeout=3).strip().splitlines()
            if out:
                name, util, used, total = [x.strip() for x in out[0].split(",")]
                val = {"name": name, "percent": float(util), "mem_used_gb": round(float(used) / 1024, 1),
                       "mem_total_gb": round(float(total) / 1024, 1)}
        elif sys.platform.startswith("linux"):
            for card in sorted(Path("/sys/class/drm").glob("card[0-9]")):
                dev = card / "device"
                if not (dev / "mem_info_vram_total").exists() or not (dev / "gpu_busy_percent").exists():
                    continue
                total = int((dev / "mem_info_vram_total").read_text())
                if total < 2.5 * GB:  # integrated: shares normal memory, the RAM bar already shows it
                    continue
                val = {"name": "AMD", "percent": float((dev / "gpu_busy_percent").read_text()),
                       "mem_used_gb": round(int((dev / "mem_info_vram_used").read_text()) / GB, 1),
                       "mem_total_gb": round(total / GB, 1)}
                break
    except Exception:
        val = None
    _GPU_CACHE.update(at=time.monotonic(), val=val)
    return val


def live_load(ai_models: list[dict] | None = None) -> dict:
    """What the top-bar meter shows. `ai_models` = Ollama's /api/ps (what the AI holds in memory right now)."""
    ram = _ram_used()
    ai = [{"name": m.get("name", ""), "gb": round(m.get("size", 0) / GB, 1),
           "gpu_gb": round(m.get("size_vram", 0) / GB, 1)} for m in (ai_models or [])]
    return {
        "cpu": _cpu_percent(),
        "cores": os.cpu_count() or 0,
        "ram_used_gb": ram[0] if ram else None,
        "ram_total_gb": ram[1] if ram else None,
        "gpu": _gpu_load(),
        "ai": ai,
    }
