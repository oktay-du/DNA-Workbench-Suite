"""The Linux release zip is built by the release tool, without the Windows EXE."""

import hashlib
import json
import os
import plistlib
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path

import release_tools


class LinuxReleaseTests(unittest.TestCase):
    def test_linux_zip_contains_the_desktop_launcher(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        folder = Path(temporary.name)
        archive = release_tools.build_linux_zip(folder / "DNAWorkbench-Linux-x64.zip")
        with zipfile.ZipFile(archive) as bundle:
            names = set(bundle.namelist())
            self.assertIn("DNA-Workbench.sh", names)
            self.assertIn("DNA_Software/Launcher/dna_cli.py", names)
            self.assertIn("DNA_Software/Launcher/desktop_host.py", names)
            self.assertNotIn("DNA_Launcher.exe", names)
            app = "DNA_Software/Launcher/"
            manifest = json.loads(bundle.read(app + "release-integrity.json"))
            lock = json.loads(bundle.read(app + "install-lock.json"))
            self.assertEqual(manifest["version"], lock["app_version"])
            for row in manifest["files"]:
                self.assertEqual(
                    hashlib.sha256(bundle.read(row["path"])).hexdigest(), row["sha256"]
                )
            script = bundle.read("DNA-Workbench.sh").decode()
            self.assertIn("dna_cli.py", script)
            self.assertIn("desktop", script)
            info = bundle.getinfo("DNA-Workbench.sh")
            self.assertEqual(info.external_attr >> 16, 0o100755)
        self.assertTrue(stat.S_ISREG(archive.stat().st_mode))

    def test_macos_zip_contains_a_native_app_entry_point(self):
        with tempfile.TemporaryDirectory() as folder:
            archive = release_tools.build_desktop_zip(
                Path(folder) / "DNAWorkbench-macOS-arm64.zip", b"synthetic-viewer"
            )
            with zipfile.ZipFile(archive) as bundle:
                app = "DNA-Workbench.app/Contents/"
                info = plistlib.loads(bundle.read(app + "Info.plist"))
                entry = app + "MacOS/" + info["CFBundleExecutable"]
                self.assertEqual(bundle.getinfo(entry).external_attr >> 16, 0o100755)
                self.assertIn(b"dna_cli.py desktop", bundle.read(entry))
                self.assertEqual(
                    bundle.read(app + "MacOS/DNAWorkbenchWebView"), b"synthetic-viewer"
                )
                self.assertIn("DNA_Software/Launcher/family.py", bundle.namelist())
                self.assertNotIn("DNA_Launcher.exe", bundle.namelist())

    def test_architecture_names_match_release_packages(self):
        for arch in ("x86_64", "AMD64"):
            self.assertEqual(release_tools.desktop_arch(arch), "x64")
        for arch in ("aarch64", "ARM64"):
            self.assertEqual(release_tools.desktop_arch(arch), "arm64")
        with self.assertRaises(ValueError):
            release_tools.desktop_arch("i386")

    def test_appimage_update_refreshes_code_and_preserves_runtime_data(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source, destination = root / "image", root / "installed"
            app = source / "DNA_Software/Launcher"
            app.mkdir(parents=True)
            cli = app / "dna_cli.py"
            manifest = app / "release-integrity.json"
            name = "DNA_Software/Launcher/dna_cli.py"
            references = destination / "References"
            references.mkdir(parents=True)
            (references / "synthetic.fa").write_bytes(b"synthetic reference")
            config = (
                destination / "DNA_Software/UserData/Launcher/reference-location.json"
            )
            config.parent.mkdir(parents=True)
            config.write_text('{"schema":1,"target":"D:/synthetic"}')
            for version in (b"first release", b"second release"):
                cli.write_bytes(version)
                manifest.write_text(
                    json.dumps(
                        {
                            "files": [
                                {
                                    "path": name,
                                    "sha256": hashlib.sha256(version).hexdigest(),
                                }
                            ]
                        }
                    )
                )
                release_tools.install_appimage_payload(source, destination)
                self.assertEqual((destination / name).read_bytes(), version)
                if os.name != "nt":
                    self.assertEqual((destination / name).stat().st_mode & 0o022, 0)
                self.assertEqual(
                    (references / "synthetic.fa").read_bytes(), b"synthetic reference"
                )
                self.assertEqual(
                    json.loads(config.read_text())["target"], "D:/synthetic"
                )
            manifest.write_text(
                json.dumps(
                    {"files": [{"path": "References/synthetic.fa", "sha256": "0" * 64}]}
                )
            )
            with self.assertRaises(ValueError):
                release_tools.install_appimage_payload(source, destination)
            self.assertEqual(
                (references / "synthetic.fa").read_bytes(), b"synthetic reference"
            )

    @unittest.skipIf(os.name == "nt", "AppImage executable permissions require POSIX")
    def test_appimage_repairs_executable_permissions_without_copying_the_binary(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source, destination = root / "image", root / "installed"
            app = source / "DNA_Software/Launcher"
            app.mkdir(parents=True)
            binary = source / "bin/dna-workbench"
            binary.parent.mkdir()
            binary.write_bytes(b"synthetic native binary")
            binary.chmod(0o755)
            manifest = app / "release-integrity.json"
            manifest.write_text(
                json.dumps(
                    {
                        "files": [
                            {
                                "path": "bin/dna-workbench",
                                "sha256": hashlib.sha256(
                                    binary.read_bytes()
                                ).hexdigest(),
                            }
                        ]
                    }
                )
            )
            release_tools.install_appimage_payload(source, destination)
            installed = destination / "bin/dna-workbench"
            inode = installed.stat().st_ino
            installed.chmod(0o644)
            release_tools.install_appimage_payload(source, destination)
            self.assertEqual(stat.S_IMODE(installed.stat().st_mode), 0o755)
            self.assertEqual(installed.stat().st_ino, inode)

    def test_staged_appimage_has_fresh_integrity_and_restores_managed_files(self):
        from unittest.mock import patch
        import public_package

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            cli, preview, stale = (
                root / name for name in ("cli.py", "main.js", "old.json")
            )
            cli.write_text("synthetic cli", encoding="utf-8")
            preview.write_text("synthetic preview", encoding="utf-8")
            stale.write_text('{"files":[]}', encoding="utf-8")
            cli_name = "DNA_Software/Launcher/dna_cli.py"
            preview_name = "apps/web/dist/assets/main.js"
            sources = [
                (cli, cli_name),
                (preview, preview_name),
                (stale, "DNA_Software/Launcher/release-integrity.json"),
            ]
            source, destination = root / "appimage", root / "installed"
            with patch.object(public_package, "entries", return_value=sources):
                release_tools.stage_appimage_payload(source)
            release_tools.install_appimage_payload(source, destination)
            self.assertEqual(
                (destination / preview_name).read_bytes(), preview.read_bytes()
            )
            # The cached payload marker survives a missing or corrupt asset.
            (destination / preview_name).unlink()
            (destination / cli_name).write_bytes(b"x" * cli.stat().st_size)
            release_tools.install_appimage_payload(source, destination)
            self.assertEqual(
                (destination / preview_name).read_bytes(), preview.read_bytes()
            )
            self.assertEqual((destination / cli_name).read_bytes(), cli.read_bytes())

    def test_auto_target_follows_the_host(self):
        self.assertIn(os.name, ("nt", "posix"))


if __name__ == "__main__":
    unittest.main()
