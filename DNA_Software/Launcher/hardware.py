"""Host resources for local tools. Detection never starts WSL or installs drivers."""

from functools import lru_cache
import os
from pathlib import Path
import platform
import subprocess
import threading


def windows_arm64():
    if os.name != "nt":
        return False
    machine = os.environ.get("PROCESSOR_ARCHITEW6432") or platform.machine()
    return machine.lower() in {"arm64", "aarch64"}


def _windows_cpu_affinity():
    import ctypes

    kernel = ctypes.WinDLL("kernel32")
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    get_affinity = kernel.GetProcessAffinityMask
    mask_type = ctypes.c_size_t
    get_affinity.argtypes = (
        ctypes.c_void_p,
        ctypes.POINTER(mask_type),
        ctypes.POINTER(mask_type),
    )
    process_mask, system_mask = mask_type(), mask_type()
    if get_affinity(
        kernel.GetCurrentProcess(),
        ctypes.byref(process_mask),
        ctypes.byref(system_mask),
    ):
        return process_mask.value.bit_count() or None
    return None


def _linux_cpu_quota(root=Path("/sys/fs/cgroup"), membership=Path("/proc/self/cgroup")):
    location = root
    try:
        group = next(
            (
                line[3:]
                for line in membership.read_text().splitlines()
                if line.startswith("0::")
            ),
            "",
        )
        components = Path(group).parts
        if group.startswith("/") and ".." not in components:
            location = root.joinpath(*components[1:])
    except OSError:
        pass
    quotas = []
    for directory in (location, *location.parents):
        if not directory.is_relative_to(root):
            break
        try:
            quota, period = (directory / "cpu.max").read_text().split()
            if quota != "max" and int(quota) > 0 and int(period) > 0:
                quotas.append(max(1, int(quota) // int(period)))
        except (OSError, ValueError):
            continue
    return min(quotas, default=None)


def cpu_threads(limit=8):
    process_count = getattr(os, "process_cpu_count", None)
    count = (process_count or os.cpu_count)() or 1
    if hasattr(os, "sched_getaffinity"):
        try:
            count = min(count, len(os.sched_getaffinity(0)))
        except OSError:
            pass
    elif os.name == "nt" and process_count is None and count <= 64:
        count = min(count, _windows_cpu_affinity() or count)
    budget = max(1, min(limit, count - 1))
    if platform.system() == "Linux":
        quota = _linux_cpu_quota()
        if quota is not None:
            budget = min(budget, quota)
    return budget


def gpu_vendors():
    try:
        return _detect_gpu_vendors()
    except (OSError, subprocess.SubprocessError, ValueError):
        # A temporarily unresponsive device provider can be queried again.
        return frozenset()


@lru_cache(maxsize=1)
def _detect_gpu_vendors():
    system = platform.system()
    if system == "Windows":
        from system_tools import windows_executable

        result = subprocess.run(
            [
                windows_executable("powershell.exe"),
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "Get-CimInstance -ErrorAction Stop Win32_VideoController | ForEach-Object { $_.PNPDeviceID; $_.Name }",
            ],
            capture_output=True,
            check=True,
            timeout=6,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        ids = result.stdout.upper()
        vendors = {
            vendor
            for pci, vendor in {
                b"VEN_10DE": "nvidia",
                b"VEN_1002": "amd",
                b"VEN_8086": "intel",
            }.items()
            if pci in ids
        }
        if b"VEN_17CB" in ids or b"ADRENO" in ids:
            vendors.add("qualcomm")
        return frozenset(vendors)
    if system == "Linux":
        vendors = set()
        for path in Path("/sys/class/drm").glob("card[0-9]*/device/vendor"):
            try:
                vendors.add(
                    {"0x10de": "nvidia", "0x1002": "amd", "0x8086": "intel"}.get(
                        path.read_text().strip()
                    )
                )
            except OSError:
                continue
        if Path("/dev/dxg").exists() and Path("/usr/lib/wsl/lib/nvidia-smi").exists():
            vendors.add("nvidia")
        if Path("/dev/nvidiactl").exists():
            vendors.add("nvidia")
        return frozenset(vendors - {None})
    return (
        frozenset({"apple"})
        if system == "Darwin" and platform.machine() == "arm64"
        else frozenset()
    )


def detect_in_background():
    threading.Thread(target=gpu_vendors, daemon=True, name="hardware-detection").start()
