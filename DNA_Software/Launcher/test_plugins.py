import os, subprocess, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import plugin_hub as hub, visual_tools as visual, on_demand as demand


class PluginTests(unittest.TestCase):
    def test_history_uses_recent_activity_and_skips_bad_records(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(hub, "STATE", Path(folder)),
        ):
            for index in range(31):
                job = f"{30 - index:02d}"
                path = hub.STATE / f"job-{job}.json"
                hub.atomic(
                    path,
                    {
                        "id": job,
                        "state": "complete",
                        "started": f"2026-12-01T12:{index:02d}:00+00:00",
                    },
                )
                stamp = 1700000000 + index
                os.utime(path, (stamp, stamp))
            hub.atomic(hub.STATE / "job-broken.json", [])
            hub.atomic(hub.STATE / "job-incomplete.json", {"state": "running"})
            result = hub.jobs()
            self.assertEqual(
                [job["id"] for job in result], [f"{index:02d}" for index in range(30)]
            )

    def test_interruption_is_reported_only_for_a_job_without_an_active_worker(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(hub, "STATE", Path(folder)),
            patch.object(hub, "ACTIVE", {"live": {}}),
        ):
            for name in ("live", "stopped"):
                hub.atomic(
                    hub.STATE / f"job-{name}.json", {"id": name, "state": "running"}
                )
            states = {job["id"]: job["state"] for job in hub.jobs()}
            self.assertEqual(states, {"live": "running", "stopped": "interrupted"})

    def test_failed_worker_submission_records_failure_and_releases_queue(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(hub, "STATE", Path(folder)),
            patch.object(hub, "ACTIVE", {}),
            patch.object(hub.POOL, "submit", side_effect=RuntimeError("Pool stopped")),
        ):
            with self.assertRaisesRegex(RuntimeError, "could not start"):
                hub.submit({"id": "peddy", "action": "probe"})
            self.assertFalse(hub.ACTIVE)
            self.assertEqual(hub.jobs()[0]["state"], "failed")

    def test_unwritable_completion_does_not_keep_queue_busy(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(hub, "STATE", Path(folder)),
            patch.object(hub, "ACTIVE", {}),
            patch.object(hub.POOL, "submit") as submit,
            patch.object(hub, "probe", return_value={"installed": True}),
        ):
            hub.submit({"id": "peddy", "action": "probe"})
            with patch.object(hub, "atomic", side_effect=OSError("Disk unavailable")):
                with self.assertRaisesRegex(OSError, "Disk unavailable"):
                    submit.call_args.args[0]()
            self.assertFalse(hub.ACTIVE)
            self.assertEqual(hub.jobs()[0]["state"], "interrupted")

    def test_installation_timeout_keeps_partial_log(self):
        def run(_command, *, stdout, **_options):
            stdout.write(b"synthetic progress")
            raise subprocess.TimeoutExpired("fixture", 3600)

        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(hub, "STATE", Path(folder)),
            patch.object(hub, "ACTIVE", {}),
            patch.object(hub.POOL, "submit") as submit,
            patch.object(
                hub.subprocess,
                "run",
                side_effect=run,
            ),
        ):
            outcome = hub.submit({"id": "peddy", "action": "install-tool"})
            submit.call_args.args[0]()
            record = hub.jobs()[0]
            self.assertEqual(record["state"], "failed")
            self.assertIn("timed out", record["detail"])
            self.assertEqual(
                (hub.STATE / f"job-{outcome['job']}.log").read_bytes(),
                b"synthetic progress",
            )

    def test_installation_keeps_full_log_without_loading_it_into_job_state(self):
        output = b"synthetic fixture\n" * 4096 + b"completed"

        def run(command, *, stdout, **_options):
            stdout.write(output)
            return subprocess.CompletedProcess(command, 0)

        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(hub, "STATE", Path(folder)),
            patch.object(hub, "ACTIVE", {}),
            patch.object(hub.POOL, "submit") as submit,
            patch.object(hub.subprocess, "run", side_effect=run),
            patch.object(demand, "status", return_value={"ready": True}),
        ):
            hub.submit({"id": "peddy", "action": "install-tool"})
            submit.call_args.args[0]()
            record = hub.jobs()[0]
            self.assertEqual(record["state"], "complete")
            result = record["result"]
            self.assertTrue(result["installation_truncated"])
            self.assertEqual(len(result["installation"]), 64 * 1024)
            self.assertTrue(result["installation"].endswith("completed"))
            self.assertEqual(Path(result["log"]).read_bytes(), output)

    def test_unknown_project_cannot_run(self):
        with self.assertRaises(ValueError):
            hub.submit({"id": "discovery-arbitrary", "action": "install"})

    def test_restricted_license_checked_before_download(self):
        with patch.object(
            hub.network_io,
            "open_https",
            side_effect=AssertionError("Must not contact network"),
        ):
            with self.assertRaisesRegex(ValueError, "Stanford"):
                hub.archive("rfmix")

    def test_sources_not_executable_recipes(self):
        for row in hub.audit()["projects"]:
            self.assertNotIn("command", row)
            self.assertRegex(row["commit"], "^[a-f0-9]{40}$")
            self.assertNotEqual(row["id"], "vestige")

    def test_recipes_cover_selected_scientific_tools(self):
        for tool in ["peddy", "whatshap", "truvari", "nextflow", "sarek", "pgsc-calc"]:
            self.assertNotEqual(demand.TOOLS[tool][2], "manual")

    def test_visual_metadata_versions_and_not_vestige(self):
        for tool in ["pycirclize", "dnafeaturesviewer"]:
            self.assertEqual(visual.LOCK[tool]["kind"], "pip")
        self.assertFalse(any("vestige" in x["url"].lower() for x in visual.CURATED))

    def test_gff_labels_and_strand(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.gff"
            path.write_text(
                "1\tdemo\tgene\t10\t25\t.\t-\t.\tID=gene_a;Name=Example%20gene\n"
            )
            rows, _ = visual.records(path, "1", 1, 100)
            self.assertEqual(rows[0]["label"], "Example gene")
            self.assertEqual(rows[0]["strand"], -1)

    def test_busy_plugin_queue_does_not_duplicate_installs(self):
        with patch.dict(hub.ACTIVE, {"busy": {}}):
            with self.assertRaisesRegex(ValueError, "already"):
                hub.submit({"id": "peddy", "action": "probe"})

    def test_native_plugin_probe_uses_the_tool_route_without_wsl(self):
        # Native behavior is exercised under Linux as well as by the Windows test suite.
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(hub, "STATE", Path(folder)),
            patch.object(hub, "os", type("NativeHost", (), {"name": "posix"})()),
            patch.object(
                demand, "linux_state", side_effect=AssertionError("WSL probe")
            ),
            patch.object(
                demand,
                "status",
                return_value={
                    "requirements": [
                        {
                            "id": "peddy",
                            "installed": True,
                            "version": "test",
                            "state": "Ready",
                        }
                    ]
                },
            ),
        ):
            result = hub.probe("peddy")
            self.assertTrue(result["installed"])
            self.assertEqual(result["version"], "test")

    def test_invalid_source_download_cleans_its_own_staging_files(self):
        import io

        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(hub, "SOURCES", Path(folder) / "archives"),
            patch.object(hub, "STATE", Path(folder) / "state"),
            patch.object(
                hub.network_io, "open_https", return_value=io.BytesIO(b"not a zip")
            ),
        ):
            with self.assertRaises(hub.zipfile.BadZipFile):
                hub.archive("pycirclize")
            self.assertEqual(list(hub.SOURCES.glob("*.zip")), [])
            self.assertEqual(list(hub.SOURCES.glob(".source-download-*")), [])
            self.assertEqual(list(hub.STATE.glob("source-*.json")), [])

    def test_verified_plugin_source_is_published_once_and_reused(self):
        import io

        fixture = io.BytesIO()
        with hub.zipfile.ZipFile(fixture, "w") as zipped:
            zipped.writestr("fixture/README.txt", "Synthetic source fixture")
        fixture.seek(0)
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(hub, "SOURCES", Path(folder) / "archives"),
            patch.object(hub, "STATE", Path(folder) / "state"),
            patch.object(hub.network_io, "open_https", return_value=fixture) as request,
        ):
            first = hub.archive("pycirclize")
            second = hub.archive("pycirclize")
            self.assertEqual(first, second)
            request.assert_called_once()
            self.assertTrue(Path(first["path"]).is_file())
            self.assertEqual(list(hub.SOURCES.glob(".source-download-*")), [])

    def test_visual_receipt_requires_the_pinned_entry(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(visual, "BASE", Path(folder)),
        ):
            base = visual.BASE / "seqviz"
            entry = base / visual.LOCK["seqviz"]["entry"]
            entry.parent.mkdir(parents=True)
            entry.write_bytes(b"synthetic")
            receipt = base / "installation.json"
            version = visual.LOCK["seqviz"]["version"]
            for wrong in ({}, [], {"../file.js": "0" * 64}):
                visual.atomic(receipt, {"version": version, "files": wrong})
                self.assertFalse(visual.installed("seqviz"))
            visual.atomic(
                receipt,
                {
                    "version": version,
                    "files": {entry.relative_to(base).as_posix(): visual.digest(entry)},
                },
            )
            self.assertTrue(visual.installed("seqviz"))

    def test_cached_source_hash_checked_before_reuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            row = hub.project("pycirclize")
            path = root / ("pycirclize-" + row["commit"] + ".zip")
            path.write_bytes(b"changed")
            with patch.object(hub, "SOURCES", root), patch.object(hub, "STATE", root):
                hub.atomic(
                    root / "source-pycirclize.json",
                    {"path": str(path), "sha256": "wrong"},
                )
                with self.assertRaisesRegex(ValueError, "checksum"):
                    hub.archive("pycirclize")


if __name__ == "__main__":
    unittest.main()
