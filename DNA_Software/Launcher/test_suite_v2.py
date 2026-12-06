"""Synthetic checks for the optional Suite 2.0 preview host path."""

from pathlib import Path
import tempfile
import unittest
from unittest import mock

import command_bus
import public_package
import suite_api
import suite_v2


class SuiteV2Tests(unittest.TestCase):
    def test_safe_asset_rejects_traversal(self):
        self.assertIsNone(suite_v2._safe_asset("../Cargo.toml"))
        self.assertIsNone(suite_v2._safe_asset("/etc/passwd"))
        self.assertIsNone(suite_v2._safe_asset(""))

    def test_available_requires_built_bundle(self):
        with tempfile.TemporaryDirectory() as folder:
            dist = Path(folder)
            with mock.patch.object(suite_v2, "DIST", dist):
                self.assertFalse(suite_v2.available())
                assets = dist / "assets"
                assets.mkdir(parents=True)
                (assets / "main.js").write_text("export {};\n", encoding="utf-8")
                self.assertTrue(suite_v2.available())

    def test_bootstrap_keeps_token_placeholder(self):
        self.assertIn("__TOKEN__", suite_v2.BOOTSTRAP)
        self.assertIn("/v2/assets/main.js", suite_v2.BOOTSTRAP)
        self.assertIn('meta name="dna-suite-token"', suite_v2.BOOTSTRAP)
        self.assertIn("__CSP__", suite_v2.BOOTSTRAP)
        self.assertIn("connect-src 'self'", suite_v2.PREVIEW_CSP)
        self.assertIn("object-src 'none'", suite_v2.PREVIEW_CSP)
        self.assertIn("form-action 'none'", suite_v2.PREVIEW_CSP)

    def test_package_uses_only_built_preview_assets(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            assets = root / "apps/web/dist/assets"
            assets.mkdir(parents=True)
            with mock.patch.object(public_package, "ROOT", root):
                (assets / "main.js").touch()
                self.assertEqual(list(public_package.preview_entries()), [])
                for name in ("main.css", "dist-js.js", "main.js.map", "private.js"):
                    (assets / name).touch()
                paths = [target for _, target in public_package.preview_entries()]
                self.assertEqual(
                    paths,
                    [
                        f"apps/web/dist/assets/{name}"
                        for name in (
                            "main.js",
                            "main.css",
                            "dist-js.js",
                        )
                    ],
                )

    def test_preview_reads_only_bounded_relative_job_text(self):
        with tempfile.TemporaryDirectory() as folder:
            job = Path(folder)
            results = job / "Results"
            results.mkdir()
            (results / "summary.txt").write_bytes(b"A" * 131073)
            (job / "outside.txt").write_text("not a result", encoding="utf-8")
            args = {"person": "alex", "job": "job_demo", "file": "summary.txt"}
            with mock.patch.object(suite_api, "job_path", return_value=job) as lookup:
                output = command_bus.invoke("result-text", args)
                lookup.assert_called_once_with("alex", "job_demo")
                self.assertTrue(output["truncated"])
                self.assertEqual(len(output["text"]), 131072)
                with self.assertRaises(command_bus.CommandError):
                    command_bus.invoke("result-text", args | {"file": "../outside.txt"})

    def test_preview_rejects_linked_results_directory(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            job = root / "job"
            job.mkdir()
            target = root / "outside"
            target.mkdir()
            (target / "summary.txt").write_text("not a result", encoding="utf-8")
            try:
                (job / "Results").symlink_to(target, target_is_directory=True)
            except OSError as error:
                self.skipTest(f"Directory symlinks unavailable: {error}")
            args = {"person": "alex", "job": "job_demo", "file": "summary.txt"}
            with mock.patch.object(suite_api, "job_path", return_value=job):
                with self.assertRaises(command_bus.CommandError):
                    command_bus.invoke("result-text", args)


if __name__ == "__main__":
    unittest.main()
