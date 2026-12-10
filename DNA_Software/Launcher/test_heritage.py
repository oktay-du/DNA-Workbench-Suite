import json, os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import heritage


class HeritageTests(unittest.TestCase):
    def test_catalog_many_places_and_original_summaries(self):
        data = heritage.catalog()
        self.assertGreater(len(data["places"]), 200)
        self.assertGreater(sum(p["curated"] for p in data["places"]), 50)
        de = next(p for p in data["places"] if p["id"] == "de")
        self.assertIn("half-timbered", de["architecture"])
        self.assertTrue(de["photos"])

    def test_photos_have_visible_credit_metadata_and_safe_paths(self):
        for place in heritage.catalog()["places"]:
            for photo in place["photos"]:
                for key in [
                    "author",
                    "license",
                    "license_url",
                    "source",
                    "sha256",
                    "caption",
                ]:
                    self.assertTrue(photo[key])
                self.assertTrue(heritage.photo_path(photo["id"]).is_file())

    def test_traversal_not_a_photo(self):
        for name in ["../family.sqlite", "de-castle/../x", "C:\\x", "unknown"]:
            with self.assertRaises(ValueError):
                heritage.photo_path(name)

    def test_no_result_is_pending_not_running(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = heritage.statuses([{"id": "P001_Test"}], [], Path(tmp))[
                "P001_Test"
            ]["ancestry"]
            self.assertEqual(state["state"], "pending")
            self.assertEqual(state["label"], "Still in progress")
            self.assertIn("no ongoing", state["detail"])

    def test_trait_only_does_not_complete_ancestry(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = heritage.statuses(
                [{"id": "P001_Test"}],
                [
                    {
                        "person": "P001_Test",
                        "data": {"traits": {"eyes": {}}, "regions": []},
                    }
                ],
                Path(tmp),
            )["P001_Test"]
            self.assertEqual(state["ancestry"]["state"], "pending")
            self.assertEqual(state["traits"]["state"], "available")

    def test_result_for_other_person_does_not_leak(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = [
                {
                    "person": "OTHER",
                    "data": {"regions": [{"name": "DE", "percent": 100}]},
                }
            ]
            state = heritage.statuses([{"id": "P001_Test"}], result, Path(tmp))[
                "P001_Test"
            ]["ancestry"]
            self.assertEqual(state["state"], "pending")

    def test_stale_job_not_running(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "Projects/Launcher/P001_Test/a/status.json"
            path.parent.mkdir(parents=True)
            path.write_text(
                json.dumps({"task": "rfmix", "status": "Running", "pid": 12345})
            )
            with patch.object(heritage, "process_alive", return_value=False):
                self.assertEqual(
                    heritage.statuses([{"id": "P001_Test"}], [], Path(tmp))[
                        "P001_Test"
                    ]["ancestry"]["state"],
                    "pending",
                )

    def test_active_job_is_distinct(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "Projects/Launcher/P001_Test/a/status.json"
            path.parent.mkdir(parents=True)
            path.write_text(
                json.dumps({"task": "rfmix", "status": "Running", "pid": 12345})
            )
            with patch.object(heritage, "process_alive", return_value=True):
                self.assertEqual(
                    heritage.statuses([{"id": "P001_Test"}], [], Path(tmp))[
                        "P001_Test"
                    ]["ancestry"]["state"],
                    "running",
                )

    def test_job_status_ignores_linked_job_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            jobs = root / "Projects/Launcher/P001_Test"
            jobs.mkdir(parents=True)
            outside = root / "outside"
            outside.mkdir()
            (outside / "status.json").write_text(
                '{"task":"rfmix","status":"Failed"}', encoding="utf-8"
            )
            try:
                (jobs / "linked").symlink_to(outside, target_is_directory=True)
            except OSError:
                self.skipTest("Symlink creation is unavailable for this account")
            statuses = heritage.statuses([{"id": "P001_Test"}], [], root)
            self.assertEqual(statuses["P001_Test"]["ancestry"]["state"], "pending")

    def test_job_status_can_disappear_without_breaking_other_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            jobs = root / "Projects/Launcher/P001_Test"
            finished = jobs / "finished/status.json"
            vanished = jobs / "vanished/status.json"
            for path in (vanished, finished):
                path.parent.mkdir(parents=True)
                path.write_text('{"task":"rfmix","status":"Failed"}', encoding="utf-8")
            stat = Path.stat

            def read_stat(path, *args, **kwargs):
                if path == vanished:
                    raise FileNotFoundError("Synthetic job removed during refresh")
                return stat(path, *args, **kwargs)

            with patch.object(Path, "stat", read_stat):
                statuses = heritage.statuses([{"id": "P001_Test"}], [], root)
            self.assertEqual(statuses["P001_Test"]["ancestry"]["state"], "failed")

    def test_the_current_process_is_alive(self):
        self.assertTrue(heritage.process_alive(os.getpid()))


if __name__ == "__main__":
    unittest.main()
