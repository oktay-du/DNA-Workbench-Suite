"""Lossless optional decoding, bounded caching and portable metadata contracts."""

import io
import json
import random
import unittest
from decimal import Decimal
from unittest.mock import patch

import portable_json


class JsonBackendTests(unittest.TestCase):
    def setUp(self):
        portable_json.clear_cache()
        self.addCleanup(portable_json.clear_cache)

    def test_native_and_fallback_preserve_metadata_and_large_numbers(self):
        rng = random.Random(20261204)
        values = [
            None,
            True,
            False,
            -0.0,
            "Türkçe العربية 日本語",
            2**100,
            {"unknown_future_field": [2**120, "unchanged"]},
        ]
        values += [rng.getrandbits(rng.randrange(1, 512)) for _ in range(500)]
        values += [rng.uniform(-1e100, 1e100) for _ in range(500)]
        for value in values:
            raw = json.dumps(value, ensure_ascii=False)
            self.assertEqual(repr(portable_json._decode(raw)), repr(json.loads(raw)))
            with patch.object(portable_json, "_FAST_DECODER", None):
                self.assertEqual(
                    repr(portable_json._decode(raw)), repr(json.loads(raw))
                )

    def test_fallback_keeps_stdlib_encodings_hooks_errors_and_nonfinite_values(self):
        for raw in ["NaN", "Infinity", "-Infinity", "1e400", '"\\ud800"']:
            self.assertEqual(repr(portable_json._decode(raw)), repr(json.loads(raw)))
        for encoding in ["utf-16", "utf-32"]:
            raw = '{"value": 123}'.encode(encoding)
            self.assertEqual(portable_json._decode(raw), json.loads(raw))
        with patch.object(portable_json, "_FAST_DECODER") as native:
            self.assertEqual(
                portable_json._decode("1.25", parse_float=Decimal), Decimal("1.25")
            )
            native.assert_not_called()
        for raw in ['{"x":', "[1,]", "invalid", "\ufeff{}"]:
            with self.subTest(raw=raw), self.assertRaises(json.JSONDecodeError):
                portable_json._decode(raw)
        for value in [memoryview(b"{}"), None, 1, {}]:
            with self.subTest(value=value), self.assertRaises(TypeError):
                portable_json._decode(value)
        self.assertEqual(
            portable_json.load(io.StringIO('{"status":"Abgeschlossen"}')),
            {"status": "Complete"},
        )

    def test_lru_retains_hot_entries_and_returns_independent_values(self):
        with patch.object(portable_json, "_CACHE_LIMIT", 2):
            first = portable_json.loads('{"a":[1]}')
            portable_json.loads('{"b":2}')
            first["a"].append(99)
            self.assertEqual(portable_json.loads('{"a":[1]}'), {"a": [1]})
            portable_json.loads('{"c":3}')
            self.assertNotIn('{"b":2}', portable_json._CACHE)
            self.assertIn('{"a":[1]}', portable_json._CACHE)
            self.assertEqual(portable_json.cache_info()["entries"], 2)

    def test_cache_budget_does_not_truncate_large_values(self):
        raw = json.dumps({"payload": "x" * 2000})
        with patch.object(portable_json, "_CACHE_BYTES_LIMIT", 512):
            self.assertEqual(portable_json.loads(raw), json.loads(raw))
            self.assertEqual(portable_json.cache_info()["entries"], 0)
        for index in range(30):
            portable_json.loads(json.dumps({"index": index, "payload": "x" * 100}))
        info = portable_json.cache_info()
        self.assertLessEqual(info["estimated_bytes"], info["budget_bytes"])
        portable_json.clear_cache()
        self.assertEqual(portable_json.cache_info()["estimated_bytes"], 0)

    def test_clear_during_decode_does_not_reinsert_stale_paths(self):
        def rebase(value):
            portable_json.clear_cache()
            return value

        with patch.object(portable_json, "rebase", side_effect=rebase):
            self.assertEqual(
                portable_json.loads('{"path":"synthetic"}'), {"path": "synthetic"}
            )
        self.assertEqual(portable_json.cache_info()["entries"], 0)

    def test_null_is_cached_and_writers_remain_byte_compatible(self):
        with patch.object(
            portable_json, "_decode", wraps=portable_json._decode
        ) as decode:
            self.assertIsNone(portable_json.loads("null"))
            self.assertIsNone(portable_json.loads("null"))
            self.assertEqual(decode.call_count, 1)
        value = {"number": 2**100, "unicode": "日本語", "nested": [True, None]}
        self.assertEqual(
            portable_json.dumps(value, sort_keys=True, ensure_ascii=False),
            json.dumps(value, sort_keys=True, ensure_ascii=False),
        )


if __name__ == "__main__":
    unittest.main()
