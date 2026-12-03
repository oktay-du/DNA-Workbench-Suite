"""Ensure the update audit includes the whole declared suite and all release channels."""

import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "upstream_inventory", ROOT / "scripts/Check-Upstream.py"
)
upstream = importlib.util.module_from_spec(spec)
spec.loader.exec_module(upstream)


class UpstreamInventoryTests(unittest.TestCase):
    def test_inventory_does_not_import_app_or_omit_tools_and_recipes(self):
        data = upstream.inventory(ROOT)
        declared = upstream.literal_assignment(
            ROOT / "DNA_Software/Launcher/on_demand.py", "TOOLS"
        )
        self.assertEqual({row["id"] for row in data["tools"]}, set(declared))
        recipes = {
            p.relative_to(ROOT).as_posix()
            for p in (ROOT / "DNA_Software/Start").glob("*Dockerfile")
        }
        self.assertEqual({row["recipe"] for row in data["containers"]}, recipes)
        for key in [
            "github:ggml-org/llama.cpp",
            "github:libracoder/kiri",
            "github:valkey-io/valkey",
            "npm:@genome-spy/core",
            "nuget:Microsoft.Web.WebView2",
            "pypi:cryptography",
            "pypi:keras",
            "maven:io.netty:netty-handler",
        ]:
            self.assertIn(key, data["components"])
        self.assertNotIn("pypi:yhaplo", data["components"])
        self.assertTrue(data["service_images"])
        for row in data["components"].values():
            self.assertTrue(row["locations"])
            self.assertFalse(
                any(
                    "UserData" in path or "Projects" in path
                    for path in row["locations"]
                )
            )

    def test_preview_and_development_versions_are_retained_without_downgrade(self):
        versions = ["1.9", "2.0b1", "1.10", "3.0.dev1", "not-a-version"]
        self.assertEqual(
            upstream.channel_versions(versions),
            {"stable": "1.10", "preview": "3.0.dev1"},
        )

    def test_registry_requests_and_redirects_reject_unreviewed_hosts(self):
        for url in [
            "http://pypi.org/pypi/x/json",
            "https://evil.invalid/x",
            "https://pypi.org@evil.invalid/x",
            "https://pypi.org:8443/x",
        ]:
            with self.subTest(url=url), self.assertRaises(ValueError):
                upstream.validate_registry(url)
        with patch.object(upstream.urllib.request, "Request") as request:
            with self.assertRaises(ValueError):
                upstream.read_metadata("http://pypi.org/x")
            request.assert_not_called()


if __name__ == "__main__":
    unittest.main()
