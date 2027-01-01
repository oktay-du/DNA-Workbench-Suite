"""VEP image pull and optional start. The GRCh38 cache is not downloaded here."""

from pathlib import PurePosixPath as ContainerPath
import json
import os
import platform
import subprocess
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

import on_demand
import system_tools


class VepCacheInstallTests(unittest.TestCase):
    def test_partial_cache_is_preserved_and_complete_cache_is_reused(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            assembly = root / "References/VEP/homo_sapiens/116_GRCh38"
            assembly.mkdir(parents=True)
            info = assembly / "info.txt"
            info.write_text("fixture")
            with (
                patch.object(on_demand, "ROOT", root),
                patch.object(on_demand, "fetch") as fetch,
            ):
                with self.assertRaisesRegex(ValueError, "incomplete VEP"):
                    on_demand.install_vep_cache()
                self.assertEqual(info.read_text(), "fixture")
                (assembly / "1").mkdir()
                (assembly / "1" / "cache.gz").write_bytes(b"fixture")
                self.assertEqual(
                    on_demand.install_vep_cache()["status"], "GRCh38 cache ready"
                )
                fetch.assert_not_called()

    def test_cache_extraction_rejects_insufficient_space_before_publication(self):
        import shutil, tarfile

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            sample = root / "sample"
            sample.mkdir()
            info = sample / "info.txt"
            entry = sample / "one.gz"
            info.write_bytes(b"a" * 10)
            entry.write_bytes(b"test")
            archive = root / "cache.tar.gz"
            with tarfile.open(archive, "w:gz") as packed:
                packed.add(info, arcname="homo_sapiens/116_GRCh38/info.txt")
                packed.add(entry, arcname="homo_sapiens/116_GRCh38/1/cache.gz")
            with (
                patch.object(on_demand, "ROOT", root),
                patch.object(on_demand, "fetch", return_value=archive),
            ):
                space = shutil.disk_usage(root)._replace(free=1)
                with patch.object(on_demand.shutil, "disk_usage", return_value=space):
                    with self.assertRaisesRegex(OSError, "needs 9 more free bytes"):
                        on_demand.install_vep_cache()
                self.assertIsNone(system_tools.kiri_vep_cache(root))
                ready = on_demand.install_vep_cache()
                self.assertEqual(Path(ready["path"]), system_tools.kiri_vep_cache(root))


def vep_help_command(prefix, route, output):
    """Start vep --help with the same isolation as a Kiri annotation job."""
    command = [
        *prefix,
        "run",
        "--rm",
        "--pull=never",
        "--platform=" + route.platform,
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--tmpfs",
        str(ContainerPath("/") / "tmp") + ":rw,nosuid,nodev,mode=1777",
        "--mount",
        f"type=bind,source={output},target=/output",
        "--workdir",
        "/output",
        "--entrypoint",
        "/bin/sh",
    ]
    if os.name != "nt":
        command.extend(["--user", f"{os.getuid()}:{os.getgid()}"])
    command.extend([route.image, "-c", "HOME=/output vep --help"])
    return command


class VepImageTests(unittest.TestCase):
    def test_prepare_builds_the_security_updated_image_without_the_cache(self):
        calls = []

        def run(command, **_kwargs):
            calls.append(list(command))
            return subprocess.CompletedProcess(command, 0)

        with (
            patch.object(on_demand, "kiri_sequence_tool", side_effect=[None, object()]),
            patch.object(on_demand.subprocess, "run", side_effect=run),
            patch.object(on_demand, "fetch") as fetch,
        ):
            on_demand.prepare_vep_image(
                ["docker", "--host", "unix:///run/kiri/docker.sock"], {}
            )
        fetch.assert_not_called()
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], "docker")
        self.assertIn("build", calls[0])
        self.assertIn(system_tools.KIRI_VEP_IMAGE, calls[0])
        self.assertIn("--load", calls[0])

    def test_prepare_skips_the_pull_when_the_image_is_present(self):
        with (
            patch.object(on_demand, "kiri_sequence_tool", return_value=object()),
            patch.object(on_demand.subprocess, "run") as run,
        ):
            on_demand.prepare_vep_image(["docker"], {})
        run.assert_not_called()

    def test_missing_image_after_the_pull_is_an_error(self):
        with (
            patch.object(on_demand, "kiri_sequence_tool", return_value=None),
            patch.object(
                on_demand.subprocess,
                "run",
                return_value=subprocess.CompletedProcess(["docker"], 0),
            ),
        ):
            with self.assertRaisesRegex(RuntimeError, "unavailable"):
                on_demand.prepare_vep_image(["docker"], {})

    def test_install_prepares_the_image_before_the_cache(self):
        with (
            patch.object(on_demand, "kiri_docker", return_value=(["docker"], {})),
            patch.object(on_demand, "prepare_vep_image") as image,
            patch.object(
                on_demand, "install_vep_cache", return_value={"tool": "vep-cache"}
            ) as cache,
        ):
            result = on_demand.install("vep")
        image.assert_called_once_with(["docker"], {})
        cache.assert_called_once_with()
        self.assertEqual(result["tool"], "vep-cache")

    def test_help_command_uses_the_isolated_engine(self):
        route = system_tools.KiriRoute(
            ["docker"], {}, "linux/arm64", "sha256:" + "a" * 64
        )
        command = vep_help_command(route.prefix, route, "/output")
        self.assertIn("--pull=never", command)
        self.assertIn("--platform=linux/arm64", command)
        self.assertIn("--network=none", command)
        self.assertIn("--read-only", command)
        self.assertIn("sha256:" + "a" * 64, command)
        self.assertIn("HOME=/output vep --help", command)
        self.assertNotIn("vep-cache", " ".join(command))


class VepSmokeTests(unittest.TestCase):
    def test_requested_smoke_fails_without_the_engine(self):
        with (
            patch.dict(os.environ, {"DNA_VEP_SMOKE": "1"}),
            patch.object(on_demand, "kiri_docker", return_value=None),
        ):
            with self.assertRaisesRegex(AssertionError, "Docker socket"):
                self.test_pinned_image_starts()

    def test_pinned_image_starts(self):
        if os.environ.get("DNA_VEP_SMOKE") != "1":
            self.skipTest("Set DNA_VEP_SMOKE=1 to pull and start the pinned VEP image.")
        local = on_demand.kiri_docker()
        if local is None:
            self.fail("DNA_VEP_SMOKE=1 requires the local Kiri or Docker socket.")
        prefix, env = local
        on_demand.prepare_vep_image(prefix, env)
        route = system_tools.kiri_sequence_tool("vep")
        self.assertIsNotNone(route)
        machine = platform.machine().lower()
        expected = "linux/arm64" if machine in {"arm64", "aarch64"} else "linux/amd64"
        self.assertEqual(route.platform, expected)
        image_id = route.image
        self.assertRegex(image_id, r"^sha256:[a-f0-9]{64}$")
        with tempfile.TemporaryDirectory() as output:
            completed = subprocess.run(
                vep_help_command(prefix, route, output),
                env=env,
                check=False,
                capture_output=True,
                text=True,
            )
        detail = completed.stdout + completed.stderr
        self.assertRegex(detail, r"ensembl-vep\s+:\s+116\.")
        print(
            "VEP_SMOKE "
            + json.dumps(
                {
                    "machine": machine,
                    "platform": route.platform,
                    "image": image_id,
                    "help_status": completed.returncode,
                }
            ),
            flush=True,
        )


if __name__ == "__main__":
    unittest.main()
