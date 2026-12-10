import importlib
import os
import unittest, tempfile, contextlib, sqlite3, json
from pathlib import Path
from unittest.mock import Mock, patch
import family, source_store, suite_api, person_profile, profile_identity, profile_transfer, profile_documents


import profile_memory
import report_metadata


class ProfileTransferTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_database_restore_cancel_rolls_back_rows_already_staged(self):
        source_root = self.base / "source"
        stage = self.base / "stage"
        person = "Synthetic"
        with (
            contextlib.closing(source_store.connect(person, root=source_root)) as db,
            db,
        ):
            db.executemany(
                "INSERT INTO blobs VALUES (?,?,?,?,?,?)",
                (
                    (f"{i:064x}", f"Profiles/{person}/{i}.txt", 1, "Report", "", "[]")
                    for i in range(1025)
                ),
            )
        incoming = source_store.folder(person, root=source_root) / "sources.sqlite"
        cancel = Mock(side_effect=(False, True))
        with self.assertRaisesRegex(InterruptedError, "database restore cancelled"):
            profile_transfer.safe_database(
                incoming, stage, {person: person}, str(source_root), {}, cancel=cancel
            )
        self.assertEqual(cancel.call_count, 2)
        with contextlib.closing(source_store.connect(person, root=stage)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM blobs").fetchone()[0], 0)

    def test_transfer_state_retries_a_temporarily_locked_windows_destination(self):
        status = self.base / "status.json"
        profile_transfer.atomic(status, {"status": "Running"})
        replace = os.replace

        def transient(source, destination):
            if mocked.call_count == 1:
                raise PermissionError("Temporary sharing violation")
            return replace(source, destination)

        with patch("durable_store.os.replace", side_effect=transient) as mocked:
            profile_transfer.atomic(status, {"status": "Complete"})
        self.assertEqual(mocked.call_count, 2)
        self.assertEqual(profile_transfer.read_status(self.base)["status"], "Complete")

    def test_job_read_recovers_completed_transfer_after_old_status_write_failure(self):
        import profile_files

        with (
            self.workspace("recovered") as root,
            patch.object(profile_files, "root", return_value=root),
        ):
            job = "transfer_20261205_synthetic"
            folder = profile_transfer.base() / job
            profile_transfer.atomic(
                folder / "status.json", {"person": "Synthetic", "status": "Running"}
            )
            self.assertEqual(profile_transfer.read_status(folder)["status"], "Running")
            with self.assertRaisesRegex(ValueError, "running/queued"):
                profile_files.busy("Synthetic")
            profile_transfer.atomic(
                folder / "Results/result.json", {"status": "applied"}
            )
            result = suite_api.dispatch("job", {"person": "Synthetic", "job": job})
            self.assertEqual(result["status"]["status"], "Complete")
            self.assertEqual(profile_transfer.jobs()[0]["status"], "Complete")
            profile_files.busy("Synthetic")
            self.assertEqual(
                json.loads((folder / "status.json").read_text())["status"], "Running"
            )

    def test_failed_transfer_launch_does_not_leave_a_running_job(self):
        with self.workspace("launch-failed"):
            with patch.object(
                profile_transfer.subprocess,
                "Popen",
                side_effect=OSError("Synthetic failure"),
            ):
                with self.assertRaisesRegex(OSError, "Synthetic failure"):
                    profile_transfer.submit("export", {"person": "Synthetic"})
            status = profile_transfer.jobs()[0]
        self.assertEqual(status["status"], "Failed")
        self.assertEqual(status["error"], "Synthetic failure")

    def test_exited_transfer_without_result_is_persisted_as_failed(self):
        with self.workspace("unexpected-exit"):
            worker = Mock(poll=Mock(return_value=7))
            with patch.object(
                profile_transfer.subprocess, "Popen", return_value=worker
            ):
                submitted = profile_transfer.submit("export", {"person": "Synthetic"})
            path = profile_transfer.base() / submitted["job"]
            result = profile_transfer.read_status(path)
            self.assertNotIn(path, profile_transfer._WORKERS)
            self.assertEqual(
                json.loads((path / "status.json").read_bytes())["status"], "Failed"
            )
        self.assertIn("code 7", result["error"])

    def test_truncated_result_does_not_recover_an_unfinished_transfer_as_complete(self):
        profile_transfer.atomic(self.base / "status.json", {"status": "Running"})
        results = self.base / "Results"
        results.mkdir()
        (results / "result.json").write_text("{", encoding="utf-8")
        self.assertEqual(profile_transfer.read_status(self.base)["status"], "Running")

    def test_previously_cancelled_transfer_does_not_call_file_manager(self):
        request = self.base / "request.json"
        profile_transfer.atomic(
            request, {"kind": "manager_apply", "args": {"person": "Synthetic"}}
        )
        profile_transfer.atomic(self.base / "status.json", {"status": "Running"})
        (self.base / "abbrechen.request").touch()
        with patch("profile_files.apply") as apply:
            profile_transfer.worker(request)
        apply.assert_not_called()
        self.assertEqual(profile_transfer.read_status(self.base)["status"], "Cancelled")

    def test_recovered_import_reports_the_assigned_profile(self):
        profile_transfer.atomic(
            self.base / "status.json",
            {"status": "Running", "task": "profile_import", "person": "Original"},
        )
        profile_transfer.atomic(
            self.base / "Results" / "result.json", {"person": "Imported"}
        )
        result = profile_transfer.read_status(self.base)
        self.assertEqual(result["status"], "Complete")
        self.assertEqual(result["target_person"], "Imported")

    def test_transfer_progress_write_does_not_discard_a_completed_operation(self):
        request = self.base / "request.json"
        profile_transfer.atomic(request, {"kind": "export", "args": {"person": "Demo"}})
        profile_transfer.atomic(self.base / "status.json", {"status": "Running"})
        write = profile_transfer.atomic

        def transient(path, value):
            if value.get("activity") == "Copying" and path.name == "status.json":
                raise PermissionError("Synthetic sharing violation")
            write(path, value)

        def export(person, destination, log, cancel):
            log("Copying")
            return {"person": person}

        with (
            patch.object(profile_transfer, "atomic", side_effect=transient),
            patch.object(profile_transfer, "export_profile", side_effect=export),
        ):
            profile_transfer.worker(request)
        result = profile_transfer.read_status(self.base)
        self.assertEqual(result["status"], "Complete")
        self.assertEqual(
            json.loads((self.base / "Results" / "result.json").read_bytes()),
            {"person": "Demo"},
        )

    @contextlib.contextmanager
    def workspace(self, name):
        root = self.base / name
        root.mkdir(exist_ok=True)
        with contextlib.ExitStack() as stack:
            for mod in (family, source_store, suite_api, profile_transfer):
                stack.enter_context(patch.object(mod, "ROOT", root))
            stack.enter_context(patch.object(family, "DB", root / "family.sqlite"))
            yield root

    def create(self):
        p = source_store.new_person("Alex Test")
        with family.connect() as db:
            db.execute("INSERT INTO people VALUES(?,?,0)", (p, "Alex Test"))
        person_profile.save(
            p,
            {
                "name": "Alex Test",
                "birth_date": "2000-01-01",
                "notes": "Keep family details",
            },
        )
        source = self.base / "raw.vcf"
        source.write_text(
            "##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tA\n1\t101\trs1\tA\tG\t60\tPASS\t.\tGT\t0/1\n"
        )
        source_store.import_batch(
            p,
            [str(source)],
            "Synthetic",
            "Test",
            storage_mode="copy",
            log=lambda _: None,
        )
        doc = self.base / "report.txt"
        doc.write_text(
            "Lactose intolerance: no symptoms reported.\nThis report is not a diagnosis.\nSex: unknown.\n"
        )
        profile_documents.index_file(
            p, doc, "Example laboratory", "2026-01-01", log=lambda _: None
        )
        profile_documents.add_fact(
            p, "Lactose intolerance", "No symptoms (self-reported)"
        )
        return p

    def test_uuid_stays_after_name_change_and_same_name_is_different_person(self):
        with self.workspace("a"):
            p = self.create()
            uid = person_profile.read(p)["identity"]["uuid"]
            person_profile.save(p, {"name": "Renamed"})
            self.assertEqual(person_profile.read(p)["identity"]["uuid"], uid)
            q = source_store.new_person("Renamed")
            with family.connect() as db:
                db.execute("INSERT INTO people VALUES(?,?,0)", (q, "Renamed"))
            self.assertNotEqual(profile_identity.ensure(q)["uuid"], uid)

    def test_roundtrip_new_workspace_restores_sources_reports_and_uuid(self):
        with self.workspace("a"):
            p = self.create()
            uid = profile_identity.ensure(p)["uuid"]
            profile_memory.save(p, "Synthetic saved exchange", kind="exchange")
            out = profile_transfer.export_profile(
                p, self.base / "backup", log=lambda _: None
            )["folder"]
        with self.workspace("b"):
            check = profile_transfer.check_import(out, log=lambda _: None)
            self.assertFalse(check["conflict"])
            restored = profile_transfer.import_profile(
                out, check["token"], log=lambda _: None
            )
            pid = restored["person"]
            self.assertEqual(profile_identity.ensure(pid)["uuid"], uid)
            self.assertEqual(len(source_store.listing(pid)), 1)
            self.assertTrue(Path(source_store.listing(pid)[0]["path"]).is_file())
            self.assertTrue(profile_documents.search(pid, "lactose"))
            self.assertEqual(len(profile_documents.facts(pid)), 1)
            self.assertEqual(person_profile.read(pid)["notes"], "Keep family details")
            saved = profile_memory.entries(pid)
            self.assertEqual(
                [(row["kind"], row["text"]) for row in saved],
                [("exchange", "Synthetic saved exchange")],
            )

    def test_restored_legacy_profile_retains_report_search_metadata(self):
        with self.workspace("a") as root:
            with family.connect() as db:
                db.execute("INSERT INTO people VALUES('LegacyAlex','Alex Example',1)")
            results = root / "Projects/Launcher/LegacyAlex/job_synthetic/Results"
            results.mkdir(parents=True)
            sidecar = results / "local-analysis-report.json"
            payload = {
                "person": "LegacyAlex",
                "job": "job_synthetic",
                "task": "synthetic",
                "artifacts": [{"name": "original.dat", "bytes": 9}],
            }
            profile_transfer.atomic(sidecar, payload)
            original = b"fixture!?"
            (results / "original.dat").write_bytes(original)
            other = results / "nested" / "local-analysis-report.json"
            other.parent.mkdir()
            profile_transfer.atomic(other, payload)
            backup = Path(
                profile_transfer.export_profile(
                    "LegacyAlex", self.base / "backup", log=lambda _: None
                )["folder"]
            )
            saved_sidecar = backup / "files" / sidecar.relative_to(root)
            saved_bytes = saved_sidecar.read_bytes()
        with self.workspace("b") as root:
            check = profile_transfer.check_import(backup, log=lambda _: None)
            restored = profile_transfer.import_profile(
                backup, check["token"], log=lambda _: None
            )
            person = restored["person"]
            self.assertNotEqual(person, "LegacyAlex")
            document = report_metadata.collect(root, person)
            self.assertEqual(document["errors"], [])
            self.assertEqual(document["reports"][0]["job"], "job_synthetic")
            imported = root / "Projects/Launcher" / person / "job_synthetic/Results"
            self.assertEqual((imported / "original.dat").read_bytes(), original)
            self.assertEqual(
                json.loads((imported / "nested" / other.name).read_bytes()), payload
            )
            self.assertEqual(saved_sidecar.read_bytes(), saved_bytes)
            self.assertEqual(list(profile_transfer.base().glob("stage_*")), [])

    def test_interrupted_copy_does_not_leave_partial_export_or_import(self):
        dest = self.base / "backup"
        with self.workspace("a"):
            person = self.create()
            interrupted = False

            def on_copy(message):
                nonlocal interrupted
                if message.startswith("Verified: "):
                    interrupted = True

            with self.assertRaises(InterruptedError):
                profile_transfer.export_profile(
                    person, dest, log=on_copy, cancel=lambda: interrupted
                )
            self.assertTrue(interrupted)
            self.assertEqual(list(dest.iterdir()), [])
            self.assertEqual(len(source_store.listing(person)), 1)
            backup = profile_transfer.export_profile(person, dest, log=lambda _: None)[
                "folder"
            ]

        with self.workspace("b"):
            check = profile_transfer.check_import(backup, log=lambda _: None)
            prepare_db = profile_transfer.safe_database
            interrupted = False

            def on_stage(*args, **kwargs):
                nonlocal interrupted
                prepare_db(*args, **kwargs)
                interrupted = True

            with patch.object(profile_transfer, "safe_database", side_effect=on_stage):
                with self.assertRaisesRegex(InterruptedError, "before activation"):
                    profile_transfer.import_profile(
                        backup,
                        check["token"],
                        log=lambda _: None,
                        cancel=lambda: interrupted,
                    )
            self.assertTrue(interrupted)
            self.assertEqual(list(profile_transfer.base().glob("stage_*")), [])
            self.assertEqual(family.snapshot()["people"], [])
            self.assertTrue(Path(backup).is_dir())

    def test_existing_uuid_needs_confirm_and_new_local_edit_invalidates_check(self):
        with self.workspace("a"):
            p = self.create()
            out = profile_transfer.export_profile(
                p, self.base / "backup", log=lambda _: None
            )["folder"]
            check = profile_transfer.check_import(out, log=lambda _: None)
            self.assertTrue(check["conflict"])
            with self.assertRaisesRegex(ValueError, "confirmation"):
                profile_transfer.import_profile(out, check["token"], log=lambda _: None)
            person_profile.save(p, {"name": "Newer local name"})
            with self.assertRaisesRegex(ValueError, "changed after preview"):
                profile_transfer.import_profile(
                    out, check["token"], True, log=lambda _: None
                )
            self.assertEqual(person_profile.read(p)["name"], "Newer local name")

    def test_legacy_transfer_without_memory_preserves_local_notes(self):
        with self.workspace("a"):
            p = self.create()
            export = profile_transfer.export_profile(
                p, self.base / "backup", log=lambda _: None
            )
            folder = Path(export["folder"])
            profile_json = folder / "profile.json"
            old_data = json.loads(profile_json.read_text(encoding="utf-8"))
            del old_data["saved_ai_context"]
            profile_transfer.atomic(profile_json, old_data)
            manifest = folder / "profile-transfer.json"
            content = json.loads(manifest.read_text(encoding="utf-8"))
            content["profile_sha256"] = profile_transfer.sha(profile_json)
            profile_transfer.atomic(manifest, content)

            profile_memory.save(p, "Local note after older export")
            check = profile_transfer.check_import(folder, log=lambda _: None)
            profile_transfer.import_profile(
                folder, check["token"], True, log=lambda _: None
            )
            self.assertEqual(
                profile_memory.entries(p)[0]["text"], "Local note after older export"
            )

    def test_memory_edited_after_preview_requires_new_confirmation(self):
        with self.workspace("a"):
            p = self.create()
            profile_memory.save(p, "Saved in the export")
            out = profile_transfer.export_profile(
                p, self.base / "backup", log=lambda _: None
            )["folder"]
            check = profile_transfer.check_import(out, log=lambda _: None)
            profile_memory.save(p, "Written after checking the backup")
            with self.assertRaisesRegex(ValueError, "changed after preview"):
                profile_transfer.import_profile(
                    out, check["token"], True, log=lambda _: None
                )
            self.assertEqual(len(profile_memory.entries(p)), 2)

    def test_explicit_restore_keeps_pre_import_backup_and_family_stubs(self):
        with self.workspace("a"):
            p = self.create()
            q = family.placeholder("Parent Example")
            family.add_link(q, p, "father")
            out = profile_transfer.export_profile(
                p, self.base / "backup", log=lambda _: None
            )["folder"]
            person_profile.save(p, {"name": "Changed"})
            check = profile_transfer.check_import(out, log=lambda _: None)
            result = profile_transfer.import_profile(
                out, check["token"], True, log=lambda _: None
            )
            self.assertTrue(Path(result["pre_import_backup"]["folder"]).is_dir())
            self.assertEqual(person_profile.read(p)["name"], "Alex Test")
            with family.connect() as db:
                self.assertEqual(
                    db.execute("SELECT a FROM links WHERE b=?", (p,)).fetchone()[0], q
                )

    def test_tampering_or_traversal_rejected_before_import(self):
        with self.workspace("a"):
            p = self.create()
            out = Path(
                profile_transfer.export_profile(
                    p, self.base / "backup", log=lambda _: None
                )["folder"]
            )
            m = json.loads((out / "profile-transfer.json").read_text())
            file = out / m["files"][0]["path"]
            file.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "checksum"):
                profile_transfer.check_import(out, log=lambda _: None)
            with self.assertRaises(ValueError):
                profile_transfer.valid_rel("../escape")

    def test_retrieval_is_profile_scoped_with_citations_and_no_automatic_diagnosis(
        self,
    ):
        with self.workspace("a"):
            p = self.create()
            q = family.placeholder("Other person")
            self.assertEqual(profile_documents.search(q, "lactose"), [])
            hits = profile_documents.search(p, "Laktose")
            self.assertTrue(hits)
            self.assertEqual(hits[0]["review"], "unreviewed_extraction")
            self.assertEqual(hits[0]["page"], 1)
            self.assertIn("no symptoms", hits[0]["quote"])
            self.assertEqual(person_profile.read(p).get("lactose_intolerance"), None)

    def test_english_is_default_but_explicit_german_is_kept(self):
        with self.workspace("a"):
            self.assertEqual(suite_api.settings()["language"], "en")
            suite_api.settings({"language": "de", "theme": "dark"})
            self.assertEqual(suite_api.settings()["language"], "de")

    def test_real_pdf_text_is_cited_without_changing_profile_diagnosis(self):
        try:
            importlib.import_module("pypdf")
        except ImportError:
            self.skipTest("Optional PDF reader not installed")
        import sample_data

        samples = self.base / "fixtures"
        sample_data.generate(samples)
        with self.workspace("a"):
            p = self.create()
            result = profile_documents.index_file(
                p,
                samples / "Results/synthetic-provider-report.pdf",
                "SYNTHETIC",
                log=lambda _: None,
            )
            self.assertEqual(result["status"], "indexed")
            hits = profile_documents.search(p, "lactose")
            self.assertTrue(any("Not a human test" in h["quote"] for h in hits))
            self.assertEqual(result["pages"], 1)

    def test_ai_quotes_manual_and_report_evidence_without_model(self):
        import local_ai

        with self.workspace("a"):
            p = self.create()
            with patch.object(local_ai, "ready", return_value=False):
                r = local_ai.chat(
                    {
                        "person": p,
                        "message": "Does this person have lactose intolerance?",
                        "language": "en",
                    }
                )
            self.assertEqual(r["mode"], "cited-local-evidence")
            self.assertIn("report.txt", r["answer"])
            self.assertIn("self-report", r["answer"])
            self.assertIn("not establish actual intolerance", r["answer"])

    def test_ai_sees_completed_analysis_and_pdf_claims_separately(self):
        import local_ai

        with self.workspace("a") as root:
            p = self.create()
            folder = root / "Projects/Launcher" / p / "job_test"
            (folder / "Results").mkdir(parents=True)
            (folder / "status.json").write_text(
                json.dumps(
                    {
                        "job": "job_test",
                        "person": p,
                        "status": "Complete",
                        "task": "pharmcat",
                        "finished": "2026-11-04",
                    }
                )
            )
            (folder / "Results/finding.txt").write_text(
                "Lactose genetic susceptibility prediction: example only, not a clinical diagnosis."
            )
            with patch.object(local_ai, "ready", return_value=False):
                r = local_ai.chat(
                    {
                        "person": p,
                        "message": "What evidence is there about lactose?",
                        "language": "en",
                    }
                )
            self.assertIn("Suite analysis output", r["answer"])
            self.assertIn("Imported report (unreviewed)", r["answer"])
            self.assertIn("no symptoms", r["answer"])

    def test_import_does_not_install_foreign_sqlite_triggers(self):
        with self.workspace("a"):
            p = self.create()
            out = Path(
                profile_transfer.export_profile(
                    p, self.base / "backup", log=lambda _: None
                )["folder"]
            )
            m = json.loads((out / "profile-transfer.json").read_text())
            entry = next(r for r in m["files"] if r["path"].endswith("/sources.sqlite"))
            db = sqlite3.connect(out / entry["path"])
            db.execute(
                "CREATE TRIGGER poison AFTER INSERT ON batches BEGIN DELETE FROM files; END"
            )
            db.commit()
            db.close()
            entry["sha256"] = profile_transfer.sha(out / entry["path"])
            entry["bytes"] = (out / entry["path"]).stat().st_size
            (out / "profile-transfer.json").write_text(json.dumps(m))
        with self.workspace("b"):
            check = profile_transfer.check_import(out, log=lambda _: None)
            r = profile_transfer.import_profile(out, check["token"], log=lambda _: None)
            self.assertEqual(len(source_store.listing(r["person"])), 1)
            db = source_store.connect(r["person"])
            self.assertFalse(
                db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='trigger'"
                ).fetchone()
            )
            db.close()


if __name__ == "__main__":
    unittest.main()
