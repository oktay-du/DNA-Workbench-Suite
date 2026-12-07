"""Profile-scoped report metadata cache and source-cited local query."""

import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import report_meta_access
import report_metadata
import suite_api
from command_bus import invoke


def write_report(root, person, job, task):
    folder = root / "Projects" / "Launcher" / person / job / "Results"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "local-analysis-report.json").write_text(
        json.dumps(
            {
                "person": person,
                "task": task,
                "job": job,
                "artifacts": [{"name": "summary.txt", "bytes": 4}],
            }
        ),
        encoding="utf-8",
    )


class ReportMetaAccessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = report_meta_access.ReportMetaCache()
        write_report(self.root, "Alex", "job_a", "vcf_qc")
        write_report(self.root, "Robin", "job_r", "mito")

    def tearDown(self):
        self.tmp.cleanup()

    def test_first_read_miss_then_cache_hit(self):
        with patch.object(
            report_metadata, "read", wraps=report_metadata.read
        ) as reader:
            first = self.store.cached_read(self.root, "Alex", backend="python")
            second = self.store.cached_read(self.root, "Alex", backend="python")
        self.assertEqual(first["cache"], "miss")
        self.assertEqual(second["cache"], "hit")
        self.assertEqual(second["reports"], first["reports"])
        self.assertEqual(reader.call_count, 1)
        self.assertEqual(first["backend"], "python")

    def test_environment_reader_switch_does_not_reuse_the_previous_backend(self):
        with patch.dict(os.environ, {"DNA_REPORT_META_BACKEND": "python"}):
            first = self.store.cached_read(self.root, "Alex")
        with patch.dict(os.environ, {"DNA_REPORT_META_BACKEND": "rust"}):
            with patch.object(report_metadata, "binary_path", return_value=None):
                with self.assertRaisesRegex(
                    report_metadata.ReportMetaError, "Rust report reader"
                ):
                    self.store.cached_read(self.root, "Alex")
        self.assertEqual(first["backend"], "python")

    def test_same_size_large_edit_with_restored_timestamp_changes_revision(self):
        report = (
            self.root
            / "Projects/Launcher/Alex/job_a/Results/local-analysis-report.json"
        )
        raw = report.read_bytes()
        raw += b" " * 70_000
        report.write_bytes(raw)
        before = self.store.cached_read(self.root, "Alex", backend="python")
        times = report.stat()
        report.write_bytes(raw.replace(b"vcf_qc", b"qc_new"))
        os.utime(report, ns=(times.st_atime_ns, times.st_mtime_ns))
        after = self.store.cached_read(self.root, "Alex", backend="python")
        self.assertNotEqual(before["revision"], after["revision"])
        self.assertEqual(after["reports"][0]["task"], "qc_new")

    def test_removed_workspace_cannot_reuse_an_empty_cache_entry(self):
        empty = self.root / "empty"
        empty.mkdir()
        self.store.cached_read(empty, "Alex", backend="python")
        empty.rmdir()
        with self.assertRaisesRegex(report_metadata.ReportMetaError, "Workspace root"):
            self.store.cached_read(empty, "Alex", backend="python")

    def test_reader_retries_once_if_reports_change_mid_read(self):
        actual = report_metadata.read
        calls = []

        def read(root, person, backend=None):
            value = actual(root, person, backend)
            calls.append(value)
            if len(calls) == 1:
                write_report(self.root, "Alex", "job_a", "updated")
            return value

        with patch.object(report_metadata, "read", side_effect=read):
            result = self.store.cached_read(self.root, "Alex", backend="python")
        self.assertEqual(len(calls), 2)
        self.assertEqual(result["reports"][0]["task"], "updated")

    def test_continuous_changes_do_not_cache_an_inconsistent_revision(self):
        with patch.object(
            report_meta_access, "revision", side_effect=["a", "b", "b", "c"]
        ):
            with self.assertRaisesRegex(
                report_metadata.ReportMetaError, "changed during reading"
            ):
                self.store.cached_read(self.root, "Alex", backend="python")
        self.assertEqual(
            self.store.cached_read(self.root, "Alex", backend="python")["cache"], "miss"
        )

    def test_precancelled_stream_does_not_read_metadata(self):
        stop = threading.Event()
        stop.set()
        with patch.object(report_meta_access, "cached_read") as reader:
            result = report_meta_access.stream(
                self.root, "Alex", "Report?", cancel=stop
            )
        reader.assert_not_called()
        self.assertEqual([row["event"] for row in result], ["cancelled"])

    def test_cancelling_after_the_last_token_does_not_emit_done(self):
        stop = threading.Event()
        stream = report_meta_access.stream_events(
            self.root, "Alex", "Report?", backend="python", cancel=stop
        )
        for event in stream:
            if event.get("text", "").endswith("not a confirmed fact."):
                stop.set()
                break
        self.assertEqual([row["event"] for row in stream], ["cancelled"])

    def test_changed_report_replaces_the_cached_document(self):
        first = self.store.cached_read(self.root, "Alex", backend="python")
        write_report(self.root, "Alex", "job_a", "pharmcat")
        third = self.store.cached_read(self.root, "Alex", backend="python")
        self.assertEqual(first["cache"], "miss")
        self.assertEqual(third["cache"], "miss")
        self.assertNotEqual(third["revision"], first["revision"])
        self.assertEqual(third["reports"][0]["task"], "pharmcat")

    def test_profiles_do_not_share_cached_metadata(self):
        alex = self.store.cached_read(self.root, "Alex", backend="python")
        robin = self.store.cached_read(self.root, "Robin", backend="python")
        alex_again = self.store.cached_read(self.root, "Alex", backend="python")
        self.assertEqual(alex_again["cache"], "hit")
        self.assertEqual(alex_again["reports"][0]["task"], "vcf_qc")
        self.assertEqual(robin["reports"][0]["task"], "mito")
        self.assertNotEqual(alex["revision"], robin["revision"])

    def test_local_query_cites_the_cached_report(self):
        answer = report_meta_access.ask(
            self.root,
            "Alex",
            "Which report is available?",
            backend="python",
            store=self.store,
        )
        self.assertEqual(answer["adapter"], "local-report-metadata")
        self.assertEqual(answer["cache"], "miss")
        self.assertEqual(
            answer["sources"],
            [
                {
                    "person": "Alex",
                    "job": "job_a",
                    "task": "vcf_qc",
                    "completed": None,
                }
            ],
        )
        self.assertIn("job_a (vcf_qc)", answer["answer"])
        self.assertIn("not a diagnosis", answer["answer"])
        again = report_meta_access.ask(
            self.root,
            "Alex",
            "Show the source again",
            backend="python",
            store=self.store,
        )
        self.assertEqual(again["cache"], "hit")
        self.assertEqual(again["sources"], answer["sources"])
        other = report_meta_access.ask(
            self.root, "Robin", "Show the source", backend="python", store=self.store
        )
        self.assertEqual(other["sources"][0]["job"], "job_r")
        self.assertNotEqual(other["sources"], answer["sources"])

    def test_symlink_replacement_changes_the_revision(self):
        job = self.root / "Projects" / "Launcher" / "Alex" / "job_link"
        job.mkdir()
        first_target = self.root / "first.json"
        second_target = self.root / "second.json"
        first_target.write_text('{"person":"Alex"}', encoding="utf-8")
        second_target.write_text('{"person":"Other"}', encoding="utf-8")
        link = job / "Results"
        link.symlink_to(first_target, target_is_directory=False)
        before = report_meta_access.revision(self.root, "Alex")
        link.unlink()
        link.symlink_to(second_target, target_is_directory=False)
        after = report_meta_access.revision(self.root, "Alex")
        self.assertNotEqual(before, after)

    def test_large_or_unreadable_reports_do_not_fail_the_fingerprint(self):
        report = (
            self.root
            / "Projects"
            / "Launcher"
            / "Alex"
            / "job_a"
            / "Results"
            / "local-analysis-report.json"
        )
        report.write_bytes(b"x" * (report_metadata.MAX_BYTES + 1))
        original = Path.open

        def guarded(self, *args, **kwargs):
            if self.stat().st_size > report_metadata.MAX_BYTES:
                raise AssertionError("read")
            return original(self, *args, **kwargs)

        with patch.object(Path, "open", guarded):
            stamped = report_meta_access.revision(self.root, "Alex")
        self.assertTrue(stamped)
        report.write_text(
            '{"person":"Alex","task":"vcf_qc","job":"job_a"}', encoding="utf-8"
        )
        with patch.object(Path, "open", side_effect=OSError("denied")):
            self.assertTrue(report_meta_access.revision(self.root, "Alex"))

    def test_profile_symlink_is_not_followed(self):
        projects = self.root / "Projects"
        moved = self.root / "moved-projects"
        projects.rename(moved)
        projects.symlink_to(moved, target_is_directory=True)
        before = report_meta_access.revision(self.root, "Alex")
        hidden = moved / "Launcher" / "Alex" / "job_a" / "Results"
        (hidden / "local-analysis-report.json").write_text(
            '{"person":"Alex","task":"changed","job":"job_a"}', encoding="utf-8"
        )
        after = report_meta_access.revision(self.root, "Alex")
        self.assertEqual(before, after)
        projects.unlink()
        projects.symlink_to(self.root / "elsewhere", target_is_directory=True)
        self.assertNotEqual(report_meta_access.revision(self.root, "Alex"), before)

    def test_unusual_symlink_targets_still_stamp(self):
        base = self.root / "Projects" / "Launcher" / "Alex"
        (base / "job_nl").symlink_to("placeholder-nl")
        (base / "job_raw").symlink_to("placeholder-raw")
        real = os.readlink

        def newline_target(path, *args, **kwargs):
            if Path(path).name == "job_nl":
                return "one\ntwo"
            return real(path, *args, **kwargs)

        def raw_target(path, *args, **kwargs):
            if Path(path).name == "job_nl":
                return "one\ntwo"
            if Path(path).name == "job_raw":
                return "\udcff"
            return real(path, *args, **kwargs)

        with patch.object(
            report_meta_access.os, "readlink", side_effect=newline_target
        ):
            stamped = report_meta_access.revision(self.root, "Alex")
        with patch.object(report_meta_access.os, "readlink", side_effect=raw_target):
            again = report_meta_access.revision(self.root, "Alex")
        self.assertNotEqual(again, stamped)
        self.assertTrue(again)

    def test_command_uses_the_profile_cache(self):
        with (
            patch.object(suite_api, "ROOT", self.root),
            patch.object(
                suite_api, "checked_person", side_effect=lambda person: person
            ),
            patch.object(report_meta_access, "cache", return_value=self.store),
        ):
            first = invoke("reports:metadata", {"person": "Alex"})
            cited = invoke(
                "reports:ask", {"person": "Alex", "question": "List report sources"}
            )
        self.assertEqual(first["cache"], "miss")
        self.assertEqual(cited["cache"], "hit")
        self.assertEqual(cited["sources"][0]["person"], "Alex")

    def test_stream_keeps_profiles_apart_and_marks_guesses(self):
        alex = report_meta_access.stream(
            self.root,
            "Alex",
            "What do the reports say?",
            backend="python",
            store=self.store,
        )
        robin = report_meta_access.stream(
            self.root,
            "Robin",
            "What do the reports say?",
            backend="python",
            store=self.store,
        )
        alex_done = alex[-1]
        robin_done = robin[-1]
        self.assertEqual(alex_done["event"], "done")
        self.assertFalse(alex_done["confirmed"])
        self.assertEqual(alex_done["kind"], "model_guess")
        self.assertEqual(alex_done["actions"], [])
        self.assertEqual([item["job"] for item in alex_done["sources"]], ["job_a"])
        self.assertEqual([item["job"] for item in robin_done["sources"]], ["job_r"])
        self.assertTrue(any(event["event"] == "token" for event in alex))
        self.assertEqual(
            "".join(event["text"] for event in alex if event["event"] == "token"),
            alex_done["answer"],
        )
        self.assertNotIn("job_r", alex_done["answer"])
        with self.assertRaises(report_metadata.ReportMetaError) as raised:
            report_meta_access.stream(
                self.root, "Alex", "   ", backend="python", store=self.store
            )
        self.assertEqual(raised.exception.code, "empty_question")
        cancel = threading.Event()
        cancel.set()
        cancelled = report_meta_access.stream(
            self.root, "Alex", "Stop", backend="python", store=self.store, cancel=cancel
        )
        self.assertEqual(cancelled[-1]["event"], "cancelled")
