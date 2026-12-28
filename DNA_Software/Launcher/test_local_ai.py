import unittest
from unittest.mock import patch
import local_ai
import hashlib
import io
import json
import os
import tarfile
from pathlib import Path
import tempfile
from types import SimpleNamespace


class LocalAITests(unittest.TestCase):
    def test_external_loopback_prompt_never_reads_profiles_or_accepts_tools(self):
        data = {"choices": [{"message": {"content": "example", "tool_calls": [{}]}}]}
        with (
            patch.dict(os.environ, DNA_LOCAL_CHAT_PORT="8080"),
            patch.object(local_ai, "evidence", side_effect=AssertionError),
            patch.object(local_ai.network_io, "open_loopback") as send,
        ):
            with self.assertRaises(ValueError):
                local_ai.local_prompt("example", False)
            send.assert_not_called()
            send.return_value = io.BytesIO(json.dumps(data).encode())
            result = local_ai.dispatch("local_prompt", {"text": "abc", "confirm": True})
            sent = send.call_args.args[0]
            self.assertEqual(sent.full_url, "http://127.0.0.1:8080/v1/chat/completions")
            self.assertEqual(
                json.loads(sent.data)["messages"], [{"role": "user", "content": "abc"}]
            )
            self.assertEqual(result["actions"], [])
            self.assertEqual(result["answer"], "example")

    def test_external_prompt_disabled_by_default(self):
        with patch.dict(os.environ, DNA_LOCAL_CHAT_PORT=""):
            with self.assertRaises(ValueError):
                local_ai.local_prompt("example", True)

    def test_model_catalog_preserves_order_and_complete_utf8_json_entries(self):
        leading = {"id": "first", "title": "Översikt", "description": 'Quoted "entry"'}
        large = {"id": "long", "title": "日本語" * 100, "description": "Large entry"}
        trailing = {"id": "last", "title": "Test", "description": "Tool"}
        raw = local_ai.model_catalog([leading, large, leading, trailing], budget=160)
        self.assertLessEqual(len(raw.encode("utf-8")), 160)
        self.assertEqual(json.loads(raw), [leading, trailing])

    def test_runtime_tar_size_is_checked_before_extracting_each_file(self):
        entry = tarfile.TarInfo("llama-server")
        entry.size = 4096
        members = local_ai.local_ai_runtime.tar_members_that_fit
        self.assertEqual(list(members([entry], 4096)), [entry])
        with self.assertRaisesRegex(OSError, "does not fit on disk"):
            list(members([entry, entry], 4096))

    def test_same_size_replacement_invalidates_verified_model(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            path = base / "models/fixture.gguf"
            path.parent.mkdir()
            path.write_bytes(b"good")
            spec = {
                "model": {
                    "filename": path.name,
                    "sha256": hashlib.sha256(b"good").hexdigest(),
                }
            }
            with (
                patch.object(local_ai, "BASE", base),
                patch.object(local_ai, "MANIFEST", spec),
                patch.object(local_ai, "VERIFIED_MODEL", None),
                patch.object(hashlib, "sha256", wraps=hashlib.sha256) as digest,
            ):
                local_ai.verify_model()
                local_ai.verify_model()
                digest.assert_called_once_with()
                before = path.stat()
                path.write_bytes(b"bad!")
                os.utime(
                    path, ns=(before.st_atime_ns, before.st_mtime_ns + 1_000_000_000)
                )
                with self.assertRaisesRegex(ValueError, "failed verification"):
                    local_ai.verify_model()

    def test_interrupted_model_verification_does_not_cache_partial_hash(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            path = base / "models/fixture.gguf"
            path.parent.mkdir()
            payload = b"synthetic!" * (1024 * 1024 // 5)
            path.write_bytes(payload)
            spec = {
                "model": {
                    "filename": path.name,
                    "sha256": hashlib.sha256(payload).hexdigest(),
                }
            }
            checks = iter((False, False, True))
            with (
                patch.object(local_ai, "BASE", base),
                patch.object(local_ai, "MANIFEST", spec),
                patch.object(local_ai, "VERIFIED_MODEL", None),
            ):
                with self.assertRaisesRegex(InterruptedError, "cancelled"):
                    local_ai.verify_model(lambda: next(checks))
                self.assertIsNone(local_ai.VERIFIED_MODEL)
                local_ai.verify_model()
                self.assertIsNotNone(local_ai.VERIFIED_MODEL)

    def test_shortened_model_does_not_keep_its_ready_status(self):
        model_bytes = b"verified fixture model"
        manifest = {
            "runtime": {"version": "fixture"},
            "model": {
                "filename": "fixture.gguf",
                "bytes": len(model_bytes),
                "sha256": hashlib.sha256(model_bytes).hexdigest(),
            },
        }
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            model = base / "models/fixture.gguf"
            model.parent.mkdir()
            model.write_bytes(model_bytes)
            (base / "installation.json").write_text(json.dumps(manifest))
            with (
                patch.object(local_ai, "BASE", base),
                patch.object(local_ai, "MANIFEST", manifest),
                patch.object(
                    local_ai.local_ai_runtime,
                    "executable",
                    return_value=base / "llama-server.exe",
                ),
            ):
                self.assertTrue(local_ai.ready())
                model.write_bytes(model_bytes[:3])
                self.assertFalse(local_ai.ready())

    def test_existing_model_triggers_runtime_only_update(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            model = base / "models" / local_ai.MANIFEST["model"]["filename"]
            model.parent.mkdir()
            model.write_bytes(b"synthetic model")
            (base / "installation.json").write_text(
                json.dumps(
                    {"runtime": {"version": "old"}, "model": local_ai.MANIFEST["model"]}
                )
            )
            with (
                patch.object(local_ai, "BASE", base),
                patch.object(local_ai, "INSTALL", {"state": "idle"}),
                patch.object(local_ai, "install") as install,
            ):
                self.assertFalse(local_ai.ready())
                local_ai.prepare_runtime()
                install.assert_called_once_with(runtime_only=True)

    def test_oversized_installation_marker_is_ignored_before_json_decode(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            (base / "installation.json").write_text("{}" + " " * (64 * 1024))
            with (
                patch.object(local_ai, "BASE", base),
                patch.object(local_ai.json, "loads") as decode,
            ):
                self.assertFalse(local_ai.ready())
            decode.assert_not_called()

    def test_runtime_update_preserves_changed_model_without_download(self):
        class InlineThread:
            def __init__(self, target, **_kwargs):
                self.target = target

            def start(self):
                self.target()

        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            model = base / "models" / "model.gguf"
            model.parent.mkdir()
            model.write_bytes(b"custom model must be preserved")
            original = b'{"runtime":{"version":"old"}}'
            (base / "installation.json").write_bytes(original)
            manifest = {
                "runtime": {"version": "new"},
                "model": {
                    "filename": "model.gguf",
                    "name": "Synthetic",
                    "bytes": 1,
                    "sha256": hashlib.sha256(b"expected").hexdigest(),
                },
            }
            with (
                patch.object(local_ai, "BASE", base),
                patch.object(local_ai, "MANIFEST", manifest),
                patch.object(local_ai, "INSTALL", {"state": "idle"}),
                patch.object(
                    local_ai, "threading", SimpleNamespace(Thread=InlineThread)
                ),
                patch.object(
                    local_ai.local_ai_runtime, "builds", return_value={"cpu": []}
                ),
                patch.object(local_ai.local_ai_runtime, "install") as runtime,
                patch.object(local_ai.network_io, "open_https") as download,
            ):
                local_ai.install(runtime_only=True)
                self.assertEqual(local_ai.INSTALL["state"], "failed")
                runtime.assert_not_called()
                download.assert_not_called()
            self.assertEqual(model.read_bytes(), b"custom model must be preserved")
            self.assertEqual((base / "installation.json").read_bytes(), original)

    def test_interrupted_model_download_resumes_with_verified_progress(self):
        payload = b"synthetic model"
        spec = {
            "url": "https://example.invalid/model.gguf",
            "bytes": len(payload),
            "sha256": hashlib.sha256(payload).hexdigest(),
        }
        with tempfile.TemporaryDirectory() as temp:
            destination = Path(temp) / "model.gguf"
            part = destination.with_suffix(".gguf.part")
            part.write_bytes(payload[:3])
            response = io.BytesIO(payload[3:])
            response.status = 206
            response.headers = {
                "Content-Range": f"bytes 3-{len(payload) - 1}/{len(payload)}"
            }
            with (
                patch.object(local_ai, "MANIFEST", {"model": spec}),
                patch.object(local_ai, "INSTALL", {}),
                patch.object(
                    local_ai.network_io, "open_https", return_value=response
                ) as download,
            ):
                result = local_ai._install_payload("model", destination)
                self.assertEqual(local_ai.INSTALL["bytes"], len(payload))
                self.assertEqual(
                    download.call_args.args[0].get_header("Range"), "bytes=3-"
                )
            self.assertEqual(result.read_bytes(), payload)
            self.assertFalse(part.exists())

    def test_failed_model_repair_preserves_existing_file(self):
        payload = b"expected content"
        spec = {
            "url": "https://example.invalid/model.gguf",
            "bytes": len(payload),
            "sha256": hashlib.sha256(payload).hexdigest(),
        }
        with tempfile.TemporaryDirectory() as temp:
            destination = Path(temp) / "model.gguf"
            destination.write_bytes(b"locally supplied model")
            with (
                patch.object(local_ai, "MANIFEST", {"model": spec}),
                patch.object(local_ai, "INSTALL", {}),
                patch.object(
                    local_ai.network_io,
                    "open_https",
                    return_value=io.BytesIO(b"x" * len(payload)),
                ),
                self.assertRaisesRegex(ValueError, "checksum"),
            ):
                local_ai._install_payload("model", destination)
            self.assertEqual(destination.read_bytes(), b"locally supplied model")

    def test_concurrent_requests_do_not_create_two_install_workers(self):
        with (
            patch.object(local_ai, "INSTALL", {"state": "idle"}),
            patch.object(local_ai.threading, "Thread") as worker,
            patch.object(
                local_ai, "status", side_effect=lambda: dict(local_ai.INSTALL)
            ),
        ):
            self.assertEqual(local_ai.install()["state"], "running")
            self.assertEqual(local_ai.install()["state"], "running")
        worker.assert_called_once()
        worker.return_value.start.assert_called_once()

    def setUp(self):
        self.context = {
            "person": "P001_Test",
            "files": [],
            "ancestry_results": [],
            "jobs": [],
            "limits": [],
        }
        self.a = patch.object(
            local_ai.suite_api, "checked_person", side_effect=lambda x: x
        )
        self.b = patch.object(local_ai, "evidence", return_value=self.context)
        self.a.start()
        self.b.start()

    def tearDown(self):
        self.a.stop()
        self.b.stop()

    def test_model_receives_summaries_without_profile_or_report_text(self):
        import io, json

        self.context.update(
            profile={"name": "PRIVATE_NAME", "story_evidence": "PRIVATE_STORY"},
            document_evidence={
                "passages": [{"quote": "PRIVATE_REPORT"}],
                "manual_facts": [{"value": "PRIVATE_FACT"}],
            },
            files=[
                {
                    "provider": "23andMe",
                    "original_name": "PRIVATE_FILENAME",
                    "build": "GRCh38",
                }
            ],
            jobs=[{"status": "Complete", "title": "PRIVATE_JOB"}],
        )
        response = io.BytesIO(
            json.dumps(
                {
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {"answer": "Use a suitable workflow", "actions": []}
                                )
                            }
                        }
                    ]
                }
            ).encode()
        )
        with (
            patch.object(local_ai, "KEY", "synthetic-test-token"),
            patch.object(local_ai, "ready", return_value=True),
            patch.object(
                local_ai, "start", return_value=(9000, "synthetic-test-token")
            ),
            patch.object(
                local_ai.network_io, "open_loopback", return_value=response
            ) as send,
        ):
            result = local_ai.chat(
                {
                    "person": "P001_Test",
                    "message": "What should I do next?",
                    "language": "en",
                }
            )
        payload = json.loads(send.call_args.args[0].data)
        prompt = payload["messages"][1]["content"]
        for value in (
            "PRIVATE_NAME",
            "PRIVATE_STORY",
            "PRIVATE_REPORT",
            "PRIVATE_FACT",
            "PRIVATE_FILENAME",
            "PRIVATE_JOB",
            "P001_Test",
        ):
            self.assertNotIn(value, prompt)
        self.assertIn("GRCh38", prompt)
        self.assertIn("file_count", prompt)
        self.assertIs(result["evidence"], self.context)
        self.assertEqual(result["mode"], "local-model")

    def test_queued_request_cannot_restart_the_model_after_stop(self):
        old_request = local_ai.start_signal()
        with patch.object(local_ai, "SERVER", None):
            local_ai.stop()
            self.assertTrue(old_request.is_set())
            self.assertFalse(local_ai.start_signal().is_set())
            with patch.object(local_ai, "ready", return_value=True) as check:
                with self.assertRaises(InterruptedError):
                    local_ai.start(cancel=old_request)
                check.assert_not_called()

    def test_missing_ancestry_never_calls_model(self):
        with patch.object(
            local_ai, "start", side_effect=AssertionError("Must not infer")
        ):
            r = local_ai.chat(
                {
                    "person": "P001_Test",
                    "message": "Which countries do I come from?",
                    "language": "de",
                }
            )
        self.assertEqual(r["mode"], "verified-suite-answer")
        self.assertIn("no registered", r["answer"])

    def test_relationship_guidance_uses_relevant_tools(self):
        r = local_ai.chat(
            {
                "person": "P001_Test",
                "message": "Which tools check relatedness?",
                "language": "en",
            }
        )
        self.assertEqual([a["task"] for a in r["actions"]], ["kinship", "peddy", "ibd"])
        self.assertNotIn("missing", r["answer"])

    def test_typed_direct_navigation(self):
        r = local_ai.chat(
            {"person": "P001_Test", "message": "Open import", "language": "de"}
        )
        self.assertTrue(r["auto_action"])
        self.assertEqual(r["actions"][0]["route"], "import")

    def test_unknown_actions_cannot_become_shell_or_file_access(self):
        r = local_ai.safe_actions(
            [
                {"type": "shell", "command": "anything"},
                {"type": "navigate", "route": "https://external"},
                {"type": "task", "task": "kinship"},
                {"type": "task", "task": []},
                {"type": "command", "command": "app.versions", "arguments": {}},
                {"type": "navigate", "route": {}},
                {"type": "task", "task": "unknown"},
            ]
        )
        self.assertEqual(r, [{"type": "task", "task": "kinship"}])

    def test_results_remain_separate_by_source(self):
        self.context["ancestry_results"] = [
            {
                "provider": "Synthetic A",
                "model": "Test",
                "version": "1",
                "regions": [{"name": "Example region", "percent": 25}],
            }
        ]
        r = local_ai.chat(
            {
                "person": "P001_Test",
                "message": "Show my ancestry results",
                "language": "en",
            }
        )
        # Direct show commands navigate; a factual question returns source-backed text.
        r = local_ai.chat(
            {
                "person": "P001_Test",
                "message": "What ancestry results exist?",
                "language": "en",
            }
        )
        self.assertIn("Synthetic A", r["answer"])
        self.assertIn("25%", r["answer"])


if __name__ == "__main__":
    unittest.main()
