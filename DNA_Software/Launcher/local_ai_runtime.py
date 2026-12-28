"""Select, install and probe pinned upstream llama.cpp builds."""

import hashlib
import json
import logging
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tarfile
import time
from tempfile import TemporaryDirectory
import zipfile

from app_control_v1 import managed_gpu
import hardware
import network_io


PACKAGES = json.loads(
    Path(__file__).with_name("ai-runtimes.json").read_text(encoding="utf-8")
)
RELEASE = (
    "https://github.com/ggml-org/llama.cpp/releases/download/"
    + PACKAGES["release"]
    + "/"
)
LOG = logging.getLogger(__name__)
PREFERENCE = {
    "nvidia": "cuda",
    "amd": "rocm",
    "intel": "sycl",
    "apple": "metal",
    "qualcomm": "opencl",
}
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def platform_key():
    machine = platform.machine().lower()
    arch = {"amd64": "x64", "x86_64": "x64", "aarch64": "arm64"}.get(machine, machine)
    return platform.system() + "-" + arch


def builds():
    return PACKAGES["platforms"].get(platform_key(), {})


def runtime_path(base, backend):
    if platform_key() == "Darwin-arm64" and backend == "metal":
        # The official Metal archive also supports CPU execution.
        backend = "cpu"
    return base / "runtimes" / PACKAGES["release"] / platform_key() / backend


def candidates(vendors, available):
    if managed_gpu("DNA"):
        return []
    preferred = [
        backend
        for vendor, backend in PREFERENCE.items()
        if vendor in vendors and backend in available
    ]
    if vendors and "vulkan" in available:
        index = (
            preferred.index("sycl")
            if vendors & {"nvidia", "amd"} and "sycl" in preferred
            else len(preferred)
        )
        preferred.insert(index, "vulkan")
    return preferred


def executable(base, backend):
    if (
        backend == "cpu"
        and platform.system() == "Windows"
        and builds().get("cpu") is None
    ):
        path = base / "runtime" / "llama-server.exe"
        return path if path.is_file() else None
    folder = runtime_path(base, backend)
    name = "llama-server.exe" if platform.system() == "Windows" else "llama-server"
    return next((path for path in sorted(folder.rglob(name)) if path.is_file()), None)


def install(base, backend):
    import durable_store
    import security_paths

    existing = executable(base, backend)
    if existing is not None:
        return existing
    target = runtime_path(base, backend)
    target.parent.mkdir(parents=True, exist_ok=True)
    lock = security_paths.contained(target.parent, target.name + ".download.lock")
    with durable_store.exclusive_file(lock):
        existing = executable(base, backend)
        return (
            existing
            if existing is not None
            else _install_runtime(base, backend, target)
        )


def _install_runtime(base, backend, target):
    assets = builds()[backend]
    with TemporaryDirectory(prefix=backend + "-", dir=target.parent) as temp:
        stage = Path(temp)
        output = stage / "runtime"
        output.mkdir()
        for name, size, digest in assets:
            if shutil.disk_usage(stage).free < size:
                raise OSError(
                    "The local inference runtime does not fit in the download folder."
                )
            archive = stage / name
            checksum = hashlib.sha256()
            with (
                network_io.open_https(RELEASE + name, timeout=120) as response,
                archive.open("wb") as dest,
            ):
                remaining = size
                while chunk := response.read(min(1024 * 1024, remaining + 1)):
                    remaining -= len(chunk)
                    if remaining < 0:
                        raise ValueError("Unexpected runtime archive size")
                    checksum.update(chunk)
                    dest.write(chunk)
            if remaining or checksum.hexdigest() != digest:
                raise ValueError("Runtime archive checksum mismatch")
            if name.endswith(".zip"):
                from visual_tools import safe_member

                with zipfile.ZipFile(archive) as package:
                    entries = package.infolist()
                    if (
                        sum(entry.file_size for entry in entries)
                        > shutil.disk_usage(output).free
                    ):
                        raise OSError(
                            "The extracted local inference runtime does not fit on disk."
                        )
                    for entry in entries:
                        path = output / safe_member(entry.filename)
                        if not entry.is_dir():
                            path.parent.mkdir(parents=True, exist_ok=True)
                            with package.open(entry) as source, path.open("wb") as dest:
                                shutil.copyfileobj(source, dest)
            else:
                available = shutil.disk_usage(output).free
                with tarfile.open(archive, "r:gz") as package:
                    package.extractall(
                        output,
                        members=tar_members_that_fit(package, available),
                        filter="data",
                    )
            archive.unlink()
        name = "llama-server.exe" if platform.system() == "Windows" else "llama-server"
        if not any(path.is_file() for path in output.rglob(name)):
            raise ValueError("Local inference server missing from runtime package")
        # A cancelled older installer may have left just an empty destination.
        if target.is_dir() and not (target.is_symlink() or target.is_junction()):
            try:
                target.rmdir()
            except OSError:
                pass
        try:
            output.rename(target)
        except OSError:
            if executable(base, backend) is None:
                raise
    return executable(base, backend)


def tar_members_that_fit(members, available):
    for member in members:
        if member.isfile():
            available -= member.size
            if available < 0:
                raise OSError(
                    "The extracted local inference runtime does not fit on disk."
                )
        yield member


def environment(binary):
    env = os.environ.copy()
    if platform.system() == "Linux":
        library_dirs = [
            str(binary.parent),
            str(binary.parent.parent / "lib"),
            str(binary.parent / "lib"),
        ]
        if Path("/usr/lib/wsl/lib").is_dir():
            library_dirs.append("/usr/lib/wsl/lib")
        if env.get("LD_LIBRARY_PATH"):
            library_dirs.append(env["LD_LIBRARY_PATH"])
        env["LD_LIBRARY_PATH"] = os.pathsep.join(library_dirs)
    return env


def select_device(output, backend):
    # Read only the list printed by --list-devices. Initialization logs can also contain GPU names.
    _, header, devices = output.partition("Available devices:")
    if not header:
        return None
    prefix = {
        "cuda": "CUDA",
        "rocm": "ROCm|HIP",
        "vulkan": "Vulkan",
        "sycl": "SYCL",
        "metal": "MTL|Metal",
        "opencl": "GPUOpenCL|OpenCL",
    }[backend]
    choices = []
    for line in devices.splitlines():
        match = re.match(rf"^\s*((?:{prefix})[0-9]*):\s*(.+)", line, re.IGNORECASE)
        if not match or re.search(
            r"llvmpipe|lavapipe|swiftshader|basic render|software|\bCPU\b",
            match[2],
            re.IGNORECASE,
        ):
            continue
        free = re.search(
            r"(?:^|[(,\s])(\d{1,9})\s*(MiB|MB)\s+free\b", match[2], re.IGNORECASE
        )
        if not free:
            continue
        memory = int(free[1])
        if free[2].lower() == "mb":
            memory = memory * 1_000_000 // (1024**2)
        if memory >= 896:
            # Integrated GPUs can report shared RAM as VRAM. Prefer a discrete Vulkan card.
            discrete = backend == "vulkan" and bool(
                re.search(
                    r"NVIDIA|Radeon\s+(RX|PRO)|Arc\s+[AB]\d", match[2], re.IGNORECASE
                )
            )
            choices.append((discrete, memory, match[1]))
    return max(choices)[2] if choices else None


def device(binary, backend, *, cancelled=None):
    if managed_gpu("DNA"):
        return None
    if cancelled is not None and cancelled():
        return None
    try:
        with subprocess.Popen(
            [str(binary), "--list-devices"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
            errors="replace",
            cwd=binary.parent,
            env=environment(binary),
            creationflags=HIDDEN,
        ) as probe:
            deadline = time.monotonic() + 15
            try:
                while cancelled is None or not cancelled():
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    try:
                        output, _ = probe.communicate(
                            timeout=remaining
                            if cancelled is None
                            else min(remaining, 0.2)
                        )
                        if cancelled is not None and cancelled():
                            return None
                        return (
                            select_device(output, backend)
                            if probe.returncode == 0
                            else None
                        )
                    except subprocess.TimeoutExpired:
                        pass
            finally:
                if probe.poll() is None:
                    probe.kill()
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def prepare(base):
    available = [
        (backend, executable(base, backend))
        for backend in candidates(hardware.gpu_vendors(), builds())
    ]
    for backend, binary in available:
        if binary is not None and device(binary, backend):
            return backend
    for backend, existing in available:
        if existing is not None:
            continue
        try:
            binary = install(base, backend)
            if binary is not None and device(binary, backend):
                return backend
        except BlockingIOError:
            # Do not cache a negative GPU result while another process installs it.
            raise
        except (
            OSError,
            ValueError,
            RuntimeError,
            tarfile.TarError,
            zipfile.BadZipFile,
        ) as error:
            LOG.info(
                "Optional local inference runtime unavailable (%s): %s", backend, error
            )
    return None
