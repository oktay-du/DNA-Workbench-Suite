"""Read historical in-suite paths at the current location, without rewriting evidence files."""

import copy, threading, sys
from collections import OrderedDict
import json as _json
from portable_paths import rebase

try:
    import msgspec as _msgspec
except (ImportError, OSError):
    _msgspec = None
_FAST_DECODER = (
    _msgspec.json.decode
    if _msgspec is not None and _msgspec.__version__ == "0.23.0"
    else None
)

JSONDecodeError = _json.JSONDecodeError
JSONEncoder = _json.JSONEncoder
JSONDecoder = _json.JSONDecoder
dump = _json.dump
dumps = _json.dumps
_CACHE = OrderedDict()
_LOCK = threading.Lock()
_CACHE_LIMIT = 2000
_CACHE_CHARS = 200_000
_CACHE_BYTES_LIMIT = 16 * 1024**2
_CACHE_BYTES = 0
_CACHE_EPOCH = 0


def clear_cache():
    """Drop parsed copies after the install location changes."""
    global _CACHE_BYTES, _CACHE_EPOCH
    with _LOCK:
        _CACHE.clear()
        _CACHE_BYTES = 0
        _CACHE_EPOCH += 1


def _decode(value, *args, **kwargs):
    if (
        _FAST_DECODER is not None
        and not args
        and not kwargs
        and isinstance(value, (str, bytes, bytearray))
    ):
        try:
            return _FAST_DECODER(value)
        except (ValueError, TypeError, RecursionError):
            # Preserve stdlib handling of nonfinite numbers, UTF-16/32 input,
            # errors and extension hooks. Encoding and source hashes stay put.
            pass
    return _json.loads(value, *args, **kwargs)


def _cache_cost(raw, parsed):
    pending, seen, size = [raw, parsed], set(), 128
    while pending:
        value = pending.pop()
        if id(value) in seen:
            continue
        seen.add(id(value))
        size += sys.getsizeof(value)
        if size > _CACHE_BYTES_LIMIT:
            return size
        if isinstance(value, dict):
            pending.extend(value.keys())
            pending.extend(value.values())
        elif isinstance(value, (list, tuple)):
            pending.extend(value)
    return size


def cache_info():
    with _LOCK:
        return {
            "entries": len(_CACHE),
            "estimated_bytes": _CACHE_BYTES,
            "budget_bytes": _CACHE_BYTES_LIMIT,
        }


def _upgrade(value):
    if isinstance(value, dict):
        layout = __import__("layout_migration").layout()
        choices = layout.get("choice_values", {})
        return {
            k: (
                layout.get("status_values", {}) if k == "status" else choices.get(k, {})
            ).get(v, v)
            if isinstance(v, str)
            else _upgrade(v)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_upgrade(v) for v in value]
    return value


def loads(value, *args, **kwargs):
    global _CACHE_BYTES
    cacheable = (
        not args
        and not kwargs
        and isinstance(value, str)
        and len(value) <= _CACHE_CHARS
    )
    if cacheable:
        with _LOCK:
            cached = _CACHE.get(value)
            epoch = _CACHE_EPOCH
            if cached is not None:
                _CACHE.move_to_end(value)
        if cached is not None:
            return copy.deepcopy(cached[0])
    parsed = rebase(_upgrade(_decode(value, *args, **kwargs)))
    if not cacheable:
        return parsed
    cost = _cache_cost(value, parsed)
    if cost > _CACHE_BYTES_LIMIT:
        return parsed
    with _LOCK:
        if epoch != _CACHE_EPOCH:
            return parsed
        previous = _CACHE.pop(value, None)
        if previous is not None:
            _CACHE_BYTES -= previous[1]
        while _CACHE and (
            len(_CACHE) >= _CACHE_LIMIT or _CACHE_BYTES + cost > _CACHE_BYTES_LIMIT
        ):
            _, (_, removed) = _CACHE.popitem(last=False)
            _CACHE_BYTES -= removed
        _CACHE[value] = (parsed, cost)
        _CACHE_BYTES += cost
    return copy.deepcopy(parsed)


def load(stream, *args, **kwargs):
    return rebase(_upgrade(_decode(stream.read(), *args, **kwargs)))


def __getattr__(name):
    return getattr(_json, name)
