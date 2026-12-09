import unittest, tempfile, json, os, hashlib
from pathlib import Path
from unittest.mock import patch
import result_cache as rc


class ResultCacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.task = {
            "id": "compare",
            "kind": "analysis",
            "fields": [{"key": k, "kind": "file"} for k in ["a", "b", "reference"]],
        }
        self.values = {}
        for name in ["a", "b", "reference"]:
            p = self.root / (name + ".txt")
            p.write_text(name)
            self.values[name] = str(p)
        self.values["threshold"] = "7"
        self.folder = self.root / "Projects/Launcher/P1/run1"
        (self.folder / "Results").mkdir(parents=True)
        (self.folder / "Results/report.txt").write_text("result")
        (self.folder / "inputs.json").write_text(
            json.dumps(
                {
                    "inputs": self.values,
                    "result_identity": rc.fingerprint(
                        self.root, "P1", self.task, self.values
                    ),
                }
            )
        )
        rc.seal(self.folder)
        self.history = [{"task": "compare", "job": "run1", "status": "Complete"}]

    def tearDown(self):
        self.tmp.cleanup()

    def lookup(self, values=None, person="P1", history=None):
        return rc.lookup(
            self.root,
            person,
            self.task,
            values or self.values,
            self.history if history is None else history,
        )

    def test_fastp_jobs_seal_the_corrected_input_recipe(self):
        for name in ("fastq_qc", "fastq_report"):
            task = dict(self.task, id=name)
            with self.subTest(task=name):
                current = rc.fingerprint(self.root, "P1", task, self.values)
                legacy = dict(current["state"])
                legacy.pop("fastp_recipe")
                old_key = hashlib.sha256(
                    json.dumps(legacy, sort_keys=True, ensure_ascii=False).encode()
                ).hexdigest()
                (self.folder / "inputs.json").write_text(
                    json.dumps(
                        {
                            "inputs": self.values,
                            "result_identity": {"complete": True, "key": old_key},
                        }
                    )
                )
                history = [dict(self.history[0], task=name)]
                self.assertFalse(
                    rc.lookup(self.root, "P1", task, self.values, history)["verified"]
                )
                (self.folder / "inputs.json").write_text(
                    json.dumps({"inputs": self.values, "result_identity": current})
                )
                self.assertTrue(
                    rc.lookup(self.root, "P1", task, self.values, history)["verified"]
                )

    def test_same_selection_reuses(self):
        self.assertTrue(self.lookup()["verified"])

    def test_running_job_with_null_finished_does_not_break_cached_lookup(self):
        complete = dict(self.history[0], finished="2026-11-05T10:00:00")
        running = {
            "job": "intake_pending",
            "task": "batch_intake",
            "status": "Running",
            "started": "2026-11-05T11:00:00",
            "finished": None,
        }
        self.assertTrue(self.lookup(history=[complete, running])["verified"])

    def test_missing_job_timestamps_do_not_break_lookup(self):
        complete = dict(self.history[0], finished="2026-11-05T10:00:00")
        missing = {
            "job": "pending",
            "task": "batch_intake",
            "status": "Failed",
            "started": None,
            "finished": None,
        }
        self.assertTrue(self.lookup(history=[complete, missing])["verified"])

    def test_different_parent_pair_initial_run(self):
        p = self.root / "mother.txt"
        p.write_text("mother")
        self.assertEqual(
            self.lookup(dict(self.values, a=str(p)))["status"], "first_run"
        )

    def test_parameter_and_reference_change(self):
        self.assertFalse(self.lookup(dict(self.values, threshold="8"))["verified"])
        Path(self.values["reference"]).write_text("newreference")
        self.assertFalse(self.lookup()["verified"])

    def test_profiles_do_not_cross(self):
        self.assertFalse(self.lookup(person="P2")["verified"])

    def test_failed_or_missing_result_never_complete(self):
        self.assertFalse(
            self.lookup(history=[dict(self.history[0], status="Failed")])["verified"]
        )
        (self.folder / "Results/report.txt").unlink()
        self.assertFalse(self.lookup()["verified"])

    def test_source_change_is_not_reused(self):
        Path(self.values["b"]).write_text("changed")
        self.assertFalse(self.lookup()["verified"])

    def test_plink_cache_follows_the_selected_companion_files(self):
        path = self.root / "cohort.pgen"
        path.write_bytes(b"synthetic PLINK file")
        samples = path.with_suffix(".psam")
        variants = path.with_suffix(".pvar")
        samples.write_text("synthetic samples")
        variants.write_text("synthetic variants")

        def identity():
            return rc.fingerprint(
                self.root, "P1", self.task, dict(self.values, a=str(path))
            )

        original = identity()
        self.assertTrue(original["complete"])
        samples.write_text("changed samples")
        self.assertNotEqual(identity()["key"], original["key"])
        compressed = path.with_suffix(".pvar.zst")
        before_switch = identity()
        compressed.write_bytes(b"synthetic compressed variants")
        self.assertNotEqual(identity()["key"], before_switch["key"])
        with_compressed = identity()
        variants.write_text("unused plain variant file")
        self.assertEqual(identity()["key"], with_compressed["key"])
        external_index = path.with_name(path.name + ".pgi")
        external_index.write_bytes(b"first")
        with_index = identity()
        self.assertNotEqual(with_index["key"], with_compressed["key"])
        original_stamp = external_index.stat()
        external_index.write_bytes(b"other")
        os.utime(
            external_index, ns=(original_stamp.st_atime_ns, original_stamp.st_mtime_ns)
        )
        self.assertNotEqual(identity()["key"], with_index["key"])
        samples.unlink()
        self.assertFalse(identity()["complete"])

    def test_new_optional_variant_index_changes_cache_identity(self):
        source = self.root / "example.vcf.gz"
        source.write_bytes(b"synthetic fixture")
        selection = dict(self.values, a=str(source))
        original = rc.fingerprint(self.root, "P1", self.task, selection)
        Path(str(source) + ".tbi").write_bytes(b"synthetic index")
        updated = rc.fingerprint(self.root, "P1", self.task, selection)
        self.assertTrue(updated["complete"])
        self.assertNotEqual(updated["key"], original["key"])

    def test_compressed_reference_indexes_change_cache_identity(self):
        source = self.root / "reference.fa.bgz"
        source.write_bytes(b"synthetic fixture")
        selection = dict(self.values, reference=str(source))
        initial = rc.fingerprint(self.root, "P1", self.task, selection)
        for extension in (".fai", ".gzi"):
            index = source.with_name(source.name + extension)
            index.write_bytes(b"synthetic index")
            updated = rc.fingerprint(self.root, "P1", self.task, selection)
            self.assertTrue(updated["complete"])
            self.assertNotEqual(updated["key"], initial["key"])
            index.unlink()
            self.assertEqual(
                rc.fingerprint(self.root, "P1", self.task, selection)["key"],
                initial["key"],
            )

    def test_existing_unrelated_import_does_not_change_explicit_selection(self):
        (self.root / "new-unselected.vcf").write_text("new")
        self.assertTrue(self.lookup()["verified"])

    def test_changed_recipe_needs_run(self):
        self.task["method_version"] = "2"
        self.assertFalse(self.lookup()["verified"])

    def test_application_update_does_not_reuse_an_old_tool_run(self):
        with patch.object(rc, "APP_VERSION", "next fixture release"):
            self.assertFalse(self.lookup()["verified"])

    def test_actions_not_reused(self):
        self.task["id"] = "import"
        self.assertEqual(self.lookup()["status"], "action")

    def test_same_size_source_edit_with_restored_timestamp_is_not_reused(self):
        path = Path(self.values["a"])
        changed = path.stat()
        path.write_text("x")
        os.utime(path, ns=(changed.st_atime_ns, changed.st_mtime_ns))
        self.assertFalse(self.lookup()["verified"])

    def test_hashes_a_hardlinked_file_once_per_fingerprint(self):
        source = self.root / "quality"
        source.mkdir()
        original = source / "first.txt"
        payload = b"synthetic quality report"
        original.write_bytes(payload)
        (source / "second.txt").hardlink_to(original)
        task = self.task | {"fields": [{"key": "folder", "kind": "folder"}]}
        values = {"folder": str(source)}
        with patch.object(rc.hashlib, "sha256", wraps=hashlib.sha256) as digest:
            current = rc.fingerprint(self.root, "P1", task, values)
        calls = [call for call in digest.call_args_list if call.args == (payload,)]
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(current["state"]["files"]), 2)
        self.assertTrue(current["complete"])
        old = original.stat()
        original.write_bytes(b"X" * len(payload))
        os.utime(original, ns=(old.st_atime_ns, old.st_mtime_ns))
        changed = rc.fingerprint(self.root, "P1", task, values)
        self.assertNotEqual(current["key"], changed["key"])

    def test_same_size_output_edit_with_restored_timestamp_is_not_reused(self):
        path = self.folder / "Results/report.txt"
        changed = path.stat()
        path.write_text("edited")
        os.utime(path, ns=(changed.st_atime_ns, changed.st_mtime_ns))
        self.assertFalse(self.lookup()["verified"])

    def test_replaced_large_output_with_old_timestamp_is_not_reused(self):
        path = self.folder / "Results/report.txt"
        with patch.object(rc, "HASH_LIMIT", 1):
            before = rc._file_state(path)
            replacement = path.with_suffix(".replacement")
            replacement.write_bytes(b"!" * before["bytes"])
            os.utime(replacement, ns=(before["mtime_ns"], before["mtime_ns"]))
            replacement.replace(path)
            self.assertFalse(rc.outputs_unchanged(self.folder, {path.name: before}))

    def test_added_output_is_not_attributed_to_the_old_analysis(self):
        (self.folder / "Results/added.txt").write_text("added")
        self.assertFalse(self.lookup()["verified"])

    def test_result_reuses_legacy_inventory_with_matching_safe_outputs(self):
        path = self.folder / "Results/report.txt"
        info = path.stat()
        self.assertTrue(
            rc.sealed_outputs_unchanged(
                self.folder,
                {
                    "schema": 1,
                    "files": [
                        {
                            "name": "report.txt",
                            "bytes": info.st_size,
                            "mtime_ns": info.st_mtime_ns,
                        }
                    ],
                },
            )
        )

    def test_duplicate_manifest_paths_cannot_be_verified(self):
        path = self.folder / "result-seal.json"
        data = json.loads(path.read_bytes())
        data["files"] *= 2
        path.write_text(json.dumps(data))
        self.assertFalse(self.lookup()["verified"])

    def test_malformed_status_record_does_not_hide_valid_cached_job(self):
        broken = self.folder.parent / "broken"
        broken.mkdir()
        (broken / "status.json").write_text("[]")
        self.assertTrue(self.lookup()["verified"])

    def test_unmanaged_folder_is_ignored_when_discovering_cached_jobs(self):
        folder = self.folder.parent / "unmanaged.job"
        folder.mkdir()
        (folder / "status.json").write_text(
            json.dumps(dict(self.history[0], finished="2026-12-05")), encoding="utf-8"
        )
        self.assertTrue(self.lookup()["verified"])

    def test_new_seal_cannot_verify_a_small_output_without_its_hash(self):
        path = self.folder / "result-seal.json"
        data = json.loads(path.read_bytes())
        data["files"][0].pop("sha256")
        path.write_text(json.dumps(data))
        self.assertFalse(self.lookup()["verified"])

    def test_oversized_cache_metadata_cannot_be_reused(self):
        with patch.object(rc, "METADATA_LIMIT", 256):
            self.assertFalse(self.lookup()["verified"])

    def test_recheck_that_cannot_finish_is_not_treated_as_an_exact_match(self):
        state = rc.fingerprint(self.root, "P1", self.task, self.values)
        with patch.object(
            rc, "fingerprint", side_effect=[state, state | {"complete": False}]
        ):
            self.assertFalse(self.lookup()["verified"])

    def test_folder_scan_with_too_many_empty_directories_is_incomplete(self):
        reference = self.root / "reference"
        reference.mkdir()
        for name in ("a", "b", "c"):
            (reference / name).mkdir()
        fields = [{"key": "index", "kind": "folder"}]
        with patch.object(rc, "MAX_INVENTORY", 2):
            state = rc.fingerprint(
                self.root,
                "P1",
                self.task | {"fields": fields},
                {"index": str(reference)},
            )
        self.assertFalse(state["complete"])

    def test_linked_output_cannot_be_reused_when_sealing_ordinary_files(self):
        target = self.root / "external.txt"
        target.write_text("synthetic local marker")
        link = self.folder / "Results/link.txt"
        try:
            link.symlink_to(target)
        except OSError:
            self.skipTest("Symlink creation is unavailable")
        rc.seal(self.folder)
        self.assertFalse(self.lookup()["verified"])
        self.assertEqual(target.read_text(), "synthetic local marker")


if __name__ == "__main__":
    unittest.main()
