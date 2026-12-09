"""Synthetic local-model stream adapter tests with missing-model fallback."""

import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import report_meta_access
import report_model
import command_bus
import family
import source_store
import suite_api


def write_report(root, person, job, task):
    folder = root / "Projects" / "Launcher" / person / job / "Results"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "local-analysis-report.json").write_text(
        json.dumps(
            {
                "person": person,
                "task": task,
                "job": job,
                "artifacts": [{"name": "summary.txt", "bytes": 4}],
            }
        ),
        encoding="utf-8",
    )


class ReportModelTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = report_meta_access.ReportMetaCache()
        write_report(self.root, "Alex", "job_a", "vcf_qc")
        write_report(self.root, "Robin", "job_r", "mito")

    def tearDown(self):
        self.tmp.cleanup()

    def test_missing_model_falls_back_and_keeps_sources(self):
        with patch.object(report_model, "model_status", return_value={"ready": False}):
            events = report_model.stream(
                self.root,
                "Alex",
                "Which reports exist?",
                backend="python",
                store=self.store,
            )
        kinds = [event["event"] for event in events]
        self.assertEqual(kinds[0], "missing_model")
        self.assertIn("source", kinds)
        self.assertIn("done", kinds)
        done = next(event for event in events if event["event"] == "done")
        self.assertEqual(done["sources"][0]["person"], "Alex")
        self.assertEqual(done["sources"][0]["job"], "job_a")
        self.assertFalse(done["confirmed"])
        self.assertNotIn("Robin", json.dumps(events))

    def test_require_model_errors_without_install(self):
        with patch.object(
            report_model,
            "model_status",
            return_value={"ready": False, "detail": "missing"},
        ):
            events = report_model.stream(
                self.root,
                "Alex",
                "hello",
                backend="python",
                store=self.store,
                require_model=True,
            )
        self.assertEqual(events[0]["event"], "error")
        self.assertEqual(events[0]["code"], "MODEL_MISSING")

    def test_injected_completer_streams_tokens_and_sources(self):
        def completer(system, user):
            self.assertIn("job_a", user)
            self.assertNotIn("job_r", user)
            return "Unconfirmed guess citing job_a."

        events = report_model.stream(
            self.root,
            "Alex",
            "Summarize",
            backend="python",
            store=self.store,
            completer=completer,
        )
        kinds = [event["event"] for event in events]
        self.assertEqual(kinds[0], "start")
        self.assertIn("token", kinds)
        done = next(event for event in events if event["event"] == "done")
        self.assertIn("job_a", done["answer"])
        self.assertIn("not a diagnosis", done["answer"].casefold())
        self.assertEqual(done["adapter"], "injected-completer")
        self.assertGreaterEqual(done.get("timing_ms", 0), 0)

    def test_report_list_reads_profile_metadata_without_starting_the_model(self):
        with patch.object(report_model, "model_status", side_effect=AssertionError):
            events = report_model.stream(
                self.root,
                "Alex",
                "List the report ID and task in one sentence.",
                backend="python",
                store=self.store,
            )
        self.assertEqual(events[-1]["kind"], "report_metadata")
        self.assertEqual(events[-1]["adapter"], "local-report-metadata")
        self.assertIn("job_a (vcf_qc)", events[-1]["answer"])
        self.assertNotIn("job_r", str(events))

    def test_local_model_context_is_bounded_and_keeps_the_requested_job(self):
        reports = [
            {
                "person": "Alex",
                "job": f"job_{number:03d}",
                "task": "vcf_qc",
                "completed": f"{number:03d}",
            }
            for number in range(100)
        ]
        with patch.object(
            report_model.report_meta_access,
            "cached_read",
            return_value={"reports": reports},
        ):
            messages = []

            def complete(system, user):
                messages.append((system, user))
                return "See job_001."

            result = report_model.stream(
                self.root, "Alex", "Read job_001", completer=complete
            )
        self.assertTrue(result[0]["sources_limited"])
        sources = [
            event["source"]["job"] for event in result if event["event"] == "source"
        ]
        self.assertIn("job_001", sources)
        self.assertLessEqual(len(sources), 12)
        self.assertIn("job=job_001", messages[0][1])
        self.assertNotIn("job=job_002 ", messages[0][1])

    def test_long_multibyte_question_keeps_the_no_model_fallback(self):
        question = "合" * 500
        with patch.object(report_model, "model_status", return_value={"ready": True}):
            result = report_model.stream(self.root, "Alex", question, backend="python")
            model_required = report_model.stream(
                self.root, "Alex", question, backend="python", require_model=True
            )
        self.assertEqual(model_required[0]["code"], "QUESTION_TOO_LONG")
        self.assertEqual(result[-1]["event"], "done")

    def test_cancel_stops_before_completion(self):
        cancel = threading.Event()
        cancel.set()
        events = report_model.stream(
            self.root,
            "Alex",
            "Summarize",
            backend="python",
            store=self.store,
            completer=lambda system, user: "should not matter",
        )
        # cancel checked around source emission; set before stream for early exit path
        events = report_model.stream(
            self.root,
            "Alex",
            "Summarize",
            backend="python",
            store=self.store,
            cancel=cancel,
            completer=lambda system, user: "late",
        )
        self.assertEqual(events[-1]["event"], "cancelled")
        self.assertNotIn("done", [event["event"] for event in events])

    def test_stop_cancels_a_stream_waiting_after_source_disclosure(self):
        import local_ai

        with (
            patch.object(local_ai, "SERVER", None),
            patch.object(report_model, "model_status", return_value={"ready": True}),
            patch.object(report_model, "_model_deltas") as connect,
        ):
            events = report_model.stream_events(self.root, "Alex", "Summarize")
            self.assertEqual(next(events)["event"], "start")
            self.assertEqual(next(events)["event"], "source")
            local_ai.stop()
            self.assertEqual([row["event"] for row in events], ["cancelled"])
            connect.assert_not_called()

    def test_stop_after_final_added_token_does_not_report_success(self):
        cancel = threading.Event()
        stream = report_model.stream_events(
            self.root,
            "Alex",
            "Summarize",
            cancel=cancel,
            completer=lambda *_: "Synthetic answer",
        )
        for event in stream:
            if event.get("text", "").strip() == "This is not a diagnosis.":
                cancel.set()
                break
        self.assertEqual([row["event"] for row in stream], ["cancelled"])

    def test_measure_records_host_environment(self):
        metrics = report_model.measure_stream(
            self.root,
            "Alex",
            "timing",
            completer=lambda system, user: "fast answer. This is not a diagnosis.",
        )
        self.assertIn("elapsed_ms", metrics)
        if metrics["host"]["system"].casefold().startswith("win"):
            self.assertTrue(
                metrics["peak_rss_mib"] is None or metrics["peak_rss_mib"] > 0
            )
        else:
            self.assertIsNotNone(metrics["peak_rss_mib"])
        self.assertTrue(metrics["host"]["system"])
        self.assertIn("done", metrics["events"])

    def test_model_failure_uses_adapter_fallback_not_missing_install(self):
        def boom(system, user):
            raise RuntimeError("llama crashed")

        events = report_model.stream(
            self.root,
            "Alex",
            "Summarize",
            backend="python",
            store=self.store,
            completer=boom,
        )
        kinds = [event["event"] for event in events]
        self.assertEqual(kinds[0], "start")
        self.assertIn("error", kinds)
        self.assertIn("adapter_fallback", kinds)
        self.assertNotIn("missing_model", kinds)
        self.assertIn("done", kinds)

    def test_strip_think_drops_unclosed_trace(self):
        truncated = report_model._strip_think(
            "<think>partial reasoning without close\nand more tokens"
        )
        self.assertEqual(truncated, "")
        kept = report_model._strip_think(
            "Lead-in. <think>hidden</think>\nVisible answer"
        )
        self.assertEqual(kept, "Lead-in. \nVisible answer")
        self.assertNotIn("<think>", kept)
        self.assertIn("Visible answer", kept)

    def test_model_yields_visible_text_before_completion_and_hides_split_tags(self):
        waiting_for_more = []

        def deltas(system, user, cancel):
            yield "Source job_a. <thi"
            waiting_for_more.append(True)
            yield "nk>hidden reasoning</th"
            yield "ink> Follow-up."

        with (
            patch.object(report_model, "model_status", return_value={"ready": True}),
            patch.object(report_model, "_model_deltas", side_effect=deltas),
        ):
            events = report_model.stream_events(self.root, "Alex", "Summarize")
            self.assertEqual(next(events)["event"], "start")
            self.assertEqual(next(events)["source"]["job"], "job_a")
            self.assertEqual(next(events)["text"], "Source job_a. ")
            self.assertFalse(waiting_for_more)
            rest = list(events)
        self.assertNotIn("hidden", json.dumps(rest))
        self.assertIn("Follow-up.", rest[-1]["answer"])
        self.assertIsNotNone(rest[-1]["first_token_ms"])


class ProfileMemoryTests(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(temp)
        self.enterContext(patch.object(family, "ROOT", self.root))
        self.enterContext(patch.object(family, "DB", self.root / "family.sqlite"))
        self.enterContext(patch.object(suite_api, "ROOT", self.root))
        self.enterContext(patch.object(source_store, "ROOT", self.root))
        with family.connect() as db:
            db.executemany(
                "INSERT INTO people VALUES(?,?,1)",
                [("Alex", "Alex"), ("Robin", "Robin")],
            )
        write_report(self.root, "Alex", "job_a", "vcf_qc")
        write_report(self.root, "Robin", "job_r", "mito")

    def call(self, action, **arguments):
        return command_bus.execute(f"ai.memory.{action}", arguments)["result"]

    def test_profile_owned_entries_can_be_persisted_edited_and_deleted(self):
        note = self.call(
            "save", person="Alex", kind="note", text="Synthetic note", job="job_a"
        )
        entries = self.call("list", person="Alex")["entries"]
        self.assertEqual(
            [(row["id"], row["text"]) for row in entries],
            [(note["id"], "Synthetic note")],
        )
        self.assertEqual(self.call("list", person="Robin")["entries"], [])
        with self.assertRaisesRegex(ValueError, "completed report"):
            self.call(
                "save", person="Robin", kind="note", text="Foreign job", job="job_a"
            )
        with self.assertRaisesRegex(ValueError, "No matching"):
            self.call("delete", person="Robin", entry=note["id"])
        with self.assertRaisesRegex(ValueError, "No matching"):
            self.call(
                "save",
                person="Robin",
                entry=note["id"],
                kind="note",
                text="Foreign edit",
            )
        note = self.call(
            "save",
            person="Alex",
            entry=note["id"],
            kind="note",
            text="Edited note",
            job="job_a",
        )
        entries = self.call("list", person="Alex")["entries"]
        self.assertEqual(
            [(row["id"], row["text"]) for row in entries], [(note["id"], "Edited note")]
        )
        command_bus.execute(
            "ai.memory.list", {"person": "Alex"}, request_id="private-fixture"
        )
        self.assertNotIn("response", command_bus.REQUESTS["private-fixture"])
        self.call("delete", person="Alex", entry=note["id"])
        with self.assertRaisesRegex(ValueError, "fresh request ID"):
            command_bus.execute(
                "ai.memory.list", {"person": "Alex"}, request_id="private-fixture"
            )
        self.assertEqual(self.call("list", person="Alex")["entries"], [])

    def test_only_explicit_opt_in_sends_active_profile_context_to_model(self):
        alex = self.call(
            "save",
            person="Alex",
            kind="note",
            text="Alex synthetic context",
            job="job_a",
        )
        self.call(
            "save", person="Robin", kind="exchange", text="Robin synthetic exchange"
        )
        prompts = []

        def complete(system, user):
            prompts.append(user)
            return "A report answer."

        with patch.object(report_model, "model_status", return_value={"ready": True}):
            blank = report_model.stream(
                self.root, "Alex", "Question", backend="python", completer=complete
            )[-1]
            used = report_model.stream(
                self.root,
                "Alex",
                "Question",
                backend="python",
                completer=complete,
                use_memory=True,
            )[-1]
        self.assertEqual(blank["memory_entries"], [])
        self.assertEqual(used["memory_entries"], [alex["id"]])
        self.assertNotIn("Alex synthetic context", prompts[0])
        self.assertIn("Alex synthetic context", prompts[1])
        self.assertNotIn("Robin synthetic exchange", prompts[1])
        self.assertEqual([item["job"] for item in used["sources"]], ["job_a"])


if __name__ == "__main__":
    unittest.main()
