"""Fault injection for small portable state writes, not a filesystem certification.

Copyright 2026 Oktay Du / OD. PolyForm Noncommercial 1.0.0.
"""

from pathlib import Path
import concurrent.futures
import json
import tempfile
import unittest
from unittest.mock import patch

import durable_store


class DurableStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "state.json"
        durable_store.write(self.path, {"version": 1})

    def tearDown(self):
        self.tmp.cleanup()

    def test_failed_flush_or_replace_preserves_live_state(self):
        for target in ("fsync", "replace"):
            with patch.object(
                durable_store.os, target, side_effect=OSError("simulated disconnect")
            ):
                with self.assertRaises(OSError):
                    durable_store.write(self.path, {"version": 2})
            self.assertEqual(json.loads(self.path.read_text())["version"], 1)
            self.assertEqual(list(self.path.parent.glob("*.partial")), [])

    def test_transient_windows_reader_lock_is_retried(self):
        replace = durable_store.os.replace
        attempts = []

        def busy_then_replace(source, destination):
            attempts.append(destination)
            if len(attempts) < 3:
                raise PermissionError("Synthetic sharing violation")
            return replace(source, destination)

        with (
            patch.object(durable_store.os, "replace", side_effect=busy_then_replace),
            patch.object(durable_store.time, "sleep"),
        ):
            durable_store.write(self.path, {"version": 2})
        self.assertEqual(len(attempts), 3)
        self.assertEqual(json.loads(self.path.read_text())["version"], 2)
        self.assertEqual(list(self.path.parent.glob("*.partial")), [])

    def test_completed_directory_publish_retries_a_transient_sharing_error(self):
        source = self.path.parent / "export.partial"
        target = self.path.parent / "export"
        source.mkdir()
        (source / "manifest.json").write_text("synthetic backup")
        real_rename = durable_store.os.rename
        failures = iter((True, False))

        def temporarily_busy(origin, destination):
            if next(failures):
                raise PermissionError("Synthetic Windows share violation")
            return real_rename(origin, destination)

        with (
            patch.object(
                durable_store.os, "rename", side_effect=temporarily_busy
            ) as moved,
            patch.object(durable_store.time, "sleep"),
        ):
            durable_store.rename(source, target)
        self.assertEqual(moved.call_count, 2)
        self.assertFalse(source.exists())
        self.assertEqual((target / "manifest.json").read_text(), "synthetic backup")

    def test_persistent_permission_denial_preserves_old_state_and_cleans_temp(self):
        with (
            patch.object(
                durable_store.os,
                "replace",
                side_effect=PermissionError("Synthetic ACL denial"),
            ) as replace,
            patch.object(durable_store.time, "sleep"),
        ):
            with self.assertRaises(PermissionError):
                durable_store.write(self.path, {"version": 2})
        self.assertEqual(replace.call_count, 7)
        self.assertEqual(json.loads(self.path.read_text())["version"], 1)
        self.assertEqual(list(self.path.parent.glob("*.partial")), [])

    def test_one_validated_backup_retained_and_identical_save_does_not_replace_it(self):
        durable_store.write(self.path, {"version": 2}, backup=True)
        backup = self.path.with_name("state.json.bak")
        self.assertEqual(json.loads(backup.read_text())["version"], 1)
        durable_store.write(self.path, {"version": 2}, backup=True)
        self.assertEqual(json.loads(backup.read_text())["version"], 1)
        durable_store.write(self.path, {"version": 3}, backup=True)
        self.assertEqual(json.loads(backup.read_text())["version"], 2)
        self.assertEqual(len(list(self.path.parent.glob("*.bak"))), 1)

    def test_nonfinite_data_and_corrupt_previous_state_are_not_silently_replaced(self):
        with self.assertRaises(ValueError):
            durable_store.write(self.path, {"value": float("nan")})
        self.path.write_text("truncated", encoding="utf-8")
        with self.assertRaises(ValueError):
            durable_store.write(self.path, {}, backup=True)
        self.assertEqual(self.path.read_text(), "truncated")

    def test_slow_write_does_not_block_an_unrelated_status_file(self):
        import threading

        other = next(
            self.path.with_name(f"job-{number}.json")
            for number in range(1000)
            if durable_store.lock_for(self.path.with_name(f"job-{number}.json"))
            is not durable_store.lock_for(self.path)
        )
        entered, release = threading.Event(), threading.Event()
        verify = durable_store._verify

        def block_one(path, payload):
            if path.name.startswith(self.path.name + "."):
                entered.set()
                if not release.wait(6):
                    raise TimeoutError("Test did not release the fixture")
            verify(path, payload)

        with (
            patch.object(durable_store, "_verify", side_effect=block_one),
            concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool,
        ):
            slow = pool.submit(durable_store.write, self.path, {"version": 2})
            try:
                self.assertTrue(entered.wait(3))
                fast = pool.submit(durable_store.write, other, {"status": "Complete"})
                fast.result(timeout=3)
                self.assertEqual(json.loads(other.read_text())["status"], "Complete")
            finally:
                release.set()
            slow.result(timeout=3)

    def test_identical_save_does_not_rewrite_the_file(self):
        with patch.object(
            durable_store.os, "replace", side_effect=AssertionError("rewritten")
        ):
            durable_store.write(self.path, {"version": 1}, backup=True)
        self.assertFalse(self.path.with_suffix(".json.bak").exists())

    @unittest.skipIf(durable_store.os.name == "nt", "directory fsync is POSIX")
    def test_mounted_filesystem_can_refuse_directory_fsync_after_valid_write(self):
        import errno
        import stat

        fsync = durable_store.os.fsync

        def sync(descriptor):
            if stat.S_ISDIR(durable_store.os.fstat(descriptor).st_mode):
                raise OSError(errno.EINVAL, "Directory fsync unsupported")
            return fsync(descriptor)

        with patch.object(durable_store.os, "fsync", side_effect=sync):
            durable_store.write(self.path, {"version": 2})
        self.assertEqual(json.loads(self.path.read_text())["version"], 2)

    def test_concurrent_threads_produce_complete_json(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            list(
                pool.map(
                    lambda x: durable_store.write(self.path, {"version": x}), range(25)
                )
            )
        self.assertIn(json.loads(self.path.read_text())["version"], range(25))
        self.assertEqual(list(self.path.parent.glob("*.partial")), [])


if __name__ == "__main__":
    unittest.main()
