from test_loopback import local_request
import json, tempfile, unittest, threading, urllib.request, urllib.error
from pathlib import Path
from unittest.mock import patch
import family, matching, genealogy_research as ged


class ResearchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.patches = [
            patch.object(family, "DB", self.root / "family.sqlite"),
            patch.object(family, "ROOT", self.root),
            patch.object(matching, "signature", side_effect=lambda p: "source-" + p),
        ]
        for p in self.patches:
            p.start()
        with family.connect() as db:
            db.executemany("INSERT INTO people VALUES(?,?,0)", [(p, p) for p in "abcd"])

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def load(self, text=None):
        return matching.import_segments(
            {
                "build": "GRCh38",
                "source": "Synthetic phased fixture",
                "text": text
                or "a,b,chrom,start,end,cm,hap1,hap2\na,b,1,100,300,10,1,1\na,c,1,150,350,11,1,1\nb,c,1,175,275,8,1,1",
            }
        )

    def test_import_build_shared_and_phase(self):
        self.assertEqual(self.load()["segments"], 3)
        items = matching.segments()
        self.assertEqual(matching.shared_matches("a", "b", items), ["c"])
        self.assertTrue(
            matching.triangulation("a", items)["candidates"][0]["phase_consistent"]
        )
        self.assertEqual(matching.segments("GRCh37"), [])
        self.assertEqual(matching.graph_clusters(items)["groups"][0]["edges"], 3)

    def test_duplicates_rejected(self):
        self.load()
        with self.assertRaises(ValueError):
            self.load()

    def test_empty_hapibd_report_and_single_sample_hbd_are_distinct(self):
        options = {"build": "GRCh38", "source": "Synthetic phased fixture"}
        empty = matching.import_hapibd(dict(options, text="\ufeff # No segments\n"))
        self.assertEqual(empty["segments"], 0)
        self.assertIsNone(empty["batch"])
        with self.assertRaisesRegex(ValueError, r"\.hbd"):
            matching.import_hapibd(dict(options, text="a 1 a 2 chr1 100 300 5"))
        imported = matching.import_hapibd(
            dict(options, text="\ufeffa 1 b 2 chr1 100 300 5")
        )
        self.assertEqual(imported["segments"], 1)

    def test_stale_sources_excluded(self):
        self.load()
        with patch.object(matching, "signature", return_value="changed"):
            self.assertEqual(matching.segments(), [])

    def test_invalid_pair_and_coordinates_atomic(self):
        with self.assertRaises(ValueError):
            self.load("a,b,chrom,start,end,cm\na,a,1,100,300,9")
        with self.assertRaises(ValueError):
            self.load("a,b,chrom,start,end,cm\na,b,1,300,100,9")
        self.assertEqual(matching.segments(), [])

    def test_overlap_not_double_counted_and_fir(self):
        self.load(
            "a,b,chrom,start,end,cm,hap1,hap2\na,b,1,100,300,10,1,1\na,b,1,150,350,12,2,2"
        )
        rows = matching.segments()
        self.assertIsNone(matching.pair_summary(rows)["total_cm"])
        self.assertEqual(len(matching.fir_candidates(rows)), 1)

    def test_incomplete_phase_not_confirmed(self):
        self.load(
            "a,b,chrom,start,end,cm\na,b,1,100,300,10\na,c,1,150,350,11\nb,c,1,175,275,8"
        )
        self.assertFalse(
            matching.triangulation("a", matching.segments())["candidates"][0][
                "phase_consistent"
            ]
        )

    def test_trio_distinct(self):
        with self.assertRaises(ValueError):
            matching.untransmitted({"a": "a", "b": "b", "child": "a"})

    def test_gedcom_export_import_and_mrca(self):
        family.add_link("a", "b", "father")
        family.add_link("a", "c", "father")
        result = ged.mrca({"a": "b", "b": "c"})
        self.assertEqual(result["common_ancestors"][0]["id"], "a")
        result = ged.import_file(
            {"text": ged.mini_export()["text"], "label": "Synthetic family"}
        )
        self.assertEqual(result["people"], 4)
        self.assertEqual(result["relationships"], 2)
        with self.assertRaises(ValueError):
            ged.parse(
                "0 HEAD\n0 @I1@ INDI\n0 @F@ FAM\n1 HUSB @I1@\n1 CHIL @I1@\n0 TRLR"
            )

    def test_gedcom_primary_name_and_stable_sibling_family(self):
        family.add_link("a", "b", "father")
        family.add_link("a", "c", "father")
        with family.connect() as db:
            db.execute("INSERT INTO links VALUES('deleted','c','mother','older data')")
        text = ged.compute_mini_export()["text"]
        self.assertEqual(text, ged.compute_mini_export()["text"])
        self.assertEqual(text.count("1 FAMC @F1@"), 2)
        self.assertEqual(text.count("1 FAMS @F1@"), 1)
        primary_first = text.replace("1 NAME a\n", "1 NAME Primary\n1 NAME Alternate\n")
        people, edges, _ = ged.parse(primary_first)
        self.assertEqual(people[0]["name"], "Primary")
        self.assertEqual(len(edges), 2)

    def test_gedcom_preserves_literal_at_and_unicode_names(self):
        with family.connect() as db:
            db.execute(
                "UPDATE people SET label=? WHERE id='a'", ("Renée @ Nord\u2028李",)
            )
        text = ged.compute_mini_export()["text"]
        self.assertIn("1 NAME Renée @@ Nord 李\n", text)
        people, _, _ = ged.parse(text.replace("\n", "\r\n"))
        self.assertEqual(people[0]["name"], "Renée @ Nord 李")

    def test_concurrent_imports_reject_the_second_copy_of_the_same_tree(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        text = ged.compute_mini_export()["text"]
        begin = Barrier(2)

        def import_once(label):
            begin.wait(timeout=5)
            try:
                return ged.import_file({"label": label, "text": text})["people"]
            except ValueError as error:
                return str(error)

        with ThreadPoolExecutor(max_workers=2) as pool:
            result = list(pool.map(import_once, ["First", "Second"]))
        self.assertCountEqual(result, [4, "This pedigree is already indicated."])
        self.assertEqual(len(ged.index()["documents"]), 1)

    def test_http_token_assets_and_feature_registry(self):
        server = family.ThreadingHTTPServer(("127.0.0.1", 0), family.Handler)
        server.token = "test-token"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = "http://127.0.0.1:" + str(server.server_port)
        try:
            html = local_request(url + "/research").read().decode()
            self.assertRegex(html, r'DNA_RESEARCH_TOKEN\s*=\s*"test-token"')
            self.assertIn(b"function show", local_request(url + "/matching.js").read())
            req = urllib.request.Request(
                url + "/research/gedcom-index",
                data=b"{}",
                headers={"X-DNA-Token": "test-token"},
            )
            self.assertEqual(json.load(local_request(req))["people"], [])
            req = urllib.request.Request(url + "/research/analysis", data=b"{}")
            with self.assertRaises(urllib.error.HTTPError) as http_error:
                local_request(req)
            self.addCleanup(http_error.exception.close)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
