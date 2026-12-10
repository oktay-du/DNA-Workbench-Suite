"""Local data adapters for the Windows DNA launcher. No network or uploads."""

from pathlib import Path
import sys, json, csv, re, html, collections

try:
    import fast_gzip as gzip
except ImportError:
    # Container jobs may mount this helper alone at /helpers.py.
    import gzip

_parents = Path(__file__).resolve().parents
_host_packages = (
    _parents[2] / "DNA_Software/Linux/PythonPackages" if len(_parents) > 2 else None
)
if sys.platform != "win32" and _host_packages is not None and _host_packages.is_dir():
    sys.path.insert(0, str(_host_packages))


def document(folder, title, body):
    p = Path(folder) / "report.html"
    p.write_text(
        '<!doctype html><meta charset="utf-8"><title>'
        + html.escape(title)
        + "</title><style>body{font:16px Segoe UI,Arial;max-width:1100px;margin:40px auto;color:#183047}table{border-collapse:collapse;width:100%}td,th{padding:9px;border-bottom:1px solid #dde4eb;text-align:left}h1{color:#117f78}</style><h1>"
        + html.escape(title)
        + "</h1>"
        + body,
        encoding="utf-8",
    )
    return p


def repack_gzip_as_bgzf(source, destination):
    import struct, zlib

    def block(data):
        compressed = zlib.compress(data, level=1, wbits=-15)
        return (
            b"\x1f\x8b\x08\x04\x00\x00\x00\x00\x00\xff\x06\x00BC\x02\x00"
            + struct.pack("<H", len(compressed) + 25)
            + compressed
            + struct.pack("<II", zlib.crc32(data), len(data))
        )

    with gzip.open(source, "rb") as original, open(destination, "xb") as output:
        # 60 KiB leaves room for the BGZF framing even for incompressible data.
        while chunk := original.read(60 * 1024):
            output.write(block(chunk))
        output.write(block(b""))


def run_opencravat(*arguments):
    """Avoid an in-memory copy of the exact reviewed hg38 index for small jobs."""
    import os, sqlite3
    from hashlib import file_digest
    from importlib.metadata import PackageNotFoundError, version

    try:
        from cravat import oc, util

        supported = version("open-cravat") == "3.2.4"
    except (ImportError, PackageNotFoundError):
        supported = False
    if not supported:
        worker = Path(sys.executable).absolute().with_name("oc")
        os.execv(worker, [str(worker), *arguments])

    load_class = util.load_class

    def open_index(path):
        uri = Path(path).resolve().as_uri() + "?mode=ro"
        return sqlite3.connect(uri, uri=True)

    def load_mapper(path, class_name=None):
        loaded = load_class(path, class_name)
        if class_name == "Mapper" and Path(path).name == "hg38.py":
            with open(path, "rb") as source:
                digest = file_digest(source, "sha256").hexdigest()
            # hg38 1.47.2 only queries the index connection returned by this method.
            if (
                digest
                == "a3e30d5bf7cf508d2a18ccce6b603e2c909c66086e600b29606eeccfc4738982"
            ):
                loaded._get_db = staticmethod(open_index)
        return loaded

    util.load_class = load_mapper
    sys.argv[1:] = arguments
    raise SystemExit(oc.main())


def detected_build(path):
    import zipfile

    def read_header(stream):
        prefix = stream.read(9)
        if prefix.startswith(b"BCF\x02"):
            length = int.from_bytes(prefix[5:9], "little")
            if len(prefix) != 9 or not length:
                raise ValueError("Missing BCF header length.")
            limit = min(length, 1024 * 1024)
            raw = stream.read(limit)
            if len(raw) != limit or (limit == length and not raw.endswith(b"\x00")):
                raise ValueError("Truncated BCF header.")
            if limit == length:
                raw = raw[:-1]
            else:
                raw = raw[: raw.rfind(b"\n") + 1]
            return raw.decode("utf-8", errors="replace")
        return (prefix + stream.read(30000 - len(prefix))).decode(
            "utf-8-sig", errors="replace"
        )

    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            member = next((entry for entry in z.infolist() if not entry.is_dir()), None)
            if member is None:
                return None
            with z.open(member) as stream:
                text = read_header(stream)
    else:
        with Path(path).open("rb") as stream:
            compressed = stream.read(2) == b"\x1f\x8b"
        op = gzip.open if compressed else open
        with op(path, "rb") as f:
            text = read_header(f)
    header = text.lower().splitlines()
    name = Path(path).name
    if name.lower().endswith((".vcf", ".vcf.gz", ".vcf.bgz", ".bcf")) or any(
        line.startswith(("##fileformat=vcf", "##reference=", "#chrom\t"))
        for line in header
    ):
        return declared_variant_build(header, name)
    # Keep the existing behavior for provider exports with free-form headers.
    if re.search(r"grch38|hg38|hs38|build[ =:]*38", text, re.I):
        return "GRCh38"
    if re.search(r"grch37|hg19|hs37|build[ =:]*37", text, re.I):
        return "GRCh37"
    return None


def declared_variant_build(header, name):
    metadata = []
    for line in header:
        line = line.lower()
        if line.startswith("#chrom\t"):
            break
        if line.startswith(("##reference=", "##assembly=")):
            metadata.append(line.split("=", 1)[1])
        elif line.startswith("##contig=<"):
            metadata.extend(re.findall(r"(?:<|,)assembly=([^,>]+)", line))
    evidence = "\n".join(metadata)
    builds = {
        build
        for build, pattern in (
            ("GRCh38", r"(?<![a-z0-9])(?:grch38|hg38|hs38|build[ =:]*38)(?![0-9])"),
            ("GRCh37", r"(?<![a-z0-9])(?:grch37|hg19|hs37|build[ =:]*37)(?![0-9])"),
        )
        if re.search(pattern, evidence)
    }
    if len(builds) > 1:
        raise ValueError(f"Conflicting reference builds in the input header: {name}")
    return next(iter(builds), None)


def check_build(path, selected):
    known = detected_build(path)
    if known and selected != known:
        raise ValueError(
            f"Input declares {known}, but {selected} was selected: {Path(path).name}"
        )
    return known


class ChipRows:
    """Row view shared by a provider parse and the educational SNP table."""

    def __init__(self, rows):
        self.rows = rows

    def __len__(self):
        return len(self.rows)

    @property
    def empty(self):
        return not self.rows

    def iterrows(self):
        for rsid, chrom, pos, genotype in self.rows:
            yield (
                rsid,
                collections.SimpleNamespace(chrom=chrom, pos=pos, genotype=genotype),
            )


def synthetic_chip_rows(path):
    """Read the educational SNP table shipped with the sample profiles.

    The snps package only accepts provider exports. The sample file is marked
    DNAWorkbenchSynthetic and is counted here so the inspect workflow still
    writes a result.
    """
    lines = Path(path).read_text(encoding="utf-8-sig", errors="replace").splitlines()
    if not lines or "DNAWorkbenchSynthetic=true" not in lines[0]:
        return None
    rows = []
    for line in lines[1:]:
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) != 4 or not re.fullmatch(r"rs\d+", parts[0]):
            raise ValueError("Synthetic SNP table has an unreadable row.")
        if not parts[2].isdigit():
            raise ValueError("Synthetic SNP table has a non-numeric position.")
        rows.append((parts[0], parts[1], int(parts[2]), parts[3]))
    if not rows:
        raise ValueError("Synthetic SNP table has no genotype rows.")
    return rows


def inspect_chip(path, out):
    synthetic = synthetic_chip_rows(path)
    if synthetic is not None:
        called = sum(1 for row in synthetic if re.fullmatch(r"[ACGT]{1,2}", row[3]))
        result = dict(
            records=len(synthetic),
            called=called,
            call_rate=float(called / len(synthetic)),
            header_build=None,
            parser_build="synthetic-educational",
            note="Synthetic SNP table counted locally. It is not a provider export and has no genome build.",
        )
        df = ChipRows(synthetic)
    else:
        from snps import SNPs

        s = SNPs(path, resources_dir="/opt/dna/cache/snps")
        frame = s.snps
        if frame.empty:
            raise ValueError(
                "No chip genotypes detected. Please select measured raw data instead of parentage/report files."
            )
        gen = frame.genotype.fillna("").astype(str)
        called = int(gen.str.fullmatch("[ACGT]{1,2}").sum())
        result = dict(
            records=int(len(frame)),
            called=called,
            call_rate=float(called / len(frame)),
            header_build=detected_build(path),
            parser_build=str(s.build),
            note="The parser build can be an assumption if the header is missing.",
        )
        df = frame
    Path(out, "chip-statistics.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False)
    )
    document(
        out,
        "Chip file: format and errors",
        "<pre>"
        + html.escape(json.dumps(result, indent=2, ensure_ascii=False))
        + "</pre>",
    )
    return df


def chip_vcf(path, reference, build, out, sample):
    import pysam

    check_build(path, build)
    df = inspect_chip(path, out)
    fasta = pysam.FastaFile(reference)
    contigs = set(fasta.references)
    records = []
    excluded = collections.Counter()
    for rsid, row in df.iterrows():
        chrom = str(row.chrom)
        pos = int(row.pos)
        gt = str(row.genotype).upper()
        if chrom.startswith("chr"):
            chrom = chrom[3:]
        variants = [chrom, "chr" + chrom]
        if chrom in ["M", "MT"]:
            variants = ["MT", "chrM", "M"]
        contig = next((c for c in variants if c in contigs), None)
        if not contig:
            excluded["contig_nicht_gefunden"] += 1
            continue
        if not re.fullmatch("[ACGT]{1,2}", gt):
            excluded["unbekannt_oder_nicht_snp"] += 1
            continue
        try:
            ref = fasta.fetch(contig, pos - 1, pos).upper()
        except ValueError:
            excluded["position_ausserhalb_referenz"] += 1
            continue
        if ref not in "ACGT" or len(ref) != 1:
            excluded["referenz_unbekannt"] += 1
            continue
        alts = sorted(set(gt) - {ref})
        alleles = [ref] + alts
        encoded = "/".join(str(alleles.index(base)) for base in gt)
        records.append(
            (
                contig,
                pos,
                str(rsid) if re.fullmatch(r"rs\d+", str(rsid)) else ".",
                ref,
                ",".join(alts) or ".",
                encoded,
            )
        )
    order = {c: i for i, c in enumerate(fasta.references)}
    records.sort(key=lambda r: (order[r[0]], r[1]))
    raw = Path(out) / "gemessene_chippositionen.vcf"
    with raw.open("w") as f:
        f.write(
            "##fileformat=VCFv4.2\n##reference="
            + build
            + "\n##source=DNA_Launcher_measured_chip_sites\n"
        )
        f.write(
            "##DNA_Launcher_note=No_imputation_no_missing_to_reference_no_invented_DP_or_GQ\n"
        )
        for c in fasta.references:
            f.write(
                "##contig=<ID="
                + c
                + ",length="
                + str(fasta.get_reference_length(c))
                + ">\n"
            )
        f.write(
            '##FORMAT=<ID=GT,Number=1,Type=String,Description="Measured genotype">\n'
        )
        f.write(
            "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\t" + sample + "\n"
        )
        for c, p, i, r, a, g in records:
            f.write("\t".join([c, str(p), i, r, a, ".", ".", ".", "GT", g]) + "\n")
    compressed = str(raw) + ".gz"
    pysam.tabix_compress(str(raw), compressed, force=True)
    pysam.tabix_index(compressed, preset="vcf", force=True)
    summary = {
        "exported_measured_sites": len(records),
        "excluded": dict(excluded),
        "build": build,
        "source": str(path),
        "note": "Only existing chip SNPs; no additional genotypes invented.",
    }
    Path(out, "konvertierung.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False)
    )
    document(
        out,
        "Measurede Chippositionen als VCF",
        "<pre>"
        + html.escape(json.dumps(summary, indent=2, ensure_ascii=False))
        + "</pre>",
    )
    if not records:
        raise ValueError("No suitable SNPs exported.")


def compare(a, b, ba, bb, out):
    import pysam

    if ba != bb:
        raise ValueError(
            "The reference builds differ, first harmonize in a controlled manner; no silent build change is made."
        )
    check_build(a, ba)
    check_build(b, bb)

    def calls(path):
        with pysam.VariantFile(path) as v:
            if len(v.header.samples) != 1:
                raise ValueError(
                    "The source comparison expects exactly one sample per VCF. For several people using family functions."
                )
            name = list(v.header.samples)[0]
            for row in v:
                if (
                    len(row.ref) != 1
                    or len(row.alts or []) != 1
                    or len(row.alts[0]) != 1
                ):
                    continue
                if set(row.ref + row.alts[0]) - set("ACGT"):
                    continue
                gt = row.samples[name].get("GT")
                if not gt or any(g is None for g in gt):
                    continue
                bases = tuple(sorted(row.alleles[g] for g in gt))
                yield (
                    (row.contig.removeprefix("chr"), row.pos, row.ref, row.alts[0]),
                    "/".join(bases),
                )

    left = dict(calls(a))
    common = same = conflicts = count_b = 0
    with Path(out, "konflikte.tsv").open("w") as f:
        f.write("Chromosom\tPosition\tREF\tALT\tQuelle_A\tQuelle_B\n")
        for key, gt in calls(b):
            count_b += 1
            if key not in left:
                continue
            common += 1
            if gt == left[key]:
                same += 1
            else:
                conflicts += 1
                f.write("\t".join(map(str, key + (left[key], gt))) + "\n")
    stats = {
        "called_biallelic_snps_a": len(left),
        "called_biallelic_snps_b": count_b,
        "common_called_snps": common,
        "same_genotypes": same,
        "conflicts": conflicts,
        "concordance_on_jointly_called_snps": same / common if common else None,
        "build": ba,
    }
    Path(out, "vergleich.json").write_text(json.dumps(stats, indent=2))
    document(
        out,
        "Source comparison",
        "<pre>"
        + html.escape(json.dumps(stats, indent=2))
        + "</pre><p>Only jointly called biallelic SNPs with matching REF/ALT are compared. Missing positions are not reference calls. This alone does not verify identity or quality.</p>",
    )
    if not common:
        raise ValueError(
            "No directly comparable jointly called SNPs found. Check reference, normalization and data type."
        )


def pca_count(psam, out, pruned=None):
    with open(psam, encoding="utf-8") as stream:
        n = sum(
            1 for line in stream if line.strip() and not line.lstrip().startswith("#")
        )
    if n < 50:
        raise ValueError(
            f"The cohort contains {n} samples. This PCA workflow estimates LD and "
            "allele frequencies from the selected cohort and requires at least 50."
        )
    if pruned is None:
        return
    with open(pruned, encoding="utf-8") as stream:
        retained = sum(1 for line in stream if line.strip())
    if retained < 2:
        raise ValueError(
            "The PCA plot requires at least two variants after LD pruning."
        )
    Path(out, "pca_k.txt").write_text(str(min(10, n - 1, retained)))
    Path(out, "pca_mode.txt").write_text("approx" if n > 1000 else "")


def pca_plot(eigenvec, labels, out):
    import pandas as pd
    import plotly.express as px

    df = pd.read_csv(
        eigenvec,
        sep=r"\s+",
        converters={key: str for key in ("FID", "#FID", "IID", "#IID")},
    )
    df.columns = [x.lstrip("#") for x in df.columns]
    df["Population"] = "Not labelled"
    if labels:
        options = {"dtype": str, "keep_default_na": False}
        try:
            meta = pd.read_csv(labels, sep=None, engine="python", **options)
        except (pd.errors.ParserError, ValueError):
            meta = pd.read_csv(labels, sep=r"\s+", **options)
        if len(meta.columns) == 1:
            meta = pd.read_csv(labels, sep=r"\s+", **options)
        meta.columns = [str(c).strip().lstrip("#") for c in meta.columns]
        idcol = next(
            (c for c in meta if c.lower() in ["iid", "sample", "sampleid", "id"]), None
        )
        pop = next(
            (
                c
                for c in meta
                if c.lower() in ["superpop", "population", "pop", "gruppe"]
            ),
            None,
        )
        if not idcol or not pop:
            raise ValueError("Metadata requires IID/Sample and Population/SuperPop.")
        family = next(
            (c for c in meta if c.lower() in ("fid", "familyid", "family_id")), None
        )
        key_columns = ["FID", "IID"] if family and "FID" in df else ["IID"]
        label_columns = [family, idcol, pop] if len(key_columns) == 2 else [idcol, pop]
        lookup = {}
        for values in meta[label_columns].itertuples(index=False, name=None):
            *identity, label = [value.strip() for value in values]
            if not all(identity) or not label:
                continue
            if lookup.setdefault(tuple(identity), label) != label:
                raise ValueError(
                    "Population labels conflict for the same sample identity."
                )
        identities = list(df[key_columns].itertuples(index=False, name=None))
        if len(key_columns) == 1 and any(
            count > 1 and key in lookup
            for key, count in collections.Counter(identities).items()
        ):
            raise ValueError(
                "Repeated sample IDs require family IDs (FID) in the metadata."
            )
        df["Population"] = [
            lookup.get(identity, "Not labelled") for identity in identities
        ]
    fig = px.scatter(
        df,
        x="PC1",
        y="PC2",
        color="Population",
        hover_name="IID",
        title="PCA of the selected cohort",
        template="plotly_white",
    )
    fig.update_layout(
        font=dict(family="Segoe UI"), legend_title_text="Referenzbeschriftung"
    )
    fig.write_html(str(Path(out, "pca_interaktiv.html")), include_plotlyjs=True)
    df.to_csv(Path(out, "pca_mit_metadaten.tsv"), sep="\t", index=False)


def score_sheet(prefix, person, out):
    sampleset = re.sub(r"[^a-zA-Z0-9]", "", person) or "Sample"
    # The pinned parser resolves relative prefixes against the samplesheet.
    path_prefix = Path(prefix).relative_to(out).as_posix()
    with Path(out, "samplesheet.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["sampleset", "path_prefix", "chrom", "format"])
        w.writerow([sampleset, path_prefix, "", "pfile"])


def main():
    action = sys.argv[1]
    a = sys.argv[2:]
    if action == "chip_vcf":
        chip_vcf(*a)
    elif action == "inspect_chip":
        inspect_chip(*a)
    elif action == "compare":
        compare(*a)
    elif action == "pca_count":
        pca_count(*a)
    elif action == "pca_plot":
        pca_plot(*a)
    elif action == "score_sheet":
        score_sheet(*a)
    elif action == "check_build":
        check_build(*a)
    elif action == "repack_gzip_as_bgzf":
        repack_gzip_as_bgzf(*a)
    elif action == "opencravat":
        run_opencravat(*a)
    else:
        raise ValueError("Unbekannter lokaler Helfer: " + action)


if __name__ == "__main__":
    main()
