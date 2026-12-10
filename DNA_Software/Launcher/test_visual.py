import tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import family, visual_store


class VisualTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.patches = [
            patch.object(family, "DB", self.base / "family.sqlite"),
            patch.object(family, "ROOT", self.base),
        ]
        for p in self.patches:
            p.start()
        with family.connect() as db:
            db.execute(
                "INSERT INTO people VALUES(?,?,1)", ("DEMO", "Synthetische Testperson")
            )
        self.r = {
            "person": "DEMO",
            "provider": "TEST",
            "model": "Synthetic, not a DNA model",
            "version": "test1",
            "regions": [{"name": "Testregion", "percent": 60, "lat": 50, "lon": 10}],
            "traits": {
                "eyes": {
                    "probabilities": {"brown": 0.7, "blue": 0.3},
                    "evidence": "Synthetischer Test",
                }
            },
        }

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.temp.cleanup()

    def test_roundtrip_versions(self):
        visual_store.save(self.r)
        visual_store.save(self.r)
        rows = visual_store.listing()
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["data"]["person"], "DEMO")
        self.assertEqual(rows[0]["sha256"], rows[1]["sha256"])

    def test_visual_listing_limits_rows_for_one_profile_before_json_parsing(self):
        visual_store.save(self.r)
        with family.connect() as db:
            db.execute(
                "INSERT INTO visual_results VALUES(?,?,?,?,?)",
                ("foreign", "OTHER", "not JSON", "irrelevant", "2099-01-01"),
            )
            for number in range(12):
                db.execute(
                    "INSERT INTO visual_results VALUES(?,?,?,?,?)",
                    (
                        f"result_{number}",
                        "DEMO",
                        "{}",
                        "fixture",
                        f"2090-01-{number + 1:02d}",
                    ),
                )
        rows = visual_store.listing("DEMO", limit=8)
        self.assertEqual(
            [row["id"] for row in rows], [f"result_{i}" for i in range(11, 3, -1)]
        )

    def test_bad_probability_rejected(self):
        self.r["traits"]["eyes"]["probabilities"]["brown"] = 0.9
        with self.assertRaises(ValueError):
            visual_store.save(self.r)

    def test_profile_scoped_visual_command_does_not_return_other_reports(self):
        import command_bus

        with family.connect() as db:
            db.execute(
                "INSERT INTO people VALUES(?,?,1)", ("OTHER", "Other synthetic profile")
            )
        visual_store.save(self.r)
        visual_store.save(self.r | {"person": "OTHER", "provider": "OTHER SOURCE"})
        result = command_bus.invoke("visual:read", {"person": "DEMO"})
        self.assertEqual([row["person"] for row in result["results"]], ["DEMO"])
        self.assertNotIn("heritage", result)

    def test_unknown_traits_not_invented(self):
        self.assertNotIn("nose", visual_store.validate(self.r)["traits"])

    def test_bad_coordinates_rejected(self):
        self.r["regions"][0]["lat"] = 100
        with self.assertRaises(ValueError):
            visual_store.save(self.r)

    def test_partial_coordinates_and_malformed_trait_probabilities_are_rejected(self):
        self.r["regions"][0].pop("lon")
        with self.assertRaisesRegex(ValueError, "outside the world map"):
            visual_store.save(self.r)
        self.r["regions"][0]["lon"] = 10
        self.r["traits"]["eyes"]["probabilities"] = ["brown"]
        with self.assertRaisesRegex(ValueError, "trait probability categories"):
            visual_store.save(self.r)
        self.assertEqual(visual_store.listing("DEMO"), [])

    def test_invalid_visual_metadata_does_not_hide_valid_versions(self):
        visible = visual_store.save(self.r)
        with family.connect() as db:
            db.execute(
                "INSERT INTO visual_results VALUES(?,?,?,?,?)",
                ("damaged", "DEMO", "not a result object", "fixture", "2099-01-01"),
            )
        self.assertEqual(
            [row["id"] for row in visual_store.listing("DEMO")], [visible["id"]]
        )

    def test_overlapping_percent_rejected(self):
        self.r["regions"] *= 2
        with self.assertRaises(ValueError):
            visual_store.save(self.r)

    def test_nan_rejected(self):
        self.r["regions"][0]["percent"] = float("nan")
        with self.assertRaises(ValueError):
            visual_store.save(self.r)

    def test_missing_evidence_rejected(self):
        self.r["traits"]["eyes"]["evidence"] = ""
        with self.assertRaises(ValueError):
            visual_store.save(self.r)

    def test_wrong_person_rejected(self):
        self.r["person"] = "FOREIGN"
        with self.assertRaises(ValueError):
            visual_store.save(self.r)


if __name__ == "__main__":
    unittest.main(verbosity=2)
