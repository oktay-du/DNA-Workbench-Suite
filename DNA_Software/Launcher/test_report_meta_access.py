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
        original = Path.read_bytes

        def guarded(self):
            if self.stat().st_size > report_metadata.MAX_BYTES:
                raise AssertionError("read")
            return original(self)

        with patch.object(Path, "read_bytes", guarded):
            stamped = report_meta_access.revision(self.root, "Alex")
        self.assertTrue(stamped)
        report.write_text(
            '{"person":"Alex","task":"vcf_qc","job":"job_a"}', encoding="utf-8"
        )
        with patch.object(Path, "read_bytes", side_effect=OSError("denied")):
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
