"""Read/alignment assets supported by completed, source-matched local QC jobs."""

from pathlib import Path
import re
import portable_json as json
import result_cache
import security_paths
import source_store


def snapshot(person, *, root=None):
    workspace = source_store.ROOT if root is None else Path(root)
    rows = source_store.listing(person, root=workspace)
    indexed = {
        str(Path(r["path"]).resolve()): r
        for r in rows
        if r["available"] and r.get("qc_color") not in ("red", "black")
    }
    assets = []
    base = workspace / "Projects/Launcher" / person
    for sf in base.glob("*/status.json"):
        try:
            status = json.loads(sf.read_text(encoding="utf-8"))
            task = status.get("task")
            if status.get("status") != "Complete" or task not in (
                "bam_qc",
                "fastq_report",
                "fastq_qc",
            ):
                continue
            seal = json.loads(
                (sf.parent / "result-seal.json").read_text(encoding="utf-8")
            )
            if not result_cache.sealed_outputs_unchanged(sf.parent, seal):
                continue
            req = json.loads((sf.parent / "inputs.json").read_text(encoding="utf-8"))
            ins = req.get("inputs", {})
            manifest = req.get("input_manifest", {}).get("sources", [])
            out = sf.parent / "Results"
            score = 0.0
            metrics = {}
            sidecars = []
            if task == "bam_qc":
                suffix = str(ins.get("bam", "")).lower()
                cram = suffix.endswith(".cram")
                index = out / ("reads.cram.crai" if cram else "reads.bam.bai")
                if not index.is_file():
                    continue
                sidecars.append(str(index))
                reference = ins.get("reference")
                if cram and not reference:
                    continue
                if reference:
                    path = Path(reference).resolve()
                    recorded = next(
                        (
                            row
                            for row in manifest
                            if row.get("field") == "reference"
                            and row.get("path") == str(path)
                        ),
                        None,
                    )
                    if not recorded or not path.is_file():
                        continue
                    current = path.stat()
                    if (recorded.get("bytes"), recorded.get("mtime_ns")) != (
                        current.st_size,
                        current.st_mtime_ns,
                    ):
                        continue
                values = {}
                with (out / "samtools_stats.txt").open(encoding="utf-8") as stream:
                    for line in stream:
                        match = re.match(
                            r"^SN\s+(raw total sequences|reads mapped):\s+(\d+)", line
                        )
                        if match:
                            values[match[1]] = int(match[2])
                            if len(values) == 2:
                                break
                count = values.get("raw total sequences", 0)
                mapped = values.get("reads mapped")
                if not count or mapped is None or mapped > count:
                    continue
                score = mapped / count
                metrics = {"mapped_fraction": score, "total_reads": count}
                keys = ["bam"]
            else:
                report = next(
                    (
                        p
                        for p in (out / "fastq_quality.json", out / "fastp.json")
                        if p.is_file()
                    ),
                    None,
                )
                if not report:
                    continue
                data = json.loads(report.read_text())
                metrics = data["summary"]["before_filtering"]
                count = metrics.get("total_reads")
                if type(count) is not int or count <= 0:
                    continue
                score = float(metrics.get("q30_rate", 0))
                keys = ["r1", "r2"]
            for key in keys:
                if not ins.get(key):
                    continue
                path = Path(ins[key]).resolve()
                row = indexed.get(str(path))
                source = next((x for x in manifest if x.get("path") == str(path)), None)
                if not row or not source or source.get("sha256") != row["sha256"]:
                    continue
                st = path.stat()
                if (source.get("bytes"), source.get("mtime_ns")) != (
                    st.st_size,
                    st.st_mtime_ns,
                ):
                    continue
                assets.append(
                    {
                        "source_id": row["id"],
                        "path": str(path),
                        "sha256": row["sha256"],
                        "bytes": st.st_size,
                        "mtime_ns": st.st_mtime_ns,
                        "provider": row["provider"],
                        "build": row["build"],
                        "kind": row["kind"],
                        "role": key,
                        "qc_job": sf.parent.name,
                        "qc_task": task,
                        "metrics": metrics,
                        "rank_score": score,
                        "sidecars": sidecars,
                        "reference": ins.get("reference", ""),
                        "status": "source-matched QC completed; not clinical or biological identity verification",
                    }
                )
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    # Keep different builds/formats separate; paired reads selected from one QC run.
    alignment = {}
    pairs = {}
    for a in assets:
        if a["role"] == "bam":
            key = (a["kind"], a["build"])
            if key not in alignment or a["rank_score"] > alignment[key]["rank_score"]:
                alignment[key] = a
        else:
            pairs.setdefault(a["qc_job"], []).append(a)
    best_pair = max(
        pairs.values(), key=lambda p: (len(p), p[0]["rank_score"]), default=[]
    )
    return {
        "assets": list(alignment.values()) + best_pair,
        "candidates": assets,
        "notice": "Alignment mapping fraction and read Q30 are separate technical metrics, not a universal genome quality score. References and sidecars retain their original QC-job provenance.",
    }


def link_into(assets, destination):
    import os

    destination = security_paths.local_path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    result = []
    for i, a in enumerate(assets, 1):
        source = Path(a["path"])
        name = f"{i:03d}-" + source.name
        target = destination / name
        try:
            os.link(source, target)
            mode = "hardlink"
        except OSError:
            mode = "reference"
            target = target.with_name(target.name + ".dna-source.json")
            with target.open("x", encoding="utf-8") as receipt:
                json.dump(a, receipt, indent=2)
        item = dict(a, bundle_path=str(target), storage=mode)
        linked = []
        for sidecar in a["sidecars"]:
            original = Path(sidecar)
            suffix = ".bai" if original.name.endswith(".bai") else ".crai"
            dest = destination / (name + suffix)
            try:
                os.link(original, dest)
                linked.append(
                    {"source": str(original), "path": str(dest), "storage": "hardlink"}
                )
            except OSError:
                linked.append({"source": str(original), "storage": "reference"})
        item["bundle_sidecars"] = linked
        result.append(item)
    return result
