"""Synthetic integrity and activation regressions; no vendor download or DNA input."""

import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import runtime_security

START = Path(__file__).resolve().parents[1] / "Start"


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, START / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


builder = load("test_local_runtime_builder", "runtime_patch.py")
compat = load("test_deepvariant_compat", "deepvariant_compat.py")


def archive(entries, prefix=b""):
    stream = io.BytesIO(prefix)
    stream.seek(len(prefix))
    with zipfile.ZipFile(stream, "a", zipfile.ZIP_DEFLATED) as output:
        for name, value in entries.items():
            output.writestr(name, value)
    return stream.getvalue()


class RuntimeRepairTests(unittest.TestCase):
    def fixture(self, root, *, signed=False):
        coordinate = "commons-beanutils:commons-beanutils:1.11.0"
        library = archive(
            {
                "org/apache/commons/beanutils/Test.class": b"fixed",
                "META-INF/LICENSE.txt": b"Synthetic fixture license",
            }
        )
        digest = hashlib.sha256(library).hexdigest()
        cache = root / "store/libraries"
        cache.mkdir(parents=True)
        (cache / (digest + ".jar")).write_bytes(library)
        entries = {
            "app/Main.class": b"application",
            "org/apache/commons/beanutils/Test.class": b"old",
        }
        if signed:
            entries["META-INF/VENDOR.SF"] = b"signed fixture"
        original = root / "original.jar"
        original.write_bytes(archive(entries, b"#!/bin/sh\n"))
        policy = {
            "schema": 1,
            "artifacts": {
                coordinate: {
                    "url": "https://repo.maven.apache.org/maven2/synthetic.jar",
                    "bytes": len(library),
                    "sha256": digest,
                }
            },
            "tools": {
                "pharmcat": {
                    "kind": "fat-jar",
                    "input_sha256": builder.sha256(original),
                    "libraries": [coordinate],
                    "output_name": "repaired.jar",
                }
            },
        }
        path = root / "policy.json"
        path.write_text(json.dumps(policy))
        return path, original, root / "store"

    def test_repairs_copy_preserving_original_prefix_and_notices(self):
        with tempfile.TemporaryDirectory() as temp:
            args = self.fixture(Path(temp))
            original = args[1].read_bytes()
            output = builder.build(args[0], "pharmcat", *args[1:])
            self.assertEqual(args[1].read_bytes(), original)
            self.assertTrue(output.read_bytes().startswith(b"#!/bin/sh\n"))
            with zipfile.ZipFile(output) as package:
                self.assertEqual(
                    package.read("org/apache/commons/beanutils/Test.class"), b"fixed"
                )
                self.assertEqual(package.read("app/Main.class"), b"application")
                self.assertTrue(
                    any("dna-security-notices/" in name for name in package.namelist())
                )
            before = output.stat().st_mtime_ns
            self.assertEqual(builder.build(args[0], "pharmcat", *args[1:]), output)
            self.assertEqual(output.stat().st_mtime_ns, before)
            output.write_bytes(b"tampered output")
            with self.assertRaisesRegex(ValueError, "integrity"):
                builder.build(args[0], "pharmcat", *args[1:])

    def test_rejects_modified_vendor_or_signed_archive(self):
        for signed in (False, True):
            with self.subTest(signed=signed), tempfile.TemporaryDirectory() as temp:
                args = self.fixture(Path(temp), signed=signed)
                if not signed:
                    args[1].write_bytes(args[1].read_bytes() + b"modified")
                with self.assertRaisesRegex(ValueError, "Signed|Original"):
                    builder.build(args[0], "pharmcat", *args[1:])

    def test_rejects_cache_tampering_and_unreviewed_urls(self):
        with tempfile.TemporaryDirectory() as temp:
            args = self.fixture(Path(temp))
            next((args[2] / "libraries").glob("*.jar")).write_bytes(
                b"tampered dependency"
            )
            with self.assertRaisesRegex(ValueError, "checksum"):
                builder.build(args[0], "pharmcat", *args[1:])
        for url in (
            "http://repo.maven.apache.org/x",
            "https://evil.invalid/x",
            "https://repo.maven.apache.org@evil.invalid/x",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                builder.validate_url(url)

    def test_archive_paths_and_crc_are_checked(self):
        for name in ("../escape", "/absolute", "C:/absolute", "a\\escape"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                builder.safe_name(name)
        raw = archive({"app.txt": b"synthetic"})
        with zipfile.ZipFile(io.BytesIO(raw)) as package:
            entry = package.infolist()[0]
            self.assertEqual(builder.vendor_entry(package, entry), b"synthetic")
            entry.CRC ^= 1
            with self.assertRaisesRegex(ValueError, "CRC"):
                builder.vendor_entry(package, entry)

    def test_unrelated_policy_recipe_does_not_duplicate_cached_tool(self):
        policy = {
            "tools": {"a": {"libraries": [], "output_name": "a"}},
            "artifacts": {},
        }
        original = builder.policy_identity(policy, "a", "builder")
        policy["tools"]["b"] = {"libraries": []}
        self.assertEqual(builder.policy_identity(policy, "a", "builder"), original)
        self.assertNotEqual(
            builder.policy_identity(policy, "a", "changed-builder"), original
        )

    def test_nested_distribution_adds_required_module(self):
        with tempfile.TemporaryDirectory() as temp:
            path, original, store = self.fixture(Path(temp))
            config = json.loads(path.read_bytes())
            coordinate = next(iter(config["artifacts"]))
            recipe = config["tools"]["pharmcat"]
            original.write_bytes(
                archive({"lib/old.jar": b"old library", "user.config": b"preserve"})
            )
            recipe.update(
                kind="nested-jars",
                input_sha256=builder.sha256(original),
                replacements={"lib/old.jar": coordinate},
                additional_jars={"lib/needed.jar": coordinate},
            )
            recipe.pop("libraries")
            path.write_text(json.dumps(config))
            output = builder.build(path, "pharmcat", original, store)
            with zipfile.ZipFile(output) as package:
                self.assertEqual(
                    package.read("lib/old.jar"), package.read("lib/needed.jar")
                )
                self.assertEqual(package.read("user.config"), b"preserve")

    def test_automatic_repair_does_not_overwrite_unknown_launcher(self):
        import on_demand

        with (
            patch.object(runtime_security, "active", return_value=False),
            patch.object(
                runtime_security, "wrapper_bytes", return_value=b"custom launcher"
            ),
            patch.object(
                runtime_security, "status", return_value={"schema": 1, "tools": {}}
            ),
            patch.object(runtime_security, "record"),
            patch.object(on_demand, "install") as install,
        ):
            with self.assertRaisesRegex(ValueError, "unrecognized local changes"):
                runtime_security.repair("pharmcat")
            install.assert_not_called()

    def test_shared_command_rejects_shell_text_as_a_tool_name(self):
        import command_bus

        with patch.object(runtime_security, "repair") as repair:
            with self.assertRaises(command_bus.CommandError):
                command_bus.execute("app.repair_runtime", {"tool": "gatk; unexpected"})
            repair.assert_not_called()

    def test_protobuf_backport_is_exact_idempotent_and_rejects_unknown_file(self):
        # Use a synthetic file with the same vulnerable statement; substituting
        # its known hash exercises the exact-match guard without vendor code.
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "json_format.py"
            raw = ("# synthetic\n" + compat.OLD).encode()
            source.write_bytes(raw)
            with patch.object(
                compat, "PROTOBUF_SHA256", hashlib.sha256(raw).hexdigest()
            ):
                digest = compat.patch_protobuf(source)
                self.assertIn(compat.NEW.encode(), source.read_bytes())
                self.assertEqual(compat.patch_protobuf(source), digest)
                source.write_bytes(source.read_bytes() + b"unknown modification")
                with self.assertRaisesRegex(ValueError, "Unrecognized"):
                    compat.patch_protobuf(source)

    def test_startup_with_no_managed_tools_downloads_nothing(self):
        with tempfile.TemporaryDirectory() as temp:
            with (
                patch.object(runtime_security, "ROOT", Path(temp)),
                patch.object(runtime_security, "wrapper_bytes", return_value=None),
                patch.object(runtime_security, "repair") as repair,
                patch.object(runtime_security, "update_installed_images"),
            ):
                runtime_security.startup()
                repair.assert_not_called()


if __name__ == "__main__":
    unittest.main()
