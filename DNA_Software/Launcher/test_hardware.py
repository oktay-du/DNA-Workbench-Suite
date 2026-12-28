import hashlib
import io
import os
import re
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from pathlib import Path
from unittest.mock import patch
import zipfile

import hardware
import local_ai
import local_ai_runtime as runtime


class HardwareTests(unittest.TestCase):
    def test_cpu_budget_respects_available_cores(self):
        count = (
            "process_cpu_count"
            if hasattr(hardware.os, "process_cpu_count")
            else "cpu_count"
        )
        with patch.object(hardware.os, count, return_value=2):
            self.assertEqual(hardware.cpu_threads(), 1)
        self.assertLessEqual(hardware.cpu_threads(4), 4)

    def test_cpu_budget_falls_back_when_affinity_is_unavailable(self):
        count = (
            "process_cpu_count"
            if hasattr(hardware.os, "process_cpu_count")
            else "cpu_count"
        )
        with (
            patch.object(hardware.os, count, return_value=6),
            patch.object(hardware, "_linux_cpu_quota", return_value=None),
            patch.object(
                hardware.os, "sched_getaffinity", create=True, side_effect=OSError
            ),
        ):
            self.assertEqual(hardware.cpu_threads(), 5)

    def test_linux_thread_budget_uses_the_strictest_parent_cpu_quota(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "cgroup"
            team = root / "team"
            worker = team / "worker"
            worker.mkdir(parents=True)
            membership = root / "membership"
            membership.write_text("0::/team/worker\n")
            (root / "cpu.max").write_text("max 100000\n")
            (team / "cpu.max").write_text("250000 100000\n")
            (worker / "cpu.max").write_text("400000 100000\n")
            self.assertEqual(hardware._linux_cpu_quota(root, membership), 2)
            (worker / "cpu.max").write_text("60000 100000\n")
            self.assertEqual(hardware._linux_cpu_quota(root, membership), 1)

    def test_linux_cap_preserves_one_thread_even_for_fractional_quota(self):
        with (
            patch.object(hardware.platform, "system", return_value="Linux"),
            patch.object(hardware, "_linux_cpu_quota", return_value=1),
        ):
            self.assertEqual(hardware.cpu_threads(), 1)

    def test_windows_gpu_probe_retries_after_temporary_failure(self):
        import subprocess

        hardware._detect_gpu_vendors.cache_clear()
        self.addCleanup(hardware._detect_gpu_vendors.cache_clear)
        response = subprocess.CompletedProcess(
            [], 0, b"PCI\\VEN_10DE NVIDIA GPU \x00", b""
        )
        with (
            patch.object(hardware.platform, "system", return_value="Windows"),
            patch("system_tools.windows_executable", return_value="powershell.exe"),
            patch.object(
                hardware.subprocess,
                "run",
                side_effect=[
                    subprocess.TimeoutExpired("powershell.exe", 6),
                    response,
                ],
            ) as run,
        ):
            self.assertEqual(hardware.gpu_vendors(), frozenset())
            self.assertEqual(hardware.gpu_vendors(), frozenset({"nvidia"}))
            self.assertEqual(hardware.gpu_vendors(), frozenset({"nvidia"}))
            self.assertEqual(run.call_count, 2)

    def test_all_pinned_runtime_assets_have_hash_and_size(self):
        for builds in runtime.PACKAGES["platforms"].values():
            for assets in builds.values():
                for name, size, digest in assets:
                    self.assertTrue(name.endswith((".zip", ".tar.gz")))
                    self.assertGreater(size, 0)
                    self.assertRegex(digest, re.compile(r"^[0-9a-f]{64}$"))

    def test_gpu_order_and_device_filter(self):
        self.assertEqual(
            runtime.candidates(
                {"nvidia", "amd", "intel"}, {"cuda", "rocm", "sycl", "vulkan"}
            ),
            ["cuda", "rocm", "vulkan", "sycl"],
        )
        text = (
            "init: Vulkan1: initialize\nAvailable devices:\n"
            "  Vulkan0: Microsoft Basic Render Driver (16384 MiB, 16384 MiB free)\n"
            "  Vulkan1: NVIDIA (8192 MiB, 128 MiB free)\n"
            "  Vulkan2: AMD (4096 MiB, 3200 MiB free)\n"
        )
        self.assertEqual(runtime.select_device(text, "vulkan"), "Vulkan2")
        hybrid = text.replace(
            "NVIDIA (8192 MiB, 128 MiB free)", "NVIDIA (8192 MiB, 6000 MiB free)"
        ).replace(
            "AMD (4096 MiB, 3200 MiB free)", "Intel UHD (16384 MiB, 14000 MiB free)"
        )
        self.assertEqual(runtime.select_device(hybrid, "vulkan"), "Vulkan1")
        self.assertEqual(
            runtime.candidates({"intel"}, {"sycl", "vulkan"}), ["sycl", "vulkan"]
        )
        self.assertIsNone(
            runtime.select_device("Available devices:\n  MTL0: Apple", "metal")
        )
        self.assertIsNone(runtime.select_device("  Vulkan0: software device", "vulkan"))

    def test_explicit_free_memory_required(self):
        row = "Available devices:\n  CUDA0: Test GPU (8192 MiB, "
        for value in (
            "unknown",
            "8192 MiB",
            "895 MiB free",
            "896 MB free",
            "-900 MiB free",
            "0.900 MiB free",
        ):
            with self.subTest(value=value):
                self.assertIsNone(runtime.select_device(row + value + ")", "cuda"))
        self.assertEqual(runtime.select_device(row + "896 MiB free)", "cuda"), "CUDA0")

    def test_managed_gpu_uses_no_direct_backend(self):
        for env in (
            {"DNA_V1_MODEL_PORT": "8091"},
            {"APP_CONTROL_GPU_POLICY": "managed"},
        ):
            with (
                patch.dict(os.environ, env),
                patch.object(runtime.subprocess, "Popen") as start,
            ):
                self.assertEqual(runtime.candidates({"nvidia"}, {"cuda", "vulkan"}), [])
                self.assertIsNone(runtime.device(Path("probe"), "cuda"))
                start.assert_not_called()

    def test_windows_arm64_can_choose_adreno_opencl(self):
        packages = runtime.PACKAGES["platforms"]["Windows-arm64"]
        self.assertEqual(
            runtime.candidates({"qualcomm"}, packages), ["opencl", "vulkan"]
        )
        text = "Available devices:\n  GPUOpenCL: Qualcomm Adreno GPU (2048 MiB, 1700 MiB free)"
        self.assertEqual(runtime.select_device(text, "opencl"), "GPUOpenCL")

    def test_runtime_download_is_verified_before_publish(self):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            archive.writestr("llama-server.exe", b"binary")
        payload = stream.getvalue()
        digest = hashlib.sha256(payload).hexdigest()
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(runtime.platform, "system", return_value="Windows"),
            patch.object(
                runtime.network_io,
                "open_https",
                side_effect=lambda *a, **k: io.BytesIO(payload),
            ),
        ):
            base = Path(folder)
            with patch.object(
                runtime,
                "builds",
                return_value={"cuda": [["x.zip", len(payload), "0" * 64]]},
            ):
                with self.assertRaisesRegex(ValueError, "checksum"):
                    runtime.install(base, "cuda")
                self.assertIsNone(runtime.executable(base, "cuda"))
            with patch.object(
                runtime,
                "builds",
                return_value={"cuda": [["x.zip", len(payload), digest]]},
            ):
                target = runtime.runtime_path(base, "cuda")
                target.mkdir()
                with (
                    patch.object(
                        runtime.shutil,
                        "disk_usage",
                        side_effect=[
                            SimpleNamespace(free=len(payload)),
                            SimpleNamespace(free=0),
                        ],
                    ),
                    self.assertRaisesRegex(OSError, "extracted.*fit"),
                ):
                    runtime.install(base, "cuda")
                self.assertEqual(list(target.iterdir()), [])
                self.assertEqual(runtime.install(base, "cuda").read_bytes(), b"binary")

    def test_unpacked_tar_runtime_respects_disk_budget(self):
        payload = io.BytesIO()
        with tarfile.open(fileobj=payload, mode="w:gz") as archive:
            for name in ("llama-server", "libggml.so"):
                entry = tarfile.TarInfo(name)
                entry.size = 6
                archive.addfile(entry, io.BytesIO(b"binary"))
        packed = payload.getvalue()
        assets = {
            "cpu": [("runtime.tar.gz", len(packed), hashlib.sha256(packed).hexdigest())]
        }
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(runtime.platform, "system", return_value="Linux"),
            patch.object(runtime, "builds", return_value=assets),
            patch.object(
                runtime.network_io, "open_https", return_value=io.BytesIO(packed)
            ),
            patch.object(
                runtime.shutil,
                "disk_usage",
                side_effect=[
                    SimpleNamespace(free=len(packed)),
                    SimpleNamespace(free=11),
                ],
            ),
        ):
            base = Path(folder)
            with self.assertRaisesRegex(OSError, "extracted.*fit"):
                runtime.install(base, "cpu")
            self.assertIsNone(runtime.executable(base, "cpu"))

    def test_same_backend_does_not_download_while_its_install_lock_is_held(self):
        import durable_store

        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            target = runtime.runtime_path(base, "cuda")
            target.parent.mkdir(parents=True)
            with (
                durable_store.exclusive_file(
                    target.with_name(target.name + ".download.lock")
                ),
                patch.object(runtime.network_io, "open_https") as download,
                self.assertRaises(BlockingIOError),
            ):
                runtime.install(base, "cuda")
            download.assert_not_called()

    def test_busy_backend_can_be_retried(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(runtime.hardware, "gpu_vendors", return_value={"nvidia"}),
            patch.object(runtime, "builds", return_value={"cuda": []}),
            patch.object(
                runtime,
                "install",
                side_effect=[BlockingIOError(), Path("llama-server")],
            ),
            patch.object(runtime, "device", return_value="CUDA0"),
        ):
            with self.assertRaises(BlockingIOError):
                runtime.prepare(Path(folder))
            self.assertEqual(runtime.prepare(Path(folder)), "cuda")

    def test_runtime_preparation_reuses_working_vulkan_instead_of_downloading_cuda(
        self,
    ):
        vulkan = Path("cached-vulkan/llama-server")
        with (
            patch.object(runtime.hardware, "gpu_vendors", return_value={"nvidia"}),
            patch.object(runtime, "builds", return_value={"cuda": [], "vulkan": []}),
            patch.object(runtime, "executable", side_effect=[None, vulkan]),
            patch.object(runtime, "device", return_value="Vulkan0") as probe,
            patch.object(runtime, "install") as install,
        ):
            self.assertEqual(runtime.prepare(Path("fixture")), "vulkan")
        probe.assert_called_once_with(vulkan, "vulkan")
        install.assert_not_called()

    def test_runtime_preparation_retries_after_a_download_failure(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(runtime.hardware, "gpu_vendors", return_value={"nvidia"}),
            patch.object(runtime, "builds", return_value={"cuda": []}),
            patch.object(runtime, "executable", return_value=None),
            patch.object(
                runtime,
                "install",
                side_effect=[OSError("temporarily unavailable"), Path("llama-server")],
            ),
            patch.object(runtime, "device", return_value="CUDA0"),
        ):
            self.assertIsNone(runtime.prepare(Path(folder)))
            self.assertEqual(runtime.prepare(Path(folder)), "cuda")

    def test_stop_interrupts_model_startup_and_terminates_candidate(self):
        import threading
        from unittest.mock import Mock

        candidate = Mock(poll=Mock(return_value=None))
        probing = threading.Event()
        errors = []

        def health(*args, **kwargs):
            probing.set()
            raise OSError("Starting")

        def launch():
            try:
                local_ai.start()
            except InterruptedError as error:
                errors.append(error)

        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(local_ai, "STATE", Path(folder)),
            patch.object(local_ai, "SERVER", None),
            patch.object(local_ai, "PORT", None),
            patch.object(local_ai, "KEY", None),
            patch.object(local_ai, "ready", return_value=True),
            patch.object(local_ai, "verify_model"),
            patch.object(local_ai, "prepare_runtime"),
            patch.object(hardware, "gpu_vendors", return_value=frozenset()),
            patch.object(
                runtime, "executable", return_value=Path(folder) / "llama-server"
            ),
            patch.object(local_ai.subprocess, "Popen", return_value=candidate),
            patch.object(local_ai.network_io, "open_loopback", side_effect=health),
        ):
            thread = threading.Thread(target=launch, daemon=True)
            thread.start()
            try:
                self.assertTrue(probing.wait(2))
            finally:
                local_ai.stop()
                thread.join(timeout=2)
            self.assertFalse(thread.is_alive())
            self.assertEqual(len(errors), 1)
            self.assertIsNone(local_ai.SERVER)
            candidate.terminate.assert_called_once()

    def test_device_probe_is_terminated_after_cancellation(self):
        import subprocess
        import threading
        from unittest.mock import MagicMock

        cancel = threading.Event()
        process = MagicMock()
        process.__enter__.return_value = process
        process.poll.return_value = None

        def read(*, timeout):
            cancel.set()
            raise subprocess.TimeoutExpired("fixture", timeout)

        process.communicate.side_effect = read
        with patch.object(runtime.subprocess, "Popen", return_value=process):
            self.assertIsNone(
                runtime.device(Path("llama-server"), "cuda", cancelled=cancel.is_set)
            )
        process.kill.assert_called_once()

    def test_failed_accelerator_server_falls_back_to_cpu(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(local_ai, "STATE", Path(folder)),
            patch.object(local_ai, "SERVER", None),
            patch.object(local_ai, "PORT", None),
            patch.object(local_ai, "KEY", None),
            patch.object(local_ai, "ready", return_value=True),
            patch.object(local_ai, "verify_model"),
            patch.object(local_ai, "prepare_runtime"),
            patch.object(hardware, "gpu_vendors", return_value={"nvidia"}),
            patch.object(runtime, "builds", return_value={"cuda": []}),
            patch.object(
                runtime, "executable", side_effect=lambda base, backend: Path(backend)
            ),
            patch.object(runtime, "device", return_value="CUDA0"),
            patch.object(
                local_ai,
                "start_server",
                side_effect=[ValueError("driver error"), "cpu server"],
            ) as start,
        ):
            local_ai.start()
            self.assertEqual(local_ai.SERVER, "cpu server")
            self.assertEqual(
                [entry.args for entry in start.call_args_list],
                [(Path("cuda"), "CUDA0"), (Path("cpu"), None)],
            )


if __name__ == "__main__":
    unittest.main()
