import cram_reference, durable_store, network_io, security_paths

"""Local visualization adapters. Scraped links never become executable recipes."""
from pathlib import Path, PureWindowsPath
from urllib.parse import urlparse, unquote, urlencode
from html.parser import HTMLParser
import base64, datetime, hashlib, math, mimetypes, os, re, shutil, stat, subprocess, sys, tarfile, tempfile, urllib.request, uuid, zipfile, zlib
import fast_gzip as gzip
import portable_json as json

APP = Path(__file__).parent
ROOT = APP.parents[1]
BASE = ROOT / "DNA_Software/Windows/VisualTools"
RUNS = ROOT / "Projects/Visualisierungen"
CACHE = ROOT / "DNA_Software/UserData/Launcher/Visualization Catalogue"
LOCK = json.loads((APP / "visual-packages.json").read_text(encoding="utf-8"))
VIEW_MANIFEST_LIMIT = 256 * 1024
ASSET_CONTENT_TYPES = {
    ".css": "text/css",
    ".js": "text/javascript",
    ".json": "application/json",
    ".mjs": "text/javascript",
    ".wasm": "application/wasm",
}
SOURCES = [
    "https://github.com/genome-spy/genome-spy",
    "https://github.com/topics/genome-visualization",
    "https://cmdcolin.github.io/awesome-genome-visualization/",
    "https://pavelavdeyev.github.io/software/",
    "https://moshi4.github.io/pyGenomeViz/",
]
CURATED = [
    {
        "id": "genomespy",
        "name": "GenomeSpy",
        "url": SOURCES[0],
        "license": "MIT",
        "formats": "VCF, BED, GFF",
        "description": "Interactive position/quality view of a selected genome window. No origin or disease calculation.",
    },
    {
        "id": "igvjs",
        "name": "IGV.js",
        "url": "https://github.com/igvteam/igv.js",
        "license": "MIT",
        "formats": "VCF, BAM, CRAM, BED, GFF + lokale FASTA/FAI",
        "description": "Reads, variants and annotations directly in the EXE. Large compressed files require suitable indices.",
    },
    {
        "id": "jbrowse",
        "name": "JBrowse 2 Web",
        "url": "https://github.com/GMOD/jbrowse-components",
        "license": "Apache-2.0",
        "formats": "VCF, BAM, CRAM, BED, GFF + lokale FASTA/FAI",
        "description": "Extensible genome browser within the EXE; reference and tracks remain local.",
    },
    {
        "id": "pygenomeviz",
        "name": "pyGenomeViz",
        "url": "https://github.com/moshi4/pyGenomeViz",
        "license": "MIT",
        "formats": "VCF, BED, GFF",
        "description": "SVG/PNG diagram of a genome window. The adapter draws variants or features; no automatic sequence comparison analysis.",
    },
    {
        "id": "pycirclize",
        "name": "pyCirclize",
        "url": "https://github.com/moshi4/pyCirclize",
        "license": "MIT",
        "formats": "VCF, BED, GFF",
        "description": "Circular representation of a selected genome window with variants and annotations. No measured DNA coverage.",
    },
    {
        "id": "dnafeaturesviewer",
        "name": "DNA Features Viewer",
        "url": "https://github.com/Edinburgh-Genome-Foundry/DnaFeaturesViewer",
        "license": "MIT",
        "formats": "VCF, BED, GFF",
        "description": "Labeled local genome sections as SVG, PNG and PDF; no automatic health assessment.",
    },
]


def now():
    return datetime.datetime.now().astimezone().isoformat()


def digest(p):
    with Path(p).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def atomic(path, value):
    durable_store.write(path, value)


def get(url, limit=30_000_000):
    if urlparse(url).scheme != "https":
        raise ValueError("Only HTTPS sources are allowed.")
    with network_io.open_https(
        urllib.request.Request(
            url, headers={"User-Agent": "DNAWorkbench-visual-catalog/1"}
        ),
        timeout=40,
    ) as r:
        data = r.read(limit + 1)
        if len(data) > limit:
            raise ValueError("Source exceeds the size limit.")
        return data


def checked_assets(folder, assets):
    for relative, expected in assets.items():
        if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected):
            return False
        path = security_paths.contained(folder, relative)
        if not path.is_file() or digest(path) != expected:
            return False
    return True


def installed(tool):
    item = LOCK.get(tool)
    if item is None:
        return False
    try:
        folder = security_paths.contained(BASE, tool)
        receipt = security_paths.contained(folder, "installation.json")
        manifest = json.loads(receipt.read_text(encoding="utf-8-sig"))
        if not isinstance(manifest, dict) or manifest.get("version") != item["version"]:
            return False
        assets = manifest.get("files")
        if not isinstance(assets, dict) or item["entry"] not in assets:
            return False
        return checked_assets(folder, assets | item.get("required_sha256", {}))
    except (OSError, ValueError, RecursionError):
        return False


def listing():
    rows = [
        dict(
            x,
            installable=x["id"] in LOCK,
            installed=installed(x["id"]),
            version=LOCK.get(x["id"], {}).get("version", ""),
            source="Editorial review",
        )
        for x in CURATED
    ]
    try:
        extra = json.loads((CACHE / "catalog.json").read_text(encoding="utf-8"))
        entries = extra.get("tools") if isinstance(extra, dict) else None
        if isinstance(entries, list):
            rows += [
                dict(item, installable=False, installed=False)
                for item in entries
                if isinstance(item, dict)
                and isinstance(item.get("url"), str)
                and item["url"].startswith("https://")
                and item["url"].rstrip("/").lower()
                != "https://github.com/angshuman1211/vestige"
            ]
    except (OSError, ValueError):
        pass
    return {
        "tools": rows,
        "sources": SOURCES,
        "note": "Only editorially tested adapters can be installed, and discovered project links are never executed as commands.",
    }


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href", "")
            if href.startswith("https://github.com/"):
                self.urls.append(href)


def refresh():
    CACHE.mkdir(parents=True, exist_ok=True)
    found = {}
    errors = []
    receipts = []

    def add(name, url, tags, source):
        if (
            not url.startswith("https://")
            or url.rstrip("/").lower() == "https://github.com/angshuman1211/vestige"
        ):
            return
        key = url.rstrip("/").lower()
        if key in {r["url"].rstrip("/").lower() for r in CURATED}:
            return
        found.setdefault(
            key,
            {
                "id": "discovery-" + hashlib.sha256(key.encode()).hexdigest()[:16],
                "name": str(name)[:140],
                "url": url,
                "license": "Check before use",
                "formats": "Examine project documentation",
                "description": " · ".join(tags)[:700]
                or "Discovered project; not yet tested execution adapter.",
                "source": source,
                "installable": False,
                "installed": False,
                "version": "",
            },
        )

    urls = [
        (
            "awesome",
            "https://raw.githubusercontent.com/cmdcolin/awesome-genome-visualization/main/TOOLS.json",
        ),
        ("topic", "https://github.com/topics/genome-visualization"),
        ("pavel", "https://pavelavdeyev.github.io/software/"),
    ]
    for name, url in urls:
        try:
            data = get(url, 8_000_000)
            (CACHE / (name + ".source")).write_bytes(data)
            receipts.append(
                {
                    "url": url,
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "fetched": now(),
                }
            )
            if name == "awesome":
                for row in json.loads(data)["tools"]:
                    add(
                        row["name"],
                        row.get("url", ""),
                        row.get("tags", []),
                        "https://cmdcolin.github.io/awesome-genome-visualization/",
                    )
            else:
                parser = Links()
                parser.feed(data.decode("utf-8"))
                for link in parser.urls:
                    parsed = urlparse(link)
                    parts = parsed.path.strip("/").split("/")
                    if len(parts) == 2 and parts[0] not in (
                        "topics",
                        "sponsors",
                        "collections",
                        "features",
                        "settings",
                        "orgs",
                    ):
                        add("/".join(parts), link, [], url)
        except Exception as e:
            errors.append({"url": url, "error": str(e)})
    result = {
        "checked": now(),
        "tools": sorted(found.values(), key=lambda r: r["name"].lower()),
        "sources": receipts,
        "errors": errors,
    }
    if not found:
        raise ValueError(
            "No projects loaded; the previous catalog was retained. " + str(errors)
        )
    atomic(CACHE / "catalog.json", result)
    return {"status": str(len(found)) + " weitere Projekte geladen", "errors": errors}


def safe_member(name):
    p = Path(name)
    if (
        name.startswith("/")
        or p.is_absolute()
        or ".." in p.parts
        or ":" in name
        or "\\" in name
    ):
        raise ValueError("Inadmissible archival path.")
    return p


def _visual_archive(item, tool):
    from on_demand import archive_lock

    npm = item["kind"] == "npm"
    suffix = ".tgz" if npm else ".zip"
    directory = security_paths.contained(BASE, "Downloads")
    destination = security_paths.contained(
        directory, tool + "-" + item["version"] + suffix
    )

    def verify(stream, output=None, limit=120_000_000):
        sha = hashlib.sha256()
        integrity = hashlib.sha512() if npm else None
        size = 0
        while block := stream.read(1024 * 1024):
            size += len(block)
            if size > limit:
                raise ValueError("Viewer archive exceeds the size or free-space limit.")
            sha.update(block)
            if integrity is not None:
                integrity.update(block)
            if output is not None:
                output.write(block)
        if integrity is not None:
            actual = "sha512-" + base64.b64encode(integrity.digest()).decode("ascii")
            matches = actual == item.get("integrity")
        else:
            matches = sha.hexdigest() == item.get("sha256")
        if not size or not matches:
            raise ValueError("Viewer archive checksum is not correct.")
        return sha.hexdigest()

    def identity(path):
        info = path.stat()
        ctime_ns = info.st_ctime_ns if os.name == "nt" else 0
        return info.st_ino, info.st_size, info.st_mtime_ns, ctime_ns

    with archive_lock(destination):
        previous = None
        if destination.exists():
            if not destination.is_file():
                raise ValueError("The viewer archive path is not a regular file.")
            previous = identity(destination)
            try:
                with destination.open("rb") as stream:
                    checksum = verify(stream)
            except ValueError:
                pass  # Keep the old copy until a replacement passes the pin.
            else:
                if identity(destination) != previous:
                    raise ValueError("Viewer archive changed during verification.")
                return destination, checksum
        available = min(120_000_000, shutil.disk_usage(directory).free)
        if available <= 0:
            raise OSError("No free space for the viewer archive.")
        with tempfile.TemporaryDirectory(
            prefix=".viewer-download-", dir=directory
        ) as folder:
            part = Path(folder) / ("viewer" + suffix)
            request = urllib.request.Request(
                item["url"], headers={"User-Agent": "DNAWorkbench-visual-catalog/1"}
            )
            with (
                network_io.open_https(request, timeout=40) as response,
                part.open("xb") as output,
            ):
                sha = verify(response, output, available)
                output.flush()
                os.fsync(output.fileno())
            if previous is None:
                durable_store.publish_new(part, destination)
            else:
                if identity(destination) != previous:
                    raise ValueError("Viewer archive changed during verification.")
                part.replace(destination)
    return destination, sha


def _unpack_viewer(source, directory, *, npm):
    budget = min(1024**3, shutil.disk_usage(directory).free)
    names = set()

    def unpack(visible_name, size, stream):
        nonlocal budget
        path = security_paths.contained(directory, safe_member(visible_name).as_posix())
        key = path.relative_to(directory).as_posix().casefold()
        if key in names:
            raise ValueError("Viewer archive contains duplicate file names.")
        if size < 0 or size > budget:
            raise ValueError("Viewer extraction exceeds the size or free-space limit.")
        names.add(key)
        budget -= size
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as output:
            shutil.copyfileobj(stream, output, length=1024 * 1024)
        if path.stat().st_size != size:
            raise ValueError("Incomplete viewer archive member.")

    if npm:
        with tarfile.open(source, mode="r|gz") as archive:
            for number, entry in enumerate(archive, 1):
                if number > 20000:
                    raise ValueError("Viewer archive contains too many files.")
                if not entry.isfile():
                    continue
                name = entry.name.removeprefix("package/")
                safe_member(name)
                if (
                    name.startswith("dist/")
                    or "license" in name.lower()
                    or name in ("package.json", "NOTICE")
                ):
                    with archive.extractfile(entry) as stream:
                        unpack(name, entry.size, stream)
    else:
        with zipfile.ZipFile(source) as archive:
            entries = archive.infolist()
            if len(entries) > 20000:
                raise ValueError("Viewer archive contains too many files.")
            for entry in entries:
                safe_member(entry.filename)
                if entry.is_dir():
                    continue
                if stat.S_ISLNK(entry.external_attr >> 16):
                    raise ValueError("Viewer archive contains a linked file.")
                with archive.open(entry) as stream:
                    unpack(entry.filename, entry.file_size, stream)


def install(tool):
    if tool not in LOCK:
        raise ValueError(
            "For this project, there is no tested installation adapter yet. Open project page."
        )
    item = LOCK[tool]
    if item["kind"] == "pip" and os.name != "nt":
        raise ValueError("This installation recipe requires Windows.")
    from on_demand import archive_lock

    dest = security_paths.contained(BASE, tool)
    with archive_lock(dest / "installation.json"):
        if installed(tool):
            if item["kind"] == "pip":
                plot_python(tool)
            return {"status": "Bereits eingerichtet", "tool": tool}
        return _install(tool, item, dest)


def plot_python(tool):
    dest = security_paths.contained(BASE, tool)
    entry = security_paths.contained(dest, LOCK[tool]["entry"])
    config = security_paths.contained(dest, "venv/pyvenv.cfg")
    with durable_store.lock_for(config):
        lines = config.read_text(encoding="utf-8-sig").splitlines()
        fields = {}
        for line in lines:
            key, _, value = line.partition("=")
            fields[key.strip().lower()] = value.strip().strip('"')
        home = fields.get("home", "")
        if Path(home).is_absolute() and (Path(home) / "python.exe").is_file():
            return entry
        # A Windows venv stores absolute interpreter paths. Reuse the same
        # managed runtime under the moved suite before considering the host.
        original = PureWindowsPath(fields.get("executable", ""))
        python = None
        if original.parent.name and original.parent.parent.name in (
            "Python",
            "Python-arm64",
        ):
            try:
                candidate = security_paths.contained(
                    BASE.parent / original.parent.parent.name,
                    original.parent.name + "/python.exe",
                )
                if candidate.is_file():
                    python = candidate
            except ValueError:
                pass
        if python is None and fields.get("version", "").split(".")[:2] == [
            str(part) for part in sys.version_info[:2]
        ]:
            candidate = Path(sys.base_prefix) / "python.exe"
            if candidate.is_file():
                python = candidate
        if python is None:
            raise ValueError("The Python runtime for this graphics tool is missing.")
        values = {"home": str(python.parent), "executable": str(python)}
        rewritten = [
            line
            for line in lines
            if line.partition("=")[0].strip().lower() not in values
        ]
        rewritten.extend(f"{key} = {value}" for key, value in values.items())
        pending = None
        try:
            with tempfile.NamedTemporaryFile(dir=config.parent, delete=False) as handle:
                pending = Path(handle.name)
                handle.write(("\n".join(rewritten) + "\n").encode())
            pending.replace(config)
        finally:
            if pending is not None:
                pending.unlink(missing_ok=True)
    return entry


def _install(tool, item, dest):
    if item["kind"] == "pip":
        venv = dest / "venv"
        subprocess.run(
            [sys.executable, "-m", "venv", str(venv)], check=True, capture_output=True
        )
        python = venv / "Scripts/python.exe"
        env = dict(
            os.environ,
            PIP_CACHE_DIR=str(BASE / "pip-cache"),
            PYTHONNOUSERSITE="1",
            MPLCONFIGDIR=str(dest / "matplotlib"),
        )
        temp = dest / "temp"
        temp.mkdir(exist_ok=True)
        env["TMP"] = env["TEMP"] = str(temp)
        with (dest / "install.log").open("wb") as log:
            p = subprocess.run(
                [
                    str(python),
                    "-m",
                    "pip",
                    "install",
                    "--only-binary=:all:",
                    "--disable-pip-version-check",
                    "--report",
                    str(dest / "pip-report.json"),
                    "-r",
                    str(APP / "Locks" / (tool + "-windows.txt")),
                ],
                stdout=log,
                stderr=subprocess.STDOUT,
                env=env,
            )
        if p.returncode:
            raise ValueError(
                "Installation fehlgeschlagen; siehe " + str(dest / "install.log")
            )
        subprocess.run(
            [
                str(python),
                "-c",
                "import "
                + item.get("module", tool)
                + "; from importlib.metadata import version; assert version("
                + repr(item["package"])
                + ")=="
                + repr(item["version"]),
            ],
            check=True,
            capture_output=True,
        )
        files = {item["entry"]: digest(python)}
    else:
        packed, checksum = _visual_archive(item, tool)
        with tempfile.TemporaryDirectory(prefix=".viewer-extract-", dir=BASE) as folder:
            stage = Path(folder)
            _unpack_viewer(packed, stage, npm=item["kind"] == "npm")
            entry = security_paths.contained(stage, item["entry"])
            if not entry.is_file():
                raise ValueError(
                    "Viewer archive is missing its entry point: " + item["entry"]
                )
            if not checked_assets(stage, item.get("required_sha256", {})):
                raise ValueError(
                    "Viewer archive contains an invalid entry point or decoder asset."
                )
            files = {item["entry"]: digest(entry)}
            targets = [
                (
                    file,
                    security_paths.contained(dest, file.relative_to(stage).as_posix()),
                )
                for file in stage.rglob("*")
                if file.is_file()
            ]
            for source, target in targets:
                target.parent.mkdir(parents=True, exist_ok=True)
                source.replace(target)
        item = dict(item, archive_sha256=checksum)
    atomic(
        dest / "installation.json", dict(item, tool=tool, installed=now(), files=files)
    )
    return {
        "status": "Set up and checked entry point",
        "tool": tool,
        "version": item["version"],
    }


def records(path, chrom, start, end, limit=20000):
    """Bounded view adapter, not a genotype/QC or coverage engine."""
    p = Path(path)
    name = p.name.lower().removesuffix(".gz").removesuffix(".bgz")
    fmt = {".vcf": "vcf", ".gff": "gff", ".gff3": "gff", ".bed": "bed"}.get(
        Path(name).suffix
    )
    if not fmt:
        raise ValueError(
            "This adapter requires VCF, BED or GFF. Chip-TXT convert controlled first."
        )
    rows = []
    scanned = 0
    truncated = False
    selected_chromosome = chrom.removeprefix("chr")
    with p.open("rb") as stream:
        compressed = stream.read(2) == b"\x1f\x8b"
    opener = gzip.open if compressed else open
    with opener(p, "rt", encoding="utf-8-sig") as f:
        for line in f:
            if fmt == "gff" and line.rstrip("\r\n") == "##FASTA":
                break
            if line.startswith(("#", "track ", "browser ")) or not line.strip():
                continue
            scanned += 1
            if scanned > 15_000_000:
                truncated = True
                break
            separator = line.find("\t")
            chrname = (
                line[:separator] if separator >= 0 else line.strip()
            ).removeprefix("chr")
            if chrname != selected_chromosome:
                continue
            c = line.rstrip("\r\n").split("\t", 8)
            try:
                if fmt == "vcf":
                    if len(c) < 8:
                        raise ValueError("VCF with less than eight columns.")
                    pos = int(c[1])
                    stop = pos + max(1, len(c[3]))
                    if "<" in c[4] and any(
                        alt.startswith("<") for alt in c[4].split(",")
                    ):
                        span = re.search(r"(?:^|;)END=(\d+)(?:;|$)", c[7])
                        if span:
                            stop = int(span[1]) + 1
                elif fmt == "gff":
                    pos = int(c[3])
                    stop = int(c[4]) + 1
                else:
                    pos = int(c[1]) + 1
                    stop = int(c[2]) + 1
                if pos < 1 or stop < pos or (stop == pos and fmt != "bed"):
                    raise ValueError("Invalid interval coordinates.")
                if pos > end or max(stop, pos + 1) <= start:
                    continue
                if fmt == "vcf":
                    label = c[2] if c[2] != "." else c[3] + ">" + c[4]
                    quality = float(c[5]) if c[5] != "." else None
                    if quality is not None and not math.isfinite(quality):
                        quality = None
                    status = c[6]
                elif fmt == "gff":
                    attrs = dict(x.split("=", 1) for x in c[8].split(";") if "=" in x)
                    label = unquote(
                        attrs.get("Name")
                        or attrs.get("gene_name")
                        or attrs.get("ID")
                        or c[2]
                    )
                    quality = None
                    status = "Annotation"
                else:
                    label = c[3] if len(c) > 3 else "Intervall"
                    quality = None
                    status = "Intervall"
            except (ValueError, IndexError) as e:
                raise ValueError(f"Unreadable {fmt.upper()} record: {e}") from e
            rows.append(
                {
                    "pos": pos,
                    "end": stop,
                    "quality": quality,
                    "score": quality if quality is not None else 0,
                    "label": label[:180],
                    "status": status,
                    "strand": (1 if c[6] == "+" else -1 if c[6] == "-" else 0)
                    if fmt == "gff"
                    else 0,
                }
            )
            if len(rows) >= limit:
                truncated = True
                break
    return rows, {
        "format": fmt,
        "records_shown": len(rows),
        "scanned_records": scanned,
        "limited": truncated,
        "limit": limit,
        "note": "Only selected window; no complete quality, genomic or source evaluation.",
    }


def reference_files(reference):
    from tool_contracts import probe

    p = Path(reference).resolve()
    if not p.is_file():
        raise ValueError("Select a local reference FASTA, plain or BGZF-compressed.")
    header = probe(p)
    name = p.name.lower()
    if name.endswith((".gz", ".bgz")):
        name = name.rsplit(".", 1)[0]
    compression = header["compression"]
    if header.get("header_error") or compression not in ("none", "bgzf"):
        raise ValueError("Reference must be an indexed plain or BGZF-compressed FASTA.")
    if header.get("sequence_format") != "FASTA":
        if not name.endswith((".fa", ".fasta", ".fna")):
            raise ValueError(
                "Select a local reference FASTA, plain or BGZF-compressed."
            )
        opener = gzip.open if compression == "bgzf" else Path.open
        with opener(p, "rb") as stream:
            if not stream.read(4096).lstrip().startswith(b">"):
                raise ValueError("The selected reference has no readable FASTA header.")
    fai = Path(str(p) + ".fai")
    if not fai.is_file():
        raise ValueError("Passender FASTA-Index fehlt: " + str(fai))
    files = {"reference": str(p), "fai": str(fai)}
    if compression == "bgzf":
        gzi = Path(str(p) + ".gzi")
        if not gzi.is_file():
            raise ValueError(
                "BGZF reference requires the matching .gzi index in addition to .fai."
            )
        with gzi.open("rb") as stream:
            count = stream.read(8)
            if len(count) != 8 or os.fstat(
                stream.fileno()
            ).st_size != 8 + 16 * int.from_bytes(count, "little"):
                raise ValueError("The reference GZI index is incomplete. Rebuild it.")
        files["gzi"] = str(gzi)
    return files


def reference_sequence(index, chrom):
    """Translate common chromosome spellings to names in the actual FASTA."""
    aliases = cram_reference.chromosome_aliases(chrom)
    alternatives = {}
    with Path(index).open("rb") as handle:
        for line in handle:
            name, _, rest = line.partition(b"\t")
            name = name.decode("utf-8", errors="replace")
            if name == chrom:
                alternatives = {name: rest}
                break
            if name in aliases:
                alternatives[name] = rest
    if not alternatives:
        raise ValueError(f"Chromosome {chrom} is absent from the selected FASTA index.")
    if len(alternatives) != 1:
        raise ValueError(
            f"Chromosome {chrom} is ambiguous in the FASTA index. Use the exact name."
        )
    name, fields = next(iter(alternatives.items()))
    try:
        length, offset, bases, width = map(int, fields.split(b"\t")[:4])
        if offset < 0 or bases < 1 or width < bases:
            raise ValueError("Invalid FASTA index offsets or line lengths.")
    except ValueError as error:
        raise ValueError(
            f"The FASTA index has invalid coordinates for {name}. Rebuild the FAI."
        ) from error
    return cram_reference.FastaSequence(name, length, offset, bases, width)


def clamp_reference_window(sequence, start, end, reference_size):
    if sequence.length < start:
        raise ValueError(
            f"The start position is beyond chromosome {sequence.name} ({sequence.length} bp)."
        )
    if reference_size is not None and sequence.end_offset > reference_size:
        raise ValueError(
            f"The FAI for {sequence.name} points outside the selected FASTA."
        )
    return {"chrom": sequence.name, "start": start, "end": min(end, sequence.length)}


def reference_window(index, chrom, start, end, reference_size=None):
    return clamp_reference_window(
        reference_sequence(index, chrom), start, end, reference_size
    )


TABIX_TRACKS = {
    ".vcf": ("VcfTabixAdapter", "vcfGzLocation"),
    ".bed": ("BedTabixAdapter", "bedGzLocation"),
    ".gff": ("Gff3TabixAdapter", "gffGzLocation"),
    ".gff3": ("Gff3TabixAdapter", "gffGzLocation"),
}
COMPRESSED_TEXT_TRACKS = tuple(
    extension + packing for extension in TABIX_TRACKS for packing in (".gz", ".bgz")
)


def track_index(path, selected):
    name = path.name.lower()
    suffixes = (
        (".bai", ".csi")
        if name.endswith(".bam")
        else (".crai",)
        if name.endswith(".cram")
        else (".tbi", ".csi")
        if name.endswith(COMPRESSED_TEXT_TRACKS)
        else ()
    )
    if selected:
        candidate = Path(selected)
        if candidate.suffix.lower() not in suffixes or not candidate.is_file():
            raise ValueError("Select an existing index matching the track format.")
        return candidate
    for full_name in (True, False):
        for suffix in suffixes:
            candidate = (
                Path(str(path) + suffix) if full_name else path.with_suffix(suffix)
            )
            if candidate.is_file():
                return candidate
    return None


def validate_crai(path, cram_size):
    """Check the first indexed slice without reading the whole index."""
    try:
        with path.open("rb") as source:
            compressed = source.read(2) == b"\x1f\x8b"
            source.seek(0)
            if compressed:
                with gzip.GzipFile(fileobj=source) as stream:
                    line = stream.readline(512)
            else:
                line = source.readline(512)
    except (OSError, EOFError, zlib.error) as error:
        raise ValueError(
            "The CRAI index is unreadable. Rebuild it for this CRAM."
        ) from error
    # A header-only CRAM can have an empty index even when both files are valid.
    if not line:
        return
    if len(line) == 512 or not re.fullmatch(
        rb"-?[0-9]+(?:\t[0-9]+){5}", line.rstrip(b"\r\n")
    ):
        raise ValueError("The selected CRAI is invalid. Rebuild it for this CRAM.")
    _, _, _, container, offset, length = map(int, line.split(b"\t"))
    if container < 26 or not length or container + offset + length > cram_size:
        raise ValueError(
            "The CRAI points outside this CRAM. Select its matching index."
        )


TRACK_INDEX_MAGIC = {".bai": b"BAI\x01", ".tbi": b"TBI\x01", ".csi": b"CSI\x01"}


def validate_track_index(path, cram_size):
    suffix = path.suffix.lower()
    if suffix == ".crai":
        validate_crai(path, cram_size)
        return
    expected = TRACK_INDEX_MAGIC[suffix]
    try:
        with path.open("rb") as source:
            prefix = source.read(4)
            if prefix.startswith(b"\x1f\x8b"):
                source.seek(0)
                with gzip.GzipFile(fileobj=source) as stream:
                    prefix = stream.read(4)
    except (OSError, EOFError, zlib.error) as error:
        raise ValueError(f"The {suffix[1:].upper()} index is unreadable.") from error
    if prefix != expected:
        raise ValueError(
            f"The selected file is not a readable {suffix[1:].upper()} index."
        )


def open_view_file(path):
    return open(
        path,
        "rb",
        opener=lambda name, flags: os.open(name, flags | getattr(os, "O_NONBLOCK", 0)),
    )


def file_revision(path):
    with open_view_file(path) as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("Viewer input must be a regular file.")
        return stat_revision(info)


def stat_revision(info):
    return [info.st_size, info.st_mtime_ns, info.st_dev, info.st_ino]


def track_config(path, urls, jbrowse=False):
    name = Path(path).name.lower()
    base = {"name": Path(path).name}
    if jbrowse:
        if name.endswith(".vcf"):
            adapter = {"type": "VcfAdapter", "vcfLocation": {"uri": urls["input"]}}
        elif name.endswith(COMPRESSED_TEXT_TRACKS):
            if "index" not in urls:
                raise ValueError(
                    "A compressed track requires a matching TBI or CSI index."
                )
            suffix = "." + name.rsplit(".", 2)[-2]
            adapter_type, location = TABIX_TRACKS[suffix]
            adapter = {
                "type": adapter_type,
                location: {"uri": urls["input"]},
                "index": {
                    "location": {"uri": urls["index"]},
                    "indexType": "CSI" if urls.get("index_kind") == "csi" else "TBI",
                },
            }
        elif name.endswith(".bam"):
            if "index" not in urls:
                raise ValueError("BAM requires BAI/CSI.")
            adapter = {
                "type": "BamAdapter",
                "bamLocation": {"uri": urls["input"]},
                "index": {
                    "location": {"uri": urls["index"]},
                    "indexType": "CSI" if urls.get("index_kind") == "csi" else "BAI",
                },
            }
        elif name.endswith(".cram"):
            if "index" not in urls:
                raise ValueError("CRAM requires CRAI.")
            adapter = {
                "type": "CramAdapter",
                "cramLocation": {"uri": urls["input"]},
                "craiLocation": {"uri": urls["index"]},
            }
        elif name.endswith((".gff", ".gff3")):
            adapter = {"type": "Gff3Adapter", "gffLocation": {"uri": urls["input"]}}
        elif name.endswith(".bed"):
            adapter = {"type": "BedAdapter", "bedLocation": {"uri": urls["input"]}}
        else:
            raise ValueError(
                "JBrowse supports VCF, indexed BAM/CRAM, BED and GFF3. Compressed feature tracks require BGZF and a matching index."
            )
        return dict(
            base,
            type="VariantTrack"
            if "Vcf" in adapter["type"]
            else "AlignmentsTrack"
            if adapter["type"] in ("BamAdapter", "CramAdapter")
            else "FeatureTrack",
            trackId="selected",
            assemblyNames=["local"],
            adapter=adapter,
        )
    if name.endswith((".bam", ".cram", ".vcf.gz", ".vcf.bgz")) and "index" not in urls:
        raise ValueError(
            "Select or provide a suitable index for BAM/CRAM or compressed VCF."
        )
    text_name = name.removesuffix(".gz").removesuffix(".bgz")
    fmt = (
        "vcf"
        if text_name.endswith(".vcf")
        else "bam"
        if name.endswith(".bam")
        else "cram"
        if name.endswith(".cram")
        else "bed"
        if text_name.endswith(".bed")
        else "gff3"
        if text_name.endswith((".gff", ".gff3"))
        else ""
    )
    if not fmt:
        raise ValueError("IGV adapter supports VCF, BAM, CRAM, BED or GFF.")
    return dict(
        base,
        format=fmt,
        url=urls["input"],
        **({"indexURL": urls["index"]} if "index" in urls else {"indexed": False}),
    )


def prepare(r):
    tool = r["tool"]
    person = r["person"]
    if tool not in LOCK or not installed(tool):
        raise ValueError("Werkzeug zuerst installieren / reparieren.")
    if not re.fullmatch("[A-Za-z0-9_-]+", person):
        raise ValueError("Invalid person.")
    p = Path(r["file"]).resolve()
    if not p.is_file():
        raise ValueError("Datensatzdatei fehlt.")
    source_root = (ROOT / "DNA_Archiv/01_Originaldownloads").resolve()
    if p.is_relative_to(source_root) and p.relative_to(source_root).parts[0] != person:
        raise ValueError(
            "According to the archive path, this file belongs to another person."
        )
    chrom = str(r.get("chrom", "1"))
    if not re.fullmatch("[A-Za-z0-9_.-]{1,80}", chrom):
        raise ValueError("Invalid chromosome name.")
    start = int(r.get("start", 1))
    end = int(r.get("end", 1000000))
    if start < 1 or end < start:
        raise ValueError("Specify valid genome window (1-based).")
    job = uuid.uuid4().hex
    folder = RUNS / job
    source = file_revision(p)
    manifest = {
        "id": job,
        "tool": tool,
        "version": LOCK[tool]["version"],
        "person": person,
        "created": now(),
        "input": str(p),
        "source_size": source[0],
        "source_mtime_ns": source[1],
        "region": {"chrom": chrom, "start": start, "end": end},
        "files": {"input": str(p)},
        "note": "View of a selected source file; original unchanged. No automatically merged master dataset.",
    }
    prefix = "/visual-run/" + job + "/"
    if tool in ("igvjs", "jbrowse"):
        alignment_format = p.suffix[1:].upper()
        name = p.name.lower()
        indexed_vcf = name.endswith((".vcf.gz", ".vcf.bgz"))
        indexed_text = indexed_vcf or (
            tool == "jbrowse" and name.endswith(COMPRESSED_TEXT_TRACKS)
        )
        if alignment_format in ("BAM", "CRAM") or indexed_text:
            from tool_contracts import probe

            header = probe(p)
            if indexed_text and (
                header["compression"] != "bgzf" or header.get("header_error")
            ):
                raise ValueError(
                    "Indexed tracks require readable BGZF data for TBI or CSI."
                )
            if indexed_vcf and not (header.get("format_version") or "").startswith(
                "VCFv"
            ):
                raise ValueError("The indexed track has no readable VCF header.")
            if not indexed_text and not (header.get("format_version") or "").startswith(
                alignment_format + " "
            ):
                raise ValueError(
                    f"The selected file does not have a readable {alignment_format} header."
                )
            if alignment_format == "CRAM":
                if header["compression"] != "none" or source[0] < 26:
                    raise ValueError(
                        "A viewer needs the original CRAM, without an extra compression layer or a truncated header."
                    )
                if tool == "jbrowse" and not header["format_version"].startswith(
                    ("CRAM 2.", "CRAM 3.")
                ):
                    raise ValueError(
                        f"JBrowse does not support {header['format_version']}. Use CRAM 2 or 3 for this viewer."
                    )
        ref = reference_files(r.get("reference", ""))
        manifest["files"].update(ref)
        reference_size = None if "gzi" in ref else Path(ref["reference"]).stat().st_size
        sequence = reference_sequence(ref["fai"], chrom)
        region = clamp_reference_window(sequence, start, end, reference_size)
        manifest["region"] = region
        chrom, start, end = region["chrom"], region["start"], region["end"]
        index = track_index(p, r.get("index", ""))
        if index:
            validate_track_index(index, source[0])
            manifest["files"]["index"] = str(index.resolve())
        manifest["file_revisions"] = {
            key: source if key == "input" else file_revision(path)
            for key, path in manifest["files"].items()
        }
        if tool == "jbrowse" and alignment_format == "CRAM" and index:
            manifest["note"] += " " + cram_reference.verify_reference(
                p, ref["reference"], sequence, ref.get("gzi")
            )
        urls = {k: prefix + "file/" + k for k in manifest["files"]}
        urls["index_kind"] = index.suffix[1:].lower() if index else ""
        if tool == "igvjs":
            config = {
                "reference": {
                    "id": "local",
                    "name": "Local reference (check assignment yourself)",
                    "fastaURL": urls["reference"],
                    "indexURL": urls["fai"],
                    **({"compressedIndexURL": urls["gzi"]} if "gzi" in urls else {}),
                },
                "locus": chrom + ":" + str(start) + "-" + str(end),
                "tracks": [track_config(p, urls)],
                "loadDefaultGenomes": False,
                "showGenomeWidget": False,
                "showIdeogram": False,
            }
        else:
            track = track_config(p, urls, True)
            display = {
                "VariantTrack": "LinearVariantDisplay",
                "AlignmentsTrack": "LinearAlignmentsDisplay",
                "FeatureTrack": "LinearBasicDisplay",
            }[track["type"]]
            config = {
                "configuration": {"disableAnalytics": True},
                "assemblies": [
                    {
                        "name": "local",
                        "sequence": {
                            "type": "ReferenceSequenceTrack",
                            "trackId": "reference",
                            "adapter": {
                                "type": "BgzipFastaAdapter"
                                if "gzi" in urls
                                else "IndexedFastaAdapter",
                                "fastaLocation": {"uri": urls["reference"]},
                                "faiLocation": {"uri": urls["fai"]},
                                **(
                                    {"gziLocation": {"uri": urls["gzi"]}}
                                    if "gzi" in urls
                                    else {}
                                ),
                            },
                        },
                    }
                ],
                "tracks": [track],
                "defaultSession": {
                    "name": "Local dataset",
                    "view": {
                        "id": "linear",
                        "type": "LinearGenomeView",
                        "tracks": [
                            {
                                "type": track["type"],
                                "configuration": "selected",
                                "displays": [
                                    {
                                        "type": display,
                                        "configuration": "selected-" + display,
                                    }
                                ],
                            }
                        ],
                    },
                },
            }
        atomic(folder / "config.json", config)
        if tool == "jbrowse":
            manifest["view_url"] = "/tool-assets/jbrowse/index.html?" + urlencode(
                {
                    "config": prefix + "config.json",
                    "assembly": "local",
                    "loc": f"{chrom}:{start}-{end}",
                    "tracks": "selected",
                }
            )
    else:
        rows, stats = records(
            p,
            chrom,
            start,
            end,
            limit=150
            if tool == "dnafeaturesviewer"
            else 2000
            if tool == "pycirclize"
            else 1000
            if tool == "pygenomeviz"
            else 20000,
        )
        manifest["stats"] = stats
        if not rows:
            raise ValueError(
                "No entries in the selected window. Check chromosome name and positions."
            )
        atomic(folder / "points.json", rows)
        if tool in ("pygenomeviz", "pycirclize", "dnafeaturesviewer"):
            spec = {
                "tool": tool,
                "folder": str(folder),
                "start": start,
                "end": end,
                "chrom": chrom,
                "rows": rows,
            }
            atomic(folder / "plot-request.json", spec)
            env = dict(
                os.environ,
                MPLCONFIGDIR=str(BASE / tool / "matplotlib"),
                PYTHONNOUSERSITE="1",
                MPLBACKEND="Agg",
            )
            proc = subprocess.run(
                [
                    str(plot_python(tool)),
                    str(
                        APP
                        / (
                            "visual_plot.py"
                            if tool == "pygenomeviz"
                            else "extended_plot.py"
                        )
                    ),
                    str(folder / "plot-request.json"),
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                env=env,
            )
            (folder / "plot.log").write_bytes(proc.stdout)
            if proc.returncode:
                raise ValueError(
                    "Diagramm fehlgeschlagen; siehe " + str(folder / "plot.log")
                )
    if "file_revisions" not in manifest:
        manifest["file_revisions"] = {"input": source}
    atomic(folder / "manifest.json", manifest)
    template = (APP / "visual-viewer.html").read_text(encoding="utf-8")
    (folder / "index.html").write_text(
        template.replace(
            "__RUN__", json.dumps(manifest, ensure_ascii=False).replace("<", "\\u003c")
        ),
        encoding="utf-8",
    )
    return {
        "path": prefix + "index.html",
        "folder": str(folder),
        "status": "Lokale Ansicht Preparing",
        "tool": tool,
    }


def serve(handler, head=False):
    """Only assets, generated runs and explicitly selected input files; supports byte ranges."""
    route = unquote(urlparse(handler.path).path)
    if not route.startswith(("/tool-assets/", "/visual-run/")):
        return False
    stream = None
    serving_body = False
    try:
        role = stamp = None
        parts = route.strip("/").split("/")
        if any(x in ("", "..", ".") or "\\" in x or ":" in x for x in parts):
            raise ValueError("Invalid path.")
        if parts[0] == "tool-assets":
            if len(parts) < 3 or parts[1] not in LOCK:
                raise ValueError("Werkzeug fehlt.")
            if any(x in ("venv", "temp") for x in parts[2:]):
                raise ValueError("Nicht freigegeben.")
            p = security_paths.contained(BASE, "/".join(parts[1:]))
        else:
            if len(parts) < 3 or not re.fullmatch("[a-f0-9]{32}", parts[1]):
                raise ValueError("Invalid view.")
            base = security_paths.contained(RUNS, parts[1])
            manifest = security_paths.contained(base, "manifest.json")
            with open_view_file(manifest) as manifest_file:
                raw = manifest_file.read(VIEW_MANIFEST_LIMIT + 1)
            if len(raw) > VIEW_MANIFEST_LIMIT:
                raise ValueError("View manifest exceeds the supported size.")
            m = json.loads(raw)
            if not isinstance(m, dict):
                raise ValueError("Invalid view manifest.")
            if len(parts) == 4 and parts[2] == "file":
                role = parts[3]
                stamp = m.get("file_revisions", {}).get(role)
                if stamp is None and role != "input":
                    raise ValueError("File revision missing; re-prepare view.")
                p = security_paths.input_file(m["files"][role])
            elif len(parts) == 3 and parts[2] in (
                "index.html",
                "config.json",
                "points.json",
                "plot.svg",
                "plot.png",
                "plot.pdf",
            ):
                p = security_paths.contained(base, parts[2])
            else:
                raise ValueError("Nicht freigegeben.")
        stream = open_view_file(p)
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("File missing.")
        if role is not None:
            current = stat_revision(info)
            if (stamp is not None and stamp != current) or (
                role == "input"
                and current[:2] != [m["source_size"], m["source_mtime_ns"]]
            ):
                raise ValueError("Source changed since launch; re-prepare view.")
        # The viewer is served over loopback. Stream assets in the same bounded
        # chunks as tracks instead of buffering and compressing each bundle.
        size = info.st_size
        first = 0
        last = size - 1
        range_value = handler.headers.get("Range")
        code = 200
        if range_value:
            match = re.fullmatch(r"bytes=(\d*)-(\d*)", range_value)
            if not match or not any(match.groups()):
                raise ValueError("Invalid byte range.")
            if match[1]:
                first = int(match[1])
                last = min(last, int(match[2])) if match[2] else last
            else:
                first = max(0, size - int(match[2]))
            code = 416 if first >= size or first > last else 206
        handler.send_response(code)
        content_type = (
            ASSET_CONTENT_TYPES.get(p.suffix.lower())
            if parts[0] == "tool-assets"
            else None
        )
        handler.send_header(
            "Content-Type",
            content_type
            or mimetypes.guess_type(p.name)[0]
            or "application/octet-stream",
        )
        handler.send_header(
            "Content-Length", "0" if code == 416 else str(max(0, last - first + 1))
        )
        handler.send_header("Accept-Ranges", "bytes")
        handler.send_header("Cache-Control", "no-store")
        handler.send_header("X-Content-Type-Options", "nosniff")
        # GenomeSpy's Vega expression compiler requires new Function. Enable only
        # on our generated GenomeSpy views/assets, with all network access self-only.
        expression = (
            " 'unsafe-eval'"
            if (parts[0] == "tool-assets" and parts[1] == "genomespy")
            or (parts[0] == "visual-run" and m.get("tool") == "genomespy")
            else ""
        )
        # JBrowse workers fetch local object URLs for rendering and its BGZF
        # decoder fetches embedded WebAssembly. No remote origin is needed.
        jbrowse_connect = (
            " blob: data:" if parts[:2] == ["tool-assets", "jbrowse"] else ""
        )
        handler.send_header(
            "Content-Security-Policy",
            "default-src 'self'; frame-src 'self' https://dna-assets.local; script-src 'self' https://dna-assets.local 'unsafe-inline' 'wasm-unsafe-eval'"
            + expression
            + "; connect-src 'self' https://dna-assets.local"
            + jbrowse_connect
            + "; style-src 'self' https://dna-assets.local 'unsafe-inline'; img-src 'self' https://dna-assets.local data: blob:; font-src 'self' https://dna-assets.local data:; worker-src 'self' blob:; object-src 'none'",
        )
        if parts[0] == "visual-run":
            handler.send_header(
                "Access-Control-Allow-Origin", "https://dna-assets.local"
            )
            handler.send_header(
                "Access-Control-Expose-Headers",
                "Content-Length, Content-Range, Accept-Ranges",
            )
        if code == 206:
            handler.send_header("Content-Range", f"bytes {first}-{last}/{size}")
        elif code == 416:
            handler.send_header("Content-Range", f"bytes */{size}")
        handler.end_headers()
        if not head and code != 416:
            serving_body = True
            stream.seek(first)
            remaining = last - first + 1
            while remaining > 0:
                data = stream.read(min(65536, remaining))
                if not data:
                    handler.close_connection = True
                    break
                handler.wfile.write(data)
                remaining -= len(data)
        return True
    except (BrokenPipeError, ConnectionResetError):
        return True
    except (ValueError, KeyError, OSError, TypeError, RecursionError):
        if serving_body:
            handler.close_connection = True
        else:
            handler.send_error(404)
        return True
    finally:
        if stream is not None:
            stream.close()


if __name__ == "__main__":
    try:
        action = sys.argv[1]
        result = (
            listing()
            if action == "list"
            else refresh()
            if action == "refresh"
            else install(sys.argv[2])
            if action == "install"
            else prepare(json.loads(Path(sys.argv[2]).read_text(encoding="utf-8-sig")))
            if action == "prepare"
            else None
        )
        if result is None:
            raise ValueError("Unbekannte Aktion.")
        print(json.dumps(result, ensure_ascii=False))
    except Exception as e:
        print(json.dumps({"error": str(e)}, ensure_ascii=False))
        sys.exit(1)
