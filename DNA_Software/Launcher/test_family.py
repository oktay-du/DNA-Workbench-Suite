from test_loopback import local_request
import tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import family


class FamilyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name)
        self.dbpatch = patch.object(family, "DB", self.path / "family.sqlite")
        self.rootpatch = patch.object(family, "ROOT", self.path)
        self.dbpatch.start()
        self.rootpatch.start()
        with family.connect() as db:
            db.executemany(
                "INSERT INTO people VALUES(?,?,0)",
                [(x, x) for x in ["a", "b", "c", "d"]],
            )

    def tearDown(self):
        self.dbpatch.stop()
        self.rootpatch.stop()
        self.temp.cleanup()

    def test_cycle_blocked(self):
        family.add_link("a", "b", "mother")
        family.add_link("b", "c", "mother")
        with self.assertRaises(ValueError):
            family.add_link("c", "a", "father")

    def test_lineage(self):
        family.add_link("a", "b", "mother")
        family.add_link("b", "c", "mother")
        self.assertEqual(family.lineage("c", "mother"), ["c", "b", "a"])

    def test_partners_not_ancestry(self):
        family.add_link("a", "b", "partner")
        self.assertEqual(family.lineage("b", "mother"), ["b"])

    def test_duplicate_parent_role_blocked(self):
        family.add_link("a", "c", "mother")
        with self.assertRaises(ValueError):
            family.add_link("b", "c", "mother")

    def test_concurrent_assignments_cannot_save_two_mothers(self):
        import concurrent.futures, threading

        start = threading.Barrier(3)

        def assign(parent):
            start.wait(timeout=5)
            try:
                family.add_link(parent, "d", "mother")
            except ValueError:
                return False
            return True

        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            self.assertEqual(sum(pool.map(assign, ("a", "b", "c"))), 1)
        self.assertEqual(len(family.lineage("d", "mother")), 2)

    def test_parent_link_does_not_make_a_sibling_an_indirect_ancestor(self):
        family.add_link("a", "b", "halfsister")
        family.add_link("a", "c", "mother")
        with self.assertRaisesRegex(ValueError, "contradicts documented siblings"):
            family.add_link("c", "b", "father")
        self.assertEqual(family.lineage("b", "father"), ["b"])

    def test_repeated_route_keeps_documented_edges_and_unrelated_removals(self):
        from command_bus import execute

        family.add_link("b", "a", "father", "Documented parent")
        family.add_link("c", "b", "partner")
        route = {
            "anchor": "a",
            "target": "d",
            "relation": "cousin",
            "side": "father",
            "parent": "b",
            "bridge": "c",
            "sibling_role": "brother",
        }
        family.add_route(route | {"note": "Working entry"})
        before = family.snapshot()["routes"][0]["id"]
        family.add_route(route | {"note": "Reviewed entry"})
        routes = family.snapshot()["routes"]
        self.assertEqual(
            [(row["id"], row["note"]) for row in routes], [(before, "Reviewed entry")]
        )
        with family.connect() as db:
            self.assertEqual(
                db.execute(
                    "SELECT note FROM links WHERE a='b' AND b='a' AND kind='father'"
                ).fetchone()[0],
                "Documented parent",
            )
        execute("family.unlink", {"a": "c", "b": "b", "kind": "partner"})
        execute("family.unlink", {"a": "c", "b": "b", "kind": "sister"})
        self.assertEqual(len(family.snapshot()["routes"]), 1)
        execute("family.unlink", {"a": "c", "b": "b", "kind": "brother"})
        self.assertEqual(family.snapshot()["routes"], [])

    def test_binding_cannot_silently_move_an_existing_source(self):
        first = family.placeholder("First example")
        second = family.placeholder("Second example")
        family.bind_profile(first, "a")
        with self.assertRaisesRegex(ValueError, "already assigned"):
            family.bind_profile(second, "a")
        family.bind_profile(first, "b")
        family.bind_profile(second, "a")
        with family.connect() as db:
            self.assertEqual(
                dict(db.execute("SELECT person,source_person FROM bindings")),
                {first: "b", second: "a"},
            )

    def test_distribution(self):
        self.assertEqual(
            family.distribution(["A", "G"], ["A", "G"]),
            {"A/A": 0.25, "A/G": 0.5, "G/G": 0.25},
        )

    def test_paternal_cousin_explicit_path(self):
        r = family.add_route(
            {
                "anchor": "a",
                "target": "d",
                "relation": "cousin",
                "side": "father",
                "parent": "b",
                "bridge": "c",
                "sibling_role": "brother",
            }
        )
        self.assertEqual(r["path"], ["a", "b", "c", "d"])
        with family.connect() as db:
            links = [tuple(x) for x in db.execute("SELECT a,b,kind FROM links")]
        self.assertIn(("b", "a", "father"), links)
        self.assertIn(("c", "b", "brother"), links)
        self.assertIn(("c", "d", "father"), links)
        self.assertEqual(family.lineage("a", "father"), ["a", "b"])

    def test_route_rollback(self):
        family.add_link("d", "c", "father")
        with self.assertRaises(ValueError):
            family.add_route(
                {
                    "anchor": "a",
                    "target": "d",
                    "relation": "cousin",
                    "side": "father",
                    "parent": "b",
                    "bridge": "c",
                }
            )
        with family.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM links").fetchone()[0], 1)

    def test_empty_profile_binding(self):
        pid = family.placeholder("Unbekannter Onkel")
        family.bind_profile(pid, "a")
        with family.connect() as db:
            self.assertEqual(
                db.execute(
                    "SELECT source_person FROM bindings WHERE person=?", (pid,)
                ).fetchone()[0],
                "a",
            )

    def test_missing_no_prediction(self):
        with patch.object(family, "locus", return_value={"status": "unbekannt"}):
            self.assertNotIn(
                "child_genotypes",
                family.calculate(
                    {"a": "a", "b": "b", "chrom": "1", "build": "GRCh38", "pos": "123"}
                ),
            )

    def test_sex_chromosomes_not_autosomal_model(self):
        with self.assertRaises(ValueError):
            family.calculate({"chrom": "X", "build": "GRCh38"})

    def test_local_http_and_token(self):
        import threading, urllib.request, urllib.error, json

        server = family.ThreadingHTTPServer(("127.0.0.1", 0), family.Handler)
        server.token = "synthetic-test-token"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            url = "http://127.0.0.1:" + str(server.server_port)
            with local_request(url) as r:
                self.assertIn(b"synthetic-test-token", r.read())
            req = urllib.request.Request(
                url + "/lines",
                data=b'{"person":"c"}',
                headers={
                    "X-DNA-Token": server.token,
                    "Content-Type": "application/json",
                },
            )
            with local_request(req) as r:
                self.assertEqual(json.load(r)["maternal"], ["c"])
            with self.assertRaises(urllib.error.HTTPError) as http_error:
                local_request(urllib.request.Request(url + "/lines", data=b"{}"))
            self.addCleanup(http_error.exception.close)
        finally:
            server.shutdown()
            server.server_close()

    def test_large_locale_response_has_complete_body_and_closes_connection(self):
        import gzip
        import json
        import threading
        import urllib.request

        server = family.ThreadingHTTPServer(("127.0.0.1", 0), family.Handler)
        server.token = "synthetic-test-token"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        payload = {"result": {"messages": {str(i): f"Köken {i}" for i in range(30000)}}}
        try:
            for encoding in ("identity", "gzip"):
                with self.subTest(encoding=encoding):
                    req = urllib.request.Request(
                        f"http://127.0.0.1:{server.server_port}/agent/execute",
                        data=b'{"command":"settings.presentation","arguments":{}}',
                        headers={
                            "X-DNA-Token": server.token,
                            "Accept-Encoding": encoding,
                        },
                    )
                    with patch("agent_control.route", return_value=payload):
                        with local_request(req, timeout=5) as response:
                            self.assertEqual(response.headers["Connection"], "close")
                            body = response.read()
                            self.assertEqual(
                                len(body), int(response.headers["Content-Length"])
                            )
                            if encoding == "gzip":
                                self.assertEqual(
                                    response.headers["Content-Encoding"], "gzip"
                                )
                                body = gzip.decompress(body)
                            self.assertEqual(json.loads(body), payload)
        finally:
            server.shutdown()
            server.server_close()

    def test_quality_report_is_served_inside_the_workspace(self):
        import threading, urllib.request, urllib.error

        folder = self.path / "Projects/Launcher/P1/job_fastp/Results"
        folder.mkdir(parents=True)
        page = "<!doctype html><title>MultiQC</title><h1>Whole report</h1>"
        (folder / "multiqc_report.html").write_text(page, encoding="utf-8")
        nested = folder / "sarek/multiqc/multiqc_report.html"
        nested.parent.mkdir(parents=True)
        payload = (
            b"<!doctype html><title>Selected nested report</title>" + b"x" * 330000
        )
        nested.write_bytes(payload)
        unreviewed = folder / "other/multiqc_report.html"
        unreviewed.parent.mkdir()
        unreviewed.write_text("Not a supported producer", encoding="utf-8")
        (folder / "secret.txt").write_text("private", encoding="utf-8")
        server = family.ThreadingHTTPServer(("127.0.0.1", 0), family.Handler)
        server.token = "synthetic-test-token"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            url = "http://127.0.0.1:" + str(server.server_port)
            with local_request(
                url + "/quality-report/P1/job_fastp/multiqc_report.html"
            ) as response:
                body = response.read().decode()
                self.assertIn("Whole report", body)
                self.assertEqual(response.headers.get("X-Frame-Options"), "SAMEORIGIN")
                csp = response.headers.get("Content-Security-Policy")
                self.assertIn("sandbox allow-scripts allow-downloads", csp)
                self.assertNotIn("allow-same-origin", csp)
                self.assertIn("connect-src 'none'", csp)
                self.assertIn("base-uri 'none'", csp)
            with local_request(
                url + "/quality-report/P1/job_fastp/sarek/multiqc/multiqc_report.html"
            ) as response:
                self.assertEqual(int(response.headers["Content-Length"]), len(payload))
                self.assertEqual(response.read(), payload)
                self.assertEqual(response.headers["Content-Security-Policy"], csp)
            with self.assertRaises(urllib.error.HTTPError) as other:
                local_request(
                    url + "/quality-report/P1/job_fastp/other/multiqc_report.html"
                )
            self.addCleanup(other.exception.close)
            self.assertEqual(other.exception.code, 404)
            with self.assertRaises(urllib.error.HTTPError) as missing:
                local_request(url + "/quality-report/P1/job_fastp/secret.txt")
            self.addCleanup(missing.exception.close)
            self.assertEqual(missing.exception.code, 404)
            with self.assertRaises(urllib.error.HTTPError) as escaped:
                local_request(url + "/quality-report/P1/job_fastp/../../secret.txt")
            self.addCleanup(escaped.exception.close)
            self.assertEqual(escaped.exception.code, 404)
        finally:
            server.shutdown()
            server.server_close()

    def test_foreign_host_rejected(self):
        import threading, urllib.request, urllib.error

        server = family.ThreadingHTTPServer(("127.0.0.1", 0), family.Handler)
        server.token = "test"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            req = urllib.request.Request(
                "http://127.0.0.1:" + str(server.server_port) + "/",
                headers={"Host": "foreign.example"},
            )
            with self.assertRaises(urllib.error.HTTPError) as result:
                local_request(req)
            self.addCleanup(result.exception.close)
            self.assertEqual(result.exception.code, 403)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
