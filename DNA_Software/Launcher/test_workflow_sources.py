import json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import workflow_sources as ws, source_store


class WorkflowSourcesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.rows = []
        self.mock = patch.object(
            source_store, "listing", lambda person, *, root=None: self.rows
        )
        self.mock.start()

    def tearDown(self):
        self.mock.stop()
        self.tmp.cleanup()

    def file(
        self,
        name,
        points=10,
        build="GRCh38",
        measurement="Measured",
        color="green",
        verified=True,
        samples=1,
    ):
        p = self.root / name
        p.write_text(
            "##fileformat=VCFv4.2\n##reference="
            + build
            + "\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT"
            + "".join("\tS" + str(i) for i in range(samples))
            + "\n1\t10\t.\tA\tG\t50\tPASS\t.\tGT"
            + ("\t0/1" * samples)
            + "\n"
        )
        row = {
            "path": str(p),
            "original_name": name,
            "provider": "Test",
            "label": "same",
            "kind": "VCF",
            "build": build,
            "available": True,
            "qc_points": points,
            "called_points": points,
            "qc_color": color,
            "qc_verified": verified,
            "measurement": measurement,
            "sha256": name,
        }
        self.rows.append(row)
        return row

    def plan(self, task="pharmcat", history=None):
        return ws.plan(self.root, "P1", task, history or [])

    def test_planning_initializes_only_the_selected_workspace(self):
        ambient = self.root / "unrelated-workspace"
        ambient.mkdir()
        selected = self.root / "selected-workspace"
        selected.mkdir()
        with patch.object(source_store, "ROOT", ambient):
            ws.plan(selected, "P1", "multiqc", [])
        self.assertTrue((selected / "Projects/Databases/P1/sources.sqlite").is_file())
        self.assertFalse((ambient / "Projects").exists())

    def test_multiqc_suggests_a_completed_quality_folder(self):
        folder = self.root / "Projects/Launcher/P1/job_fastp/Results"
        folder.mkdir(parents=True)
        (folder / "conversion_stats.txt").write_text("synthetic BCFtools stats")
        older = self.root / "Projects/Launcher/P1/job_old/Results"
        older.mkdir(parents=True)
        (older / "fastp.json").write_text("{}")
        os_time = older.stat().st_mtime - 50
        import os

        os.utime(older, (os_time, os_time))
        empty = self.root / "Projects/Launcher/P1/job_empty/Results"
        empty.mkdir(parents=True)
        (empty / "samtools_stats.txt").touch()
        os.utime(empty, (folder.stat().st_mtime + 50,) * 2)
        plan = self.plan(
            "multiqc",
            history=[
                {"status": "Complete", "job": "job_old", "title": "older"},
                {"status": "Complete", "job": "job_fastp", "title": "FASTQ"},
                {"status": "Complete", "job": "job_empty", "title": "No data"},
            ],
        )
        self.assertEqual(plan["inputs"]["folder"], str(folder))

    def test_multiqc_prefers_the_later_job_when_an_older_folder_was_touched(self):
        import os

        jobs = []
        for job, finished in (
            ("old", "2026-11-12T10:10:00+01:00"),
            ("new", "2026-11-12T09:30:00Z"),
        ):
            results = self.root / "Projects" / "Launcher" / "P1" / job / "Results"
            results.mkdir(parents=True)
            (results / "samtools_stats.txt").write_text("synthetic QC")
            jobs.append({"status": "Complete", "job": job, "finished": finished})
        older = self.root / "Projects/Launcher/P1/old/Results"
        os.utime(older, (older.stat().st_mtime + 50,) * 2)
        self.assertEqual(
            self.plan("multiqc", jobs)["inputs"]["folder"],
            str(self.root / "Projects/Launcher/P1/new/Results"),
        )

    def test_saved_report_inventory_is_stable(self):
        folder = self.root / "Projects/Launcher/P1/job_fixture/Results"
        folder.mkdir(parents=True)
        for filename in ["z.txt", "a.txt", "middle.txt", "multiqc_report.html"]:
            (folder / filename).write_text("synthetic", encoding="utf-8")
        self.assertEqual(
            [row["name"] for row in ws.result_files(self.root, "P1", "job_fixture")],
            ["multiqc_report.html", "a.txt", "middle.txt", "z.txt"],
        )

    def test_result_listing_does_not_offer_links_that_preview_refuses(self):
        folder = self.root / "Projects/Launcher/P1/job_fixture/Results"
        folder.mkdir(parents=True)
        within = folder / "summary.txt"
        within.write_text("synthetic", encoding="utf-8")
        try:
            (folder / "multiqc_report.html").symlink_to(within)
        except OSError:
            self.skipTest("Symlink creation is unavailable")
        self.assertEqual(
            [row["name"] for row in ws.result_files(self.root, "P1", "job_fixture")],
            ["summary.txt"],
        )

    def test_workflows_without_raw_reads_do_not_scan_qc_assets(self):
        with patch("best_assets.snapshot") as scan:
            self.plan("multiqc")
        scan.assert_not_called()

    def test_compatible_quality_wins_not_size_or_date(self):
        self.file("large_imputed.vcf", 900000, measurement="Imputed")
        best = self.file("measured.vcf", 100)
        self.assertEqual(self.plan()["inputs"]["vcf"], best["path"])
        self.assertEqual(self.plan()["inputs"]["build"], "GRCh38")

    def test_pharmcat_rejects_grch37_and_bad_qc(self):
        self.file("old.vcf", build="GRCh37")
        self.file("bad.vcf", color="black")
        self.assertNotIn("vcf", self.plan()["inputs"])

    def test_multi_sample_workflow_does_not_suggest_single_person(self):
        self.file("single.vcf", 10000)
        multi = self.file("multi.vcf", 10, samples=2)
        self.assertEqual(self.plan("kinship")["inputs"]["vcf"], multi["path"])

    def test_pair_has_distinct_sources_and_separate_builds(self):
        a = self.file("a.vcf", 100, build="GRCh37")
        b = self.file("b.vcf", 50)
        for row in (a, b):
            p = Path(row["path"])
            p.write_text("##bcftools_normCommand=norm\n" + p.read_text())
        r = self.plan("conflicts")
        self.assertNotEqual(r["inputs"]["a"], r["inputs"]["b"])
        self.assertNotEqual(r["inputs"]["build_a"], r["inputs"]["build_b"])
        self.assertTrue(r["warnings"])

    def old(self, task="pharmcat", manifest=True):
        plan = self.plan(task)
        base = self.root / "Projects/Launcher/P1/old"
        base.mkdir(parents=True)
        data = {"inputs": plan["inputs"]}
        if manifest:
            data["input_manifest"] = ws.manifest(task, plan["inputs"], self.rows)
        (base / "inputs.json").write_text(json.dumps(data))
        (base / "Results").mkdir()
        (base / "Results/report.txt").write_text("synthetic report")
        return [{"task": task, "status": "Complete", "job": "old"}]

    def test_existing_result_and_better_source_detection(self):
        self.file("first.vcf", 100)
        history = self.old()
        self.assertEqual(self.plan(history=history)["freshness"], "current")
        self.file("better.vcf", 500)
        plan = self.plan(history=history)
        self.assertEqual(plan["freshness"], "better")
        self.assertEqual(plan["previous"]["artifacts"][0]["name"], "report.txt")

    def test_newer_lower_quality_does_not_invalidate(self):
        self.file("first.vcf", 100)
        history = self.old()
        self.file("new.vcf", 50)
        self.assertEqual(self.plan(history=history)["freshness"], "current")

    def test_old_provenance_not_claimed_current(self):
        self.file("first.vcf")
        history = self.old(manifest=False)
        self.assertEqual(self.plan(history=history)["freshness"], "unknown")

    def test_modified_input_is_flagged(self):
        row = self.file("first.vcf")
        history = self.old()
        Path(row["path"]).write_text("changed")
        self.assertEqual(self.plan(history=history)["freshness"], "changed")

    def test_reference_auxiliary_not_automatically_chosen(self):
        self.file("first.vcf")
        r = self.plan("normalize")
        self.assertNotIn("reference", r["inputs"])

    def test_file_build_from_header_not_filename(self):
        row = self.file("hg19_named.vcf", build="GRCh38")
        self.assertEqual(ws.metadata(row["path"])["build"], "GRCh38")

    def test_compressed_uppercase_vcf_uses_the_same_header_probe(self):
        import gzip

        path = Path(self.file("upper-source.vcf")["path"])
        compressed = self.root / "UPPER-SOURCE.VCF.GZ"
        compressed.write_bytes(gzip.compress(path.read_bytes()))
        self.assertEqual(ws.metadata(compressed)["sample_names"], ["S0"])

    def test_planner_reuses_actual_compression_header_and_catalog_per_request(self):
        import gzip, suite_api, tool_contracts

        row = self.file("export.txt", samples=2)
        path = Path(row["path"])
        path.write_bytes(gzip.compress(path.read_bytes()))
        row["kind"] = "Raw data / text"
        row["build"] = "Unknown"
        detected = ws.metadata(path)
        self.assertEqual(detected["kind"], "VCF")
        self.assertEqual(detected["build"], "GRCh38")
        self.assertEqual(detected["sample_names"], ["S0", "S1"])
        with (
            patch.object(tool_contracts, "probe", wraps=tool_contracts.probe) as probe,
            patch.object(suite_api, "CAT", wraps=suite_api.CAT) as catalog,
        ):
            planned = self.plan("kinship")
        self.assertEqual(planned["inputs"]["vcf"], str(path))
        self.assertEqual(probe.call_count, 1)
        self.assertEqual(catalog.call_count, 1)

    def test_raw_vcf_not_suggested_as_normalized(self):
        self.file("raw.vcf")
        self.assertNotIn("a", self.plan("conflicts")["inputs"])

    def test_completed_normalized_output_is_available_without_qc_inheritance(self):
        row = self.file("raw.vcf")
        history = self.old()
        base = self.root / "Projects/Launcher/P1/old/Results"
        output = base / "normalized.vcf"
        output.write_text(
            "##bcftools_normCommand=norm\n" + Path(row["path"]).read_text()
        )
        plan = self.plan("merge", history)
        self.assertEqual(plan["inputs"]["files"], [str(output)])
        self.assertEqual(plan["options"]["files"][0]["rank"], [1, False, 0, 0])


if __name__ == "__main__":
    unittest.main()
