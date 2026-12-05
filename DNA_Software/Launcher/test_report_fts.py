"""Synthetic profile isolation and revision tests for report FTS."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import report_fts
import report_meta_access
import suite_api
from command_bus import invoke


def write_report(root, person, job, task, artifact="summary.txt"):
    folder = root / "Projects" / "Launcher" / person / job / "Results"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "local-analysis-report.json").write_text(
        json.dumps(
            {
                "person": person,
                "task": task,
                "job": job,
                "artifacts": [{"name": artifact, "bytes": 4}],
            }
        ),
        encoding="utf-8",
    )


class ReportFtsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = report_meta_access.ReportMetaCache()
        write_report(self.root, "Alex", "job_a", "vcf_qc", "alex-summary.txt")
        write_report(self.root, "Robin", "job_r", "mito", "robin-mito.txt")

    def tearDown(self):
        for person in ("Alex", "Robin"):
            try:
                report_fts.drop(self.root, person)
            except OSError:
                pass
        self.tmp.cleanup()

    def test_search_stays_inside_one_profile(self):
        alex = report_fts.search(
            self.root, "Alex", "alex-summary vcf_qc", backend="python", store=self.store
        )
        robin = report_fts.search(
            self.root, "Robin", "robin-mito mito", backend="python", store=self.store
        )
        self.assertTrue(alex["hits"])
        self.assertTrue(robin["hits"])
        self.assertTrue(all(hit["person"] == "Alex" for hit in alex["hits"]))
        self.assertTrue(all(hit["person"] == "Robin" for hit in robin["hits"]))
        self.assertTrue(all(src["person"] == "Alex" for src in alex["sources"]))
        self.assertNotIn("Robin", json.dumps(alex))
        self.assertNotIn("job_r", json.dumps(alex))
        self.assertNotIn("job_a", json.dumps(robin))

    def test_changed_report_updates_hits(self):
        first = report_fts.search(
            self.root, "Alex", "vcf_qc", backend="python", store=self.store
        )
        self.assertEqual(first["hits"][0]["task"], "vcf_qc")
        write_report(self.root, "Alex", "job_a", "pharmcat", "alex-summary.txt")
        # Bust RAM cache so revision moves.
        self.store.drop_profile("Alex")
        second = report_fts.search(
            self.root, "Alex", "pharmcat", backend="python", store=self.store
        )
        self.assertNotEqual(second["revision"], first["revision"])
        self.assertEqual(second["hits"][0]["task"], "pharmcat")
        missing = report_fts.search(
            self.root, "Alex", "vcf_qc", backend="python", store=self.store
        )
        self.assertEqual(missing["hits"], [])

    def test_deleted_report_removes_hits(self):
        report_fts.search(
            self.root, "Alex", "alex-summary", backend="python", store=self.store
        )
        report = (
            self.root
            / "Projects"
            / "Launcher"
            / "Alex"
            / "job_a"
            / "Results"
            / "local-analysis-report.json"
        )
        report.unlink()
        self.store.drop_profile("Alex")
        empty = report_fts.search(
            self.root, "Alex", "alex-summary", backend="python", store=self.store
        )
        self.assertEqual(empty["hits"], [])
        self.assertEqual(empty["indexed"], 0)

    def test_drop_removes_profile_database(self):
        report_fts.sync(self.root, "Alex", backend="python", store=self.store)
        path = report_fts.db_path(self.root, "Alex")
        self.assertTrue(path.is_file())
        report_fts.drop(self.root, "Alex")
        self.assertFalse(path.is_file())

    def test_command_bus_search(self):
        with (
            patch.object(suite_api, "ROOT", self.root),
            patch.object(
                suite_api, "checked_person", side_effect=lambda person: person
            ),
            patch.object(
                report_meta_access,
                "cache",
                return_value=self.store,
            ),
        ):
            # Ensure people validation is bypassed for synthetic ids.
            result = invoke(
                "reports:search",
                {"person": "Alex", "query": "alex-summary"},
            )
        self.assertEqual(result["person"], "Alex")
        self.assertTrue(result["hits"])

    def test_question_text_or_query_and_unicode_tokens(self):
        write_report(self.root, "Alex", "job_u", "qualität_check", "übersicht.txt")
        self.store.drop_profile("Alex")
        hits = report_fts.search(
            self.root,
            "Alex",
            "Which reports exist for qualität übersicht?",
            backend="python",
            store=self.store,
        )
        self.assertTrue(hits["hits"])
        self.assertTrue(all(hit["person"] == "Alex" for hit in hits["hits"]))
        query = report_fts._fts_query("Which reports exist for vcf_qc alex-summary?")
        self.assertIn(" OR ", query)
        self.assertIn('"vcf_qc"', query)
        self.assertNotIn("which", query)


if __name__ == "__main__":
    unittest.main()
