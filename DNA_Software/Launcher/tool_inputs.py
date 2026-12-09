"""One technical input gate shared by GUI, CLI and MCP; never a DNA identity check."""

from pathlib import Path
import security_paths, suite_api, workflow_sources, source_store, tool_contracts

CONFIG_FILES = {
    "reference",
    "chain",
    "map",
    "panel",
    "labels",
    "populations",
    "score",
    "ped",
    "baseline",
    "analysis",
    "folder",
    "reference_panel",
    "refpanel",
    "sample_map",
    "samplemap",
    "base",
}


def source_fields(task):
    roles = workflow_sources.ROLES.get(task["id"], {})
    return (
        list(roles)
        if roles
        else [
            f["key"]
            for f in task["fields"]
            if f["kind"] == "file" and f["key"] not in CONFIG_FILES
        ]
    )


def prepare(r):
    person = suite_api.checked_person(r["person"])
    task = next((t for t in suite_api.CAT()["tasks"] if t["id"] == r["task"]), None)
    if not task:
        raise ValueError("Unknown tool")
    inputs = r.get("inputs", {})
    if not isinstance(inputs, dict):
        raise ValueError("Expected tool inputs by field name")
    values = dict(inputs)
    known = {f["key"] for f in task["fields"]}
    accepted_keys = known | ({"checked_folder"} if task["id"] == "import" else set())
    if set(values) - accepted_keys:
        raise ValueError("Unknown input field")
    sources = source_fields(task)
    phase = r.get("phase", "ready")
    errors = []
    missing = []
    files = []
    rows = source_store.listing(person)
    registered = {Path(x["path"]).resolve(): x for x in rows}
    profile_base = (source_store.ROOT / "Profiles").resolve()
    if task["id"] == "import" and "checked_folder" in values:
        try:
            checks = security_paths.local_path(values["checked_folder"])
            if checks != security_paths.job(suite_api.ROOT, person, checks.name):
                raise ValueError("Select an inspection from this profile.")
            if not security_paths.contained(checks, "inspection.json").is_file():
                raise ValueError("Select a completed file inspection.")
            values["checked_folder"] = str(checks)
        except (ValueError, OSError) as error:
            errors.append({"field": "checked_folder", "message": str(error)})
    if task["id"] == "best_dataset":
        builds = {
            x["build"]
            for x in rows
            if x["kind"] in ("VCF", "Chip / table", "Raw data / text")
            and x.get("origin") != "own_generated"
        }
        if builds:
            selected = values.get("build", "Automatic")
            if selected == "Automatic":
                selected = (
                    "GRCh38"
                    if "GRCh38" in builds
                    else "GRCh37"
                    if "GRCh37" in builds
                    else "Automatic"
                )
                values["build"] = selected
            if selected == "Automatic":
                missing.append({"field": "build", "label": "Confirmed target build"})
            if not values.get("reference"):
                missing.append(
                    {"field": "reference", "label": "Matching indexed reference FASTA"}
                )
        else:
            import best_assets

            if not best_assets.snapshot(person)["assets"]:
                errors.append(
                    {
                        "field": "profile",
                        "message": "Run BAM/FASTQ QC first; no checked sequence assets are available.",
                    }
                )
    contracts = [
        tool_contracts.contract(task, f) for f in task["fields"] if f["kind"] == "file"
    ]
    remedies = []
    for f in task["fields"]:
        k = f["key"]
        v = values.get(k, "")
        if phase == "sources" and k not in sources:
            continue
        if f.get("required") and (
            not v or (isinstance(v, str) and (not v.strip() or v == "Please select"))
        ):
            missing.append({"field": k, "label": f["label"]})
            continue
        if not v:
            continue
        if f.get("multi"):
            if isinstance(v, str):
                v = values[k] = [v]
        elif not isinstance(v, str):
            errors.append({"field": k, "message": "Expected a single value"})
            continue
        if f["kind"] == "choice" and v not in f["choices"]:
            errors.append({"field": k, "message": "Invalid choice"})
            continue
        if f["kind"] in ("file", "folder"):
            paths = v if isinstance(v, list) else [v]
            for path in paths:
                try:
                    p = security_paths.local_path(path)
                except (ValueError, OSError) as error:
                    errors.append({"field": k, "message": str(error)})
                    continue
                if not (p.is_file() if f["kind"] == "file" else p.is_dir()):
                    errors.append(
                        {"field": k, "message": "File/folder is not available"}
                    )
                    continue
                if p.is_relative_to(profile_base):
                    parts = p.relative_to(profile_base).parts
                    if not parts or parts[0] != person:
                        errors.append(
                            {
                                "field": k,
                                "message": "File or folder belongs to another profile.",
                            }
                        )
                        continue
                if f["kind"] == "folder":
                    continue
                meta = workflow_sources.metadata(str(p))
                if task["id"] == "variant_evidence_audit" and phase == "ready":
                    samples = meta.get("sample_names", [])
                    selected_sample = values.get("sample", "").strip()
                    if len(samples) > 1 and not selected_sample:
                        missing.append(
                            {
                                "field": "sample",
                                "label": "VCF sample: " + ", ".join(samples)[:1000],
                            }
                        )
                    elif selected_sample and samples and selected_sample not in samples:
                        errors.append(
                            {
                                "field": "sample",
                                "message": "Select a sample present in the VCF: "
                                + ", ".join(samples)[:1000],
                            }
                        )
                role = workflow_sources.ROLES.get(task["id"], {}).get(k)
                reg = registered.get(p, {})
                row = dict(
                    reg, **meta, available=True, qc_color=reg.get("qc_color", "orange")
                )
                row["build"] = (
                    meta.get("build")
                    or reg.get("build")
                    or values.get({"a": "build_a", "b": "build_b"}.get(k, "build"), "")
                )
                gate = tool_contracts.evaluate(task, f, p, row)
                if not gate["accepted"]:
                    errors.extend(
                        {"field": k, "message": message} for message in gate["issues"]
                    )
                    remedies.extend(
                        {"field": k, "action": action} for action in gate["remedies"]
                    )
                    continue
                compatibility_task = (
                    ""
                    if phase == "sources"
                    and task["id"] in ("pharmcat", "liftover_snps")
                    and row["build"] not in ("GRCh37", "GRCh38")
                    else task["id"]
                )
                if (
                    role
                    and not (role in ("r1", "r2") and row["kind"] == "FASTQ")
                    and not workflow_sources.compatible(
                        row, role, compatibility_task, spec=task
                    )
                ):
                    errors.append(
                        {
                            "field": k,
                            "message": "This file type, build or sample layout is not suitable for this tool.",
                        }
                    )
                    continue
                buildkey = {"a": "build_a", "b": "build_b"}.get(k, "build")
                detected = (
                    meta.get("build") or reg.get("build")
                    if reg.get("build") in ("GRCh37", "GRCh38")
                    else meta.get("build")
                )
                if detected and buildkey in known:
                    selected = values.get(buildkey)
                    if selected in ("GRCh37", "GRCh38") and selected != detected:
                        errors.append(
                            {
                                "field": buildkey,
                                "message": "Reference build contradicts file contents.",
                            }
                        )
                    else:
                        values[buildkey] = detected
                if (
                    row["kind"] == "CRAM"
                    and phase == "ready"
                    and not values.get("reference")
                ):
                    missing.append(
                        {
                            "field": "reference",
                            "label": "Exact original CRAM reference FASTA",
                        }
                    )
                files.append(
                    {
                        "field": k,
                        "name": p.name,
                        "kind": meta["kind"],
                        "build": detected or "unknown",
                        "compression": meta["compression"],
                        "format_version": meta.get("format_version"),
                        "warnings": gate["warnings"],
                    }
                )
    return {
        "person": person,
        "task": task["id"],
        "source_fields": sources,
        "inputs": values,
        "accepted": not errors and not missing,
        "missing": missing,
        "errors": errors,
        "files": files,
        "contracts": contracts,
        "remedies": remedies,
        "notice": "Technical compatibility only; not biological identity, clinical verification or a complete genome.",
    }
