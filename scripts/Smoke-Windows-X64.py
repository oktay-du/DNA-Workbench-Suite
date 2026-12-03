"""Execute small native Windows x64 tool fixtures; never read profiles or references."""

import argparse
import gzip
import hashlib
import json
import os
import platform
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "DNA_Software/Launcher"))
import network_io


def fetch(item, folder):
    destination = folder / Path(item["relative_path"]).name
    if not destination.is_file():
        part = destination.with_suffix(destination.suffix + ".part")
        with (
            network_io.open_https(item["url"], timeout=120) as response,
            part.open("wb") as stream,
        ):
            while block := response.read(4 * 1024 * 1024):
                stream.write(block)
        with part.open("rb") as stream:
            if (
                hashlib.file_digest(stream, "sha256").hexdigest()
                != item["expected_sha256"]
            ):
                raise ValueError("Pinned native-tool archive checksum mismatch")
        part.replace(destination)
    with destination.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != item["expected_sha256"]:
            raise ValueError("Existing native-tool archive checksum mismatch")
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
    gatk = args.store / "gatk-local.jar"
    with zipfile.ZipFile(gatk_zip) as bundle:
        name = next(n for n in bundle.namelist() if n.endswith("-local.jar"))
        gatk.write_bytes(bundle.read(name))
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
    result = {
        "platform": "Windows-x64",
        "java": items["java21-windows"]["version"],
        "beagle_samples": 24,
        "beagle_phased_variants": 100,
        "gatk_validated_variants": 100,
        "scope": "Synthetic native CLI execution; not clinical validation or proof of every GUI workflow.",
    }
    (args.store / "windows-native-proof.json").write_text(
        json.dumps(result, indent=2), encoding="utf-8"
    )
    print(json.dumps(result))


if __name__ == "__main__":
    main()
