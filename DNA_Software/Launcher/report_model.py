"""Optional local-model adapter for report-grounded streaming answers.

When llama-server is not installed, the stream falls back to the deterministic
local-test adapter and emits an explicit missing_model event. Model output is
always marked unconfirmed and may only cite the supplied profile sources.
"""

from __future__ import annotations

import json
import os
import re
import time

import report_meta_access
import report_metadata

_TOKEN = re.compile(r"\S+|\s+")


def model_status():
    try:
        import local_ai
    except Exception as error:  # pragma: no cover - import guard
        return {"ready": False, "detail": str(error), "adapter": "unavailable"}
    try:
        status = local_ai.status()
    except Exception as error:
        return {"ready": False, "detail": str(error), "adapter": "unavailable"}
    ready = bool(local_ai.ready())
    return {
        "ready": ready,
        "detail": status.get("detail") or status.get("state") or "",
        "model": (status.get("model") or {}).get("name")
        if isinstance(status.get("model"), dict)
        else status.get("model"),
        "adapter": "local-llama" if ready else "missing-model",
    }


def _source_block(sources):
    if not sources:
        return "No completed local report metadata is available for this profile."
    lines = []
    for source in sources:
        lines.append(
            "- job={job} task={task} person={person}".format(
                job=source.get("job"),
                task=source.get("task"),
                person=source.get("person"),
            )
        )
    return "\n".join(lines)


def _chunk_text(text):
    pieces = _TOKEN.findall(text)
    if not pieces:
        yield text
        return
    for piece in pieces:
        yield piece


def _strip_think(content):
    text = str(content or "")
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    # Truncated thinking dumps often lack </think>; drop the incomplete span.
    if "<think>" in text:
        text = text.split("<think>", 1)[0]
    return text.replace("</think>", "").strip()


def _fallback_events(
    root,
    person,
    question,
    backend=None,
    store=None,
    cancel=None,
    reason="missing_model",
    detail=None,
):
    if reason == "missing_model":
        yield {
            "event": "missing_model",
            "person": person,
            "adapter": "local-test-adapter",
            "confirmed": False,
            "detail": detail
            or "Local model is not installed; using the deterministic test adapter.",
        }
    else:
        yield {
            "event": "adapter_fallback",
            "person": person,
            "adapter": "local-test-adapter",
            "reason": reason,
            "confirmed": False,
            "detail": detail
            or "Local model failed; using the deterministic test adapter.",
        }
    yield from report_meta_access.stream_events(
        root, person, question, backend=backend, store=store, cancel=cancel
    )


def _complete_with_model(question, sources, completer):
    system = (
        "You are a local DNA Workbench helper. Use only the provided report "
        "metadata sources. Do not invent results, diagnoses, ancestry, or files. "
        "Cite jobs by id. State that the answer is unconfirmed. Reply in plain text."
    )
    user = (
        "PROFILE SOURCES:\n"
        + _source_block(sources)
        + "\nQUESTION:\n"
        + question
        + "\nRemind the reader this is not a diagnosis."
    )
    return str(completer(system, user) or "").strip()


def default_completer(system, user):
    import local_ai

    local_ai.start()
    request = {
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": 0.1,
        "max_tokens": 400,
        "stream": False,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    import urllib.request
    import network_io

    raw = json.dumps(request).encode()
    req = urllib.request.Request(
        "http://127.0.0.1:" + str(local_ai.PORT) + "/v1/chat/completions",
        data=raw,
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + local_ai.KEY,
        },
    )
    with network_io.open_loopback(req, timeout=120) as response:
        result = json.load(response)
    content = result["choices"][0]["message"]["content"]
    return _strip_think(content)[:4000]


def stream_events(
    root,
    person,
    question,
    backend=None,
    store=None,
    cancel=None,
    completer=None,
    require_model=False,
):
    text = str(question or "").strip()
    if not text:
        raise report_metadata.ReportMetaError("empty_question", "Enter a question.")
    document = report_meta_access.cached_read(
        root, person, backend=backend, store=store
    )
    sources = [
        {
            "person": person,
            "job": report.get("job"),
            "task": report.get("task"),
            "completed": report.get("completed"),
        }
        for report in document.get("reports") or []
        if report.get("person", person) == person
    ]
    status = model_status()
    if not status["ready"] and completer is None:
        if require_model:
            yield {
                "event": "error",
                "person": person,
                "code": "MODEL_MISSING",
                "adapter": "missing-model",
                "confirmed": False,
                "detail": status.get("detail") or "Local model is not installed.",
            }
            return
        yield from _fallback_events(
            root, person, question, backend=backend, store=store, cancel=cancel
        )
        return

    yield {
        "event": "start",
        "person": person,
        "adapter": "local-llama" if completer is None else "injected-completer",
        "cache": document.get("cache"),
        "revision": document.get("revision"),
        "confirmed": False,
        "model": status.get("model"),
    }
    for source in sources:
        if cancel is not None and cancel.is_set():
            yield {"event": "cancelled", "person": person, "confirmed": False}
            return
        yield {"event": "source", "source": source, "confirmed": False}

    started = time.perf_counter()
    try:
        answer = _complete_with_model(text, sources, completer or default_completer)
    except Exception as error:
        yield {
            "event": "error",
            "person": person,
            "code": "MODEL_FAILED",
            "adapter": "local-llama",
            "confirmed": False,
            "detail": str(error),
        }
        if require_model:
            return
        yield from _fallback_events(
            root,
            person,
            question,
            backend=backend,
            store=store,
            cancel=cancel,
            reason="model_failed",
            detail=str(error),
        )
        return
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    if not answer:
        answer = (
            "Unconfirmed guess: the local model returned an empty answer for "
            + person
            + ". This is not a diagnosis."
        )
    if "not a diagnosis" not in answer.casefold():
        answer = answer.rstrip() + " This is not a diagnosis."
    pieces = []
    for piece in _chunk_text(answer):
        if cancel is not None and cancel.is_set():
            yield {"event": "cancelled", "person": person, "confirmed": False}
            return
        pieces.append(piece)
        yield {"event": "token", "text": piece, "confirmed": False}
    yield {
        "event": "done",
        "person": person,
        "answer": "".join(pieces),
        "sources": sources,
        "adapter": "local-llama" if completer is None else "injected-completer",
        "cache": document.get("cache"),
        "revision": document.get("revision"),
        "confirmed": False,
        "kind": "model_guess",
        "actions": [],
        "timing_ms": elapsed_ms,
        "model": status.get("model"),
    }


def stream(*args, **kwargs):
    return list(stream_events(*args, **kwargs))


def _peak_rss_mib():
    """Best-effort resident set size for the current process."""
    import platform
    import sys

    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class PROCESS_MEMORY_COUNTERS_EX(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
                ("PrivateUsage", ctypes.c_size_t),
            ]

        counters = PROCESS_MEMORY_COUNTERS_EX()
        counters.cb = ctypes.sizeof(counters)
        handle = ctypes.windll.kernel32.GetCurrentProcess()
        psapi = getattr(ctypes.windll, "psapi", None)
        if psapi is None:
            return None
        if not psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
            return None
        return round(counters.PeakWorkingSetSize / (1024.0 * 1024.0), 2)
    try:
        import resource
    except ImportError:  # pragma: no cover
        return None
    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # Linux reports KiB; macOS reports bytes.
    if platform.system() == "Darwin":
        return round(usage / (1024.0 * 1024.0), 2)
    return round(usage / 1024.0, 2)


def measure_stream(root, person, question, completer, sample_label="synthetic"):
    """Return timing and RSS samples for one synthetic stream on this host."""
    import platform

    before = _peak_rss_mib()
    started = time.perf_counter()
    events = stream(
        root,
        person,
        question,
        backend="python",
        completer=completer,
    )
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    after = _peak_rss_mib()
    peak = None
    if before is not None and after is not None:
        peak = max(before, after)
    elif after is not None:
        peak = after
    return {
        "sample": sample_label,
        "elapsed_ms": elapsed_ms,
        "peak_rss_mib": peak,
        "events": [event.get("event") for event in events],
        "host": {
            "system": platform.system(),
            "machine": platform.machine(),
            "python": platform.python_version(),
            "platform": platform.platform(),
            "cpus": os.cpu_count(),
        },
    }
