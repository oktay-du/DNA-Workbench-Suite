"""Synthetic profile isolation and revision tests for report FTS."""

import json
import sqlite3
import tempfile
import unicodedata
import unittest
from pathlib import Path
from unittest.mock import patch

import report_fts
import report_meta_access
import report_metadata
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

    def test_unchanged_index_search_needs_no_write_transaction(self):
        import sqlite3
        from contextlib import closing

        report_fts.sync(self.root, "Alex", backend="python", store=self.store)
        path = report_fts.db_path(self.root, "Alex")
        with closing(sqlite3.connect(path)) as writer:
            writer.execute("BEGIN IMMEDIATE")
            with patch.object(
                report_fts, "_connect", side_effect=AssertionError("Unexpected writer")
            ):
                result = report_fts.search(
                    self.root, "Alex", "vcf_qc", backend="python", store=self.store
                )
        self.assertEqual(result["hits"][0]["job"], "job_a")

    def test_existing_index_search_avoids_rebuilding_uncached_report_metadata(self):
        store = report_meta_access.ReportMetaCache(max_entry_bytes=0)
        options = {"backend": "python", "store": store}
        first = report_fts.search(self.root, "Alex", "vcf_qc", **options)
        with patch.object(
            report_metadata, "read", side_effect=AssertionError("reader called")
        ):
            repeated = report_fts.search(self.root, "Alex", "vcf_qc", **options)
        self.assertEqual(repeated["hits"], first["hits"])
        self.assertEqual(repeated["revision"], first["revision"])

    def test_explicit_rust_search_preserves_reader_errors_with_an_existing_index(self):
        report_fts.sync(self.root, "Alex", backend="python", store=self.store)
        with patch.object(report_metadata, "binary_path", return_value=None):
            with self.assertRaisesRegex(
                report_metadata.ReportMetaError, "Rust report reader is not installed"
            ):
                report_fts.search(
                    self.root, "Alex", "vcf_qc", backend="rust", store=self.store
                )

    def test_drop_removes_profile_database(self):
        report_fts.sync(self.root, "Alex", backend="python", store=self.store)
        path = report_fts.db_path(self.root, "Alex")
        self.assertTrue(path.is_file())
        report_fts.drop(self.root, "Alex")
        self.assertFalse(path.is_file())

    def test_corrupt_derived_index_keeps_search_available_in_memory(self):
        options = {"backend": "python", "store": self.store}
        expected = report_fts.search(self.root, "Alex", "summary mito", **options)
        path = report_fts.db_path(self.root, "Alex")
        damaged = b"damaged SQLite database"
        path.write_bytes(damaged)
        actual = report_fts.search(self.root, "Alex", "summary mito", **options)
        self.assertEqual(actual["index_storage"], "memory")
        self.assertEqual(actual["revision"], expected["revision"])
        self.assertEqual(actual["hits"], expected["hits"])
        self.assertEqual(actual["sources"], expected["sources"])
        self.assertEqual(path.read_bytes(), damaged)
        self.assertEqual(
            report_fts.search(self.root, "Robin", "mito", **options)["index_storage"],
            "disk",
        )

    def test_busy_index_error_remains_visible(self):
        error = sqlite3.OperationalError("database is locked")
        error.sqlite_errorcode = sqlite3.SQLITE_BUSY
        with patch.object(report_fts, "_search_index", side_effect=error) as search:
            with self.assertRaises(sqlite3.OperationalError):
                report_fts.search(self.root, "Alex", "summary")
        search.assert_called_once()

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

    def test_index_and_its_companions_do_not_follow_links(self):
        path = report_fts.db_path(self.root, "Alex")
        target = self.root / "private-placeholder"
        target.write_bytes(b"synthetic marker")
        path.parent.mkdir()
        for suffix in ("", "-journal", "-wal", "-shm"):
            link = path.with_name(path.name + suffix)
            link.symlink_to(target)
            try:
                with self.assertRaisesRegex(
                    report_metadata.ReportMetaError, "Linked report index"
                ):
                    report_fts.sync(
                        self.root, "Alex", backend="python", store=self.store
                    )
            finally:
                link.unlink()
        path.parent.rmdir()
        other = self.root / "external-index"
        other.mkdir()
        path.parent.symlink_to(other, target_is_directory=True)
        try:
            with self.assertRaisesRegex(
                report_metadata.ReportMetaError, "Linked report index"
            ):
                report_fts.sync(self.root, "Alex", backend="python", store=self.store)
            self.assertEqual(list(other.iterdir()), [])
        finally:
            path.parent.unlink()
        self.assertEqual(target.read_bytes(), b"synthetic marker")

    def test_invalid_limit_fails_before_indexing(self):
        with patch.object(report_meta_access, "cached_read") as reader:
            with self.assertRaisesRegex(
                report_metadata.ReportMetaError, "Invalid report search limit"
            ):
                report_fts.search(self.root, "Alex", "summary", limit="invalid")
        reader.assert_not_called()

    def test_decomposed_queries_and_filenames_match_the_same_terms(self):
        write_report(
            self.root,
            "Alex",
            "job_u",
            "summary",
            unicodedata.normalize("NFD", "Café.txt"),
        )
        for query in ("CAFÉ", unicodedata.normalize("NFD", "Café")):
            hits = report_fts.search(
                self.root, "Alex", query, backend="python", store=self.store
            )["hits"]
            self.assertEqual([row["job"] for row in hits], ["job_u"])
        self.assertTrue(
            report_fts._fts_query(
                " ".join("_" * n for n in range(2, 15)) + " summary"
            ).endswith('"summary"')
        )

    def test_turkish_dotted_capital_i_matches_a_report_filename(self):
        write_report(self.root, "Alex", "job_tr", "summary", "inceleme.txt")
        result = report_fts.search(
            self.root, "Alex", "İNCELEME", backend="python", store=self.store
        )
        self.assertEqual([hit["job"] for hit in result["hits"]], ["job_tr"])

    def test_index_without_a_persisted_count_is_rebuilt(self):
        import sqlite3
        from contextlib import closing

        report_fts.sync(self.root, "Alex", backend="python", store=self.store)
        with closing(sqlite3.connect(report_fts.db_path(self.root, "Alex"))) as db, db:
            db.execute("DELETE FROM meta WHERE key='indexed'")
        rebuilt = report_fts.sync(self.root, "Alex", backend="python", store=self.store)
        self.assertTrue(rebuilt["changed"])
        self.assertEqual(rebuilt["indexed"], 1)
        existing = report_fts.sync(
            self.root, "Alex", backend="python", store=self.store
        )
        self.assertFalse(existing["changed"])
        self.assertEqual(existing["indexed"], 1)

    def test_equal_rank_results_have_a_stable_job_order(self):
        for job in ("job_c", "job_b"):
            write_report(self.root, "Alex", job, "identical", "common.txt")
        result = report_fts.search(
            self.root, "Alex", "identical", backend="python", store=self.store
        )
        self.assertEqual([row["job"] for row in result["hits"]], ["job_b", "job_c"])

    def test_excerpt_contains_a_late_matching_artifact(self):
        folder = self.root / "Projects/Launcher/Alex/job_a/Results"
        (folder / "local-analysis-report.json").write_text(
            json.dumps(
                {
                    "person": "Alex",
                    "job": "job_a",
                    "task": "synthetic",
                    "artifacts": [
                        {"name": f"ordinary-{n:03}.txt", "bytes": 2} for n in range(80)
                    ]
                    + [{"name": "zzzneedle.txt", "bytes": 2}],
                }
            ),
            encoding="utf-8",
        )
        hits = report_fts.search(
            self.root, "Alex", "zzzneedle", backend="python", store=self.store
        )["hits"]
        self.assertIn("zzzneedle", hits[0]["snippet"])

    def test_hits_and_index_revision_share_the_same_transaction(self):
        actual = report_fts._sync
        seen = []

        def track(db, *args):
            seen.append(db.in_transaction)
            result = actual(db, *args)
            seen.append(db.in_transaction)
            return result

        with patch.object(
            report_fts, "_connect", wraps=report_fts._connect
        ) as connection:
            with patch.object(report_fts, "_sync", side_effect=track):
                result = report_fts.search(
                    self.root, "Alex", "summary", backend="python", store=self.store
                )
        self.assertEqual(seen, [True, True])
        self.assertEqual(connection.call_count, 1)
        self.assertEqual(result["hits"][0]["job"], "job_a")


if __name__ == "__main__":
    unittest.main()
