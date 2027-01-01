from test_loopback import local_request
import gzip, json, tempfile, threading, unittest, urllib.request, urllib.error
from urllib.parse import parse_qs, urlsplit
from pathlib import Path
from unittest.mock import Mock, patch
from http.server import ThreadingHTTPServer
import family, visual_tools as vis


class VisualToolTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.p = self.root / "demo.vcf"
        self.p.write_text(
            "##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n1\t10\trs1\tA\tG\t42\tPASS\t.\n1\t20\trs2\tA\tC\t.\t.\t.\n2\t10\t.\tA\tG\t20\tPASS\t.\n"
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_regions_not_full_dataset(self):
        rows, stats = vis.records(self.p, "chr1", 15, 30)
        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0]["quality"])
        self.assertFalse(stats["limited"])

    def test_feature_metadata_is_parsed_only_for_the_selected_window(self):
        self.p.write_text(
            "1\t10\tout_of_view\tA\tG\tinvalid\tPASS\t.\n"
            "1\t20\tin_view\tA\tC\t40\tPASS\t.\n"
        )
        rows, stats = vis.records(self.p, "1", 15, 30)
        self.assertEqual(stats["scanned_records"], 2)
        self.assertEqual(
            [(row["label"], row["quality"]) for row in rows], [("in_view", 40)]
        )
        with self.assertRaisesRegex(ValueError, "Unreadable VCF record"):
            vis.records(self.p, "1", 1, 15)

    def test_jbrowse_cannot_be_ready_with_a_missing_or_damaged_decoder(self):
        folder = self.root / "jbrowse"
        folder.mkdir()
        entry = folder / "index.html"
        entry.write_bytes(b"entry")
        decoder = folder / "decoder.js"
        decoder.write_bytes(b"decoder")
        lock = {
            "jbrowse": {
                "version": "fixture",
                "entry": entry.name,
                "required_sha256": {decoder.name: vis.digest(decoder)},
            }
        }
        # Older installations only recorded index.html in their receipt.
        (folder / "installation.json").write_text(
            json.dumps({"version": "fixture", "files": {entry.name: vis.digest(entry)}})
        )
        with patch.multiple(vis, BASE=self.root, LOCK=lock):
            self.assertTrue(vis.installed("jbrowse"))
            decoder.unlink()
            self.assertFalse(vis.installed("jbrowse"))
            decoder.write_bytes(b"damaged")
            self.assertFalse(vis.installed("jbrowse"))

    def test_plot_limits_visible(self):
        rows, stats = vis.records(self.p, "1", 1, 30, 1)
        self.assertTrue(stats["limited"])
        self.assertEqual(len(rows), 1)

    def test_bed_zero_based_to_one_based(self):
        p = self.root / "x.bed"
        p.write_text("1\t0\t10\tfeature\n")
        rows, _ = vis.records(p, "1", 1, 10)
        self.assertEqual((rows[0]["pos"], rows[0]["end"]), (1, 11))

    def test_bed_insertion_at_window_start_is_visible_without_an_adjacent_span(self):
        track = self.root / "insertions.bed"
        track.write_text("1\t1\t9\tadjacent\n1\t9\t9\tinsertion\n")
        rows, _ = vis.records(track, "1", 10, 15)
        self.assertEqual(
            [(item["label"], item["pos"], item["end"]) for item in rows],
            [("insertion", 10, 10)],
        )

    def test_compressed_feature_tracks_preserve_their_features(self):
        from test_fast_gzip import bgzf

        for name, payload in (
            ("fixture.bed.bgz", b"1\t0\t10\tfixture\n"),
            (
                "fixture.gff3.bgz",
                b"1\t.\tgene\t1\t10\t.\t+\t.\tID=fixture\n##FASTA\n>1\nACGT\n",
            ),
        ):
            with self.subTest(name=name):
                path = self.root / name
                path.write_bytes(bgzf(payload) + bgzf(b""))
                rows, stats = vis.records(path, "1", 1, 10)
                self.assertEqual(stats["scanned_records"], 1)
                self.assertEqual(rows[0]["label"], "fixture")
                self.assertEqual((rows[0]["pos"], rows[0]["end"]), (1, 11))

    def test_symbolic_variants_overlap_their_reported_interval(self):
        path = self.root / "structural.vcf"
        path.write_text(
            "##fileformat=VCFv4.2\n"
            "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n"
            "1\t10\tdeletion\tA\t<DEL>\tNaN\tPASS\tSVTYPE=DEL;END=200\n"
        )
        rows, _ = vis.records(path, "1", 100, 110)
        self.assertEqual((rows[0]["pos"], rows[0]["end"]), (10, 201))
        self.assertIsNone(rows[0]["quality"])
        self.assertFalse(vis.records(path, "1", 201, 210)[0])

    def test_raw_chip_rejected(self):
        with self.assertRaises(ValueError):
            vis.records(self.root / "chip.txt", "1", 1, 100)

    def test_discovery_cannot_install_code(self):
        with self.assertRaises(ValueError):
            vis.install("discovery-random")

    def test_graphics_venv_reuses_the_moved_managed_python(self):
        windows = self.root / "Windows"
        tools = windows / "VisualTools"
        viewer = tools / "pygenomeviz"
        configuration = viewer / "venv/pyvenv.cfg"
        entry = viewer / "venv/Scripts/python.exe"
        entry.parent.mkdir(parents=True)
        entry.write_bytes(b"synthetic launcher")
        runtime = windows / "Python/cpython-test/python.exe"
        runtime.parent.mkdir(parents=True)
        runtime.write_bytes(b"synthetic runtime")
        configuration.write_text(
            "home = Z:\\detached\\Python\\old-alias\n"
            "executable = Z:\\detached\\Python\\cpython-test\\python.exe\n"
            "include-system-site-packages = false\n"
            "version = 3.12.16\n"
        )
        with patch.object(vis, "BASE", tools):
            self.assertEqual(vis.plot_python("pygenomeviz"), entry)
            repaired = configuration.read_text()
            self.assertIn(f"home = {runtime.parent}", repaired)
            self.assertIn(f"executable = {runtime}", repaired)
            self.assertIn("include-system-site-packages = false", repaired)
            self.assertEqual(vis.plot_python("pygenomeviz"), entry)
            self.assertEqual(configuration.read_text(), repaired)

    def test_viewer_install_reuses_verified_archive_for_repair(self):
        import hashlib
        import io
        import zipfile

        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as zipped:
            zipped.writestr("index.html", "<h1>Fixture viewer</h1>")
            zipped.writestr("assets/view.js", "const fixture = true;")
        data = stream.getvalue()
        package = {
            "kind": "zip",
            "entry": "index.html",
            "version": "fixture",
            "url": "https://example.invalid/fixture.zip",
            "sha256": hashlib.sha256(data).hexdigest(),
        }
        with (
            patch.object(vis, "BASE", self.root / "viewers"),
            patch.dict(vis.LOCK, {"fixture": package}),
            patch.object(
                vis.network_io, "open_https", return_value=io.BytesIO(data)
            ) as request,
        ):
            vis.install("fixture")
            self.assertTrue(vis.installed("fixture"))
            artifact = vis.BASE / "fixture/assets/view.js"
            self.assertEqual(artifact.read_text(), "const fixture = true;")
            (vis.BASE / "fixture/index.html").unlink()
            self.assertFalse(vis.installed("fixture"))
            vis.install("fixture")
            self.assertTrue(vis.installed("fixture"))
            request.assert_called_once()
            self.assertEqual(len(list((vis.BASE / "Downloads").glob("*.zip"))), 1)
            self.assertEqual(list(vis.BASE.glob(".viewer-extract-*")), [])

    def test_failed_viewer_download_does_not_publish_a_cache_or_receipt(self):
        import io

        package = {
            "kind": "zip",
            "entry": "index.html",
            "version": "fixture",
            "url": "https://example.invalid/fixture.zip",
            "sha256": "0" * 64,
        }
        with (
            patch.object(vis, "BASE", self.root / "viewers"),
            patch.dict(vis.LOCK, {"fixture": package}),
            patch.object(
                vis.network_io, "open_https", return_value=io.BytesIO(b"altered bytes")
            ),
        ):
            with self.assertRaisesRegex(ValueError, "checksum"):
                vis.install("fixture")
            self.assertFalse(vis.installed("fixture"))
            self.assertEqual(list((vis.BASE / "Downloads").glob("*.zip")), [])
            self.assertEqual(
                list((vis.BASE / "Downloads").glob(".viewer-download-*")), []
            )

    def test_npm_viewer_checks_integrity_and_extracts_only_distribution_files(self):
        import base64
        import hashlib
        import io
        import tarfile

        stream = io.BytesIO()
        with tarfile.open(fileobj=stream, mode="w:gz") as archive:
            for name, content in (
                ("dist/main.js", b"fixture"),
                ("src/unbundled.js", b"source"),
            ):
                entry = tarfile.TarInfo("package/" + name)
                entry.size = len(content)
                archive.addfile(entry, io.BytesIO(content))
        data = stream.getvalue()
        package = {
            "kind": "npm",
            "entry": "dist/main.js",
            "version": "fixture",
            "url": "https://example.invalid/fixture.tgz",
            "integrity": "sha512-"
            + base64.b64encode(hashlib.sha512(data).digest()).decode(),
        }
        with (
            patch.object(vis, "BASE", self.root / "viewers"),
            patch.dict(vis.LOCK, {"fixture": package}),
            patch.object(vis.network_io, "open_https", return_value=io.BytesIO(data)),
        ):
            vis.install("fixture")
            self.assertTrue(vis.installed("fixture"))
            self.assertEqual(
                (vis.BASE / "fixture/dist/main.js").read_bytes(), b"fixture"
            )
            self.assertFalse((vis.BASE / "fixture/src").exists())

    def test_corrupt_cached_viewer_is_replaced_only_after_pin_verification(self):
        import hashlib
        import io
        import zipfile

        buffered = io.BytesIO()
        with zipfile.ZipFile(buffered, "w") as zipped:
            zipped.writestr("index.html", "Fixture viewer")
        data = buffered.getvalue()
        package = {
            "kind": "zip",
            "entry": "index.html",
            "version": "fixture",
            "url": "https://example.invalid/fixture.zip",
            "sha256": hashlib.sha256(data).hexdigest(),
        }
        with (
            patch.object(vis, "BASE", self.root / "viewers"),
            patch.dict(vis.LOCK, {"fixture": package}),
            patch.object(
                vis.network_io,
                "open_https",
                side_effect=[io.BytesIO(b"bad reply"), io.BytesIO(data)],
            ),
        ):
            archived = vis.BASE / "Downloads/fixture-fixture.zip"
            archived.parent.mkdir(parents=True)
            archived.write_bytes(b"old cache")
            with self.assertRaisesRegex(ValueError, "checksum"):
                vis.install("fixture")
            self.assertEqual(archived.read_bytes(), b"old cache")
            vis.install("fixture")
            self.assertEqual(archived.read_bytes(), data)
            self.assertTrue(vis.installed("fixture"))

    def test_archive_traversal_rejected(self):
        for name in ["../x", "C:/x", "/root/x", "a\\b"]:
            with self.assertRaises(ValueError):
                vis.safe_member(name)

    def test_igv_config_format_explicit_and_index_required(self):
        self.assertEqual(
            vis.track_config("a.vcf", {"input": "/file/input"})["format"], "vcf"
        )
        with self.assertRaises(ValueError):
            vis.track_config("a.bam", {"input": "/file/input"})

    def test_local_reference_index_required(self):
        p = self.root / "a.fa"
        p.write_text(">1\nAAAA\n")
        with self.assertRaises(ValueError):
            vis.reference_files(p)

    def test_compressed_local_reference_requires_the_bgzf_indices(self):
        import gzip
        from test_fast_gzip import bgzf

        p = self.root / "chr1.fa.gz"
        sample = b">chr1\nACGT\n"
        p.write_bytes(gzip.compress(sample))
        fai = Path(str(p) + ".fai")
        fai.write_text("chr1\t4\t6\t4\t5\n")
        with self.assertRaisesRegex(ValueError, "indexed plain or BGZF"):
            vis.reference_files(p)
        p.write_bytes(bgzf(sample) + bgzf(b""))
        with self.assertRaisesRegex(ValueError, r"matching \.gzi"):
            vis.reference_files(p)
        index = Path(str(p) + ".gzi")
        index.write_bytes((10).to_bytes(8, "little"))
        with self.assertRaisesRegex(ValueError, "GZI index is incomplete"):
            vis.reference_files(p)
        index.write_bytes(bytes(8))
        self.assertEqual(vis.reference_files(p)["gzi"], str(index))

    def test_viewers_accept_indexed_reference_with_only_a_bgzf_suffix(self):
        from test_fast_gzip import bgzf

        reference = self.root / "download.bgz"
        reference.write_bytes(bgzf(b">chr1\nACGT\n") + bgzf(b""))
        fai = reference.with_name(reference.name + ".fai")
        fai.write_text("chr1\t4\t6\t4\t5\n")
        gzi = reference.with_name(reference.name + ".gzi")
        gzi.write_bytes(bytes(8))
        self.assertEqual(
            vis.reference_files(reference),
            {"reference": str(reference), "fai": str(fai), "gzi": str(gzi)},
        )

    def test_viewers_reject_an_unrelated_reference_or_unusable_fai(self):
        reference = self.root / "sample.fa"
        index = Path(str(reference) + ".fai")
        reference.write_bytes(b"not a FASTA\n")
        index.write_text("chr1\t4\t6\t4\t5\n")
        with self.assertRaisesRegex(ValueError, "no readable FASTA header"):
            vis.reference_files(reference)
        reference.write_bytes(b">chr1\nACGT\n")
        self.assertEqual(vis.reference_files(reference)["reference"], str(reference))
        with self.assertRaisesRegex(ValueError, "points outside"):
            vis.reference_window(index, "chr1", 1, 4, reference_size=9)
        for invalid in ("4", "4\t-1\t4\t5", "4\t6\t0\t5", "4\t6\t4\t3"):
            index.write_text(f"chr1\t{invalid}\n")
            with self.subTest(fai=invalid):
                with self.assertRaisesRegex(ValueError, "invalid coordinates"):
                    vis.reference_window(index, "chr1", 1, 4)

    def test_readable_variant_index_required_before_preparing_both_viewers(self):
        from test_fast_gzip import bgzf

        reference = self.root / "sample.fa"
        reference.write_bytes(b">1\nACGT\n")
        Path(str(reference) + ".fai").write_text("1\t4\t3\t4\t5\n")
        track = self.root / "track.vcf.gz"
        track.write_bytes(bgzf(self.p.read_bytes()) + bgzf(b""))
        index = track.with_name(track.name + ".tbi")
        index.write_bytes(b"CSI\x01" + bytes(8))
        request = {
            "person": "Synthetic",
            "file": str(track),
            "reference": str(reference),
        }
        with patch.object(vis, "installed", return_value=True):
            for tool in ("igvjs", "jbrowse"):
                with self.subTest(tool=tool):
                    with self.assertRaisesRegex(ValueError, "not a readable TBI index"):
                        vis.prepare(dict(request, tool=tool))
        index.write_bytes(bgzf(b"TBI\x01" + bytes(8)) + bgzf(b""))
        vis.validate_track_index(index, track.stat().st_size)

    def test_viewers_select_only_a_sidecar_for_the_track_format(self):
        bam = self.root / "fixture.bam"
        unrelated = bam.with_suffix(".tbi")
        unrelated.touch()
        self.assertIsNone(vis.track_index(bam, ""))
        with self.assertRaisesRegex(ValueError, "matching the track format"):
            vis.track_index(bam, unrelated)
        matching = self.root / "fixture.bam.bai"
        matching.touch()
        self.assertEqual(vis.track_index(bam, ""), matching)
        vcf = self.root / "fixture.vcf.gz"
        vcf.with_suffix(".tbi").touch()
        exact = vcf.with_name(vcf.name + ".csi")
        exact.touch()
        self.assertEqual(vis.track_index(vcf, ""), exact)

    def test_jbrowse_configures_cram_with_a_local_index_and_reference(self):
        urls = {"input": "/reads"}
        with self.assertRaisesRegex(ValueError, "CRAM requires CRAI"):
            vis.track_config("reads.cram", urls, jbrowse=True)
        urls["index"] = "/reads-index"
        track = vis.track_config("reads.cram", urls, jbrowse=True)
        self.assertEqual(track["type"], "AlignmentsTrack")
        self.assertEqual(track["assemblyNames"], ["local"])
        self.assertEqual(
            track["adapter"],
            {
                "type": "CramAdapter",
                "cramLocation": {"uri": "/reads"},
                "craiLocation": {"uri": "/reads-index"},
            },
        )

    def test_jbrowse_uses_the_bed_and_gff3_tabix_configuration(self):
        for filename, adapter, location, index in (
            ("track.bed.bgz", "BedTabixAdapter", "bedGzLocation", "tbi"),
            ("track.gff3.gz", "Gff3TabixAdapter", "gffGzLocation", "csi"),
        ):
            urls = {"input": "/track"}
            with (
                self.subTest(filename=filename),
                self.assertRaisesRegex(ValueError, "TBI or CSI"),
            ):
                vis.track_config(filename, urls, jbrowse=True)
            urls.update(index="/index", index_kind=index)
            track = vis.track_config(filename, urls, jbrowse=True)
            self.assertEqual(track["type"], "FeatureTrack")
            self.assertEqual(track["adapter"]["type"], adapter)
            self.assertEqual(track["adapter"][location], {"uri": "/track"})
            self.assertEqual(track["adapter"]["index"]["indexType"], index.upper())

    def test_indexed_vcf_rejects_plain_gzip_and_unrelated_bgzf_in_both_viewers(self):
        from test_fast_gzip import bgzf

        path = self.root / "variants.vcf.gz"
        with patch.object(vis, "installed", return_value=True):
            for name in ("igvjs", "jbrowse"):
                request = {"tool": name, "person": "Demo", "file": str(path)}
                for content, diagnostic in (
                    (gzip.compress(self.p.read_bytes()), "require readable BGZF"),
                    (bgzf(b"other format\n") + bgzf(b""), "no readable VCF header"),
                ):
                    path.write_bytes(content)
                    with self.subTest(tool=name, diagnostic=diagnostic):
                        with self.assertRaisesRegex(ValueError, diagnostic):
                            vis.prepare(request)

    def test_alignment_view_rejects_a_file_with_a_misleading_extension(self):
        runs = self.root / "runs"
        with (
            patch.object(vis, "RUNS", runs),
            patch.object(vis, "installed", return_value=True),
        ):
            for tool in ("igvjs", "jbrowse"):
                for extension in ("bam", "cram"):
                    with self.subTest(tool=tool, extension=extension):
                        source = self.root / f"mislabeled.{extension}"
                        source.write_bytes(b"This is not an alignment file.")
                        with self.assertRaisesRegex(
                            ValueError, f"readable {extension.upper()} header"
                        ):
                            vis.prepare(
                                {"tool": tool, "person": "Demo", "file": str(source)}
                            )
            self.assertFalse(runs.exists())

    def test_invalid_view_does_not_publish_an_empty_run_directory(self):
        runs = self.root / "runs"
        with (
            patch.object(vis, "RUNS", runs),
            patch.object(vis, "installed", return_value=True),
        ):
            for tool in ("igvjs", "jbrowse", "genomespy"):
                with self.subTest(tool=tool), self.assertRaises(ValueError):
                    vis.prepare(
                        {
                            "person": "Demo",
                            "tool": tool,
                            "file": str(self.p),
                            "chrom": "chrMissing",
                        }
                    )
            self.assertFalse(runs.exists())

    def test_jbrowse_starts_the_selected_track_in_its_local_assembly(self):
        fasta = self.root / "fixture.fa"
        fasta.write_bytes(b">chr1\nAAAA\n")
        Path(str(fasta) + ".fai").write_text("chr1\t4\t6\t4\t5\n")
        features = self.root / "converted.vcf.bed"
        features.write_text("chr1\t0\t4\tFixture\n")
        with (
            patch.object(vis, "RUNS", self.root / "runs"),
            patch.object(vis, "installed", return_value=True),
        ):
            run = vis.prepare(
                {
                    "person": "Fixture",
                    "tool": "jbrowse",
                    "file": str(features),
                    "reference": str(fasta),
                    "chrom": "1",
                    "start": 1,
                    "end": 100,
                }
            )
        folder = Path(run["folder"])
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        params = parse_qs(urlsplit(manifest["view_url"]).query)
        self.assertEqual(params["assembly"], ["local"])
        self.assertEqual(params["loc"], ["chr1:1-4"])
        self.assertEqual(params["tracks"], ["selected"])
        config = json.loads((folder / "config.json").read_text(encoding="utf-8"))
        self.assertTrue(config["configuration"]["disableAnalytics"])
        track = config["defaultSession"]["view"]["tracks"][0]
        self.assertEqual(track["type"], "FeatureTrack")
        self.assertEqual(track["displays"][0]["type"], "LinearBasicDisplay")

    def test_jbrowse_rejects_an_unsupported_cram_before_starting_the_viewer(self):
        cram = self.root / "reads.cram"
        request = {"tool": "jbrowse", "person": "Synthetic", "file": str(cram)}
        with patch.object(vis, "installed", return_value=True):
            for content, diagnostic in (
                (b"CRAM\x03\x01", "truncated header"),
                (gzip.compress(b"CRAM\x03\x01" + bytes(20)), "extra compression"),
                (b"CRAM\x04\x00" + bytes(20), "does not support CRAM 4.0"),
            ):
                cram.write_bytes(content)
                with self.subTest(diagnostic=diagnostic):
                    with self.assertRaisesRegex(ValueError, diagnostic):
                        vis.prepare(request)

    def test_jbrowse_cram_preparation_checks_the_reference_checksum(self):
        from test_cram_reference import header_fixture

        fasta = self.root / "fixture.fa"
        fasta.write_bytes(b">chr1\nAAAA\n")
        Path(str(fasta) + ".fai").write_text("chr1\t4\t6\t4\t5\n")
        cram = self.root / "reads.cram"
        cram.write_bytes(
            header_fixture(
                b"@HD\tVN:1.6\n@SQ\tSN:chr1\tLN:4\tM5:098890dde069e9abad63f19a0d9e1f32\n"
            )
        )
        Path(str(cram) + ".crai").touch()
        request = {
            "person": "Fixture",
            "tool": "jbrowse",
            "file": str(cram),
            "reference": str(fasta),
            "chrom": "chr1",
            "start": 1,
            "end": 4,
        }
        with (
            patch.object(vis, "RUNS", self.root / "runs"),
            patch.object(vis, "installed", return_value=True),
        ):
            run = vis.prepare(request)
            path = Path(run["folder"]) / "manifest.json"
            manifest = json.loads(path.read_text(encoding="utf-8"))
            self.assertIn("checksum for chr1 matches", manifest["note"])
            wrong = self.root / "wrong.fa"
            wrong.write_bytes(b">chr1\nAAAT\n")
            Path(str(wrong) + ".fai").write_text("chr1\t4\t6\t4\t5\n")
            with self.assertRaisesRegex(ValueError, "checksum.*does not match"):
                vis.prepare(dict(request, reference=str(wrong)))

    def test_jbrowse_distinguishes_empty_cram_index_from_corrupt_or_unmatched_index(
        self,
    ):
        index = self.root / "reads.crai"
        for data in (b"", b"0\t1\t10\t30\t5\t20\n", b"-1\t0\t0\t30\t5\t20"):
            for content in (data, gzip.compress(data)):
                with self.subTest(data=data, compressed=content != data):
                    index.write_bytes(content)
                    vis.validate_crai(index, 100)
        for data, message in (
            (b"BAI\x01", "invalid"),
            (b"0\t1\t10\t90\t5\t20\n", "outside"),
            (b"\x1f\x8b\x08", "unreadable"),
        ):
            with self.subTest(data=data):
                index.write_bytes(data)
                with self.assertRaisesRegex(ValueError, message):
                    vis.validate_crai(index, 100)

    def test_reference_window_checks_bounds_and_preserves_exact_names(self):
        index = self.root / "fixture.fa.fai"
        index.write_bytes(
            b"chr1\t40\t6\t40\t41\nchrM\t20\t52\t20\t21\nMT\t31\t77\t31\t32\n"
        )
        self.assertEqual(
            vis.reference_window(index, "1", 4, 500),
            {"chrom": "chr1", "start": 4, "end": 40},
        )
        self.assertEqual(vis.reference_window(index, "MT", 1, 200)["end"], 31)
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            vis.reference_window(index, "M", 1, 20)
        with self.assertRaisesRegex(ValueError, "absent"):
            vis.reference_window(index, "2", 1, 20)
        with self.assertRaisesRegex(ValueError, "beyond"):
            vis.reference_window(index, "1", 41, 100)

    def test_visual_tool_list_survives_invalid_cached_rows(self):
        (self.root / "catalog.json").write_text('{"tools":[null,{"url":42}]}')
        with (
            patch.object(vis, "CACHE", self.root),
            patch.object(vis, "installed", return_value=False),
        ):
            self.assertEqual(len(vis.listing()["tools"]), len(vis.CURATED))

    def test_large_local_viewer_bundle_is_sent_in_bounded_chunks(self):
        folder = self.root / "genomespy"
        folder.mkdir()
        bundle = folder / "fixture.js"
        payload = b"// local fixture file\n" * 8192
        bundle.write_bytes(payload)
        handler = Mock(
            path="/tool-assets/genomespy/fixture.js",
            headers={"Accept-Encoding": "gzip"},
        )
        with patch.object(vis, "BASE", self.root):
            self.assertTrue(vis.serve(handler))
        chunks = [call.args[0] for call in handler.wfile.write.call_args_list]
        self.assertEqual(b"".join(chunks), payload)
        self.assertLessEqual(max(map(len, chunks)), 65536)
        self.assertNotIn(
            "Content-Encoding",
            {call.args[0] for call in handler.send_header.call_args_list},
        )

    def test_embedded_decoder_and_blob_fetch_policy_is_only_for_jbrowse(self):
        for tool in ("jbrowse", "igvjs", "genomespy"):
            with self.subTest(tool=tool):
                folder = self.root / tool
                folder.mkdir()
                (folder / "worker.js").write_bytes(b"")
                handler = Mock(path=f"/tool-assets/{tool}/worker.js", headers={})
                with patch.object(vis, "BASE", self.root):
                    self.assertTrue(vis.serve(handler))
                headers = dict(call.args for call in handler.send_header.call_args_list)
                directives = headers["Content-Security-Policy"].split("; ")
                connect = next(
                    line for line in directives if line.startswith("connect-src ")
                )
                expected = ["connect-src", "'self'", "https://dna-assets.local"]
                if tool == "jbrowse":
                    expected.extend(["blob:", "data:"])
                self.assertEqual(connect.split(), expected)

    def test_jbrowse_script_and_wasm_content_types_do_not_depend_on_the_os(self):
        folder = self.root / "jbrowse"
        folder.mkdir()
        for name, content_type in (
            ("worker.js", "text/javascript"),
            ("decoder.wasm", "application/wasm"),
        ):
            with self.subTest(name=name):
                (folder / name).write_bytes(b"")
                handler = Mock(path=f"/tool-assets/jbrowse/{name}", headers={})
                with (
                    patch.object(vis, "BASE", self.root),
                    patch.object(
                        vis.mimetypes, "guess_type", return_value=(None, None)
                    ),
                ):
                    self.assertTrue(vis.serve(handler))
                handler.send_header.assert_any_call("Content-Type", content_type)

    def test_interrupted_range_does_not_send_a_second_http_status(self):
        folder = self.root / "jbrowse"
        folder.mkdir()
        (folder / "worker.js").write_bytes(b"0123456789")
        handler = Mock(
            path="/tool-assets/jbrowse/worker.js", headers={"Range": "bytes=0-4"}
        )
        handler.wfile.write.side_effect = OSError("fixture connection lost")
        with patch.object(vis, "BASE", self.root):
            self.assertTrue(vis.serve(handler))
        handler.send_response.assert_called_once_with(206)
        handler.send_error.assert_not_called()
        self.assertIs(handler.close_connection, True)

    def test_range_requests_can_queue_while_the_viewer_server_is_busy(self):
        from contextlib import ExitStack
        from http.client import HTTPResponse
        from socket import create_connection

        payload = self.root / "jbrowse" / "worker.js"
        payload.parent.mkdir()
        payload.write_bytes(b"0123456789")
        with (
            patch.object(vis, "BASE", self.root),
            family.FamilyHTTPServer(("127.0.0.1", 0), family.Handler) as server,
            ExitStack() as stack,
        ):
            request = (
                "GET /tool-assets/jbrowse/worker.js HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{server.server_port}\r\n"
                "Range: bytes=3-5\r\nConnection: close\r\n\r\n"
            ).encode("ascii")
            clients = [
                stack.enter_context(create_connection(server.server_address, timeout=1))
                for _ in range(16)
            ]
            for client in clients:
                client.sendall(request)
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                for client in clients:
                    client.settimeout(5)
                    with HTTPResponse(client) as response:
                        response.begin()
                        self.assertEqual(response.status, 206)
                        self.assertEqual(response.read(), b"345")
            finally:
                server.shutdown()
                thread.join()

    def test_private_files_range_head_and_traversal(self):
        job = "a" * 32
        folder = self.root / job
        folder.mkdir()
        source = self.root / "source.bin"
        source.write_bytes(b"0123456789")
        index = self.root / "source.bai"
        index.write_bytes(b"index")
        (folder / "manifest.json").write_text(
            json.dumps(
                {
                    "files": {
                        "input": str(source),
                        "index": str(index),
                        "reference": str(source),
                    },
                    "file_revisions": {"index": vis.file_revision(index)},
                    "source_size": 10,
                    "source_mtime_ns": source.stat().st_mtime_ns,
                }
            )
        )
        with patch.object(vis, "RUNS", self.root):
            server = ThreadingHTTPServer(("127.0.0.1", 0), family.Handler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            url = (
                "http://127.0.0.1:"
                + str(server.server_port)
                + "/visual-run/"
                + job
                + "/file/input"
            )
            try:
                with local_request(
                    urllib.request.Request(url, headers={"Range": "bytes=2-5"}),
                    timeout=10,
                ) as r:
                    self.assertEqual(r.status, 206)
                    self.assertEqual(r.read(), b"2345")
                    self.assertEqual(r.headers["Content-Range"], "bytes 2-5/10")
                with local_request(
                    urllib.request.Request(url, method="HEAD"), timeout=10
                ) as r:
                    self.assertEqual(r.headers["Content-Length"], "10")
                    self.assertEqual(r.read(), b"")
                with self.assertRaises(urllib.error.HTTPError) as unavailable:
                    local_request(
                        urllib.request.Request(
                            url,
                            headers={
                                "Origin": "https://dna-assets.local",
                                "Range": "bytes=10-20",
                            },
                        ),
                        timeout=10,
                    )
                with unavailable.exception as response:
                    self.assertEqual(response.code, 416)
                    self.assertEqual(response.headers["Content-Length"], "0")
                    self.assertEqual(response.headers["Content-Range"], "bytes */10")
                    self.assertEqual(
                        response.headers["Access-Control-Allow-Origin"],
                        "https://dna-assets.local",
                    )
                    self.assertEqual(response.read(), b"")
                for suffix in ["../manifest.json", "/arbitrary"]:
                    with self.assertRaises(urllib.error.HTTPError) as http_error:
                        local_request(url + suffix, timeout=10)
                    self.addCleanup(http_error.exception.close)
                reference_url = url.removesuffix("/input") + "/reference"
                with self.assertRaises(urllib.error.HTTPError) as missing_revision:
                    local_request(reference_url, timeout=10)
                self.addCleanup(missing_revision.exception.close)
                self.assertEqual(missing_revision.exception.code, 404)
                index_url = url.removesuffix("/input") + "/index"
                with local_request(index_url, timeout=10) as r:
                    self.assertEqual(r.read(), b"index")
                index.write_bytes(b"replacement")
                with self.assertRaises(urllib.error.HTTPError) as http_error:
                    local_request(index_url, timeout=10)
                self.addCleanup(http_error.exception.close)
                source.write_bytes(b"changed")
                with self.assertRaises(urllib.error.HTTPError) as http_error:
                    local_request(url, timeout=10)
                self.addCleanup(http_error.exception.close)
            finally:
                server.shutdown()
                server.server_close()
                thread.join()

    def test_visual_range_checks_the_opened_file_against_its_manifest(self):
        job = "a" * 32
        folder = self.root / job
        folder.mkdir()
        source = self.root / "fixture.bin"
        replacement = self.root / "new.bin"
        source.write_bytes(b"old")
        replacement.write_bytes(b"new")
        revision = vis.file_revision(source)
        (folder / "manifest.json").write_text(
            json.dumps(
                {
                    "files": {"input": str(source)},
                    "file_revisions": {"input": revision},
                    "source_size": revision[0],
                    "source_mtime_ns": revision[1],
                }
            )
        )
        handler = Mock(
            path=f"/visual-run/{job}/file/input", headers={"Range": "bytes=0-2"}
        )

        def open_selected(path, *args, **kwargs):
            if Path(path) == source:
                replacement.replace(source)
            return open(path, *args, **kwargs)

        with (
            patch.object(vis, "RUNS", self.root),
            patch.object(vis, "open", side_effect=open_selected, create=True),
        ):
            self.assertTrue(vis.serve(handler))
        handler.send_error.assert_called_once_with(404)
        handler.wfile.write.assert_not_called()
        self.assertFalse(replacement.exists())

    def test_oversized_view_manifest_is_rejected_before_body_transfer(self):
        job = "a" * 32
        folder = self.root / job
        folder.mkdir()
        (folder / "manifest.json").write_bytes(b"{}" + b" " * vis.VIEW_MANIFEST_LIMIT)
        handler = Mock(path=f"/visual-run/{job}/file/input", headers={})
        with patch.object(vis, "RUNS", self.root):
            self.assertTrue(vis.serve(handler))
        handler.send_error.assert_called_once_with(404)
        handler.wfile.write.assert_not_called()


if __name__ == "__main__":
    unittest.main()
