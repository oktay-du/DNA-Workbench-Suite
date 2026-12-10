"""Parity between the Rust report reader and the Python fallback."""

import json
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import command_bus
import report_metadata
import suite_api


def write_report(root, person, job, payload):
    folder = root / "Projects" / "Launcher" / person / job / "Results"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "local-analysis-report.json").write_text(
        json.dumps(payload), encoding="utf-8"
    )


class ReportMetadataTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        write_report(
            self.root,
            "Alex",
            "job_b",
            {
                "person": "Alex",
                "task": "mito",
                "job": "job_b",
                "completed": None,
                "artifacts": [{"name": "z.txt", "bytes": 4}],
            },
        )
        write_report(
            self.root,
            "Alex",
            "job_a",
            {
                "schema": 1,
                "person": "Alex",
                "task": "vcf_qc",
                "job": "job_a",
                "completed": "2026-01-02T00:00:00+00:00",
                "profile_uuid": "11111111-1111-1111-1111-111111111111",
                "review": "unreviewed_local_analysis",
                "kind": "analysis_output",
                "artifacts": [
                    {"name": "b.txt", "bytes": 2},
                    {
                        "name": "a.txt",
                        "bytes": 1,
                        "sha256": "ab" * 32,
                    },
                ],
            },
        )
        write_report(
            self.root,
            "Alex",
            "job_c",
            {"person": "Other", "task": "pca", "job": "job_c"},
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_python_collects_sorted_metadata_and_file_errors(self):
        document = report_metadata.collect(self.root, "Alex")
        self.assertEqual(
            [row["job"] for row in document["reports"]], ["job_a", "job_b"]
        )
        self.assertEqual(document["reports"][0]["artifacts"][0]["name"], "a.txt")
        self.assertEqual(document["reports"][0]["artifact_count"], 2)
        self.assertNotIn("sha256", document["reports"][0]["artifacts"][1])
        self.assertEqual(document["errors"][0]["code"], "person_mismatch")
        self.assertEqual(document["reports"][1]["completed"], None)

    def test_empty_profile_is_a_successful_read(self):
        document = report_metadata.collect(self.root, "Robin")
        self.assertEqual(document["reports"], [])
        self.assertEqual(document["errors"], [])

    def test_parser_depth_failure_is_reported_for_only_the_failed_report(self):
        load = json.loads

        def decode(text):
            data = load(text)
            if data.get("job") == "job_c":
                raise RecursionError("decoder depth limit")
            return data

        with patch.object(report_metadata.json, "loads", side_effect=decode):
            document = report_metadata.collect(self.root, "Alex")
        self.assertEqual(
            [row["job"] for row in document["reports"]], ["job_a", "job_b"]
        )
        self.assertEqual(document["errors"][0]["job"], "job_c")
        self.assertEqual(document["errors"][0]["code"], "invalid_json")

    def test_invalid_person_and_symlink_are_fatal(self):
        with self.assertRaises(report_metadata.ReportMetaError) as raised:
            report_metadata.collect(self.root, "../Alex")
        self.assertEqual(raised.exception.code, "invalid_person")
        linked = self.root / "Projects" / "Launcher" / "Sam"
        linked.symlink_to(
            self.root / "Projects" / "Launcher" / "Alex", target_is_directory=True
        )
        with self.assertRaises(report_metadata.ReportMetaError) as raised:
            report_metadata.collect(self.root, "Sam")
        self.assertEqual(raised.exception.code, "profile_symlink")

    def test_windows_executable_suffix_is_accepted_only_on_windows(self):
        folder = self.root / "bin"
        folder.mkdir()
        windows = folder / "dna-report-meta.exe"
        windows.write_text("#!/bin/sh\n", encoding="utf-8")
        windows.chmod(windows.stat().st_mode | stat.S_IEXEC)
        with patch.dict(
            os.environ, {"DNA_REPORT_META_BIN": str(folder / "dna-report-meta")}
        ):
            expected = windows if os.name == "nt" else None
            self.assertEqual(report_metadata.binary_path(), expected)

    def test_python_backend_does_not_require_rust(self):
        with patch.object(report_metadata, "binary_path", return_value=None):
            document = report_metadata.read(self.root, "Alex", backend="python")
        self.assertEqual(document["backend"], "python")
        self.assertNotIn("fallback", document)

    def test_missing_rust_binary_falls_back(self):
        with patch.object(report_metadata, "binary_path", return_value=None):
            document = report_metadata.read(self.root, "Alex", backend="auto")
        self.assertEqual(document["backend"], "python")
        self.assertEqual(document["fallback"], "rust_binary_missing")
        self.assertEqual(len(document["reports"]), 2)

    def test_invalid_profile_never_reaches_the_native_reader(self):
        with patch.object(report_metadata, "binary_path") as binary:
            with self.assertRaisesRegex(
                report_metadata.ReportMetaError, "Invalid managed"
            ):
                report_metadata.read(self.root, "CON", backend="rust")
        binary.assert_not_called()

    def test_missing_workspace_never_reaches_the_native_reader(self):
        with patch.object(report_metadata, "binary_path") as binary:
            with self.assertRaisesRegex(
                report_metadata.ReportMetaError, "Workspace root"
            ):
                report_metadata.read(self.root / "absent", "Alex", backend="auto")
        binary.assert_not_called()

    def test_native_timeout_uses_python_or_reports_the_strict_error(self):
        with (
            patch.object(
                report_metadata, "binary_path", return_value=self.root / "reader"
            ),
            patch.object(
                report_metadata.subprocess,
                "run",
                side_effect=subprocess.TimeoutExpired(["reader"], 30),
            ),
        ):
            self.assertEqual(
                report_metadata.read(self.root, "Alex", backend="auto")["fallback"],
                "rust_timeout",
            )
            with self.assertRaisesRegex(report_metadata.ReportMetaError, "timed out"):
                report_metadata.read(self.root, "Alex", backend="rust")

    def test_unlaunchable_native_reader_uses_python(self):
        with (
            patch.object(
                report_metadata, "binary_path", return_value=self.root / "reader"
            ),
            patch.object(
                report_metadata.subprocess,
                "run",
                side_effect=PermissionError("Cannot start test reader"),
            ),
        ):
            result = report_metadata.read(self.root, "Alex", backend="auto")
            self.assertEqual(result["fallback"], "rust_unavailable")
            self.assertTrue(result["reports"])

    def test_native_json_requires_an_object(self):
        completed = subprocess.CompletedProcess(["reader"], 0, b"[]", b"")
        with (
            patch.object(
                report_metadata, "binary_path", return_value=self.root / "reader"
            ),
            patch.object(report_metadata.subprocess, "run", return_value=completed),
        ):
            self.assertEqual(
                report_metadata.read(self.root, "Alex", backend="auto")["fallback"],
                "rust_failed",
            )
            with self.assertRaisesRegex(
                report_metadata.ReportMetaError, "invalid JSON"
            ):
                report_metadata.read(self.root, "Alex", backend="rust")

    def test_report_growth_is_bounded_after_the_size_check(self):
        import io

        class GrowingFile(io.BytesIO):
            def read(self, count=-1):
                if count != report_metadata.MAX_BYTES + 1:
                    raise AssertionError("The reader must use a bounded read")
                return super().read(count)

        with patch.object(
            Path,
            "open",
            return_value=GrowingFile(b"x" * (report_metadata.MAX_BYTES + 1)),
        ):
            row = report_metadata._read_job(
                self.root / "Projects/Launcher/Alex", "job_a"
            )
        self.assertEqual(row["code"], "too_large")

    @unittest.skipUnless(os.name == "nt", "Windows directory junction")
    def test_windows_profile_junction_is_rejected(self):
        profiles = self.root / "Projects/Launcher"
        alias = profiles / "Alias"
        subprocess.run(
            ["cmd.exe", "/d", "/c", "mklink", "/J", str(alias), str(profiles / "Alex")],
            check=True,
            capture_output=True,
        )
        try:
            with self.assertRaisesRegex(
                report_metadata.ReportMetaError, "symbolic link"
            ):
                report_metadata.collect(self.root, "Alias")
            binary = report_metadata.binary_path()
            if binary:
                completed = subprocess.run(
                    [str(binary), "--root", str(self.root), "--person", "Alias"],
                    capture_output=True,
                    check=False,
                )
                self.assertEqual(completed.returncode, 4)
                self.assertEqual(
                    json.loads(completed.stdout)["error"], "profile_symlink"
                )
        finally:
            alias.rmdir()

    def test_rust_mismatch_falls_back_and_strict_mode_raises(self):
        payload = json.dumps(
            {"schema": 1, "person": "Alex", "reports": [], "errors": []}
        ).encode()
        completed = subprocess.CompletedProcess(
            args=["dna-report-meta"], returncode=0, stdout=payload, stderr=b""
        )
        binary = self.root / "dna-report-meta"
        binary.write_bytes(b"")
        with (
            patch.object(report_metadata, "binary_path", return_value=binary),
            patch.object(report_metadata.subprocess, "run", return_value=completed),
        ):
            fallback = report_metadata.read(self.root, "Alex", backend="auto")
            self.assertEqual(fallback["fallback"], "rust_mismatch")
            self.assertEqual(len(fallback["reports"]), 2)
            with self.assertRaises(report_metadata.ReportMetaError) as raised:
                report_metadata.read(self.root, "Alex", backend="rust")
        self.assertEqual(raised.exception.code, "rust_python_mismatch")

    def test_command_uses_the_selected_workspace(self):
        with (
            patch.object(suite_api, "ROOT", self.root),
            patch.object(
                suite_api, "checked_person", side_effect=lambda person: person
            ),
            patch.dict(os.environ, {"DNA_REPORT_META_BACKEND": "python"}),
        ):
            document = command_bus.invoke("reports:metadata", {"person": "Alex"})
        self.assertEqual(document["backend"], "python")
        self.assertEqual(document["person"], "Alex")


@unittest.skipUnless(os.name == "nt", "Requires the Windows dna-report-meta.exe")
class WindowsReportMetaSmokeTests(unittest.TestCase):
    def test_real_exe_matches_python(self):
        exe = (
            Path(__file__).resolve().parents[2]
            / "target"
            / "debug"
            / "dna-report-meta.exe"
        )
        if not exe.is_file():
            if os.environ.get("DNA_REPORT_META_REQUIRE_WINDOWS_EXE") == "1":
                self.fail("dna-report-meta.exe was not built")
            self.skipTest("dna-report-meta.exe is not built")
        folder = self._workspace()
        completed = subprocess.run(
            [str(exe), "--root", str(folder), "--person", "Alex"],
            capture_output=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        rust_doc = json.loads(completed.stdout.decode("utf-8"))
        python_doc = report_metadata.collect(folder, "Alex")
        self.assertEqual(rust_doc["reports"], python_doc["reports"])
        self.assertEqual(
            [artifact["name"] for artifact in rust_doc["reports"][0]["artifacts"]],
            ["a.txt", "multiqc/detail.html", "pgs/sample/score/report.html"],
        )
        self.assertEqual(rust_doc["errors"], python_doc["errors"])
        self.assertNotIn("backend", rust_doc)

    def _workspace(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        write_report(
            root,
            "Alex",
            "job_a",
            {
                "person": "Alex",
                "task": "vcf_qc",
                "job": "job_a",
                "artifacts": [
                    {"name": "a.txt", "bytes": 3, "sha256": "cd" * 32},
                    {"name": r"multiqc\detail.html", "bytes": 17},
                    {"name": "pgs/sample/score/report.html", "bytes": 42},
                ],
            },
        )
        write_report(
            root,
            "Alex",
            "job_b",
            {"person": "Other", "task": "pca", "job": "job_b"},
        )
        return root


@unittest.skipUnless(
    report_metadata.binary_path(), "dna-report-meta binary is not built"
)
class RustParityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        write_report(
            self.root,
            "Alex",
            "job_a",
            {
                "person": "Alex",
                "task": "vcf_qc",
                "job": "job_a",
                "artifacts": [
                    {"name": "a.txt", "bytes": 3, "sha256": "cd" * 32},
                    {"name": r"multiqc\detail.html", "bytes": 17},
                    {"name": "pgs/sample/score/report.html", "bytes": 42},
                ],
            },
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_rust_matches_python_and_is_selected(self):
        python_doc = report_metadata.collect(self.root, "Alex")
        rust_doc = report_metadata.read(self.root, "Alex", backend="rust")
        self.assertEqual(rust_doc["backend"], "rust")
        self.assertEqual(rust_doc["reports"], python_doc["reports"])
        self.assertEqual(
            [artifact["name"] for artifact in rust_doc["reports"][0]["artifacts"]],
            ["a.txt", "multiqc/detail.html", "pgs/sample/score/report.html"],
        )
        self.assertEqual(rust_doc["errors"], python_doc["errors"])
        auto = report_metadata.read(self.root, "Alex", backend="auto")
        self.assertEqual(auto["backend"], "rust")
