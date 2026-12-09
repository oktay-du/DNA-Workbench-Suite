"""Execute small native Windows x64 tool fixtures; never read profiles or references."""

import argparse
import gzip
import hashlib
import json
import os
import platform
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "DNA_Software/Launcher"))
import network_io

sys.path.insert(0, str(ROOT / "DNA_Software/Start"))
import runtime_patch


def fetch(item, folder):
    destination = folder / Path(item["relative_path"]).name
    expected_size = item.get("expected_bytes")
    expected_hash = item["expected_sha256"]
    if destination.is_file():
        if expected_size and destination.stat().st_size != expected_size:
            raise ValueError("Existing native-tool archive size mismatch")
        with destination.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected_hash:
                raise ValueError("Existing native-tool archive checksum mismatch")
        return destination
    digest = hashlib.sha256()
    size = 0
    with tempfile.TemporaryDirectory(prefix=".download-", dir=folder) as staging:
        part = Path(staging) / destination.name
        with (
            network_io.open_https(item["url"], timeout=120) as response,
            part.open("wb") as stream,
        ):
            while block := response.read(4 * 1024 * 1024):
                size += len(block)
                if expected_size and size > expected_size:
                    raise ValueError(
                        "Pinned native-tool archive is larger than expected"
                    )
                digest.update(block)
                stream.write(block)
        if (
            expected_size and size != expected_size
        ) or digest.hexdigest() != expected_hash:
            raise ValueError("Pinned native-tool archive size or checksum mismatch")
        part.replace(destination)
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", type=Path, required=True)
    args = parser.parse_args()
    if os.name != "nt" or platform.machine().lower() not in {"amd64", "x86_64"}:
        raise ValueError("This execution proof requires native Windows x64")
    args.store.mkdir(parents=True, exist_ok=True)
    items = {
        i["id"]: i
        for i in json.loads(
            (ROOT / "DNA_Software/Launcher/install-lock.json").read_bytes()
        )["items"]
    }
    runtime = args.store / "jre"
    runtime.mkdir(exist_ok=True)
    java_archive = fetch(items["java21-windows"], args.store)
    with zipfile.ZipFile(java_archive) as bundle:
        for entry in bundle.infolist():
            target = (runtime / entry.filename).resolve()
            if not target.is_relative_to(runtime.resolve()):
                raise ValueError("Unexpected JRE archive path")
        java_name = next(n for n in bundle.namelist() if n.endswith("/bin/java.exe"))
        bundle.extractall(runtime)
    java = runtime / java_name
    version = subprocess.run(
        [str(java), "-version"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
        timeout=30,
    ).stderr
    if items["java21-windows"]["version"].split("+")[0] not in version:
        raise ValueError("The patched pinned Java runtime did not start")
    fixture = args.store / "synthetic.vcf"
    lines = [
        "##fileformat=VCFv4.2",
        "##contig=<ID=1,length=1000000>",
        '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">',
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\t"
        + "\t".join("Synthetic" + str(n) for n in range(24)),
    ]
    for marker in range(100):
        lines.append(
            "1\t"
            + str(1000 + marker * 100)
            + "\tsynthetic"
            + str(marker)
            + "\tA\tG\t.\tPASS\t.\tGT\t"
            + "\t".join(
                ["0/0", "0/1", "1/1"][(marker + sample) % 3] for sample in range(24)
            )
        )
    fixture.write_bytes(("\n".join(lines) + "\n").encode("ascii"))
    beagle = fetch(items["beagle-5-5"], args.store)
    run = subprocess.run(
        [
            str(java),
            "-Xmx512m",
            "-jar",
            str(beagle),
            "gt=" + str(fixture),
            "out=" + str(args.store / "phased"),
            "nthreads=2",
            "burnin=1",
            "iterations=1",
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if run.returncode:
        raise RuntimeError("Native Beagle fixture failed: " + run.stderr[-1000:])
    with gzip.open(args.store / "phased.vcf.gz", "rt") as stream:
        records = [line for line in stream if not line.startswith("#")]
    if len(records) != 100 or not all("|" in row for row in records):
        raise ValueError("Native Beagle did not phase the synthetic fixture")
    gatk_zip = fetch(items["gatk-4-7-0-0"], args.store)
    os.environ["DNA_REPAIR_JAVA"] = str(java.resolve())
    policy = ROOT / "DNA_Software/Start/runtime-patches.json"
    repair_store = args.store / "repairs"
    gatk = runtime_patch.build(policy, "gatk", gatk_zip, repair_store)
    with zipfile.ZipFile(gatk) as package:
        names = set(package.namelist())
        for required in (
            "org/sparkproject/jetty/server/Server.class",
            "com/fasterxml/jackson/module/scala/DefaultScalaModule$.class",
            "org/apache/spark/ui/static/",
            "org/broadinstitute/hellbender/tools/spark/pipelines/PrintReadsSpark.class",
        ):
            if required not in names:
                raise RuntimeError("The complete GATK runtime is missing " + required)
    run = subprocess.run(
        [
            str(java),
            "-Xmx1g",
            "-jar",
            str(gatk),
            "ValidateVariants",
            "-V",
            str(fixture),
            "--validation-type-to-exclude",
            "REF",
            "--validation-type-to-exclude",
            "IDS",
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if run.returncode:
        raise RuntimeError("Native GATK fixture failed: " + run.stderr[-1000:])
    pharmcat_proof(items, java, args.store, policy, repair_store)
    igv_proof(items, java, args.store, policy, repair_store, fixture)
    result = {
        "platform": "Windows-x64",
        "java": items["java21-windows"]["version"],
        "beagle_samples": 24,
        "beagle_phased_variants": 100,
        "gatk_validated_variants": 100,
        "gatk_backport_allocation_regression": "passed",
        "pharmcat_synthetic_report": "passed",
        "igv_synthetic_vcf_index": "passed",
        "scope": "Synthetic native CLI execution; not clinical validation or proof of every GUI workflow.",
    }
    (args.store / "windows-native-proof.json").write_text(
        json.dumps(result, indent=2), encoding="utf-8"
    )
    print(json.dumps(result))


def pharmcat_proof(items, java, store, policy, repair_store):
    original = fetch(items["pharmcat-3-4-0-all-jar"], store)
    jar = runtime_patch.build(policy, "pharmcat", original, repair_store)
    positions = fetch(items["pharmcat-positions-3-4-0-vcf-bgz"], store)
    lines = []
    with gzip.open(positions, "rt") as stream:
        for line in stream:
            if line.startswith("##"):
                lines.append(line.rstrip())
            elif line.startswith("#CHROM"):
                lines.append(
                    "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tSynthetic"
                )
            else:
                lines.append("\t".join(line.rstrip().split("\t")[:8]) + "\tGT\t0/0")
    fixture = store / "pharmcat-synthetic.vcf"
    fixture.write_bytes(("\n".join(lines) + "\n").encode())
    output = store / "pharmcat-synthetic"
    output.mkdir(exist_ok=True)
    run = subprocess.run(
        [
            str(java),
            "-jar",
            str(jar),
            "-vcf",
            str(fixture),
            "-o",
            str(output),
            "-bf",
            "synthetic",
        ],
        capture_output=True,
        timeout=180,
    )
    if run.returncode or not (output / "synthetic.report.html").is_file():
        raise RuntimeError("Repaired PharmCAT did not produce the synthetic report")


def igv_proof(items, java, store, policy, repair_store, fixture):
    original = fetch(items["igv-2-19-8"], store)
    archive = runtime_patch.build(policy, "igv", original, repair_store)
    output = store / "igv-synthetic"
    output.mkdir(exist_ok=True)
    with zipfile.ZipFile(archive) as source:
        for entry in source.infolist():
            if not (output / entry.filename).resolve().is_relative_to(output.resolve()):
                raise ValueError("IGV fixture archive path escapes its directory")
        source.extractall(output)
    run = subprocess.run(
        [
            str(java),
            "-Djava.awt.headless=true",
            "--module-path",
            str(output.resolve() / "IGV_2.19.9/lib"),
            "--module",
            "org.igv/org.broad.igv.tools.IgvTools",
            "index",
            str(fixture.resolve()),
        ],
        capture_output=True,
        timeout=60,
    )
    index = fixture.with_suffix(".vcf.idx")
    if run.returncode or not index.is_file() or index.stat().st_size == 0:
        raise RuntimeError("Repaired IGV did not index the synthetic VCF")


if __name__ == "__main__":
    main()
