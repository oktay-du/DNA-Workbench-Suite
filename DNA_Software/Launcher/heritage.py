"""Public place context, kept separate from per-person genetic evidence."""

from pathlib import Path
import ctypes, heapq, os, re
import portable_json as json
import security_paths

APP = Path(__file__).parent


def catalog():
    data = json.loads((APP / "heritage-places.json").read_text(encoding="utf-8"))
    try:
        photos = json.loads((APP / "heritage-images.json").read_text(encoding="utf-8"))[
            "images"
        ]
    except (OSError, ValueError):
        photos = []
    for place in data["places"]:
        place["photos"] = [
            dict(p, url="/heritage-image/" + p["id"])
            for p in photos
            if p["place"] == place["id"]
            and (APP / "heritage-assets" / p["file"]).is_file()
        ]
    return data


def photo_path(identifier):
    if not re.fullmatch("[a-z0-9_-]{1,80}", identifier):
        raise ValueError("Invalid image identifier.")
    images = json.loads((APP / "heritage-images.json").read_text(encoding="utf-8"))[
        "images"
    ]
    image = next((p for p in images if p["id"] == identifier), None)
    if not image or not re.fullmatch("[a-z0-9_-]+[.]jpg", image["file"]):
        raise ValueError("Bild fehlt.")
    return APP / "heritage-assets" / image["file"]


def process_alive(pid):
    if type(pid) is not int or pid < 1:
        return False
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except (OSError, OverflowError):
            return False
    try:
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = ctypes.c_void_p
        kernel.GetExitCodeProcess.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_ulong),
        ]
        kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            return (
                bool(kernel.GetExitCodeProcess(handle, ctypes.byref(code)))
                and code.value == 259
            )
        finally:
            kernel.CloseHandle(handle)
    except (AttributeError, OSError):
        return False


def recent_jobs(root, person):
    try:
        jobs = security_paths.profile_jobs(root, person)
    except (OSError, ValueError):
        return ()

    def available():
        for candidate in jobs.glob("*/status.json"):
            try:
                job = security_paths.identifier(candidate.parent.name)
                path = security_paths.contained(jobs, f"{job}/status.json")
                yield path.stat().st_mtime_ns, path
            except (OSError, ValueError):
                continue

    return (path for _, path in heapq.nlargest(100, available()))


def statuses(people, results, root):
    answer = {}
    with_regions = {row["person"] for row in results if row["data"].get("regions")}
    with_traits = {row["person"] for row in results if row["data"].get("traits")}
    for person in people:
        pid = person["id"]
        ready = pid in with_regions
        traits = pid in with_traits
        state = "available" if ready else "pending"
        detail = (
            "Source, model and version remain visible."
            if ready
            else "This profile has not yet been evaluated for its origin, and no ongoing analysis of its origin has yet been established."
        )
        if not ready:
            for path in recent_jobs(root, pid):
                try:
                    job = json.loads(path.read_text(encoding="utf-8"))
                    if not isinstance(job, dict):
                        continue
                    name = job.get("task", "")
                    if name not in ("rfmix", "pca", "ancestry", "admixture"):
                        continue
                    job_status = str(job.get("status", "")).casefold()
                    if job_status in (
                        "running",
                        "in bearbeitung",
                    ) and process_alive(job.get("pid")):
                        state = "running"
                        detail = (
                            "A local analysis is underway: "
                            + str(job.get("title", name))
                            + ". We do not yet have a comprehensible result of origin."
                        )
                        break
                    if job_status in ("fehlgeschlagen", "fehler", "failed"):
                        state = "failed"
                        detail = "The last analysis of origin has failed: order and protocol check; no results invented."
                        break
                except (OSError, ValueError, RecursionError):
                    continue
        answer[pid] = {
            "ancestry": {
                "state": state,
                "label": "Result available" if ready else "Still in progress",
                "detail": detail,
            },
            "traits": {
                "state": "available" if traits else "pending",
                "label": "Existing feature result" if traits else "Still in progress",
                "detail": "Imported model estimation is available."
                if traits
                else "No evaluable model result is yet available for these characteristics.",
            },
        }
    return answer
