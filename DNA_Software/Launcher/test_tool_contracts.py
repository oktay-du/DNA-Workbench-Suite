import unittest, tempfile, gzip, bz2, lzma, zipfile, tarfile, io, json
from pathlib import Path
from unittest.mock import patch
import tool_contracts as c, source_store, suite_api, archive_io


class Contracts(unittest.TestCase):
    def test_docker_desktop_mount_preserves_host_path(self):
        import csv
        import engine

        with tempfile.TemporaryDirectory(prefix="dna, test ") as tmp:
            path = Path(tmp).resolve()
            mount = engine.kiri_bind(path, "/input", readonly=True, desktop=True)
        self.assertEqual(
            next(csv.reader([mount])),
            ["type=bind", "source=" + str(path), "target=/input", "readonly"],
        )

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.enterContext(patch("engine.container_cpu_threads", return_value=2))

    def tearDown(self):
        self.tmp.cleanup()

    def task(self, name):
        return next(t for t in suite_api.CAT()["tasks"] if t["id"] == name)

    def gate(self, task, key, p):
        t = self.task(task)
        f = next(f for f in t["fields"] if f["key"] == key)
        m = {"kind": source_store.classify(p.name), **c.probe(p)}
        return c.evaluate(t, f, p, m)

    def vcf(self, version="4.2"):
        return (
            "##fileformat=VCFv"
            + version
            + "\n##reference=GRCh38\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n1\t1\t.\tA\tG\t.\tPASS\t.\n"
        ).encode()

    def test_analysis_process_stops_if_status_cannot_be_persisted(self):
        import engine
        import subprocess
        import sys

        job = engine.Job.__new__(engine.Job)
        job.folder = self.root
        started = []
        spawn = subprocess.Popen

        def capture(*args, **kwargs):
            process = spawn(*args, **kwargs)
            started.append(process)
            return process

        with (
            patch.object(job, "log"),
            patch.object(job, "save", side_effect=OSError("status write failed")),
            patch.object(engine.subprocess, "Popen", side_effect=capture),
        ):
            try:
                with self.assertRaisesRegex(OSError, "status write failed"):
                    job.run_process(
                        [sys.executable, "-c", "import time; time.sleep(30)"]
                    )
                self.assertEqual(len(started), 1)
                self.assertIsNotNone(started[0].poll())
                self.assertTrue(started[0].stdout.closed)
            finally:
                for process in started:
                    if process.poll() is None:
                        process.kill()
                        process.wait()

    def test_tool_log_reads_long_lines_in_bounded_chunks(self):
        import engine
        import sys

        job = engine.Job.__new__(engine.Job)
        job.folder = self.root
        with patch.object(job, "log") as log, patch.object(job, "save"):
            job.run_process(
                [sys.executable, "-c", "import sys; sys.stdout.write('x' * 262155)"]
            )
        messages = [call.args[0] for call in log.call_args_list[1:]]
        self.assertEqual(sum(map(len, messages)), 262155)
        self.assertLessEqual(max(map(len, messages)), 64 * 1024)

    def test_analysis_waits_for_completion_instead_of_sleeping_after_a_short_tool(self):
        import engine
        from unittest.mock import Mock

        job = engine.Job.__new__(engine.Job)
        job.folder = self.root
        process = Mock(returncode=0, stdout=io.StringIO("ready\n"))
        process.poll.side_effect = [None, 0]
        with (
            patch.object(engine.subprocess, "Popen", return_value=process),
            patch.object(job, "log") as log,
            patch.object(job, "save") as save,
        ):
            job.run_process(["synthetic-tool"])
        process.wait.assert_called_once_with(timeout=1)
        save.assert_called_once()
        log.assert_any_call("ready")

    def test_cancelled_analysis_never_spawns_its_tool(self):
        import engine

        job = engine.Job.__new__(engine.Job)
        job.folder = self.root
        (job.folder / "abbrechen.request").touch()
        with (
            patch.object(engine.subprocess, "Popen") as spawn,
            self.assertRaises(InterruptedError),
        ):
            job.run_process(["tool"])
        spawn.assert_not_called()

    def test_every_file_field_has_explicit_contract(self):
        for t in suite_api.CAT()["tasks"]:
            for f in t["fields"]:
                if f["kind"] == "file":
                    self.assertTrue(c.contract(t, f)["formats"], (t["id"], f["key"]))

    def test_gzip_vcf_direct_zip_not_direct_for_vcf_tool(self):
        p = self.root / "sample.vcf.gz"
        p.write_bytes(gzip.compress(self.vcf()))
        self.assertTrue(self.gate("vcf_qc", "vcf", p)["accepted"])
        self.assertEqual(c.probe(p)["format_version"], "VCFv4.2")
        z = self.root / "sample.zip"
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("sample.vcf", self.vcf())
        r = self.gate("vcf_qc", "vcf", z)
        self.assertFalse(r["accepted"])
        self.assertIn("batch_extract", r["remedies"])

    def test_future_version_is_unverified_not_silently_accepted(self):
        p = self.root / "future.vcf"
        p.write_bytes(self.vcf("9.0"))
        r = self.gate("vcf_qc", "vcf", p)
        self.assertFalse(r["accepted"])
        self.assertIn("validate_format_version", r["remedies"])

    def test_htslib_tasks_accept_vcf_44_and_45(self):
        path = self.root / "sample.vcf"
        for version in ("4.4", "4.5"):
            path.write_bytes(self.vcf(version))
            for task, field in (
                ("inspect", "file"),
                ("vcf_qc", "vcf"),
                ("filter", "vcf"),
                ("normalize", "vcf"),
                ("variant_convert", "vcf"),
                ("merge", "files"),
            ):
                with self.subTest(version=version, task=task):
                    self.assertTrue(self.gate(task, field, path)["accepted"])
            self.assertFalse(self.gate("pharmcat", "vcf", path)["accepted"])

    def test_truncated_gzip_and_fake_extension_fail(self):
        p = self.root / "broken.vcf.gz"
        p.write_bytes(gzip.compress(self.vcf())[:-8])
        self.assertFalse(self.gate("vcf_qc", "vcf", p)["accepted"])
        p = self.root / "fake.vcf"
        p.write_text("not a VCF")
        self.assertFalse(self.gate("vcf_qc", "vcf", p)["accepted"])

    def test_invalid_deflate_reports_a_header_error_with_stdlib(self):
        path = self.root / "broken.vcf.gz"
        damaged = bytearray(gzip.compress(self.vcf()))
        damaged[10] |= 6  # Set both BTYPE bits to the reserved DEFLATE block type.
        path.write_bytes(damaged)
        with patch.dict("os.environ", {"DNA_GZIP_BACKEND": "stdlib"}):
            header = c.probe(path)
        self.assertEqual(header["compression"], "gzip")
        self.assertTrue(header["header_error"])

    def test_single_chip_zip_only_and_multi_payload_requires_batch(self):
        p = self.root / "chip.zip"
        with zipfile.ZipFile(p, "w") as f:
            f.writestr("raw.txt", "rsid chromosome position genotype")
        self.assertTrue(self.gate("chip_vcf", "file", p)["accepted"])
        with zipfile.ZipFile(p, "a") as f:
            f.writestr("second.txt", "other")
        self.assertFalse(self.gate("chip_vcf", "file", p)["accepted"])

    def test_bcf_only_supported_by_declared_adapters(self):
        p = self.root / "x.bcf"
        p.write_bytes(gzip.compress(b"BCF\x02\x02" + b"header"))
        self.assertTrue(self.gate("vcf_qc", "vcf", p)["accepted"])
        self.assertFalse(self.gate("pharmcat", "vcf", p)["accepted"])

    def test_reference_must_be_decoded_and_pgen_sidecars_required(self):
        p = self.root / "ref.fa.gz"
        p.write_bytes(gzip.compress(b">chr1\nACGT\n"))
        self.assertFalse(self.gate("normalize", "reference", p)["accepted"])
        p = self.root / "cohort.pgen"
        p.write_bytes(b"plink")
        self.assertFalse(self.gate("pca", "file", p)["accepted"])
        p.with_suffix(".psam").write_text("#IID")
        p.with_suffix(".pvar").write_text("#CHROM")
        self.assertTrue(self.gate("pca", "file", p)["accepted"])

    def test_archives_keep_outer_and_inner_names_and_sidecar_stems(self):
        p = self.root / "Oktay_genome_2026.zip"
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("lane/file.vcf.gz", gzip.compress(self.vcf()))
            z.writestr("lane/file.vcf.gz.tbi", b"index")
        rows = archive_io.unpack(p, self.root / "out")
        names = {Path(x).name for x in rows}
        self.assertIn("Oktay_genome_2026__file.vcf.gz", names)
        self.assertIn("Oktay_genome_2026__file.vcf.gz.tbi", names)
        self.assertTrue(p.exists())
        self.assertIn("lane/file.vcf.gz", rows.values())

    def test_zip_slip_and_case_collision_rejected(self):
        for names in [(".." + "/escape.txt",), ("A.txt", "a.txt")]:
            p = self.root / ("bad" + str(len(names)) + ".zip")
            with zipfile.ZipFile(p, "w") as z:
                for n in names:
                    z.writestr(n, "hello")
            with self.assertRaises(ValueError):
                archive_io.unpack(p, self.root / ("out" + str(len(names))))
        self.assertFalse((self.root / "escape.txt").exists())

    def test_single_streams_and_tar_extracted_checked(self):
        for ext, encode in [
            (".gz", gzip.compress),
            (".bz2", bz2.compress),
            (".xz", lzma.compress),
        ]:
            p = self.root / ("sample.vcf" + ext)
            p.write_bytes(encode(self.vcf()))
            rows = archive_io.unpack(p, self.root / ("out" + ext))
            self.assertEqual(next(Path(x).read_bytes() for x in rows), self.vcf())
        p = self.root / "reads.tar.gz"
        with tarfile.open(p, "w:gz") as z:
            data = b"@r\nACGT\n+\nIIII\n"
            m = tarfile.TarInfo("R1.fastq")
            m.size = len(data)
            z.addfile(m, io.BytesIO(data))
        rows = archive_io.unpack(p, self.root / "tarout")
        self.assertEqual(next(iter(rows.values())), "R1.fastq")

    def test_tar_symlinks_not_followed(self):
        p = self.root / "bad.tar"
        with tarfile.open(p, "w") as z:
            m = tarfile.TarInfo("link")
            m.type = tarfile.SYMTYPE
            m.linkname = "../../elsewhere"
            z.addfile(m)
        with self.assertRaises(ValueError):
            archive_io.unpack(p, self.root / "out")

    def test_unsupported_archive_is_explicit_not_fake_success(self):
        p = self.root / "x.7z"
        p.write_bytes(b"7z\xbc\xaf\x27\x1c")
        self.assertEqual(c.probe(p)["compression"], "7z")
        with self.assertRaisesRegex(ValueError, "no installed portable"):
            archive_io.unpack(p, self.root / "out")

    def test_cancelled_extraction_preserves_source(self):
        p = self.root / "cancel.zip"
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("raw.txt", "payload")
        with self.assertRaises(InterruptedError):
            archive_io.unpack(p, self.root / "out", lambda: True)
        self.assertTrue(p.exists())
        self.assertFalse(list((self.root / "out").glob("*.extracting")))

    def test_cancel_after_first_member_leaves_destination_reusable(self):
        archive = self.root / "retry.zip"
        dest = self.root / "out"
        first = dest / "first/retry__one.txt"
        dest.mkdir()
        existing = dest / "keep.txt"
        existing.write_text("existing")
        with zipfile.ZipFile(archive, "w") as stream:
            stream.writestr("first/one.txt", "one")
            stream.writestr("second/two.txt", "two")
        with self.assertRaises(InterruptedError):
            archive_io.unpack(archive, dest, first.exists)
        self.assertEqual(list(dest.iterdir()), [existing])
        self.assertEqual(
            set(archive_io.unpack(archive, dest).values()),
            {
                "first/one.txt",
                "second/two.txt",
            },
        )
        self.assertEqual(existing.read_text(), "existing")

    def test_concurrent_archive_publication_preserves_the_other_file(self):
        archive = self.root / "retry.zip"
        dest = self.root / "out"
        with zipfile.ZipFile(archive, "w") as stream:
            stream.writestr("one.txt", "first")
        publish = archive_io.durable_store.publish_new

        def competing_publish(part, target):
            target.write_text("already published")
            publish(part, target)

        with (
            patch.object(
                archive_io.durable_store,
                "publish_new",
                side_effect=competing_publish,
            ),
            self.assertRaisesRegex(ValueError, "already exists"),
        ):
            archive_io.unpack(archive, dest)
        self.assertEqual(list(dest.iterdir()), [dest / "retry__one.txt"])
        self.assertEqual((dest / "retry__one.txt").read_text(), "already published")

    def test_repacking_is_explicit_and_does_not_change_reference(self):
        import engine, json
        from unittest.mock import patch

        root = self.root / "suite"
        folder = root / "Projects/Launcher/P1/convert"
        folder.mkdir(parents=True)
        vcf = self.root / "source.vcf"
        vcf.write_bytes(self.vcf())
        req = folder / "inputs.json"
        req.write_text(
            json.dumps(
                {
                    "task": "variant_convert",
                    "person": "P1",
                    "inputs": {"vcf": str(vcf), "output_format": "VCF.gz (BGZF)"},
                }
            )
        )
        with patch.object(engine, "ROOT", root):
            job = engine.Job(req)
            try:
                job.validate()
                command = job.shell()
            finally:
                job.log_handle.close()
        self.assertIn("bcftools view -Oz", command)
        self.assertNotIn("liftover", command)
        self.assertNotIn("bcftools norm", command)

    def test_alignment_jobs_discard_input_aliases_after_producing_outputs(self):
        import engine

        job = engine.Job.__new__(engine.Job)
        job.folder = self.root
        job.out = self.root / "Results"
        job.task = self.task("bam_qc")
        fasta = self.root / "reference.fa.bgz"
        fasta.write_bytes(gzip.compress(b">1\nACGT\n"))
        job.v = {"bam": str(self.root / "alignment.cram"), "reference": str(fasta)}
        script = job.shell()
        align = engine.Q(job.o("reads.cram"))
        reference = engine.Q(job.o("referenz.fa.gz"))
        self.assertIn(f"if [ -L {align} ]; then unlink -- {align}; fi", script)
        self.assertIn(f"if [ -L {reference} ]; then unlink -- {reference}; fi", script)
        self.assertGreater(script.index("unlink"), script.index("multiqc "))
        self.assertNotIn("unlink -- " + engine.Q(engine.linux(fasta)), script)
        self.assertNotIn("unlink -- " + engine.Q(job.o("reads.cram.crai")), script)

    def test_alignment_routing_uses_bytes_when_the_filename_disagrees(self):
        import engine
        import on_demand

        cram = self.root / "export.bam"
        cram.write_bytes(b"CRAM\x03\x01" + b"\x00" * 20)
        variant = self.root / "renamed.cram"
        variant.write_bytes(self.vcf())
        self.assertEqual(on_demand.mapped("inspect", str(cram)), ["samtools"])
        self.assertEqual(on_demand.mapped("inspect", str(variant)), ["bcftools"])
        job = engine.Job.__new__(engine.Job)
        job.folder = self.root
        job.out = self.root / "Results"
        job.task = self.task("bam_qc")
        job.v = {"bam": str(cram)}
        with self.assertRaisesRegex(ValueError, "exact matching reference"):
            job.shell()
        fasta = self.root / "reference.fa"
        fasta.write_bytes(b">chr1\nACGT\n")
        job.v["reference"] = str(fasta)
        self.assertIn("reads.cram", job.shell())
        job.task = self.task("inspect")
        job.v = {"file": str(variant)}
        self.assertIn("bcftools stats", job.shell())
        job.v["file"] = str(cram)
        self.assertIn("samtools quickcheck -u -v", job.shell())

    def test_whatshap_repacks_only_ordinary_gzip_inputs(self):
        import engine
        from test_fast_gzip import bgzf

        job = engine.Job.__new__(engine.Job)
        job.folder = self.root
        job.out = self.root / "Results"
        job.task = self.task("whatshap")
        fasta = self.root / "reference.fa"
        fasta.write_bytes(b">chr1\nACGT\n")
        variants = self.root / "reads.vcf.bgz"
        job.v = {
            "vcf": str(variants),
            "alignment": str(self.root / "reads.cram"),
            "reference": str(fasta),
            "build": "GRCh38",
        }
        variants.write_bytes(gzip.compress(self.vcf()))
        script = job.shell()
        self.assertIn("repack_gzip_as_bgzf", script)
        self.assertIn(" EXIT", script)
        self.assertIn("whatshap-input.vcf.gz", script)
        variants.write_bytes(bgzf(self.vcf()) + bgzf(b""))
        self.assertNotIn("repack_gzip_as_bgzf", job.shell())

    def test_fastq_pair_preflight_detects_swapped_and_unrelated_reads(self):
        first = self.root / "read1.fastq"
        second = self.root / "read2.fastq.gz"
        first.write_bytes(b"@example 1:N:0:1\nACGT\n+\nIIII\n")
        read2 = b"\nACGT\n+\nIIII\n"
        for header, diagnostic in (
            (b"@example/2", None),
            (b"@unrelated/2", "different read IDs"),
            (b"@example/1", "mate labels disagree"),
            (b"@export_with_custom_unnumbered_identifier", None),
        ):
            with self.subTest(header=header):
                second.write_bytes(gzip.compress(header + read2))
                if diagnostic:
                    with self.assertRaisesRegex(ValueError, diagnostic):
                        c.check_fastq_mates(first, second)
                else:
                    c.check_fastq_mates(first, second)
        first.write_bytes(b"@example/1\nAC\nGT\n+\nIIII\n")
        c.check_fastq_mates(first, second)

    def test_opencravat_fallback_uses_its_own_environment(self):
        import linux_helpers
        from types import SimpleNamespace
        from unittest.mock import patch

        executable = self.root / "venv/bin/python"
        worker = executable.with_name("oc")
        package = SimpleNamespace(oc=None, util=None)
        with (
            patch.dict("sys.modules", {"cravat": package}),
            patch("importlib.metadata.version", return_value="3.2.5"),
            patch.object(linux_helpers.sys, "executable", str(executable)),
            patch("os.execv", side_effect=FileNotFoundError) as launch,
            self.assertRaises(FileNotFoundError),
        ):
            linux_helpers.run_opencravat("version")
        launch.assert_called_once_with(worker, [str(worker), "version"])

    def test_opencravat_only_uses_the_bounded_mapper_for_small_batches(self):
        path = self.root / "variants.vcf.gz"
        header, _, row = self.vcf().rstrip(b"\n").rpartition(b"\n")
        for count, expected in ((0, False), (1, True), (256, True), (257, False)):
            path.write_bytes(gzip.compress(header + b"\n" + (row + b"\n") * count))
            self.assertEqual(c.small_opencravat_batch(path), expected)
        path.write_bytes(gzip.compress(b"#" * (512 * 1024 + 1)))
        self.assertFalse(c.small_opencravat_batch(path))

    def test_pharmcat_distinguishes_empty_sources_from_called_reference_genotypes(self):
        path = self.root / "variants.vcf.gz"
        header, _, row = self.vcf().rstrip(b"\n").rpartition(b"\n")
        path.write_bytes(gzip.compress(header + b"\n"))
        with self.assertRaisesRegex(ValueError, "sample genotype column"):
            c.check_pharmcat_calls(path)
        header += b"\tFORMAT\tSynthetic\n"
        path.write_bytes(gzip.compress(header))
        with self.assertRaisesRegex(ValueError, "no called sample genotypes"):
            c.check_pharmcat_calls(path)
        path.write_bytes(gzip.compress(header + row + b"\tGT:DP\t.|.:2\n"))
        with self.assertRaisesRegex(ValueError, "no called sample genotypes"):
            c.check_pharmcat_calls(path)
        path.write_bytes(gzip.compress(header + row + b"\tGT:DP\t0|0:20\n"))
        c.check_pharmcat_calls(path)

    def test_sarek_writes_schema_compatible_samplesheet(self):
        import csv
        import engine
        import on_demand
        from unittest.mock import patch

        job = engine.Job.__new__(engine.Job)
        job.folder = self.root
        job.out = self.root / "Results"
        job.task = {"action": "sarek"}
        job.person = "P001_Ich"
        job.v = {
            "reference": str(self.root / "reference.fa"),
            "r1": str(self.root / "Read One.fastq.BGZ"),
            "r2": str(self.root / "Read Two.fastq.gz"),
            "sex": "XX",
            "caller": "haplotypecaller",
        }
        Path(job.v["reference"]).write_bytes(b">1\nACGT\n")
        raw = b"@fixture\nACGT\n+\nIIII\n"
        Path(job.v["r1"]).write_bytes(gzip.compress(raw))
        Path(job.v["r2"]).write_bytes(raw)
        with (
            patch.object(
                on_demand,
                "native_pipeline_docker_socket",
                return_value="/run/docker.sock",
            ),
            patch.object(on_demand, "host_command", return_value="/opt/nextflow"),
        ):
            script = job.shell()
        with (self.root / "samplesheet.csv").open(
            newline="", encoding="utf-8"
        ) as sheet:
            sample = next(csv.DictReader(sheet))
        self.assertEqual(sample["sample"], "P001_Ich")
        self.assertEqual(sample["sex"], "XX")
        self.assertEqual(
            sample["fastq_1"], engine.linux(self.root / "sarek-inputs/r1.fastq.gz")
        )
        self.assertEqual(
            sample["fastq_2"], engine.linux(self.root / "sarek-inputs/r2.fastq.gz")
        )
        self.assertIn(
            "Read One.fastq.BGZ",
            next(
                line
                for line in script.splitlines()
                if line.startswith("ln -s ") and "r1.fastq.gz" in line
            ),
        )
        self.assertIn(
            "Read Two.fastq.gz",
            next(
                line for line in script.splitlines() if line.startswith("gzip -c -- ")
            ),
        )
        self.assertIn("-params-file", script)
        self.assertEqual(
            json.loads((self.root / "sarek-params.json").read_text()),
            {"genome": None, "igenomes_ignore": True},
        )
        self.assertIn("nextflow-work", script)
        job.v["caller"] = "strelka"
        job.shell()
        self.assertTrue(
            json.loads((self.root / "sarek-params.json").read_text())[
                "save_output_as_bam"
            ]
        )

    def test_pgs_samplesheet_uses_alphanumeric_sampleset(self):
        import csv
        from linux_helpers import score_sheet

        score_sheet(self.root / "genotypes", "P001_Ich", self.root)
        with (self.root / "samplesheet.csv").open(newline="") as sheet:
            sample = next(csv.DictReader(sheet))
        self.assertEqual(sample["sampleset"], "P001Ich")
        self.assertEqual(sample["path_prefix"], "genotypes")

    def test_kiri_pipeline_refuses_unauthenticated_nextflow_launcher(self):
        import engine
        from unittest.mock import patch

        job = engine.Job.__new__(engine.Job)
        launcher = self.root / "nextflow-dist"
        with patch("runtime_security.cached", return_value=None) as cached:
            with self.assertRaisesRegex(ValueError, "approved local Nextflow launcher"):
                job.run_kiri_pipeline((None, None, self.root, launcher))
        cached.assert_called_once_with("nextflow", verify=True)

    def test_kiri_pipeline_prepares_windows_access_before_container_writes(self):
        import engine
        from system_tools import KiriRoute
        from unittest.mock import call, patch

        job = engine.Job.__new__(engine.Job)
        job.folder = self.root / "job"
        job.out = job.folder / "Results"
        job.out.mkdir(parents=True)
        job.task = {"action": "pgs"}
        job.v = {
            "vcf": str(self.root / "synthetic.vcf"),
            "score": str(self.root / "weights.txt"),
            "build": "GRCh38",
        }
        launcher = self.root / "nextflow-dist"
        pipeline = self.root / "pipeline"
        route = KiriRoute(["docker"], {}, "linux/amd64", "synthetic-image")
        cache = self.root / "DNA_Software/UserData/Launcher/Nextflow"
        with (
            patch.object(engine, "ROOT", self.root),
            patch.object(job, "shell", return_value="#!/bin/bash\n"),
            patch.object(job, "log"),
            patch("runtime_security.cached", return_value=launcher),
            patch("linux_helpers.check_build"),
            patch.object(engine, "container_cpu_threads", return_value=2) as threads,
            patch.object(engine, "prepare_container_output") as prepare,
            patch.object(job, "run_process") as run,
        ):
            run.side_effect = lambda *a, **k: self.assertEqual(
                prepare.call_args_list, [call(job.folder), call(cache)]
            )
            job.run_kiri_pipeline((route, route, pipeline, launcher))
        self.assertEqual(run.call_count, 2)
        threads.assert_called_once_with(route.prefix, route.env)
        self.assertIn(
            "plink2 --threads 2",
            (job.folder / "kiri-pipeline-prep.sh").read_text(encoding="utf-8"),
        )

    def test_kiri_conversion_limits_mounts_and_publishes_expected_files(self):
        import csv
        import engine
        from unittest.mock import patch

        source = self.root / "synthetic, sample.vcf"
        source.write_bytes(self.vcf())
        results = self.root / "Results"
        results.mkdir()
        job = engine.Job.__new__(engine.Job)
        job.folder = self.root
        job.out = results
        job.task = {"action": "variant_convert"}
        job.v = {"vcf": str(source), "output_format": "BCF"}
        prefix = ["docker", "--host", "local-kiri"]
        image_id = "sha256:" + "a" * 64

        def run(args, *, env, cancel_command):
            self.assertEqual(args[:4], [*prefix, "run"])
            self.assertIn("--pull=never", args)
            self.assertIn("--platform=linux/arm64", args)
            self.assertIn("--network=none", args)
            self.assertIn("--read-only", args)
            self.assertIn("--cap-drop=ALL", args)
            self.assertEqual(
                cancel_command, [*prefix, "rm", "-f", args[args.index("--name") + 1]]
            )
            mounts = [
                next(csv.reader([args[i + 1]]))
                for i, arg in enumerate(args)
                if arg == "--mount"
            ]
            self.assertEqual(
                mounts[1],
                [
                    "type=bind",
                    "source=" + engine.linux(source),
                    "target=/input",
                    "readonly",
                ],
            )
            self.assertEqual(mounts[0][-1], "target=/output")
            self.assertEqual(len(mounts), 2)
            self.assertIn(image_id, args)
            staging = next(
                p for p in self.root.iterdir() if p.is_dir() and p != results
            )
            prepare_output.assert_called_once_with(str(staging))
            (staging / "converted.bcf").write_bytes(b"BCF")
            (staging / "conversion_stats.txt").write_bytes(b"stats")
            (staging / "converted.bcf.csi").write_bytes(b"CSI")

        with (
            patch.object(job, "log"),
            patch.object(
                engine,
                "prepare_container_output",
                wraps=engine.prepare_container_output,
            ) as prepare_output,
            patch.object(job, "run_process", side_effect=run, create=True),
        ):
            job.run_with_kiri((prefix, {}, "linux/arm64", image_id))
        self.assertEqual((results / "converted.bcf").read_bytes(), b"BCF")
        self.assertEqual((results / "conversion_stats.txt").read_bytes(), b"stats")
        self.assertEqual((results / "converted.bcf.csi").read_bytes(), b"CSI")
        self.assertEqual(source.read_bytes(), self.vcf())

    def test_kiri_fastq_report_preserves_gzip_suffix_for_paired_reads(self):
        import engine
        from unittest.mock import patch

        job = engine.Job.__new__(engine.Job)
        job.folder = self.root
        job.out = self.root / "Results"
        job.out.mkdir()
        job.task = {"action": "fastq_report"}
        job.v = {
            "r1": str(self.root / "R 1.fastq.gz"),
            "r2": str(self.root / "R 2.fastq"),
        }

        raw = b"@fixture\nACGT\n+\nIIII\n"
        Path(job.v["r1"]).write_bytes(gzip.compress(raw))
        Path(job.v["r2"]).write_bytes(raw)

        def run(args, **kwargs):
            self.assertEqual(args[args.index("--cpus") + 1], "2")
            self.assertIn("--thread 2", args[-1])
            self.assertIn("--in1 /read1.gz", args[-1])
            self.assertIn("--in2 /read2", args[-1])
            self.assertTrue(any("target=/read1.gz,readonly" in arg for arg in args))
            staging = next(
                p for p in self.root.iterdir() if p.is_dir() and p != job.out
            )
            (staging / "fastq_quality.html").write_text("synthetic")
            (staging / "fastq_quality.json").write_text(
                '{"summary":{"before_filtering":{"total_reads":2}}}'
            )

        with (
            patch.object(job, "log"),
            patch.object(job, "run_process", side_effect=run),
        ):
            job.run_with_kiri((["docker"], {}, "linux/arm64", "image"))
        self.assertEqual(
            {p.name for p in job.out.iterdir()},
            {"fastq_quality.html", "fastq_quality.json"},
        )

    def test_kiri_normalization_checks_build_before_launch(self):
        import engine
        from unittest.mock import patch

        source = self.root / "sample.vcf"
        source.write_bytes(
            self.vcf().replace(
                b"##fileformat=VCFv4.2", b"##fileformat=VCFv4.2\n##reference=GRCh38"
            )
        )
        reference = self.root / "reference.fa"
        reference.write_text(">chr1\nACTG\n")
        job = engine.Job.__new__(engine.Job)
        job.folder = self.root
        job.out = self.root / "Results"
        job.out.mkdir()
        job.task = {"action": "normalize"}
        job.v = {"vcf": str(source), "reference": str(reference), "build": "GRCh37"}
        route = (["docker"], {}, "linux/arm64", "image")
        with patch.object(job, "run_process") as run:
            with self.assertRaisesRegex(ValueError, "GRCh38"):
                job.run_with_kiri(route)
            run.assert_not_called()

        job.v["build"] = "GRCh38"
        names = {"normalisiert.vcf.gz", "normalisiert.vcf.gz.tbi", "referenz.fa.fai"}

        def run(args, **kwargs):
            self.assertIn("--network=none", args)
            self.assertTrue(any("target=/reference,readonly" in arg for arg in args))
            self.assertIn("samtools faidx referenz.fa", args[-1])
            self.assertIn("--check-ref e", args[-1])
            staging = next(
                p for p in self.root.iterdir() if p.is_dir() and p != job.out
            )
            for name in names:
                (staging / name).write_text("synthetic")

        with (
            patch.object(job, "log"),
            patch.object(job, "run_process", side_effect=run),
        ):
            job.run_with_kiri(route)
        self.assertEqual({p.name for p in job.out.iterdir()}, names)

    def test_filter_expression_preserves_thresholds(self):
        from engine import variant_filter_options

        self.assertEqual(variant_filter_options({"pass_only": "All entries"}), [])
        self.assertEqual(
            variant_filter_options({"pass_only": "PASS only", "dp": "12", "gq": 30}),
            ["-i", 'FILTER="PASS" && (FMT/DP>=12 & FMT/GQ>=30)'],
        )
        with self.assertRaisesRegex(ValueError, "at least 0"):
            variant_filter_options({"dp": -1})

    def test_pharmcat_command_uses_a_canonical_suffix_without_copying_vcf(self):
        from engine import Job, linux

        job = Job.__new__(Job)
        job.folder = self.root
        job.out = self.root / "Results"
        job.task = self.task("pharmcat")
        for name, content, alias in (
            ("compressed.vcf", gzip.compress(self.vcf()), "vcf.vcf.gz"),
            ("reads.VCF.BGZ", gzip.compress(self.vcf()), "vcf.vcf.gz"),
            ("plain.vcf.gz", self.vcf(), "vcf.vcf"),
        ):
            with self.subTest(name=name):
                source = self.root / name
                source.write_bytes(content)
                job.v = {"vcf": str(source), "build": "GRCh38"}
                script = job.shell()
                self.assertIn("ln -sfn --", script)
                command = next(
                    line for line in script.splitlines() if line.startswith("pharmcat ")
                )
                self.assertIn(linux(job.folder / alias), command)
                self.assertEqual(source.read_bytes(), content)

    def test_fastp_shell_uses_suffixes_that_match_streams(self):
        from engine import Job, linux

        reads = self.root / "read 1.fastq.BGZ"
        mate = self.root / "read 2.fastq.gz"
        raw = b"@fixture\nACGT\n+\nIIII\n"
        reads.write_bytes(gzip.compress(raw))
        mate.write_bytes(raw)
        job = Job.__new__(Job)
        job.folder = self.root
        job.out = self.root / "Results"
        job.v = {"r1": str(reads), "r2": str(mate)}
        for action in ("fastq_qc", "fastq_report"):
            with self.subTest(action=action):
                job.task = self.task(action)
                script = job.shell()
                self.assertIn("ln -sfn --", script)
                line = next(
                    line for line in script.splitlines() if line.startswith("fastp ")
                )
                self.assertIn(linux(job.folder / "r1.fastq.gz"), line)
                self.assertIn(linux(job.folder / "r2.fastq"), line)
                self.assertNotIn(linux(mate), line)

    def test_fastp_rejects_zero_input_but_accepts_zero_retained_reads(self):
        from engine import verify_fastp_report

        report = self.root / "fastp.json"
        report.write_text(
            '{"summary":{"before_filtering":{"total_reads":4},'
            '"after_filtering":{"total_reads":0}}}'
        )
        verify_fastp_report(report)
        report.write_text('{"summary":{"before_filtering":{"total_reads":0}}}')
        with self.assertRaisesRegex(RuntimeError, "zero FASTQ records"):
            verify_fastp_report(report)
        report.write_text('{"summary":{"before_filtering":{"total_reads":true}}}')
        with self.assertRaisesRegex(RuntimeError, "invalid input read count"):
            verify_fastp_report(report)
        report.write_text('{"summary":')
        with self.assertRaisesRegex(RuntimeError, "readable quality summary"):
            verify_fastp_report(report)

    def test_fastq_mates_cannot_reference_the_same_file(self):
        from engine import Job

        reads = self.root / "reads.fastq"
        reads.write_text("@read\nACGT\n+\nIIII\n")
        mate = self.root / "other-name.fastq"
        mate.hardlink_to(reads)
        job = Job.__new__(Job)
        job.v = {"r1": str(reads), "r2": str(mate)}
        for task in ("fastq_qc", "fastq_report"):
            with self.subTest(task=task):
                job.task = self.task(task)
                with self.assertRaisesRegex(ValueError, "different files"):
                    job.validate()

    def test_reference_contract_accepts_bgzf_for_local_alignment_indexing(self):
        from test_fast_gzip import bgzf

        reference = self.root / "reference.FA.BGZ"
        raw = b">chrFixture\nACGT\n"
        reference.write_bytes(bgzf(raw) + bgzf(b""))
        for task in ("bam_qc", "normalize", "whatshap", "truvari"):
            with self.subTest(task=task):
                self.assertTrue(self.gate(task, "reference", reference)["accepted"])
        reference.write_bytes(gzip.compress(raw))
        self.assertFalse(self.gate("bam_qc", "reference", reference)["accepted"])

    def test_reference_and_fastq_identification_without_conventional_suffixes(self):
        from creative_exports import read_sequence
        from test_fast_gzip import bgzf
        from workflow_sources import metadata

        reference = self.root / "download.bgz"
        reference.write_bytes(bgzf(b">synthetic\r\nACGT\r\n") + bgzf(b""))
        for task in ("bam_qc", "normalize", "whatshap", "truvari"):
            self.assertTrue(self.gate(task, "reference", reference)["accepted"])
        self.assertEqual(metadata(reference)["kind"], "FASTA")

        reads = self.root / "download.data"
        record = b"@synthetic/1\r\nACGT\r\n+\r\nIIII\r\n"
        reads.write_bytes(gzip.compress(record))
        self.assertTrue(self.gate("fastq_qc", "r1", reads)["accepted"])
        self.assertEqual(metadata(reads)["kind"], "FASTQ")
        self.assertEqual(read_sequence(reads, 4)[0], "ACGT")

        reads.write_bytes(gzip.compress(record.replace(b"IIII", b"III")))
        self.assertFalse(self.gate("fastq_qc", "r1", reads)["accepted"])
        self.assertFalse(self.gate("bam_qc", "reference", reads)["accepted"])

    def test_build_detection_handles_uppercase_and_reads_only_zip_prefix(self):
        from linux_helpers import detected_build

        text = b"##reference=GRCh38\n"
        compressed = self.root / "example.VCF.GZ"
        compressed.write_bytes(gzip.compress(text))
        self.assertEqual(detected_build(compressed), "GRCh38")
        archive = self.root / "example.zip"
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as package:
            package.writestr("sample.txt", text + b"A" * 100_000)
        with patch.object(
            zipfile.ZipFile, "read", side_effect=AssertionError("unbounded read")
        ):
            self.assertEqual(detected_build(archive), "GRCh38")

    def test_vcf_build_uses_declared_assembly_and_rejects_conflicts(self):
        from linux_helpers import check_build

        path = self.root / "input.vcf"
        header = (
            "##fileformat=VCFv4.2\n"
            "##previousToolCommand=lift from GRCh38\n"
            "##contig=<ID=1,assembly=GRCh37>\n"
            "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tGRCh38_sample\n"
        )
        path.write_text(header, encoding="utf-8")
        self.assertEqual(check_build(path, "GRCh37"), "GRCh37")
        with self.assertRaisesRegex(ValueError, "declares GRCh37"):
            check_build(path, "GRCh38")
        path.write_text(
            header.replace("##previousToolCommand=", "##reference="), encoding="utf-8"
        )
        with self.assertRaisesRegex(ValueError, "Conflicting reference builds"):
            check_build(path, "GRCh37")

    def test_binary_variant_build_uses_only_the_bcf_header(self):
        from linux_helpers import check_build

        path = self.root / "variants.bcf"
        header = b"##fileformat=VCFv4.2\n##reference=GRCh37\n#CHROM\tPOS\x00"
        binary = b"BCF\x02\x02" + len(header).to_bytes(4, "little") + header
        path.write_bytes(gzip.compress(binary + b"GRCh38"))
        self.assertEqual(check_build(path, "GRCh37"), "GRCh37")
        large = (
            b"##fileformat=VCFv4.2\n##reference=GRCh37\n##description="
            + b"a" * (1024 * 1024)
            + b"\n#CHROM\tPOS\x00"
        )
        path.write_bytes(
            gzip.compress(b"BCF\x02\x02" + len(large).to_bytes(4, "little") + large)
        )
        self.assertEqual(check_build(path, "GRCh37"), "GRCh37")
        path.write_bytes(gzip.compress(binary[:-1]))
        with self.assertRaisesRegex(ValueError, "Truncated BCF header"):
            check_build(path, "GRCh37")

    def test_beagle_rejects_declared_build_mismatch_with_reference_panel(self):
        from engine import Job

        target = self.root / "target.vcf"
        panel = self.root / "panel.vcf"
        genetic_map = self.root / "chr1.map"
        target.write_bytes(self.vcf())
        panel.write_bytes(self.vcf().replace(b"GRCh38", b"GRCh37"))
        genetic_map.write_text("1 marker 0 1\n")
        job = Job.__new__(Job)
        job.task = self.task("beagle")
        job.v = {
            "vcf": str(target),
            "map": str(genetic_map),
            "refpanel": str(panel),
            "chrom": "1",
        }
        with self.assertRaisesRegex(
            ValueError, "input declares GRCh38.*panel declares GRCh37"
        ):
            job.validate()

    def test_native_multiqc_preserves_same_named_runs_and_requires_a_report(self):
        import os
        from engine import Job

        job = Job.__new__(Job)
        job.folder = self.root
        job.out = self.root / "Results"
        job.task = self.task("multiqc")
        job.v = {"folder": str(self.root)}
        plan = job.shell()
        self.assertIn("--dirs --filename multiqc_report.html", plan)
        self.assertRegex(plan, r"test -s .*multiqc_report\.html")
        if os.name == "nt":
            self.assertIn("command -v multiqc", plan)
            self.assertIn("dna_multiqc=(python3 -m multiqc)", plan)
            self.assertIn('"${dna_multiqc[@]}"', plan)

    def test_container_fastq_report_recognizes_bgzf_mates_and_preserves_bases(self):
        from engine import Job
        from test_fast_gzip import bgzf

        job = Job.__new__(Job)
        job.folder = self.root
        job.out = self.root / "Results"
        job.out.mkdir()
        job.task = {"action": "fastq_report"}
        job.v = {
            "r1": str(self.root / "reads1.fastq.BGZ"),
            "r2": str(self.root / "reads2.fq.GZ"),
        }
        sample = b"@fixture\nACGT\n+\nIIII\n"
        Path(job.v["r1"]).write_bytes(bgzf(sample) + bgzf(b""))
        Path(job.v["r2"]).write_bytes(gzip.compress(sample))
        job.task = self.task("fastq_report")
        job.validate()

        def run(args, **kwargs):
            self.assertTrue(any("target=/read1.gz,readonly" in arg for arg in args))
            self.assertTrue(any("target=/read2.gz,readonly" in arg for arg in args))
            self.assertIn("--disable_trim_poly_g", args[-1])
            self.assertIn("--in2 /read2.gz", args[-1])
            stage = next(
                path
                for path in self.root.iterdir()
                if path.is_dir() and path != job.out
            )
            (stage / "fastq_quality.html").write_text("synthetic")
            (stage / "fastq_quality.json").write_text(
                '{"summary":{"before_filtering":{"total_reads":2}}}'
            )

        with (
            patch.object(job, "run_process", side_effect=run),
            patch.object(job, "log"),
        ):
            job.run_with_kiri((["docker"], {}, "linux/arm64", "image"))
        self.assertEqual(len(list(job.out.iterdir())), 2)

    def test_merge_requires_distinct_files_before_running_bcftools(self):
        import engine

        source = self.root / "source.vcf"
        alias = self.root / "alias.vcf"
        other = self.root / "other.vcf"
        source.write_bytes(self.vcf())
        alias.hardlink_to(source)
        other.write_bytes(self.vcf())
        job = engine.Job.__new__(engine.Job)
        job.task = engine.TASKS["merge"]
        job.v = {"files": [str(source), str(alias)], "build": "GRCh38"}
        with self.assertRaisesRegex(ValueError, "only once"):
            job.validate()
        job.v["files"] = str(source)
        with self.assertRaisesRegex(ValueError, "at least two"):
            job.validate()
        job.v["files"] = [str(source), str(other)]
        job.validate()

    def test_kiri_merge_preserves_source_order_and_sample_maps(self):
        import engine
        from unittest.mock import patch

        sources = [self.root / name for name in ("first.vcf", "second, input.vcf")]
        for source in sources:
            source.write_bytes(self.vcf())
        job = engine.Job.__new__(engine.Job)
        job.folder = self.root
        job.out = self.root / "Results"
        job.out.mkdir()
        job.task = {"action": "merge"}
        job.v = {"files": [str(p) for p in sources], "build": "GRCh38"}
        route = (["docker"], {}, "linux/arm64", "image")
        result = "getrennte_proben.vcf.gz"

        native_script = job.shell()
        self.assertEqual(native_script.count("bcftools query -l"), 2)
        self.assertEqual(native_script.count("bcftools view --no-version"), 2)
        self.assertIn("DNA_SAMPLE_MAP=", native_script)
        self.assertIn("VCF does not contain samples.", native_script)

        def run(args, **kwargs):
            self.assertIn("--network=none", args)
            self.assertEqual(args[-1].count("bcftools view --no-version"), 2)
            for i in (1, 2):
                self.assertTrue(
                    any(f"target=/input_{i},readonly" in arg for arg in args)
                )
                self.assertIn(f"prefix=Source{i}", args[-1])
                self.assertIn(f"bcftools query -l quelle_{i}.vcf.gz", args[-1])
            self.assertIn(
                f"-m none -Oz -o {result} benannt_1.vcf.gz benannt_2.vcf.gz", args[-1]
            )
            staging = next(
                p for p in self.root.iterdir() if p.is_dir() and p != job.out
            )
            (staging / result).write_bytes(b"vcf")
            (staging / (result + ".tbi")).write_bytes(b"index")
            for i in (1, 2):
                sub = staging / f"Source__{i}"
                sub.mkdir()
                (sub / "neue_probennamen.txt").write_text(f"Source{i}_S1\n")
                (sub / "probenzuordnung.tsv").write_text(
                    f"Original\tLauncher_Name\nsame\tSource{i}_S1\n"
                )
                for name in (f"quelle_{i}.vcf.gz", f"benannt_{i}.vcf.gz"):
                    (staging / name).write_bytes(b"vcf")
                    (staging / (name + ".tbi")).write_bytes(b"index")

        with (
            patch.object(job, "log"),
            patch.object(job, "run_process", side_effect=run) as process,
        ):
            sources[1].write_bytes(self.vcf().replace(b"GRCh38", b"GRCh37"))
            with self.assertRaisesRegex(ValueError, "GRCh37"):
                job.run_with_kiri(route)
            process.assert_not_called()
            sources[1].write_bytes(self.vcf())
            job.run_with_kiri(route)
        self.assertTrue((job.out / (result + ".tbi")).is_file())
        for i in (1, 2):
            mapping = job.out / f"Source__{i}" / "probenzuordnung.tsv"
            self.assertIn(f"same\tSource{i}_S1", mapping.read_text())

    def test_kiri_cram_qc_requires_reference_and_publishes_indices_and_report(self):
        import engine
        from unittest.mock import patch

        job = engine.Job.__new__(engine.Job)
        job.folder = self.root
        job.out = self.root / "Results"
        job.out.mkdir()
        job.task = {"action": "bam_qc"}
        job.v = {"bam": str(self.root / "sample.cram")}
        route = (["docker"], {}, "linux/arm64", "image")
        with self.assertRaisesRegex(ValueError, "matching reference"):
            job.run_with_kiri(route)
        job.v["reference"] = str(self.root / "reference.FA")
        Path(job.v["reference"]).write_bytes(gzip.compress(b">chr1\nACGT\n"))
        output_files = (
            "reads.cram.crai",
            "referenz.fa.gz.fai",
            "referenz.fa.gz.gzi",
            "flagstat.txt",
            "samtools_stats.txt",
            "abdeckung.mosdepth.global.dist.txt",
            "abdeckung.mosdepth.summary.txt",
            "qualitaetsbericht/multiqc_report.html",
            "qualitaetsbericht/multiqc_data/multiqc_sources.txt",
        )

        def run(args, **kwargs):
            self.assertIn("--network=none", args)
            self.assertTrue(any("target=/alignment,readonly" in arg for arg in args))
            self.assertTrue(any("target=/reference,readonly" in arg for arg in args))
            command = args[-1]
            self.assertIn("samtools faidx referenz.fa.gz", command)
            self.assertRegex(command, r"samtools index -@ \d+ reads\.cram")
            self.assertIn(
                "--input-fmt-option reference=referenz.fa.gz reads.cram", command
            )
            self.assertIn(
                "--reference referenz.fa.gz reads.cram > samtools_stats.txt", command
            )
            self.assertIn("--fasta referenz.fa.gz abdeckung reads.cram", command)
            self.assertIn("multiqc flagstat.txt samtools_stats.txt", command)
            staging = next(
                p for p in self.root.iterdir() if p.is_dir() and p != job.out
            )
            for filename in output_files:
                path = staging / filename
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("synthetic")

        with (
            patch.object(job, "log"),
            patch.object(job, "run_process", side_effect=run),
        ):
            job.run_with_kiri(route)
        self.assertEqual(
            {
                p.relative_to(job.out).as_posix()
                for p in job.out.rglob("*")
                if p.is_file()
            },
            set(output_files),
        )

    def test_kiri_plink_jobs_publish_the_same_named_results(self):
        import engine
        from unittest.mock import patch

        source = self.root / "sample.vcf"
        source.write_bytes(self.vcf())
        actions = {
            "roh": (
                "--homozyg --out roh",
                "roh_input.bed roh_input.bim roh_input.fam roh_input.log "
                "roh.hom roh.hom.indiv roh.hom.summary roh.log",
            ),
            "kinship": (
                "--set-all-var-ids '@:#:$r:$a' --rm-dup error --make-king-table",
                "familie.pgen familie.pvar familie.psam familie.log "
                "verwandtschaft.kin0 verwandtschaft.log",
            ),
        }
        for action, (option, files) in actions.items():
            with self.subTest(action=action):
                job = engine.Job.__new__(engine.Job)
                job.folder = self.root / action
                job.out = job.folder / "Results"
                job.out.mkdir(parents=True)
                job.task = {"action": action}
                job.v = {"vcf": str(source)}
                if action == "kinship":
                    self.assertIn(option, job.shell())

                def run(args, **kwargs):
                    self.assertIn(option, args[-1])
                    self.assertTrue(
                        any("target=/input,readonly" in arg for arg in args)
                    )
                    stage = next(p for p in job.folder.iterdir() if p != job.out)
                    for filename in files.split():
                        (stage / filename).write_text("synthetic")

                with (
                    patch.object(job, "log"),
                    patch.object(job, "run_process", side_effect=run),
                ):
                    job.run_with_kiri((["docker"], {}, "linux/arm64", "image"))
                self.assertEqual(
                    {p.name for p in job.out.iterdir()}, set(files.split())
                )

    def test_kiri_pca_mounts_only_selected_pgen_sidecars(self):
        import engine
        from unittest.mock import patch

        job = engine.Job.__new__(engine.Job)
        job.folder = self.root
        job.out = self.root / "Results"
        job.out.mkdir()
        job.task = {"action": "pca"}
        source = self.root / "cohort.pgen"
        labels = self.root / "labels.tsv"
        for path in (
            source,
            source.with_name(source.name + ".pgi"),
            source.with_suffix(".psam"),
            source.with_suffix(".pvar.zst"),
            labels,
        ):
            path.touch()
        job.v = {"file": str(source), "labels": str(labels)}
        files = {
            "kohorte.pgen",
            "kohorte.pvar",
            "kohorte.psam",
            "kohorte.log",
            "ld.prune.in",
            "ld.log",
            "pca_k.txt",
            "pca.eigenval",
            "pca.eigenvec",
            "pca.log",
            "pca_interaktiv.html",
            "pca_mit_metadaten.tsv",
        }

        def run(args, **kwargs):
            self.assertIn("--network=none", args)
            self.assertEqual(args.count("--mount"), 7)
            for target in (
                "/cohort.pgen",
                "/cohort.pgen.pgi",
                "/cohort.psam",
                "/cohort.pvar.zst",
                "/labels",
                "/pca_helpers.py",
            ):
                self.assertTrue(any(f"target={target},readonly" in arg for arg in args))
            self.assertIn("--pfile /cohort vzs", args[-1])
            self.assertEqual(args[-1].count("--set-all-var-ids '@:#:$r:$a'"), 2)
            self.assertEqual(args[-1].count("--rm-dup error"), 2)
            self.assertLess(
                args[-1].index("pca_count"), args[-1].index("--indep-pairwise")
            )
            self.assertIn("pca_plot pca.eigenvec /labels", args[-1])
            stage = next(p for p in self.root.iterdir() if p.is_dir() and p != job.out)
            for name in files:
                (stage / name).write_text("synthetic")
            (stage / "pca_mode.txt").touch()

        with (
            patch.object(job, "log"),
            patch.object(job, "run_process", side_effect=run),
        ):
            job.run_with_kiri((["docker"], {}, "linux/arm64", "image"))
        self.assertEqual({p.name for p in job.out.iterdir()}, files | {"pca_mode.txt"})

    def test_kiri_beagle_passes_reference_and_keeps_imputation_disabled(self):
        import engine
        from unittest.mock import patch

        job = engine.Job.__new__(engine.Job)
        job.folder = self.root
        job.out = self.root / "Results"
        job.out.mkdir()
        job.task = {"action": "beagle"}
        job.v = {
            "vcf": str(self.root / "cohort.vcf.bgz"),
            "map": str(self.root / "chr1.map"),
            "refpanel": str(self.root / "panel.vcf"),
            "chrom": "1",
        }

        prefixed = self.vcf().replace(b"\n1\t", b"\nchr1\t")
        Path(job.v["vcf"]).write_bytes(gzip.compress(prefixed))
        Path(job.v["refpanel"]).write_bytes(prefixed)
        Path(job.v["map"]).write_bytes(gzip.compress(b"chr1 rs1 0.1 1\n"))

        def run(args, **kwargs):
            self.assertIn("--network=none", args)
            self.assertIn("gt=/input.vcf.gz", args[-1])
            self.assertIn("map=/map.gz", args[-1])
            self.assertIn("chrom=chr1", args[-1])
            self.assertIn("ref=/panel.vcf", args[-1])
            self.assertIn("impute=false", args[-1])
            for target in ("/input.vcf.gz", "/map.gz", "/panel.vcf"):
                self.assertTrue(any(f"target={target},readonly" in arg for arg in args))
            stage = next(p for p in self.root.iterdir() if p.is_dir() and p != job.out)
            for name in ("phasiert.vcf.gz", "phasiert.log"):
                (stage / name).write_text("synthetic")

        with (
            patch.object(job, "log"),
            patch.object(job, "run_process", side_effect=run),
        ):
            job.run_with_kiri((["docker"], {}, "linux/arm64", "image"))
        self.assertEqual(
            {p.name for p in job.out.iterdir()}, {"phasiert.vcf.gz", "phasiert.log"}
        )

    def test_beagle_names_must_match_the_target_and_the_genetic_map(self):
        from engine import beagle_chromosome

        vcf = self.root / "fixture.vcf"
        genetic_map = self.root / "genetic.map"
        vcf.write_bytes(self.vcf().replace(b"\n1\t", b"\nchr1\t"))
        values = {"vcf": str(vcf), "chrom": "1", "map": str(genetic_map)}
        genetic_map.write_text("1 rs1 0.1 1\n")
        with self.assertRaisesRegex(ValueError, "chromosome chr1"):
            beagle_chromosome(values)
        genetic_map.write_text("chr1 rs1 0.1 1\n")
        self.assertEqual(beagle_chromosome(values), "chr1")
        # A VCF can omit contig declarations and have a differently spelled
        # chromosome before the selected one.
        vcf.write_bytes(
            self.vcf().replace(b"\n1\t", b"\n2\t") + b"chr1\t1\t.\tA\tG\t.\tPASS\t.\n"
        )
        self.assertEqual(beagle_chromosome(values), "chr1")
        unprefixed = self.root / "panel.vcf"
        unprefixed.write_bytes(self.vcf())
        values["refpanel"] = str(unprefixed)
        with self.assertRaisesRegex(ValueError, "same chromosome names"):
            beagle_chromosome(values)

    def test_compressed_genetic_map_allowed_for_the_two_java_adapters(self):
        genetic_map = self.root / "genetic.map.gz"
        genetic_map.write_bytes(gzip.compress(b"1 rsA 0.1 10\n1 rsB 0.2 20\n"))
        for task in ("beagle", "ibd"):
            self.assertTrue(self.gate(task, "map", genetic_map)["accepted"])
        self.assertFalse(self.gate("rfmix", "map", genetic_map)["accepted"])

    def test_gatk_rejects_gzip_that_cannot_have_a_variant_index(self):
        variants = self.root / "fixture.vcf.gz"
        variants.write_bytes(gzip.compress(self.vcf()))
        self.assertIn(
            "decode_or_repack", self.gate("gatk_validate", "vcf", variants)["remedies"]
        )
        variants = self.root / "fixture.vcf"
        variants.write_bytes(self.vcf())
        self.assertTrue(self.gate("gatk_validate", "vcf", variants)["accepted"])

    def test_hap_ibd_preflight_catches_missing_and_unphased_genotypes(self):
        from engine import validate_hapibd_input

        path = self.root / "fixture.vcf.bgz"
        header = (
            b"##fileformat=VCFv4.2\n"
            b"#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tSampleA\tSampleB\n"
        )
        prefix = b"chr1\t100\t.\tA\tG\t60\tPASS\t.\tGT:DP\t1|0:37\t"
        path.write_bytes(gzip.compress(header + prefix + b"0|1:17\n"))
        validate_hapibd_input(path, lambda: False)
        with self.assertRaises(InterruptedError):
            validate_hapibd_input(path, lambda: True)
        for sample in (b"0/1:17", b"0|.:17", b".:17", b""):
            with self.subTest(sample=sample):
                path.write_bytes(gzip.compress(header + prefix + sample + b"\n"))
                with self.assertRaisesRegex(
                    ValueError, "phased, non-missing genotypes"
                ):
                    validate_hapibd_input(path, lambda: False)
        path.write_bytes(gzip.compress(header + prefix + b"0|8:17\n"))
        with self.assertRaisesRegex(ValueError, "allele absent from REF/ALT"):
            validate_hapibd_input(path, lambda: False)
        multisite = prefix.replace(b"\tG\t", b"\tG,T\t") + b"1|2:17\n"
        path.write_bytes(gzip.compress(header + multisite))
        validate_hapibd_input(path, lambda: False)
        path.write_bytes(
            gzip.compress(header + multisite + multisite.replace(b"\t100\t", b"\t90\t"))
        )
        with self.assertRaisesRegex(ValueError, "sorted by position"):
            validate_hapibd_input(path, lambda: False)

    def test_hap_ibd_checks_per_sample_ploidy_across_records(self):
        from engine import validate_hapibd_input

        path = self.root / "ploidy.vcf"
        header = (
            b"##fileformat=VCFv4.2\n"
            b"#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tSampleA\tSampleB\n"
        )
        columns = b"\t.\tA\tG\t60\tPASS\t.\tGT:EXTRA\t"
        for first, later, valid in (
            (b"0:note|text\t0", b"1\t1", True),
            (b"0|1\t1", b"1|0\t0", True),
            (b"0|1\t1", b"0\t1|1", False),
            (b"0|1\t1|1", b"0\t1|1", False),
        ):
            path.write_bytes(
                header
                + b"chr1\t100"
                + columns
                + first
                + b"\n"
                + b"chr2\t100"
                + columns
                + later
                + b"\n"
            )
            with self.subTest(first=first, later=later):
                if valid:
                    validate_hapibd_input(path, lambda: False)
                else:
                    with self.assertRaisesRegex(ValueError, "same ploidy.*record 2"):
                        validate_hapibd_input(path, lambda: False)

    def test_kiri_hap_ibd_preserves_gzip_input_and_all_three_outputs(self):
        import engine
        from unittest.mock import patch

        job = engine.Job.__new__(engine.Job)
        job.folder = self.root
        job.out = self.root / "Results"
        job.out.mkdir()
        job.task = {"action": "ibd"}
        job.v = {
            "vcf": str(self.root / "cohort.vcf.bgz"),
            "map": str(self.root / "chr1.map"),
        }
        Path(job.v["vcf"]).write_bytes(gzip.compress(self.vcf()))
        Path(job.v["map"]).write_bytes(gzip.compress(b"chr1 rs1 0.1 1\n"))
        outputs = {"segmente.ibd.gz", "segmente.hbd.gz", "segmente.log"}

        def run(args, **kwargs):
            self.assertIn("--network=none", args)
            self.assertIn(
                "gt=/input.vcf.gz map=/map.gz out=segmente nthreads=", args[-1]
            )
            self.assertEqual(args.count("--mount"), 3)
            for target in ("/input.vcf.gz", "/map.gz"):
                self.assertTrue(any(f"target={target},readonly" in arg for arg in args))
            stage = next(p for p in self.root.iterdir() if p.is_dir() and p != job.out)
            for name in outputs - {"segmente.hbd.gz"}:
                (stage / name).write_text("synthetic")
            if complete:
                (stage / "segmente.hbd.gz").write_bytes(gzip.compress(b""))

        route = (["docker"], {}, "linux/arm64", "image")
        with (
            patch.object(job, "log"),
            patch.object(job, "run_process", side_effect=run),
        ):
            complete = False
            with self.assertRaisesRegex(RuntimeError, "expected result files"):
                job.run_with_kiri(route)
            self.assertFalse(list(job.out.iterdir()))
            complete = True
            job.run_with_kiri(route)
        self.assertEqual({p.name for p in job.out.iterdir()}, outputs)

    def test_kiri_reference_export_mounts_selected_panel_files(self):
        import engine
        from unittest.mock import patch

        panel = self.root / "References/HGDP_GRCh38/hgdp_statphase"
        panel.parent.mkdir(parents=True)
        for suffix in (".pgen", ".pvar.zst", ".psam"):
            panel.with_suffix(suffix).write_text("synthetic")
        job = engine.Job.__new__(engine.Job)
        job.folder = self.root
        job.out = self.root / "Results"
        job.out.mkdir()
        job.task = {"action": "ref_export"}
        job.v = {"panel": "HGDP GRCh38", "chrom": "22"}
        route = (["docker"], {}, "linux/arm64", "image")
        names = {
            "referenz_chr22.vcf.gz",
            "referenz_chr22.vcf.gz.tbi",
            "referenz_chr22.log",
        }

        def run(args, **kwargs):
            self.assertIn("--network=none", args)
            self.assertEqual(args.count("--mount"), 4)
            for suffix in (".pgen", ".pvar.zst", ".psam"):
                self.assertTrue(
                    any(
                        f"source={engine.linux(panel.with_suffix(suffix))},target=/panel{suffix},readonly"
                        in arg
                        for arg in args
                    )
                )
            self.assertIn("--pfile /panel vzs --chr 22", args[-1])
            self.assertIn("-ft referenz_chr22.vcf.gz", args[-1])
            stage = next(
                p
                for p in self.root.iterdir()
                if p not in {job.out, self.root / "References"}
            )
            for name in names:
                (stage / name).write_text("synthetic")

        with (
            patch.object(engine, "ROOT", self.root),
            patch.object(job, "log"),
            patch.object(job, "run_process", side_effect=run) as process,
        ):
            job.v["panel"] = "1000 Genomes GRCh38"
            with self.assertRaisesRegex(ValueError, "not installed or incomplete"):
                job.run_with_kiri(route)
            process.assert_not_called()
            job.v["panel"] = "HGDP GRCh38"
            job.run_with_kiri(route)
        self.assertEqual({p.name for p in job.out.iterdir()}, names)

    def test_kiri_peddy_accepts_a_report_without_sex_chromosome_results(self):
        import engine
        from unittest.mock import patch

        source = self.root / "sample.vcf"
        source.write_bytes(self.vcf())
        job = engine.Job.__new__(engine.Job)
        job.folder = self.root
        job.out = self.root / "Results"
        job.out.mkdir()
        job.task = {"action": "peddy"}
        job.v = {
            "vcf": str(source),
            "ped": str(self.root / "family.ped"),
            "build": "GRCh38",
        }
        results = {
            "peddy_input.vcf.gz",
            "peddy_input.vcf.gz.tbi",
            "familien_qc.html",
            "familien_qc.peddy.ped",
            "familien_qc.het_check.csv",
            "familien_qc.ped_check.csv",
            "familien_qc.background_pca.json",
        }

        def run(args, **kwargs):
            self.assertIn("--network=none", args)
            self.assertTrue(any("target=/pedigree,readonly" in arg for arg in args))
            self.assertIn("--sites hg38 --prefix familien_qc", args[-1])
            stage = next(p for p in self.root.iterdir() if p.is_dir() and p != job.out)
            for name in results:
                (stage / name).write_text("synthetic")

        route = (["docker"], {}, "linux/arm64", "image")
        with (
            patch.object(job, "log"),
            patch.object(job, "run_process", side_effect=run) as process,
        ):
            job.v["build"] = "GRCh37"
            with self.assertRaisesRegex(ValueError, "GRCh38"):
                job.run_with_kiri(route)
            process.assert_not_called()
            job.v["build"] = "GRCh38"
            job.run_with_kiri(route)
        self.assertEqual({p.name for p in job.out.iterdir()}, results)

    def test_kiri_whatshap_creates_local_cram_and_reference_indices(self):
        import engine
        from unittest.mock import patch

        source = self.root / "sample.vcf.gz"
        source.write_bytes(gzip.compress(self.vcf()))
        job = engine.Job.__new__(engine.Job)
        job.folder = self.root
        job.out = self.root / "Results"
        job.out.mkdir()
        job.task = {"action": "whatshap"}
        job.v = {
            "vcf": str(source),
            "alignment": str(self.root / "sample.cram"),
            "reference": str(self.root / "reference.fa.bgz"),
            "build": "GRCh38",
        }
        Path(job.v["reference"]).write_bytes(gzip.compress(b">chr1\nACGT\n"))
        outputs = {"read_phased.vcf", "phase_stats.tsv"}

        def run(args, **kwargs):
            self.assertIn("--network=none", args)
            for target in ("/input.vcf.gz", "/alignment", "/reference", "/helpers.py"):
                self.assertTrue(any(f"target={target},readonly" in arg for arg in args))
            self.assertIn(
                "repack_gzip_as_bgzf /input.vcf.gz whatshap-input.vcf.gz", args[-1]
            )
            self.assertIn("samtools faidx reference.fa.gz", args[-1])
            self.assertIn(
                "reads.cram && whatshap phase --reference reference.fa.gz", args[-1]
            )
            stage = next(p for p in self.root.iterdir() if p.is_dir() and p != job.out)
            for name in outputs | {"reads.cram.crai", "reference.fa.gz.fai"}:
                (stage / name).write_text("synthetic")

        with (
            patch.object(job, "log"),
            patch.object(job, "run_process", side_effect=run) as process,
        ):
            job.v["build"] = "GRCh37"
            with self.assertRaisesRegex(ValueError, "GRCh38"):
                job.run_with_kiri((["docker"], {}, "linux/arm64", "image"))
            process.assert_not_called()
            job.v["build"] = "GRCh38"
            job.run_with_kiri((["docker"], {}, "linux/arm64", "image"))
        self.assertEqual({p.name for p in job.out.iterdir()}, outputs)

    def test_kiri_variant_comparison_and_lineage_jobs(self):
        import engine
        from unittest.mock import patch

        cases = {
            "truvari": (
                {"base": "base.vcf", "comparison": "other.vcf", "reference": "ref.fa"},
                "samtools faidx reference.fa && truvari bench",
                (
                    "sv_basis.vcf.gz",
                    "sv_basis.vcf.gz.tbi",
                    "sv_vergleich.vcf.gz",
                    "sv_vergleich.vcf.gz.tbi",
                    "sv_vergleichsergebnis/summary.json",
                ),
            ),
            "mito": (
                {"vcf": "mt.vcf"},
                "--tree phylotree-fu-rcrs@1.3",
                ("mt_input.vcf.gz", "mt_input.vcf.gz.tbi", "haplogroups.txt"),
            ),
            "yhaplo": (
                {"vcf": "y.vcf"},
                "yhaplo -i y_input.vcf.gz -o yhaplo -aao",
                (
                    "y_input.vcf.gz",
                    "y_input.vcf.gz.tbi",
                    "yhaplo/haplogroups.y_input.txt",
                ),
            ),
            "pharmcat": (
                {"vcf": "pharm.vcf"},
                "-o pharmcat -bf pharmakogenetik",
                ("pharmcat/pharmakogenetik.report.html",),
            ),
            "gatk_validate": (
                {"vcf": "input.vcf", "reference": "reference.fa"},
                "--validation-type-to-exclude IDS",
                ("referenz.fa.fai", "referenz.dict"),
            ),
            "compare": (
                {"a": "one.vcf", "b": "two.vcf"},
                "/helpers.py compare /a.vcf /b.vcf GRCh37 GRCh37",
                ("konflikte.tsv", "vergleich.json", "report.html"),
            ),
        }
        route = (["docker"], {}, "linux/arm64", "image")
        for action, (inputs, expected_command, outputs) in cases.items():
            with self.subTest(action=action):
                job = engine.Job.__new__(engine.Job)
                job.folder = self.root / action
                job.out = job.folder / "Results"
                job.out.mkdir(parents=True)
                job.task = {"action": action}
                build = "GRCh38" if action == "pharmcat" else "GRCh37"
                job.v = {"build": build, "build_a": build, "build_b": build}
                for key, name in inputs.items():
                    path = job.folder / name
                    path.write_bytes(self.vcf().replace(b"GRCh38", build.encode()))
                    job.v[key] = str(path)

                def run(args, **kwargs):
                    self.assertIn("--network=none", args)
                    self.assertIn(expected_command, args[-1])
                    self.assertEqual(
                        sum(arg.endswith(",readonly") for arg in args),
                        len(inputs) + (action == "compare"),
                    )
                    stage = next(
                        p for p in job.folder.iterdir() if p.is_dir() and p != job.out
                    )
                    for name in outputs:
                        output = stage / name
                        output.parent.mkdir(exist_ok=True)
                        output.write_text(
                            '{"TP-base":0,"TP-comp":0,"FP":0,"FN":0,"base cnt":0,"comp cnt":0}'
                            if name == "sv_vergleichsergebnis/summary.json"
                            else "synthetic"
                        )

                with (
                    patch.object(job, "log"),
                    patch.object(job, "run_process", side_effect=run) as process,
                ):
                    if action in {"truvari", "yhaplo"}:
                        job.v["build"] = "GRCh38"
                        with self.assertRaisesRegex(ValueError, "GRCh37"):
                            job.run_with_kiri(route)
                        process.assert_not_called()
                        job.v["build"] = "GRCh37"
                    job.run_with_kiri(route)
                self.assertEqual(
                    {
                        p.relative_to(job.out).as_posix()
                        for p in job.out.rglob("*")
                        if p.is_file()
                    },
                    set(outputs),
                )

    def test_kiri_vep_uses_only_the_versioned_cache_and_input(self):
        import engine
        from unittest.mock import patch

        cache = self.root / "References/VEP/homo_sapiens/116_GRCh38"
        cache.mkdir(parents=True)
        source = self.root / "sample.vcf"
        source.write_bytes(gzip.compress(self.vcf()))
        annotated = self.vcf().replace(
            b"#CHROM",
            b'##INFO=<ID=CSQ,Number=.,Type=String,Description="Consequence">\n#CHROM',
        )
        job = engine.Job.__new__(engine.Job)
        job.folder = self.root
        job.out = self.root / "Results"
        job.out.mkdir()
        job.task = {"action": "vep"}
        job.v = {"vcf": str(source), "build": "GRCh38"}
        route = (["docker"], {}, "linux/arm64", "image")

        def run(args, **kwargs):
            self.assertIn("--network=none", args)
            self.assertIn(
                "--offline --cache --dir_cache /cache --cache_version 116 --assembly GRCh38",
                args[-1],
            )
            self.assertTrue(
                any(
                    "target=/cache/homo_sapiens/116_GRCh38,readonly" in arg
                    for arg in args
                )
            )
            self.assertTrue(any("target=/input.vcf.gz,readonly" in arg for arg in args))
            self.assertIn("--input_file /input.vcf.gz", args[-1])
            self.assertEqual(args.count("--mount"), 3)
            stage = next(
                p
                for p in self.root.iterdir()
                if p.is_dir() and p.name not in {"Results", "References"}
            )
            (stage / "vep_annotation.vcf").write_bytes(annotated)

        with (
            patch.object(engine, "ROOT", self.root),
            patch.object(job, "log"),
            patch.object(job, "run_process", side_effect=run) as process,
        ):
            with self.assertRaisesRegex(ValueError, "116 GRCh38 cache"):
                job.run_with_kiri(route)
            process.assert_not_called()
            (cache / "info.txt").write_text("Fixture cache 116 GRCh38")
            (cache / "1").mkdir()
            (cache / "1/1-1000000.gz").touch()
            job.run_with_kiri(route)
        self.assertEqual((job.out / "vep_annotation.vcf").read_bytes(), annotated)

    def test_annotation_and_comparison_validators_require_their_real_outputs(self):
        from engine import verify_truvari_report, verify_vep_report

        report = self.root / "report.json"
        report.write_text('{"TP-base":2,"TP-comp":2,"FP":false,"FN":0}')
        with self.assertRaisesRegex(RuntimeError, "summary is incomplete"):
            verify_truvari_report(report)
        report.write_text(
            '{"TP-base":0,"TP-comp":0,"FP":0,"FN":1,"base cnt":1,"comp cnt":0}'
        )
        self.assertEqual(verify_truvari_report(report), (1, 0))
        report.write_text(
            '{"TP-base":0,"TP-comp":0,"FP":0,"FN":1,"base cnt":2,"comp cnt":0}'
        )
        with self.assertRaisesRegex(RuntimeError, "inconsistent variant counts"):
            verify_truvari_report(report)
        variants = self.root / "result.vcf"
        variants.write_bytes(self.vcf())
        with self.assertRaisesRegex(RuntimeError, "CSQ annotation header"):
            verify_vep_report(variants)
        variants.write_bytes(
            b"##fileformat=VCFv4.2\n##INFO=<ID=CSQ,Number=.,Type=String>\n"
        )
        with self.assertRaisesRegex(RuntimeError, "VCF column header"):
            verify_vep_report(variants)

    def test_vep_validates_large_headers_and_rejects_partial_columns(self):
        from engine import verify_vep_report

        path = self.root / "annotation.vcf"
        header = b"##fileformat=VCFv4.2\n##INFO=<ID=CSQ,Number=.,Type=String>\n"
        long_metadata = (b"##description=" + b"A" * 1024 + b"\n") * 1100
        path.write_bytes(
            header + long_metadata + b"#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n"
        )
        self.assertFalse(verify_vep_report(path))
        with path.open("ab") as result:
            result.write(b"1\t1\t.\tA\tG\t.\tPASS\tCSQ=G|intergenic_variant\n")
        self.assertTrue(verify_vep_report(path))
        path.write_bytes(header + b"#CHROM\tPOS")
        with self.assertRaisesRegex(RuntimeError, "incomplete VCF column header"):
            verify_vep_report(path)

    def test_kiri_opencravat_checks_module_data_and_keeps_reports(self):
        import sqlite3
        from contextlib import closing

        import engine
        from unittest.mock import patch

        modules = self.root / "References/OpenCRAVAT/modules"
        for category, name in (
            ("converters", "vcf-converter"),
            ("mappers", "hg38"),
            ("reporters", "textreporter"),
            ("reporters", "excelreporter"),
            ("annotators", "clinvar"),
            ("annotators", "gnomad4"),
            ("postaggregators", "tagsampler"),
            ("postaggregators", "casecontrol"),
            ("postaggregators", "varmeta"),
            ("postaggregators", "vcfinfo"),
        ):
            path = modules / category / name / (name + ".yml")
            path.parent.mkdir(parents=True)
            path.touch()
        clinvar = modules / "annotators/clinvar/data"
        clinvar.mkdir()
        (clinvar / "clinvar.sqlite").touch()
        gnomad = modules / "annotators/gnomad4/data"
        gnomad.mkdir()
        for chrom in (*range(1, 23), "X"):
            (gnomad / f"chr{chrom}.vcf.gz").touch()
            if chrom != "X":
                (gnomad / f"chr{chrom}.vcf.gz.tbi").touch()
        source = self.root / "sample.vcf"
        source.write_bytes(self.vcf())
        job = engine.Job.__new__(engine.Job)
        job.folder = self.root
        job.out = self.root / "Results"
        job.out.mkdir()
        job.task = {"action": "opencravat_run"}
        job.v = {"vcf": str(source), "build": "GRCh38"}
        route = (["docker"], {}, "linux/arm64", "image")

        def run(args, **kwargs):
            self.assertIn("--network=none", args)
            self.assertTrue(any("target=/modules,readonly" in arg for arg in args))
            self.assertIn("OPENCRAVAT_MD=/modules", args[-1])
            self.assertTrue(any("target=/helpers.py,readonly" in arg for arg in args))
            self.assertIn("python /helpers.py opencravat run", args[-1])
            self.assertIn("-l hg38 -a clinvar gnomad4", args[-1])
            stage = next(
                p
                for p in self.root.iterdir()
                if p.is_dir() and p.name not in {"Results", "References"}
            )
            with closing(sqlite3.connect(stage / "annotation/varianten.sqlite")) as db:
                db.execute("CREATE TABLE variant (base__uid INTEGER)")
                db.execute("CREATE TABLE variant_annotator (name TEXT)")
                db.execute("CREATE TABLE info (colkey TEXT, colval TEXT)")
                db.execute("INSERT INTO info VALUES (?, ?)", ("Input genome", genome))
                db.executemany(
                    "INSERT INTO variant_annotator VALUES (?)",
                    [(name,) for name in annotators],
                )
                db.commit()
            (stage / "annotation/varianten.xlsx").write_text("synthetic")

        annotators = ["clinvar"]
        genome = "hg19"

        with (
            patch.object(engine, "ROOT", self.root),
            patch.object(job, "log") as report_log,
            patch.object(job, "run_process", side_effect=run) as process,
        ):
            with self.assertRaisesRegex(ValueError, "OpenCRAVAT modules"):
                job.run_with_kiri(route)
            process.assert_not_called()
            (gnomad / "chrX.vcf.gz.csi").touch()
            with self.assertRaisesRegex(RuntimeError, "incomplete: gnomad4"):
                job.run_with_kiri(route)
            self.assertFalse((job.out / "annotation").exists())
            annotators.append("gnomad4")
            with self.assertRaisesRegex(RuntimeError, "requested input assembly"):
                job.run_with_kiri(route)
            self.assertFalse((job.out / "annotation").exists())
            genome = "hg38"
            job.run_with_kiri(route)
            report_log.assert_any_call(
                "OpenCRAVAT completed without reportable variants. See the converter log."
            )
        self.assertEqual(
            {p.name for p in (job.out / "annotation").iterdir()},
            {"varianten.sqlite", "varianten.xlsx"},
        )


if __name__ == "__main__":
    unittest.main()
