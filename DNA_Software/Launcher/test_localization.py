"""English-source and migration contracts use synthetic files only."""

from pathlib import Path
import json, sqlite3, tempfile, unittest
import localization, layout_migration, portable_paths, portable_json
from unittest.mock import patch
from contextlib import closing


class LocalizationTests(unittest.TestCase):
    def test_path_like_sample_and_contig_names_are_preserved(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with closing(sqlite3.connect(root / "evidence.sqlite")) as db, db:
                db.execute(
                    "CREATE TABLE Calls(sample TEXT,CHROM TEXT,gt TEXT,metadata_path TEXT)"
                )
                values = (
                    "DNA_Projekte/sample",
                    "DNA_Projekte/contig",
                    "0/1",
                    "DNA_Projekte/Ergebnisse/notes.txt",
                )
                db.execute("INSERT INTO calls VALUES(?,?,?,?)", values)
                db.commit()
                layout_migration.database(db, root)
                self.assertEqual(
                    db.execute("SELECT * FROM calls").fetchone(),
                    values[:3] + ("Projects/Results/notes.txt",),
                )

    def test_wide_schema_migration_supports_older_sqlite_parameter_limits(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with closing(sqlite3.connect(root / "wide.sqlite")) as db, db:
                db.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, 999)
                db.execute(
                    "CREATE TABLE metadata("
                    + ",".join(f"c{i} TEXT" for i in range(80))
                    + ")"
                )
                values = ["0/1"] * 79 + ["DNA_Projekte/Ergebnisse/report.txt"]
                db.execute(
                    "INSERT INTO metadata VALUES("
                    + ",".join("?" for _ in values)
                    + ")",
                    values,
                )
                db.commit()
                layout_migration.database(db, root)
                actual = db.execute("SELECT * FROM metadata").fetchone()
                self.assertEqual(
                    list(actual), values[:79] + ["Projects/Results/report.txt"]
                )

    def test_migration_filters_genotypes_and_keeps_mixed_path_forms(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            file = root / "synthetic.sqlite"
            values = [
                str(root / "DNA_Projekte/Ergebnisse/a.txt"),
                str(root / "DNA_Projekte/Ergebnisse/b.txt").replace("/", "\\"),
                "DNA_Projekte/Launcher_Importe/Ergebnisse/original.txt",
                "Projects/Ergebnisse/c.txt",
                "DNA_Software\\Benutzerdaten\\familie.sqlite",
                "DNA_Projekte",
                "unrelated/Ergebnisse/report.txt",
                "0/1",
                None,
                b"DNA_Projekte/Ergebnisse",
            ]
            expected = [layout_migration.path(value, root) for value in values]
            with closing(sqlite3.connect(file)) as db, db:
                db.execute("CREATE TABLE metadata(value TEXT)")
                db.executemany("INSERT INTO metadata VALUES(?)", ((v,) for v in values))
                db.execute("CREATE TABLE calls(chrom TEXT,gt TEXT,ref TEXT,alt TEXT)")
                db.executemany(
                    "INSERT INTO calls VALUES(?,?,?,?)", [("1", "0/1", "A", "T")] * 2000
                )
                db.commit()
                with patch.object(
                    layout_migration, "path", wraps=layout_migration.path
                ) as translate:
                    layout_migration.database(db, root)
                self.assertLess(translate.call_count, 20)
                self.assertEqual(
                    [
                        r[0]
                        for r in db.execute("SELECT value FROM metadata ORDER BY rowid")
                    ],
                    expected,
                )
                self.assertEqual(
                    db.execute("SELECT count(*) FROM calls WHERE gt='0/1'").fetchone()[
                        0
                    ],
                    2000,
                )
            with closing(
                sqlite3.connect(str(file) + ".before-english-migration.bak")
            ) as backup:
                self.assertEqual(
                    [
                        r[0]
                        for r in backup.execute(
                            "SELECT value FROM metadata ORDER BY rowid"
                        )
                    ],
                    values,
                )

    def test_relative_migration_root_keeps_legacy_matching_semantics(self):
        with closing(sqlite3.connect(":memory:")) as db, db:
            db.execute("CREATE TABLE metadata(value TEXT)")
            values = [
                "Workspace/DNA_Projekte/Ergebnisse/a.txt",
                "workspace/DNA_Projekte/Ergebnisse/b.txt",
            ]
            db.executemany("INSERT INTO metadata VALUES(?)", ((v,) for v in values))
            where, parameters = layout_migration.path_candidates(["value"], "Workspace")
            self.assertEqual(
                [
                    r[0]
                    for r in db.execute(
                        "SELECT value FROM metadata WHERE " + where, parameters
                    )
                ],
                values,
            )

    def test_english_is_the_default_source_language(self):
        self.assertEqual(localization.text("Settings"), "Settings")
        self.assertEqual(localization.text("Settings", "de"), "Einstellungen")
        app = Path(__file__).parent
        self.assertFalse((app / "ui-strings.json").exists())
        catalog = json.loads((app / "catalog.json").read_text(encoding="utf-8"))
        self.assertEqual(catalog["categories"][0], "All steps")
        self.assertTrue(all("Ã¤" not in x["title"] for x in catalog["tasks"]))

    def test_interface_languages_have_local_dictionaries_and_flags(self):
        languages = localization.languages()
        self.assertEqual(len(languages), 36)
        self.assertEqual(
            {code for code, row in languages.items() if row.get("dir") == "rtl"},
            {"ar", "fa", "ur"},
        )
        assets = localization.ui_assets()
        for code, row in languages.items():
            with self.subTest(language=code):
                flag = assets[f"/Locales/flags/{row['flag']}.svg"]
                self.assertTrue(flag.read_bytes().startswith(b"<svg"))
                if code != "en":
                    dictionary = localization.dictionary(code)
                    self.assertIn("Language", dictionary)
                    self.assertNotEqual(dictionary["Language"], "Language")
                    self.assertGreaterEqual(len(dictionary), 3000)
        self.assertEqual(localization.dictionary("../project_info"), {})

    def test_all_website_languages_cover_the_landing_page(self):
        import re

        site = Path(__file__).resolve().parents[2] / "site"
        page = (site / "index.html").read_text(encoding="utf-8")
        names = set(
            re.findall(r'<option\b[^>]*\blang="[^"]+"[^>]*\bvalue="([^"]+)"', page)
        )
        self.assertEqual(names, set(localization.languages()))
        keys = set(re.findall(r'data-i18n(?:-[a-z-]+)?="([^"]+)"', page))
        for language in sorted(names - {"en"}):
            with self.subTest(language=language):
                entries = json.loads(
                    (site / "i18n" / (language + ".json")).read_bytes()
                )
                self.assertEqual(
                    sorted(
                        key
                        for key in keys
                        if not isinstance(entries.get(key), str)
                        or not entries[key].strip()
                    ),
                    [],
                )

    def test_legacy_paths_are_rebased_only_inside_the_workspace(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            old = root / "DNA_Projekte/Launcher/Example/Job/Ergebnisse/result.txt"
            self.assertEqual(
                Path(portable_paths.rebase(str(old), root, [])),
                root / "Projects/Launcher/Example/Job/Results/result.txt",
            )
            outside = str(root.parent / "External/Ergebnisse/result.txt")
            self.assertEqual(layout_migration.path(outside, root), outside)

    def test_database_paths_are_migrated_with_a_backup(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            file = root / "family.sqlite"
            with sqlite3.connect(file) as db:
                db.execute("CREATE TABLE docs(path TEXT,name TEXT)")
                db.execute(
                    "INSERT INTO docs VALUES(?,?)",
                    (
                        str(root / "DNA_Projekte/Launcher/P1/Ergebnisse/file.pdf"),
                        "Original person name",
                    ),
                )
                db.commit()
                layout_migration.database(db, root)
                path, name = db.execute("SELECT * FROM docs").fetchone()
                self.assertEqual(
                    Path(path), root / "Projects/Launcher/P1/Results/file.pdf"
                )
                self.assertEqual(name, "Original person name")
            db.close()
            self.assertTrue(
                file.with_name("family.sqlite.before-english-migration.bak").is_file()
            )

    def test_legacy_status_mapping_does_not_translate_report_text(self):
        raw = json.dumps({"status": "Abgeschlossen", "note": "Abgeschlossen"})
        result = portable_json.loads(raw)
        self.assertEqual(result["status"], "Complete")
        self.assertEqual(result["note"], "Abgeschlossen")

    def test_legacy_choices_preserve_free_text_and_sources(self):
        result = portable_json.loads(
            json.dumps(
                {
                    "measurement": "Unbekannt / gemischt",
                    "export_kind": "Automatisch erkennen",
                    "compression_mode": "Manuell",
                    "note": "Manuell",
                    "original_name": "Automatisch erkennen.txt",
                }
            )
        )
        self.assertEqual(result["measurement"], "Unknown / mixed")
        self.assertEqual(result["export_kind"], "Detect automatically")
        self.assertEqual(result["compression_mode"], "Manual")
        self.assertEqual(result["note"], "Manuell")
        self.assertEqual(result["original_name"], "Automatisch erkennen.txt")

    def test_plugin_metadata_and_tool_choices_are_english(self):
        import re, plugin_hub

        app = Path(__file__).parent
        german = re.compile(
            r"\b(?:Deklarative|getrennte|Vorhandener|Optionaler|Lokaler|erstellen|auswerten|erneuern|starten|Automatisch|Manuell|Unbekannt|Lizenzgebundener|Recherche|Spezialanalysen|angebunden|Variantenanalyse|Optionales|Genom-KI|Entwicklerbibliothek|Transkriptomik|Medizinischer|Dateninfrastruktur|Phylogenetik)\b"
        )
        for item in plugin_hub.audit()["projects"]:
            for key in ("analysis", "decision", "category"):
                self.assertIsNone(german.search(item.get(key, "")), (item["id"], key))
        catalog = json.loads((app / "catalog.json").read_text(encoding="utf-8"))
        for task in catalog["tasks"]:
            values = [task["title"], task["description"], task["tools"], task["button"]]
            values += [
                str(field.get(key, ""))
                for field in task["fields"]
                for key in ("label", "choices", "default")
            ]
            for value in values:
                self.assertIsNone(german.search(value), (task["id"], value))
        self.assertIn(
            "Local genomics workspace",
            (app / "Launcher.cs").read_text(encoding="utf-8"),
        )


class DesktopLocales(unittest.TestCase):
    def test_common_settings_and_review_labels(self):
        for code in ("de", "tr", "ar"):
            words = localization.dictionary(code)
            for key in (
                "Language",
                "Settings",
                "General",
                "☀ Light",
                "◐ Dark",
                "Matrix effect",
                "Accessibility",
                "Update",
                "Check for updates",
                "Install update",
                "Export reviewed evidence",
                "Review GEDCOM",
            ):
                self.assertTrue(words[key].strip(), (code, key))
                if (code, key) != ("de", "Update"):
                    self.assertNotEqual(words[key], key, (code, key))
            self.assertEqual(
                localization.languages()[code].get("dir", "ltr"),
                "rtl" if code == "ar" else "ltr",
            )


if __name__ == "__main__":
    unittest.main()
