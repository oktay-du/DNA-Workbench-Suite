from test_loopback import local_request
import json, tempfile, threading, unittest, urllib.request, urllib.error
from pathlib import Path
from unittest.mock import Mock, patch
import family, source_store, suite_api, engine, mcp_dna


class SuiteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.patches = [
            patch.object(family, "DB", self.root / "family.sqlite"),
            patch.object(family, "ROOT", self.root),
            patch.object(source_store, "ROOT", self.root),
            patch.object(suite_api, "ROOT", self.root),
            patch.object(engine, "ROOT", self.root),
        ]
        for p in self.patches:
            p.start()
        with family.connect() as db:
            db.execute(
                "INSERT INTO people VALUES(?,?,0)", ("P001_Test", "Test profile")
            )

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def test_matrix_preference_survives_other_changes(self):
        initial = suite_api.settings()
        self.assertTrue(initial["matrix"])
        suite_api.settings({**initial, "matrix": False})
        self.assertFalse(
            suite_api.settings({"theme": "light", "language": "en"})["matrix"]
        )
        with self.assertRaises(ValueError):
            suite_api.settings({**initial, "matrix": "false"})

    def test_display_change_preserves_app_preferences(self):
        suite_api.settings(
            dict(
                language="de",
                theme="system",
                design="archive",
                matrix=False,
                zoom="150",
            )
        )
        result = suite_api.settings(dict(language="de", theme="system", contrast=True))
        self.assertEqual(
            (result["design"], result["matrix"], result["zoom"]),
            ("archive", False, "150"),
        )
        self.assertTrue(result["contrast"])

    def test_settings_persist_and_validate(self):
        suite_api.settings({"language": "en", "theme": "dark"})
        self.assertEqual(suite_api.settings()["theme"], "dark")
        suite_api.settings({"language": "zh-Hans", "theme": "system"})
        self.assertEqual(suite_api.settings()["language"], "zh-Hans")
        with self.assertRaises(ValueError):
            suite_api.settings({"language": "unknown", "theme": "dark"})

    def test_job_path_traversal_denied(self):
        for name in ["../other", "x/y", "C:\\Windows"]:
            with self.assertRaises(ValueError):
                suite_api.job_path("P001_Test", name)

    def job_fixture(self, name="synthetic_job", **status):
        folder = suite_api.job_path("P001_Test", name)
        (folder / "Results").mkdir(parents=True)
        (folder / "status.json").write_text(json.dumps(status), encoding="utf-8")
        return folder, {"person": "P001_Test", "job": name}

    def test_large_job_status_is_parsed_whole_and_logs_keep_their_tail(self):
        status = {"status": "Complete", "details": "x" * 90000}
        folder, args = self.job_fixture(**status)
        (folder / "auftrag.log").write_bytes(b"old" + b"x" * 90000 + b"tail")
        result = suite_api.dispatch("job", args)
        self.assertEqual(result["status"], status)
        self.assertTrue(result["log"].endswith("tail"))
        self.assertEqual(len(result["log"]), suite_api.MAX_JOB_LOG)

    def test_missing_started_values_do_not_break_local_job_sort(self):
        self.job_fixture("old", started=None)
        self.job_fixture("new", started="2026-12-01")
        self.assertEqual(
            [row["job"] for row in suite_api.jobs("P001_Test")], ["new", "old"]
        )

    def test_job_list_uses_the_profile_directory_for_legacy_records(self):
        self.job_fixture("legacy", person="Synthetic_other")
        rows = suite_api.jobs("P001_Test")
        self.assertEqual(
            [(row["job"], row["person"]) for row in rows], [("legacy", "P001_Test")]
        )

    def test_job_list_ignores_a_linked_job_directory(self):
        folder, _ = self.job_fixture("owned")
        linked = folder.with_name("linked")
        try:
            linked.symlink_to(folder, target_is_directory=True)
        except OSError:
            self.skipTest("Symlink creation is unavailable")
        self.assertEqual([row["job"] for row in suite_api.jobs("P001_Test")], ["owned"])

    def test_global_jobs_survive_non_object_historical_analysis(self):
        folder, args = self.job_fixture(task="profile_analyze", status="Complete")
        (folder / "Results/analysis.json").write_text("[]", encoding="utf-8")
        row = suite_api.all_jobs()[0]
        self.assertEqual(row["job"], args["job"])
        self.assertEqual(row["status"], "Complete")

    def test_global_jobs_keep_other_rows_when_a_job_disappears(self):
        self.job_fixture("available")
        self.job_fixture("gone")
        real_path = suite_api._owned_job_path

        def owned_path(pid, job):
            if job == "gone":
                raise FileNotFoundError(job)
            return real_path(pid, job)

        with patch.object(suite_api, "_owned_job_path", side_effect=owned_path):
            self.assertEqual(
                [row["job"] for row in suite_api.all_jobs()], ["available"]
            )

    def test_global_jobs_do_not_read_a_linked_activity_log(self):
        folder, _ = self.job_fixture()
        outside = self.root / "unrelated.log"
        outside.write_text("Unrelated file", encoding="utf-8")
        try:
            (folder / "auftrag.log").symlink_to(outside)
        except OSError:
            self.skipTest("Symlink creation is unavailable")
        self.assertEqual(suite_api.all_jobs()[0]["activity"], "")

    def test_preview_does_not_mark_an_active_inspection_complete_early(self):
        folder, args = self.job_fixture(status="Running")
        for name in ("check-request.json", "inspection.json", "000_inspection.json"):
            (folder / name).write_text("{}", encoding="utf-8")
        with patch.dict(
            suite_api.PROCESSES, {folder: Mock(poll=Mock(return_value=None))}
        ):
            response = suite_api.dispatch("job", args)
        self.assertEqual(response["status"]["status"], "Running")
        self.assertNotIn("checks", response)

    def test_inspection_cancel_is_not_overwritten_by_a_failed_process_exit(self):
        folder, args = self.job_fixture(
            status="Cancelled", error="Synthetic cancellation"
        )
        for name in ("check-request.json", "inspection.json"):
            (folder / name).write_text("{}", encoding="utf-8")
        with patch.dict(suite_api.PROCESSES, {folder: Mock(poll=Mock(return_value=1))}):
            response = suite_api.dispatch("job", args)
        self.assertEqual(response["status"]["status"], "Cancelled")
        self.assertNotIn("checks", response)

    def test_inspection_process_start_failure_records_a_terminal_job(self):
        sample = self.root / "dummy.txt"
        sample.write_text("synthetic text")
        with patch.object(
            suite_api.subprocess,
            "Popen",
            side_effect=OSError("Synthetic launch failure"),
        ):
            with self.assertRaisesRegex(OSError, "Synthetic launch failure"):
                suite_api.inspect({"person": "P001_Test", "files": [str(sample)]})
        jobs = suite_api.jobs("P001_Test")
        self.assertEqual(jobs[0]["status"], "Failed")
        self.assertEqual(jobs[0]["error"], "Synthetic launch failure")

    def test_engine_launch_failure_records_a_terminal_job(self):
        import result_cache

        with (
            patch.object(result_cache, "fingerprint") as fingerprint,
            patch.object(
                suite_api.subprocess,
                "Popen",
                side_effect=OSError("Synthetic engine launch failure"),
            ),
            self.assertRaisesRegex(OSError, "Synthetic engine launch failure"),
        ):
            suite_api.start({"person": "P001_Test", "task": "report", "preview": True})
        fingerprint.assert_not_called()
        job = suite_api.jobs("P001_Test")[0]
        self.assertEqual(job["status"], "Failed")
        self.assertEqual(job["error"], "Synthetic engine launch failure")
        self.assertTrue(job["finished"])
        request = suite_api.job_path("P001_Test", job["job"]) / "inputs.json"
        self.assertIsNone(json.loads(request.read_bytes())["result_identity"])

    def test_cache_hit_skips_capture_of_a_new_source_snapshot(self):
        source = self.root / "fixture.vcf"
        source.write_text(
            "##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n"
            "1\t1\t.\tA\tC\t.\tPASS\t.\n",
            encoding="ascii",
        )
        with (
            patch(
                "result_cache.lookup", return_value={"previous": {"job": "existing"}}
            ),
            patch("execution_journal.source_state") as capture,
        ):
            result = suite_api.start(
                {
                    "person": "P001_Test",
                    "task": "vcf_qc",
                    "inputs": {"vcf": str(source)},
                }
            )
        self.assertEqual((result["status"], result["job"]), ("cached", "existing"))
        capture.assert_not_called()

    def test_job_list_and_detail_use_the_tracked_workers_exit_status(self):
        folder, args = self.job_fixture(status="Running")
        self.job_fixture("historical", status="Running")
        with patch.dict(
            suite_api.PROCESSES,
            {
                folder: Mock(poll=Mock(return_value=7)),
            },
        ):
            rows = {row["job"]: row for row in suite_api.jobs("P001_Test")}
            result = suite_api.dispatch("job", args)["status"]
        self.assertEqual(rows["historical"]["status"], "Running")
        self.assertEqual(rows[args["job"]]["status"], "Failed")
        self.assertEqual(result["status"], "Failed")
        self.assertIn("code 7", result["error"])
        self.assertEqual(json.loads((folder / "status.json").read_text()), result)

    def test_reaper_releases_finished_processes_after_persisting_status(self):
        ended, ended_args = self.job_fixture("ended", status="Running")
        running, running_args = self.job_fixture("live", status="Running")
        with patch.object(suite_api, "PROCESSES", {}):
            suite_api._track_worker(ended, Mock(poll=Mock(return_value=1)))
            suite_api._track_worker(running, Mock(poll=Mock(return_value=None)))
            suite_api._reap_finished_workers()
            self.assertEqual(list(suite_api.PROCESSES), [running])
            self.assertEqual(
                suite_api.dispatch("job", ended_args)["status"]["status"], "Failed"
            )
            self.assertEqual(
                suite_api.dispatch("job", running_args)["status"]["status"], "Running"
            )

    def test_worker_outcome_is_scoped_to_the_profile_job_directory(self):
        bound, args = self.job_fixture("same_name", status="Running")
        with family.connect() as db:
            db.execute(
                "INSERT INTO people VALUES(?,?,0)", ("P002_Test", "Other test profile")
            )
        other = suite_api.job_path("P002_Test", args["job"])
        other.mkdir(parents=True)
        (other / "status.json").write_text('{"status":"Running"}', encoding="utf-8")
        with patch.object(suite_api, "PROCESSES", {}):
            suite_api._track_worker(bound, Mock(poll=Mock(return_value=4)))
            unchanged = suite_api.dispatch("job", args | {"person": "P002_Test"})
            failed = suite_api.dispatch("job", args)
        self.assertEqual(unchanged["status"], {"status": "Running"})
        self.assertEqual(failed["status"]["status"], "Failed")
        self.assertIn("code 4", failed["status"]["error"])

    def test_job_exit_preserves_a_worker_status_written_during_poll(self):
        folder, args = self.job_fixture(status="Running")
        final = {"status": "Complete", "outputs": ["synthetic.txt"]}

        def finish():
            (folder / "status.json").write_text(json.dumps(final), encoding="utf-8")
            return 0

        with patch.dict(suite_api.PROCESSES, {folder: Mock(poll=finish)}):
            self.assertEqual(suite_api.dispatch("job", args)["status"], final)

    def test_completed_job_cannot_be_cancelled(self):
        folder, args = self.job_fixture(status="Complete")
        self.assertEqual(suite_api.dispatch("cancel", args), {"status": "not-running"})
        self.assertFalse((folder / "abbrechen.request").exists())

    def test_double_cancellation_keeps_the_original_request(self):
        import os

        folder, args = self.job_fixture(status="Running")
        suite_api.dispatch("cancel", args)
        marker = folder / "abbrechen.request"
        original = 1_700_000_000_000_000_000
        os.utime(marker, ns=(original, original))
        suite_api.dispatch("cancel", args)
        self.assertEqual(marker.stat().st_mtime_ns, original)

    def test_stopped_inspection_does_not_begin_reading_files(self):
        folder = self.root / "synthetic-inspection"
        with patch.object(suite_api.inspector, "inspect") as inspect:
            with self.assertRaises(InterruptedError):
                suite_api.inspector.check_batch(
                    "P001_Test", ["fixture"], folder, cancel=lambda: True
                )
        inspect.assert_not_called()
        self.assertFalse((folder / "inspection.json").exists())

    def test_unknown_workflow_and_inputs_do_not_execute(self):
        with patch.object(
            suite_api.subprocess,
            "Popen",
            side_effect=AssertionError("Must not execute"),
        ):
            with self.assertRaises(ValueError):
                suite_api.start(
                    {"person": "P001_Test", "task": "arbitrary-shell", "inputs": {}}
                )
            with self.assertRaises(ValueError):
                suite_api.start(
                    {
                        "person": "P001_Test",
                        "task": "report",
                        "inputs": {"shell": "echo bad"},
                    }
                )

    def test_missing_required_files_block_launch(self):
        with patch.object(
            suite_api.subprocess,
            "Popen",
            side_effect=AssertionError("Must not execute"),
        ):
            with self.assertRaises(ValueError):
                suite_api.start(
                    {"person": "P001_Test", "task": "kinship", "inputs": {}}
                )

    def test_mcp_result_read_is_bounded_to_job(self):
        path = suite_api.job_path("P001_Test", "demo") / "Results"
        path.mkdir(parents=True)
        (path / "summary.txt").write_text("synthetic evidence")
        args = {"person": "P001_Test", "job": "demo", "file": "summary.txt"}
        self.assertEqual(
            mcp_dna.call("read_result", args)["text"], "synthetic evidence"
        )
        with self.assertRaises(ValueError):
            mcp_dna.call("read_result", dict(args, file="../inputs.json"))

    def test_mcp_import_requires_explicit_storage_mode(self):
        with self.assertRaises(ValueError):
            mcp_dna.call(
                "run_workflow", {"person": "P001_Test", "task": "import", "inputs": {}}
            )

    def test_detected_build_mismatch_blocks_launch(self):
        p = self.root / "synthetic.vcf"
        p.write_text("##fileformat=VCFv4.2\n##reference=GRCh38\n")
        with patch.object(
            suite_api.subprocess,
            "Popen",
            side_effect=AssertionError("Must not execute"),
        ):
            with self.assertRaises(ValueError):
                suite_api.start(
                    {
                        "person": "P001_Test",
                        "task": "pharmcat",
                        "inputs": {"vcf": str(p), "build": "GRCh37"},
                    }
                )

    def test_multiqc_report_stays_inside_the_preview(self):
        folder = suite_api.job_path("P001_Test", "demo") / "Results"
        folder.mkdir(parents=True)
        page = "<h1>MultiQC</h1>" + ("A" * 600000)
        (folder / "multiqc_report.html").write_text(page, encoding="utf-8")
        result = suite_api.dispatch(
            "result-preview",
            {"person": "P001_Test", "job": "demo", "file": "multiqc_report.html"},
        )
        self.assertTrue(result["interactive_report"])
        self.assertFalse(result["truncated"])
        self.assertTrue(result["text"].startswith("<h1>MultiQC</h1>"))
        self.assertEqual(len(result["text"]), len(page))

    def test_pipeline_reports_are_listed_and_previewed_in_the_selected_job(self):
        report = "pgs/SYNTHETIC/score/report.html"
        multiqc = "sarek/multiqc/multiqc_report.html"
        for job_id, name in (
            ("pgs_demo", report),
            ("sarek_demo", multiqc),
            ("bam_demo", "qualitaetsbericht/multiqc_report.html"),
            ("pharmcat_demo", "pharmcat/pharmakogenetik.report.html"),
        ):
            folder = suite_api.job_path("P001_Test", job_id) / "Results"
            folder.mkdir(parents=True)
            for i in range(101):
                (folder / f"output-{i}.txt").touch()
            file = folder / name
            file.parent.mkdir(parents=True)
            text = f"<h1>{job_id}</h1>" + ("A" * 600000)
            file.write_text(text, encoding="utf-8")
            payload = {"person": "P001_Test", "job": job_id}
            listed = suite_api.dispatch("job", payload)["artifacts"]
            self.assertEqual(len(listed), 100)
            self.assertEqual(listed[0]["name"], name)
            preview = suite_api.dispatch("result-preview", dict(payload, file=name))
            self.assertFalse(preview["truncated"])
            self.assertEqual(preview["text"], text)
            for invalid in (str(file), f"./{name}", f"../Results/{name}"):
                with self.assertRaises(ValueError):
                    suite_api.dispatch("result-preview", dict(payload, file=invalid))
        with self.assertRaises(ValueError):
            suite_api.dispatch(
                "result-preview",
                {"person": "P001_Test", "job": "pgs_demo", "file": multiqc},
            )

    def test_result_preview_cannot_escape_output(self):
        p = suite_api.job_path("P001_Test", "demo")
        (p / "Results").mkdir(parents=True)
        (p / "inputs.json").write_text("private request")
        with self.assertRaises(ValueError):
            suite_api.dispatch(
                "result-preview",
                {"person": "P001_Test", "job": "demo", "file": "../inputs.json"},
            )

    def test_preview_cap_is_based_on_the_bytes_actually_read(self):
        folder, args = self.job_fixture(status="Complete")
        (folder / "Results/summary.txt").write_text("x" * 524289, encoding="ascii")
        result = suite_api.dispatch("result-preview", args | {"file": "summary.txt"})
        self.assertTrue(result["truncated"])
        self.assertEqual(result["text"], "x" * 524288)

    def test_import_availability_does_not_start_renewal(self):
        import profile_pipeline

        profile_pipeline.atomic(
            profile_pipeline.queue_path("P001_Test"),
            {"person": "P001_Test", "status": "available"},
        )
        with patch.object(suite_api, "start") as launch:
            suite_api.refresh_tick()
            launch.assert_not_called()

    def test_explicit_renewal_queues_behind_running_job_and_can_be_cancelled(self):
        import profile_pipeline

        busy = type("Busy", (), {"poll": lambda self: None})()
        with (
            patch.object(
                profile_pipeline,
                "summary",
                return_value={"sets": [{"build": "GRCh38"}], "refresh": {}},
            ),
            patch.object(suite_api, "PROCESSES", {"busy": busy}),
        ):
            result = suite_api.submit_renewal({"person": "P001_Test"})
        path = suite_api.job_path("P001_Test", result["job"])
        self.assertEqual(
            json.loads((path / "status.json").read_text())["status"], "Queued"
        )
        suite_api.dispatch("cancel", result)
        self.assertEqual(
            json.loads((path / "status.json").read_text())["status"], "Cancelled"
        )
        self.assertEqual(
            json.loads(profile_pipeline.queue_path("P001_Test").read_text())["status"],
            "cancelled",
        )

    def test_cancelling_a_renewal_before_the_worker_starts_keeps_cancelled_state(self):
        import profile_pipeline

        busy = Mock(poll=Mock(return_value=None))
        with (
            patch.object(
                profile_pipeline,
                "summary",
                return_value={"sets": [{"build": "GRCh38"}], "refresh": {}},
            ),
            patch.object(profile_pipeline, "refresh_available", return_value=True),
            patch.object(suite_api, "PROCESSES", {"busy": busy}),
        ):
            queued = suite_api.submit_renewal({"person": "P001_Test"})
        actual_start = suite_api.start

        def cancel_first(args, *, queued_job):
            self.assertEqual(
                suite_api.dispatch("cancel", queued), {"status": "cancel-requested"}
            )
            return actual_start(args, queued_job=queued_job)

        with (
            patch.object(profile_pipeline, "refresh_available", return_value=True),
            patch.object(suite_api, "start", side_effect=cancel_first),
            patch.object(suite_api.subprocess, "Popen") as launch,
        ):
            suite_api.refresh_tick()
            launch.assert_not_called()
        self.assertEqual(
            suite_api.dispatch("job", queued)["status"]["status"], "Cancelled"
        )
        marker = profile_pipeline.queue_path("P001_Test")
        self.assertEqual(json.loads(marker.read_text())["status"], "cancelled")

    def test_shell_http_requires_local_token(self):
        server = family.ThreadingHTTPServer(("127.0.0.1", 0), family.Handler)
        server.token = "synthetic-suite"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = "http://127.0.0.1:" + str(server.server_port)
        try:
            with local_request(url + "/app", timeout=10) as response:
                self.assertRegex(
                    response.read().decode(), r'DNA_SUITE_TOKEN\s*=\s*"synthetic-suite"'
                )
            req = urllib.request.Request(
                url + "/suite/settings",
                data=b'{"language":"en","theme":"dark"}',
                headers={"X-DNA-Token": "synthetic-suite"},
            )
            with local_request(req, timeout=10) as response:
                self.assertEqual(json.load(response)["theme"], "dark")
            req = urllib.request.Request(url + "/suite/snapshot", data=b"{}")
            with self.assertRaises(urllib.error.HTTPError) as http_error:
                local_request(req, timeout=10)
            self.addCleanup(http_error.exception.close)
            for arguments in ({}, {"include_context": False}):
                req = urllib.request.Request(
                    url + "/visual-data",
                    data=json.dumps(arguments).encode("utf-8"),
                    headers={"X-DNA-Token": "synthetic-suite"},
                )
                with local_request(req, timeout=10) as response:
                    visual = json.load(response)
                self.assertEqual(visual["people"][0]["id"], "P001_Test")
                self.assertIn("P001_Test", visual["statuses"])
                self.assertEqual("world" in visual, not arguments)
                self.assertEqual("heritage" in visual, not arguments)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
