"""Synthetic local-model stream adapter tests with missing-model fallback."""

import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import report_meta_access
import report_model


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


if __name__ == "__main__":
    unittest.main()
