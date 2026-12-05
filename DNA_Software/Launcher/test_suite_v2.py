"""Synthetic checks for the optional Suite 2.0 preview host path."""

from pathlib import Path
import tempfile
import unittest
from unittest import mock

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


if __name__ == "__main__":
    unittest.main()
