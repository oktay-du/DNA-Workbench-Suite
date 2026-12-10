import unittest, tempfile, contextlib, time
import json
import os
from pathlib import Path
from unittest.mock import patch
import workflows, source_store, family, suite_api


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.stack = contextlib.ExitStack()
        for m in (source_store, family, suite_api):
            self.stack.enter_context(patch.object(m, "ROOT", self.root))
        self.stack.enter_context(
            patch.object(family, "DB", self.root / "family.sqlite")
        )
        with family.connect() as db:
            db.executemany(
                "INSERT INTO people VALUES(?,?,0)",
                [("Child", "Child"), ("Mother", "Mother"), ("Father", "Father")],
            )
        workflows.ACTIVE = None
        workflows.OWNER = None

    def tearDown(self):
        self.stack.close()
        self.tmp.cleanup()
        workflows.ACTIVE = None
        workflows.OWNER = None

    def test_plan_tracks_share_preparation_without_starting(self):
        with patch.object(suite_api, "start") as start:
            a = workflows.plan("Child", "health")
            b = workflows.plan("Child", "medication")
        self.assertEqual(a["steps"][0]["task"], b["steps"][0]["task"])
        start.assert_not_called()
        self.assertIn("vcf", a["steps"][1]["missing"])

    def test_remembered_reference_is_reused_not_missing_paths(self):
        ref = self.root / "ref.fa"
        ref.write_text(">1\nA\n")
        workflows.configure(
            "Child", "normalize", {"reference": str(ref), "build": "GRCh38"}
        )
        p = workflows.task_plan("Child", "normalize")
        self.assertEqual(p["inputs"]["reference"], str(ref))
        self.assertTrue(p["autofill"])
        ref.unlink()
        self.assertFalse(
            workflows.task_plan("Child", "normalize")["inputs"].get("reference")
        )

    def test_remembered_inputs_only_read_the_managed_job(self):
        folder = self.root / "Projects/Launcher/Child"
        for job in ("selected", "neighbor"):
            path = folder / job / "inputs.json"
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({"inputs": {"build": job}}), encoding="utf-8")
        history = [
            {"task": "normalize", "status": "Complete", "job": job}
            for job in ("selected/../neighbor", "selected")
        ]
        saved = workflows.remembered("Child", "normalize", history)
        self.assertEqual(saved["inputs"], {"build": "selected"})

    def test_manual_unknown_fields_rejected(self):
        with self.assertRaises(ValueError):
            workflows.configure("Child", "pharmcat", {"shell": "bad"})
        with self.assertRaises(ValueError):
            workflows.plan("Child", "shell")

    def test_pipeline_persists_partial_progress_and_continues(self):
        def task(person, name, recipe=""):
            return {
                "task": name,
                "tools": "Synthetic",
                "inputs": {},
                "missing": ["fixture"],
                "status": "needs_input",
                "dependencies": [],
            }

        with patch.object(workflows, "task_plan", side_effect=task):
            r = workflows.start("Child", "health")
            for _ in range(100):
                if workflows.ACTIVE is None:
                    break
                time.sleep(0.01)
        state = workflows.read(**r)
        self.assertEqual(state["state"], "needs_attention")
        self.assertTrue(all(x["status"] == "needs_input" for x in state["steps"]))
        self.assertEqual(state["percent"], 0)
        self.assertTrue(
            (workflows.path(**r) / "Results/workflow-summary.json").is_file()
        )

    def test_cached_steps_do_not_launch_or_check_dependencies(self):
        def task(person, name, recipe=""):
            return {
                "task": name,
                "tools": "Synthetic",
                "inputs": {},
                "missing": [],
                "status": "reusable",
                "previous": {"job": "saved"},
                "dependencies": [],
            }

        with (
            patch.object(workflows, "task_plan", side_effect=task),
            patch.object(suite_api, "start") as launch,
        ):
            r = workflows.start("Child", "health")
            for _ in range(100):
                if workflows.ACTIVE is None:
                    break
                time.sleep(0.01)
            launch.assert_not_called()
        self.assertEqual(workflows.read(**r)["percent"], 100)

    def test_cross_workflow_run_guard(self):
        workflows.ACTIVE = ("Child", "flow_test")
        workflows.OWNER = -1
        with self.assertRaises(ValueError):
            workflows.assert_idle()

    def fixture(self, job="flow_fixture", state="running", steps=()):
        folder = workflows.path("Child", job)
        (folder / "Results").mkdir(parents=True)
        payload = {
            "job": job,
            "person": "Child",
            "recipe": "health",
            "state": state,
            "log": [],
            "created": workflows.now(),
            "completed": 0,
            "total": len(steps),
            "percent": 0,
            "steps": list(steps),
        }
        (folder / "workflow.json").write_text(json.dumps(payload), encoding="utf-8")
        return folder, payload

    def test_workflow_file_must_match_the_requested_profile_and_job(self):
        folder, payload = self.fixture()
        (folder / "workflow.json").write_text(
            json.dumps(payload | {"person": "Mother"}), encoding="utf-8"
        )
        with self.assertRaisesRegex(ValueError, "does not match"):
            workflows.read("Child", payload["job"])

    def test_completed_workflow_with_missing_or_corrupt_status_needs_review(self):
        folder, payload = self.fixture(state="completed")
        for text in (None, "{", "[]"):
            if text is not None:
                (folder / "status.json").write_text(text, encoding="utf-8")
            self.assertEqual(
                workflows.read("Child", payload["job"])["state"], "needs_review"
            )

    def test_history_keeps_valid_records_when_an_entry_disappears_during_sort(self):
        self.fixture(job="flow_old")
        self.fixture(job="flow_new")
        original = Path.stat

        def stat(path, *args, **kwargs):
            if path.parent.name == "flow_new" and path.name == "workflow.json":
                raise FileNotFoundError("Synthetic concurrent change")
            return original(path, *args, **kwargs)

        with patch.object(Path, "stat", stat):
            runs = workflows.overview("Child")["runs"]
        self.assertEqual([row["job"] for row in runs], ["flow_old"])

    def test_thread_start_failure_clears_workflow_guard_and_records_failure(self):
        with patch.object(
            workflows.threading.Thread,
            "start",
            side_effect=RuntimeError("Synthetic thread failure"),
        ):
            with self.assertRaisesRegex(RuntimeError, "Synthetic thread failure"):
                workflows.start("Child", "health")
        self.assertIsNone(workflows.ACTIVE)
        self.assertIsNone(workflows.OWNER)
        self.assertEqual(workflows.overview("Child")["runs"][0]["state"], "failed")

    def test_final_persistence_failure_releases_the_workflow_slot(self):
        folder, payload = self.fixture()
        workflows.ACTIVE = ("Child", payload["job"])
        with patch.object(
            workflows, "save", side_effect=OSError("Synthetic disk error")
        ):
            with self.assertRaisesRegex(OSError, "Synthetic disk error"):
                workflows.worker(folder, payload)
        self.assertIsNone(workflows.ACTIVE)
        self.assertIsNone(workflows.OWNER)

    def test_unexpected_worker_failure_is_visible_in_job_status_and_log(self):
        folder, payload = self.fixture(steps=[{"task": "synthetic"}])
        with patch.object(
            workflows, "task_plan", side_effect=RuntimeError("Synthetic plan error")
        ):
            workflows.worker(folder, payload)
        snapshot = json.loads((folder / "status.json").read_text(encoding="utf-8"))
        self.assertEqual(snapshot["status"], "Failed")
        self.assertEqual(snapshot["error"], "Synthetic plan error")
        self.assertIn(
            "Synthetic plan error", (folder / "auftrag.log").read_text(encoding="utf-8")
        )

    def test_workflow_cancel_does_not_write_for_an_inactive_job(self):
        folder, payload = self.fixture()
        self.assertEqual(
            workflows.cancel("Child", payload["job"]), {"requested": False}
        )
        self.assertEqual(
            suite_api.dispatch("cancel", {"person": "Child", "job": payload["job"]}),
            {"status": "not-running"},
        )
        self.assertFalse((folder / "abbrechen.request").exists())

    def test_duplicate_cancellation_keeps_the_original_marker(self):
        folder, payload = self.fixture()
        workflows.ACTIVE = ("Child", payload["job"])
        self.assertTrue(workflows.cancel("Child", payload["job"])["requested"])
        marker = folder / "abbrechen.request"
        old = 1_700_000_000_000_000_000
        os.utime(marker, ns=(old, old))
        self.assertEqual(
            suite_api.dispatch("cancel", {"person": "Child", "job": payload["job"]}),
            {"status": "cancel-requested"},
        )
        self.assertEqual(marker.stat().st_mtime_ns, old)

    def test_cancelled_last_child_is_reported_as_cancelled_at_both_levels(self):
        folder, payload = self.fixture(steps=[{"task": "synthetic"}])
        workflows.ACTIVE = ("Child", payload["job"])
        child = suite_api.job_path("Child", "synthetic_child")
        child.mkdir(parents=True)

        def start(_):
            workflows.cancel("Child", payload["job"])
            (child / "status.json").write_text(
                '{"status":"Cancelled"}', encoding="utf-8"
            )
            return {"job": "synthetic_child", "status": "running"}

        ready = {
            "task": "synthetic",
            "status": "ready",
            "missing": [],
            "inputs": {},
            "tools": "Synthetic",
        }
        with (
            patch.object(workflows, "task_plan", return_value=ready),
            patch("on_demand.status", return_value={"ready": True}),
            patch.object(suite_api, "start", side_effect=start),
        ):
            workflows.worker(folder, payload)
        result = workflows.read("Child", payload["job"])
        self.assertEqual(result["state"], "cancelled")
        self.assertEqual(result["steps"][0]["status"], "cancelled")

    def test_success_is_published_after_the_workflow_summary(self):
        folder, payload = self.fixture(state="completed")
        written = []
        with (
            patch(
                "profile_pipeline.atomic",
                side_effect=lambda path, _: written.append(path.name),
            ),
            patch("execution_journal.source_state", return_value={}),
            patch("execution_journal.register"),
        ):
            workflows.save(folder, payload)
        self.assertLess(
            written.index("workflow-summary.json"), written.index("status.json")
        )

    def test_maternal_paternal_rules_not_copied_into_child_calls(self):
        family.add_link("Mother", "Child", "mother")
        family.add_link("Father", "Child", "father")
        r = workflows.parent_origin("Child")
        self.assertEqual(r["maternal_line"], ["Child", "Mother"])
        self.assertEqual(r["paternal_line"], ["Child", "Father"])
        self.assertEqual(r["loci"], [])
        self.assertIn("daughters normally do not inherit Y", r["rules"]["Y"])

    def index_fixture(self, person, fid, state, gt, position=100, chrom="1"):
        with contextlib.closing(source_store.connect(person)) as db, db:
            db.execute(
                "INSERT OR IGNORE INTO batches(id,provider,label) VALUES('batch','test','synthetic')"
            )
            db.execute(
                "INSERT OR IGNORE INTO blobs(sha256,stored_rel,bytes,kind) VALUES('fixture','fixture.vcf',0,'VCF')"
            )
            db.execute(
                "INSERT OR IGNORE INTO files(id,batch_id,sha256,index_state) VALUES(?,'batch','fixture',?)",
                (fid, state),
            )
            db.execute(
                """INSERT INTO calls(file_id,sample,build,chrom,pos,ref,alt,gt,dp,gq,filter)
                   VALUES(?, 'sample', 'GRCh38', ?, ?, 'A', 'G', ?, '30', '60', 'PASS')""",
                (fid, chrom, position, gt),
            )

    def test_variant_index_rejects_a_concurrent_writer_and_recovers_on_retry(self):
        from durable_store import exclusive_file

        path = self.root / "truncated.vcf"
        header = (
            "##fileformat=VCFv4.2\n##reference=GRCh38\n"
            "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tA\tB\n"
        )
        row = "1\t100\trsFixture\tA\tG\t60\tPASS\t.\tGT\t0/1"
        path.write_text(header + row + "\n")
        self.index_fixture("Child", "file", "Incomplete", "0/1")
        source = {
            "id": "file",
            "path": str(path),
            "kind": "VCF",
            "declared_build": "GRCh38",
        }
        lock = source_store.folder("Child") / "file.variant-index.lock"
        with patch.object(source_store, "listing", return_value=[source]):
            with (
                exclusive_file(lock),
                self.assertRaises(BlockingIOError),
            ):
                source_store.index_vcfs("Child", [path], log=lambda _: None)
            with self.assertRaisesRegex(ValueError, "declared sample columns"):
                source_store.index_vcfs("Child", [path], log=lambda _: None)
            with contextlib.closing(source_store.connect("Child")) as db:
                self.assertEqual(
                    db.execute("SELECT index_state FROM files").fetchone()[0],
                    "Incomplete",
                )
            path.write_text(header + row + "\t1/1\n")

            def growing_source(_):
                with path.open("a", encoding="utf-8") as stream:
                    stream.write("\n")

            with self.assertRaisesRegex(ValueError, "VCF changed while indexing"):
                source_store.index_vcfs("Child", [path], log=growing_source)
            summary = source_store.index_vcfs("Child", [path, path], log=lambda _: None)
            self.assertEqual(len(summary), 1)
            self.assertEqual(summary[0]["variant_rows"], 1)
            with contextlib.closing(source_store.connect("Child")) as db:
                self.assertEqual(
                    db.execute("SELECT count(*) FROM calls").fetchone()[0], 2
                )

    def test_locus_does_not_return_partially_indexed_calls(self):
        self.index_fixture("Child", "pending", "Incomplete", "0/1")
        source = {
            "id": "pending",
            "measurement": "Measured",
            "qc_color": "green",
            "sha256": "test",
            "original_name": "example.vcf",
        }
        with patch.object(source_store, "listing", return_value=[source]):
            result = family.locus("Child", "GRCh38", "1", 100)
            self.assertNotIn("alleles", result)
            with contextlib.closing(source_store.connect("Child")) as db, db:
                db.execute("UPDATE files SET index_state='Complete' WHERE id='pending'")
            self.assertEqual(
                family.locus("Child", "GRCh38", "1", 100)["alleles"], ["A", "G"]
            )
            with contextlib.closing(source_store.connect("Child")) as db, db:
                db.execute("INSERT INTO file_tombstones(file_id) VALUES('pending')")
            self.assertNotIn("alleles", family.locus("Child", "GRCh38", "1", 100))

    def test_trio_only_unambiguous_high_quality_autosomal_alleles(self):
        family.add_link("Mother", "Child", "mother")
        family.add_link("Father", "Child", "father")
        for pid, gt in [("Mother", "0/0"), ("Father", "1/1"), ("Child", "0/1")]:
            self.index_fixture(pid, pid, "Complete", gt)
            self.index_fixture(pid, pid, "Complete", gt, position=101, chrom="Y")
            self.index_fixture(pid, pid, "Complete", None, position=102)
            self.index_fixture(pid, "pending", "Incomplete", "1/1")

        def listing(pid):
            return [
                {"id": fid, "measurement": "Measured", "qc_color": "orange"}
                for fid in (pid, "pending")
            ]

        with (
            patch.object(source_store, "listing", side_effect=listing),
            patch("execution_journal.source_state", return_value={}),
        ):
            r = workflows.parent_origin("Child")
        self.assertEqual(len(r["loci"]), 1)
        self.assertEqual(r["loci"][0]["maternal_allele"], "A")
        self.assertEqual(r["loci"][0]["paternal_allele"], "G")


if __name__ == "__main__":
    unittest.main()
