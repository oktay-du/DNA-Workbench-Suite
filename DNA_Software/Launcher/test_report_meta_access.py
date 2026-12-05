"""Profile-scoped report metadata cache and source-cited local query."""

import json
import tempfile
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
