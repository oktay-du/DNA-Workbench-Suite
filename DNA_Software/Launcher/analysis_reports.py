"""Source-labelled research PDFs for completed local tests; no invented diagnosis."""

from pathlib import Path
import json, hashlib, html, tempfile
import durable_store, report_metadata, result_cache, security_paths


def text_preview(path, limit):
    with path.open("r", encoding="utf-8", errors="replace") as stream:
        return stream.read(limit)


def publish(folder, person, task, title=None, *, status=None):
    import source_store, profile_identity, profile_documents
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib import colors

    base = security_paths.profile_jobs(source_store.ROOT, person)
    folder = security_paths.contained(
        base, Path(folder).absolute().relative_to(base).as_posix()
    )
    out = security_paths.contained(folder, "Results")
    if status is None:
        status = json.loads(
            security_paths.contained(folder, "status.json").read_text(
                encoding="utf-8-sig"
            )
        )
    if status.get("status") != "Complete":
        raise ValueError("Only completed local tests can be published")
    request = json.loads(
        security_paths.contained(folder, "inputs.json").read_text(encoding="utf-8-sig")
    )
    out.mkdir(exist_ok=True)
    pdf = security_paths.contained(out, "local-analysis-report.pdf")
    metadata = security_paths.contained(out, "local-analysis-report.json")
    already_published = pdf.is_file()
    if already_published and metadata.is_file():
        profile_documents.index_file(
            person,
            pdf,
            provider="DNA Workbench / " + task,
            report_date=str(status.get("finished", ""))[:10],
            kind="analysis_output",
            copy=False,
            log=lambda x: None,
        )
        return {"pdf": str(pdf), "existing": True}
    styles = getSampleStyleSheet()
    styles["BodyText"].fontSize = 9
    styles["BodyText"].leading = 13

    def para(text, style="BodyText"):
        return Paragraph(html.escape(str(text)).replace("\n", "<br/>"), styles[style])

    story = [
        para(title or status.get("title", task), "Title"),
        para("LOCAL ANALYSIS · RESEARCH OUTPUT", "Heading2"),
        para(
            "Not a clinical diagnosis. This report records an executed local workflow and its outputs. It does not replace the original result artifacts."
        ),
        Spacer(1, 14),
    ]
    ident = profile_identity.ensure(person)
    details = {
        "Profiles": person,
        "Permanent profile UUID": ident["uuid"],
        "Tool/workflow": task,
        "Job": folder.name,
        "Completed": status.get("finished", ""),
        "Inputs and parameters": request.get("inputs", {}),
    }
    for key, value in details.items():
        story.extend(
            [
                para(key, "Heading3"),
                para(
                    json.dumps(value, ensure_ascii=True, indent=2)
                    if isinstance(value, dict)
                    else value
                ),
            ]
        )
    versions = security_paths.contained(folder, "versionen.json")
    if versions.is_file():
        story.extend(
            [
                para("Recorded installation versions", "Heading2"),
                para(text_preview(versions, 12000)),
            ]
        )
    else:
        story.append(
            para(
                "No per-job executable version snapshot was recorded. Consult the dependency menu and original job log."
            )
        )
    story.append(para("Original outputs", "Heading2"))
    artifacts = []
    budget = 24000
    files, complete_inventory = result_cache._tree(out)
    report_files = [
        path
        for path in files
        if not path.name.startswith(
            ("local-analysis-report.", "result-seal.", ".analysis-")
        )
    ]
    truncated = (
        not complete_inventory or len(report_files) > report_metadata.MAX_ARTIFACTS
    )
    for p in report_files[: report_metadata.MAX_ARTIFACTS]:
        stat = p.stat()
        item = {"name": p.relative_to(out).as_posix(), "bytes": stat.st_size}
        # Never rescan large genome files just to create an overview PDF.
        if stat.st_size <= 8 * 1024**2:
            with p.open("rb") as f:
                item["sha256"] = hashlib.file_digest(f, "sha256").hexdigest()
        artifacts.append(item)
        story.append(
            para(
                item["name"]
                + " · "
                + str(item["bytes"])
                + " bytes"
                + (
                    " · SHA-256 " + item["sha256"]
                    if "sha256" in item
                    else " · large artifact, no additional hash scan"
                )
            )
        )
        if (
            p.suffix.lower() in (".txt", ".json", ".csv", ".tsv", ".md")
            and stat.st_size <= 1024**2
            and budget > 0
        ):
            text = text_preview(p, min(6000, budget))
            budget -= len(text)
            story.append(para(text))
            story.append(Spacer(1, 9))
    if truncated:
        story.append(
            para(
                "This report shows a bounded inventory. Review the job Results folder for all artifacts."
            )
        )
    story.extend(
        [
            para("Interpretation and limitations", "Heading2"),
            para(
                "Imported provider statements, measured variants, imputed estimates and manually entered information remain separate evidence sources. A completed workflow does not prove a medical finding. Review the full output, missing data, reference build, coverage, method and conflicting assessments before interpretation."
            ),
        ]
    )

    def footer(canvas, doc):
        canvas.setFillColor(colors.HexColor("#64748b"))
        canvas.setFont("Helvetica", 8)
        canvas.drawString(40, 24, "DNA Workbench · OD · Local research report")
        canvas.drawRightString(555, 24, str(doc.page))

    if not already_published:
        with tempfile.NamedTemporaryFile(
            dir=out, prefix=".analysis-", suffix=".partial.pdf", delete=False
        ) as stream:
            temporary = Path(stream.name)
        try:
            SimpleDocTemplate(
                str(temporary),
                leftMargin=40,
                rightMargin=40,
                topMargin=40,
                bottomMargin=42,
            ).build(story, onFirstPage=footer, onLaterPages=footer)
            try:
                durable_store.publish_new(temporary, pdf)
            except FileExistsError:
                if not pdf.is_file():
                    raise
        finally:
            temporary.unlink(missing_ok=True)
    durable_store.write(
        metadata,
        {
            "schema": 1,
            "kind": "analysis_output",
            "person": person,
            "profile_uuid": ident["uuid"],
            "task": task,
            "job": folder.name,
            "completed": status.get("finished"),
            "artifacts": artifacts,
            "artifacts_truncated": truncated,
            "review": "unreviewed_local_analysis",
        },
    )
    profile_documents.index_file(
        person,
        pdf,
        provider="DNA Workbench / " + task,
        report_date=str(status.get("finished", ""))[:10],
        kind="analysis_output",
        copy=False,
        log=lambda x: None,
    )
    return {"pdf": str(pdf), "existing": already_published}


def publish_all(person, log=print):
    import source_store, result_cache

    rows = []
    base = source_store.ROOT / "Projects/Launcher" / person
    for p in sorted(base.glob("*/status.json")):
        status = json.loads(p.read_text(encoding="utf-8"))
        if status.get("status") != "Complete" or status.get("task", "").startswith(
            "profile_publish"
        ):
            continue
        if status.get("kind") == "launch" or status.get("task") in result_cache.ACTIONS:
            continue
        log("Publish local report: " + p.parent.name)
        rows.append(publish(p.parent, person, status["task"]))
        result_cache.seal(p.parent)
    return {"reports": rows}
