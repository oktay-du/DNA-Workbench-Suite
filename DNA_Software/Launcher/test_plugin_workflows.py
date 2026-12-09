import gzip, json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import engine


class PluginWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.rootpatch = patch.object(engine, "ROOT", self.root)
        self.rootpatch.start()
        (self.root / "a.fa").write_bytes(b">1\nACGT\n")

    def tearDown(self):
        self.rootpatch.stop()
        self.tmp.cleanup()

    def job(self, task, inputs):
        folder = self.root / "Projects/Launcher" / task
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "request.json"
        path.write_text(
            json.dumps({"task": task, "person": "Synthetic", "inputs": inputs})
        )
        return engine.Job(path)

    def test_peddy_grch37_uses_shipped_default_sites(self):
        job = self.job(
            "peddy",
            {
                "vcf": str(self.root / "input.vcf"),
                "ped": str(self.root / "input.ped"),
                "build": "GRCh37",
            },
        )
        try:
            script = job.shell()
            self.assertNotIn("--sites hg19", script)
            self.assertIn("peddy --plot", script)
        finally:
            job.log_handle.close()

    def test_peddy_grch38_sites_explicit(self):
        job = self.job(
            "peddy",
            {
                "vcf": str(self.root / "input.vcf"),
                "ped": str(self.root / "input.ped"),
                "build": "GRCh38",
            },
        )
        try:
            self.assertIn("--sites hg38", job.shell())
        finally:
            job.log_handle.close()

    def test_read_phasing_preserves_read_group_checks(self):
        job = self.job(
            "whatshap",
            {
                "vcf": str(self.root / "a.vcf"),
                "alignment": str(self.root / "a.bam"),
                "reference": str(self.root / "a.fa"),
                "build": "GRCh38",
            },
        )
        try:
            script = job.shell()
            self.assertIn("whatshap phase --reference", script)
            self.assertIn("whatshap stats", script)
            self.assertNotIn("--ignore-read-groups", script)
        finally:
            job.log_handle.close()

    def test_gatk_indexes_a_canonical_job_alias_for_compressed_vcf(self):
        variants = self.root / "fixture.vcf.bgz"
        variants.write_bytes(gzip.compress(b"##fileformat=VCFv4.2\n"))
        job = self.job(
            "gatk_validate",
            {
                "vcf": str(variants),
                "reference": str(self.root / "a.fa"),
                "build": "GRCh38",
            },
        )
        try:
            script = job.shell()
            index = next(
                line for line in script.splitlines() if "IndexFeatureFile" in line
            )
            self.assertIn("/gatk_validate/variants.vcf.gz", index)
            self.assertNotIn("fixture.vcf.bgz", index)
            self.assertLess(script.index(index), script.index("gatk ValidateVariants"))
        finally:
            job.log_handle.close()

    def test_pca_count_caps_dimensions_at_retained_markers(self):
        from linux_helpers import pca_count

        cohort = self.root / "cohort.psam"
        pruned = self.root / "ld.prune.in"
        cohort.write_text("#IID\n" + "".join(f"Sample{i}\n" for i in range(60)))
        pruned.write_text("1:10:A:G\n")
        with self.assertRaisesRegex(ValueError, "at least two variants"):
            pca_count(cohort, self.root, pruned)
        self.assertFalse((self.root / "pca_k.txt").exists())
        pruned.write_text("1:10:A:G\n1:20:A:G\n1:30:A:G\n")
        pca_count(cohort, self.root, pruned)
        self.assertEqual((self.root / "pca_k.txt").read_text(), "3")

    def test_pca_metadata_distinguishes_the_same_iid_in_different_families(self):
        import csv
        import importlib.util
        from linux_helpers import pca_plot

        if not all(importlib.util.find_spec(name) for name in ("pandas", "plotly")):
            self.skipTest("Optional PCA plotting packages are not installed")
        vectors = self.root / "pca.eigenvec"
        vectors.write_text(
            "#FID\tIID\tPC1\tPC2\nfamily1\t001\t0.1\t0.2\nfamily2\t001\t0.3\t0.4\n"
        )
        metadata = self.root / "labels.tsv"
        metadata.write_text(
            "FID\tIID\tPopulation\nfamily1\t001\tOne\nfamily2\t001\tTwo\n"
        )
        pca_plot(vectors, metadata, self.root)
        with (self.root / "pca_mit_metadaten.tsv").open() as stream:
            rows = list(csv.DictReader(stream, delimiter="\t"))
        self.assertEqual(
            [(row["IID"], row["Population"]) for row in rows],
            [("001", "One"), ("001", "Two")],
        )
        metadata.write_text("IID\tPopulation\n001\tOne\n")
        with self.assertRaisesRegex(ValueError, "require family IDs"):
            pca_plot(vectors, metadata, self.root)

    def test_native_vep_passes_a_quoted_input_stream_and_explicit_vcf_format(self):
        variants = self.root / "O'Reilly sample.vcf.gz"
        variants.write_bytes(gzip.compress(b"##fileformat=VCFv4.2\n"))
        job = self.job("vep", {"vcf": str(variants), "build": "GRCh38"})
        try:
            script = job.shell()
            self.assertIn("--format vcf --input_file STDIN", script)
            self.assertIn(
                "gzip -dc -- " + engine.Q(engine.linux(variants)) + " | vep ", script
            )
            self.assertIn("set -euo pipefail", script)
        finally:
            job.log_handle.close()

    def test_sv_comparison_checks_both_builds_before_comparison(self):
        job = self.job(
            "truvari",
            {
                "base": str(self.root / "base.vcf"),
                "comparison": str(self.root / "comparison.vcf"),
                "reference": str(self.root / "a.fa"),
                "build": "GRCh38",
            },
        )
        try:
            script = job.shell()
            self.assertEqual(script.count("check_build"), 2)
            self.assertIn("truvari bench -b", script)
            self.assertIn("sv_vergleichsergebnis", script)
        finally:
            job.log_handle.close()


if __name__ == "__main__":
    unittest.main()
