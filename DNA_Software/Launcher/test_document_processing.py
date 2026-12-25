import os, unittest, tempfile, contextlib
from pathlib import Path
from unittest.mock import patch
import family, source_store, suite_api, profile_documents, document_processing, command_bus


class DocumentProcessingTests(unittest.TestCase):
    def test_processing_rejects_links_in_destination(self):
        findings = source_store.profile_dir("TEST") / "Findings"
        findings.mkdir(parents=True, exist_ok=True)
        outside = self.root / "outside"
        outside.mkdir()
        try:
            (findings / "Processed").symlink_to(outside, target_is_directory=True)
        except OSError:
            self.skipTest("Symlink creation is unavailable for this account")
        with self.assertRaisesRegex(ValueError, "Linked paths"):
            document_processing.process(
                {"person": "TEST", "document": self.doc["id"], "translate": False}
            )
        self.assertEqual(list(outside.iterdir()), [])

    def test_document_search_preserves_full_sort_ranking_with_bounded_results(self):
        with family.connect() as db:
            profile_documents.schema(db)
            db.execute(
                "DELETE FROM document_chunks WHERE document=?", (self.doc["id"],)
            )
            rows = [
                (
                    f"chunk-{i}",
                    self.doc["id"],
                    i + 1,
                    0,
                    ("lactose " * (i % 7 + 1)) + f" passage {i}",
                    "[]",
                )
                for i in range(120)
            ]
            db.executemany("INSERT INTO document_chunks VALUES(?,?,?,?,?,?)", rows)
            records = db.execute(
                "SELECT c.* FROM document_chunks c JOIN profile_documents d ON c.document=d.id WHERE d.person=?",
                ("TEST",),
            ).fetchall()
            plan = " ".join(
                str(tuple(r))
                for r in db.execute(
                    "EXPLAIN QUERY PLAN SELECT * FROM profile_documents WHERE person=? AND status!='deleted' ORDER BY updated DESC",
                    ("TEST",),
                )
            )
            self.assertIn("documents_person_updated", plan)
            self.assertNotIn("TEMP B-TREE", plan)
        expected = sorted(
            records,
            key=lambda row: min(4, row["text"].casefold().count("lactose")),
            reverse=True,
        )[:8]
        hits = profile_documents.search("TEST", "lactose", 8)
        self.assertEqual([r["quote"] for r in hits], [r["text"] for r in expected])
        self.assertEqual(len(profile_documents.search("TEST", "lactose", 100)), 20)
        self.assertEqual(profile_documents.search("TEST", "no_matching_word_here"), [])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.stack = contextlib.ExitStack()
        for m in (family, source_store, suite_api):
            self.stack.enter_context(patch.object(m, "ROOT", self.root))
        self.stack.enter_context(
            patch.object(family, "DB", self.root / "family.sqlite")
        )
        with family.connect() as db:
            db.execute("INSERT INTO people VALUES(?,?,0)", ("TEST", "Synthetic"))
        p = self.root / "report.txt"
        p.write_text("Lactose intolerance was not reported.", encoding="utf-8")
        self.doc = profile_documents.index_file(
            "TEST", p, "Synthetic", "2026-11-04", log=lambda _: None
        )

    def tearDown(self):
        self.stack.close()
        self.tmp.cleanup()

    def test_missing_saved_document_is_not_cited_and_can_be_imported_again(self):
        Path(self.doc["path"]).unlink()
        self.assertEqual(profile_documents.search("TEST", "lactose"), [])
        self.assertNotIn("lactose", profile_documents.overview("TEST")["topics"])
        repaired = profile_documents.index_file(
            "TEST", self.root / "report.txt", log=lambda _: None
        )
        self.assertNotEqual(repaired["id"], self.doc["id"])
        self.assertEqual(
            profile_documents.search("TEST", "lactose")[0]["document"], repaired["id"]
        )

    def test_failed_reindex_preserves_the_last_usable_version(self):
        with patch.object(
            profile_documents,
            "_extract_pages",
            return_value=([], "extraction_failed", "fixture failure"),
        ):
            with self.assertRaisesRegex(ValueError, "fixture failure"):
                profile_documents.reindex("TEST", self.doc["id"], log=lambda _: None)
        document = profile_documents.listing("TEST")[0]
        self.assertEqual(document["updated"], self.doc["updated"])
        self.assertEqual(document["kind"], self.doc["kind"])
        self.assertEqual(
            profile_documents.search("TEST", "lactose")[0]["document"], self.doc["id"]
        )

    def test_reindex_changes_content_without_replacing_document_identity(self):
        original = Path(self.doc["path"])
        original.write_text("Updated synthetic genotype note", encoding="utf-8")
        self.assertEqual(profile_documents.search("TEST", "lactose"), [])
        updated = profile_documents.reindex("TEST", self.doc["id"], log=lambda _: None)
        self.assertEqual(updated["id"], self.doc["id"])
        self.assertEqual(updated["name"], self.doc["name"])
        self.assertNotEqual(updated["sha256"], self.doc["sha256"])
        self.assertEqual(len(profile_documents.listing("TEST")), 1)
        passages = profile_documents.search("TEST", "genotype")
        self.assertEqual(
            [(item["document"], item["sha256"]) for item in passages],
            [(updated["id"], updated["sha256"])],
        )

    def test_parallel_document_import_keeps_one_copy(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        source = self.root / "new.txt"
        source.write_text("Identical synthetic document", encoding="utf-8")
        barrier = Barrier(2)
        extract = profile_documents._extract_pages

        def extract_together(path):
            barrier.wait(timeout=8)
            return extract(path)

        with (
            patch.object(
                profile_documents, "_extract_pages", side_effect=extract_together
            ),
            ThreadPoolExecutor(max_workers=2) as pool,
        ):
            jobs = [
                pool.submit(
                    profile_documents.index_file, "TEST", source, log=lambda _: None
                )
                for _ in range(2)
            ]
            first, second = [job.result(timeout=15) for job in jobs]
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(
            sum(bool(item.get("deduplicated")) for item in (first, second)), 1
        )
        self.assertEqual(len(list(Path(self.doc["path"]).parent.glob("*-new.txt"))), 1)
        self.assertTrue(source.is_file())

    def test_outputs_keep_original_and_cited_machine_labels(self):
        with patch.object(
            document_processing,
            "translate",
            side_effect=lambda text, source, target, **kwargs: (
                "Translated to " + target + ": " + text
            ),
        ):
            r = document_processing.process(
                {"person": "TEST", "document": self.doc["id"], "source_language": "en"},
                log=lambda _: None,
            )
        self.assertEqual(
            [o["language"] for o in r["generated"]], ["original", "en", "de"]
        )
        hits = profile_documents.search("TEST", "lactose")
        self.assertTrue(
            any(h["review"] == "unreviewed_machine_translation" for h in hits)
        )
        self.assertTrue(
            all(
                "source_document" in h["processing_notes"]
                for h in hits
                if h["kind"].startswith("machine_translation")
            )
        )

    def test_identical_translations_keep_their_own_source_citations(self):
        import json

        source = self.root / "different.txt"
        source.write_text("Another synthetic source text", encoding="utf-8")
        second = profile_documents.index_file("TEST", source, log=lambda _: None)
        with patch.object(
            document_processing,
            "translate",
            return_value="Synthetic shared translation",
        ):
            for doc in (self.doc, second):
                document_processing.process(
                    {"person": "TEST", "document": doc["id"], "source_language": "en"},
                    log=lambda _: None,
                )
        hits = profile_documents.search("TEST", "shared translation", 20)
        english = [item for item in hits if item["kind"] == "machine_translation_en"]
        self.assertEqual(len({item["document"] for item in english}), 2)
        self.assertEqual(
            {
                json.loads(item["processing_notes"])["source_document"]
                for item in english
            },
            {self.doc["id"], second["id"]},
        )

    def test_processing_text_does_not_repeat_index_chunk_overlaps(self):
        source = self.root / "long.txt"
        text = "".join(f"synthetic line {i:04d}\n" for i in range(250))
        source.write_text(text, encoding="utf-8")
        doc = profile_documents.index_file("TEST", source, log=lambda _: None)
        result = document_processing.process(
            {
                "person": "TEST",
                "document": doc["id"],
                "source_language": "en",
                "translate": False,
            },
            log=lambda _: None,
        )
        output = Path(result["generated"][0]["path"]).read_text(encoding="utf-8")
        self.assertEqual(output, "SOURCE PAGE 1\n" + text)

    def test_translation_reuses_one_model_for_multiple_pages(self):
        with patch.object(
            document_processing,
            "_translation_model",
            side_effect=lambda a, b: str.upper,
        ) as load:
            models = {}
            self.assertEqual(
                document_processing.translate("first", "en", "de", models=models),
                "FIRST",
            )
            self.assertEqual(
                document_processing.translate("second", "en", "de", models=models),
                "SECOND",
            )
        load.assert_called_once_with("en", "de")

    def test_german_translation_reuses_the_english_pivot(self):
        with patch.object(
            document_processing,
            "translate",
            side_effect=lambda text, src, dest, **kwargs: f"{src}>{dest}: {text}",
        ) as translate:
            result = document_processing.process(
                {"person": "TEST", "document": self.doc["id"], "source_language": "fr"},
                log=lambda _: None,
            )
        self.assertEqual(
            [(call.args[1], call.args[2]) for call in translate.call_args_list],
            [
                ("fr", "en"),
                ("en", "de"),
            ],
        )
        output = Path(result["generated"][-1]["path"]).read_text(encoding="utf-8")
        self.assertIn("en>de: fr>en: Lactose", output)

    def test_pdf_text_path_rejects_long_documents_instead_of_truncating(self):
        from pypdf import PdfWriter

        path = self.root / "hundred-and-one.pdf"
        writer = PdfWriter()
        for _ in range(101):
            writer.add_blank_page(width=300, height=300)
        writer.write(path)
        with (
            self.assertRaisesRegex(ValueError, "100 pages"),
            document_processing.pdf_pages(path),
        ):
            self.fail("A document beyond the page bound was opened")

    def test_modified_original_blocks_processing(self):
        row = profile_documents.listing("TEST")[0]
        Path(row["path"]).write_text("changed")
        with self.assertRaises(ValueError):
            document_processing.process(
                {"person": "TEST", "document": self.doc["id"], "source_language": "en"}
            )

    def test_other_profile_cannot_process_document(self):
        with family.connect() as db:
            db.execute("INSERT INTO people VALUES(?,?,0)", ("OTHER", "Other"))
        with self.assertRaises(ValueError):
            document_processing.process(
                {"person": "OTHER", "document": self.doc["id"], "source_language": "en"}
            )

    def test_cancellation_does_not_mark_as_success(self):
        with self.assertRaises(InterruptedError):
            document_processing.process(
                {"person": "TEST", "document": self.doc["id"], "source_language": "en"},
                cancel=lambda: True,
            )

    def test_arabic_medical_translation_is_blocked(self):
        with self.assertRaises(ValueError):
            document_processing.process(
                {
                    "person": "TEST",
                    "document": self.doc["id"],
                    "source_language": "ar",
                    "translate": True,
                }
            )

    def test_unsupported_language_not_guessed(self):
        with self.assertRaises(ValueError):
            document_processing.process(
                {
                    "person": "TEST",
                    "document": self.doc["id"],
                    "source_language": "unknown",
                }
            )

    def test_new_actions_are_agent_ready(self):
        ids = {d["id"] for d in command_bus.definitions()}
        self.assertTrue(
            {
                "profile.documents.process",
                "profile.results.publish",
                "result.lookup",
                "research.analysis-saved",
                "menu.findings",
            }
            <= ids
        )


class FileStampTests(unittest.TestCase):
    @unittest.skipIf(os.name == "nt", "POSIX inode change time semantics")
    def test_access_time_update_is_not_a_document_change(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "synthetic.txt"
            path.write_text("synthetic", encoding="utf-8")
            before = profile_documents.file_stamp(path)
            state = path.stat()
            # Touching only the access time bumps the POSIX inode change
            # time without changing size, content or modification time.
            os.utime(path, ns=(state.st_atime_ns + 1_000_000_000, state.st_mtime_ns))
            self.assertEqual(profile_documents.file_stamp(path), before)

    @unittest.skipIf(os.name == "nt", "POSIX inode change time semantics")
    def test_other_module_stamps_ignore_access_time_updates(self):
        import cram_reference, local_ai, optional_assets, result_cache

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "synthetic.bin"
            path.write_bytes(b"synthetic" * 200_000)
            helpers = (
                cram_reference._stamp,
                local_ai._revision,
                optional_assets._file_state,
                result_cache._stamp,
            )
            before = [helper(path.stat()) for helper in helpers]
            revision_before = result_cache._file_state(path)["revision"]
            state = path.stat()
            os.utime(path, ns=(state.st_atime_ns + 1_000_000_000, state.st_mtime_ns))
            self.assertEqual([helper(path.stat()) for helper in helpers], before)
            self.assertEqual(
                result_cache._file_state(path)["revision"], revision_before
            )


if __name__ == "__main__":
    unittest.main()
