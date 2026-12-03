"""Read upstream release channels for the whole declared suite; never install candidates.

Run with Python and packaging installed. GitHub uses the existing gh account. Only
public software metadata is sent: no runtime folders, profiles or references are read.
"""

import argparse
import ast
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import subprocess
import urllib.parse
import urllib.request
from defusedxml import ElementTree as ET
from defusedxml.common import DefusedXmlException

from packaging.version import InvalidVersion, Version


ROOT = Path(__file__).resolve().parents[1]
GITHUB = re.compile(r"https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)")
PIN = re.compile(
    r"(?<![\w.-])([A-Za-z0-9][A-Za-z0-9_.-]*)(?:\[[^\]\n]+\])?==([A-Za-z0-9_.+!-]+)"
)


def normalized(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def literal_assignment(path, name):
    """Inspect declarations without importing application modules or starting services."""
    for node in ast.parse(path.read_text(encoding="utf-8-sig")).body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == name
            for target in node.targets
        ):
            return ast.literal_eval(node.value)
    raise ValueError(f"Missing declaration {name}: {path.name}")


def inventory(root):
    app = root / "DNA_Software/Launcher"
    components = {}
    tools = literal_assignment(app / "on_demand.py", "TOOLS")

    def add(ecosystem, name, pin, location):
        key = ecosystem + ":" + (normalized(name) if ecosystem == "pypi" else name)
        row = components.setdefault(
            key, {"ecosystem": ecosystem, "name": name, "pins": [], "locations": []}
        )
        if pin and pin not in row["pins"]:
            row["pins"].append(pin)
        if location not in row["locations"]:
            row["locations"].append(location)
        return key

    lock = json.loads((app / "install-lock.json").read_text(encoding="utf-8-sig"))
    artifacts = []
    for item in lock["items"]:
        match = GITHUB.match(item.get("source", ""))
        # A download URL can identify the publisher when a source field is absent.
        match = match or GITHUB.match(item.get("url", ""))
        key = (
            add("github", match[1], item.get("version"), item["id"]) if match else None
        )
        artifacts.append(
            {
                "id": item["id"],
                "version": item.get("version"),
                "group": item.get("group"),
                "commit": item.get("commit"),
                "component": key,
                "source": item.get("source") or item.get("url"),
                "sha256": item.get("expected_sha256"),
            }
        )
    tool_rows = []
    for name, (source, artifact, route) in tools.items():
        match = GITHUB.match(source)
        key = add("github", match[1], None, "tool:" + name) if match else None
        tool_rows.append(
            {
                "id": name,
                "source": source,
                "component": key,
                "artifact": artifact,
                "route": route,
            }
        )
    platform_artifacts = json.loads((app / "windows-arm64-packages.json").read_bytes())
    for name, item in platform_artifacts.items():
        match = GITHUB.match(item.get("source", "")) or GITHUB.match(
            item.get("url", "")
        )
        if match:
            add("github", match[1], item.get("version"), "windows-arm64:" + name)

    # Explicit bounded source directories only. Never recurse into installed data.
    sources = [
        *root.glob("requirements*.txt"),
        *root.glob("requirements*.in"),
        *sorted((app / "Locks").glob("*.txt")),
        *sorted((root / "DNA_Software/Start").glob("*.txt")),
        *sorted((root / "DNA_Software/Start").glob("*Dockerfile")),
        app / "on_demand.py",
        app / "visual_tools.py",
        app / "document_reader.py",
        app / "document_translation.py",
        app / "local_ai_runtime.py",
    ]
    containers = []
    for path in sources:
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8-sig")
        rel = path.relative_to(root).as_posix()
        for match in PIN.finditer(text):
            # seqviz is an npm dependency also present in the PIP display table.
            if normalized(match[1]) == "yhaplo":
                # Installed from the checksum-pinned 23andMe source, not PyPI.
                continue
            add("npm" if match[1] == "seqviz" else "pypi", match[1], match[2], rel)
        if path.name.endswith("Dockerfile"):
            bases = re.findall(r"^FROM\s+(\S+)", text, re.MULTILINE)
            containers.append({"recipe": rel, "bases": bases})
    for path in (app / "visual-packages.json", app / "ai-packages.json"):
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        for name, item in data.items():
            if not isinstance(item, dict):
                continue
            kind = item.get("kind")
            if kind in ("pip", "npm"):
                add(
                    "pypi" if kind == "pip" else "npm",
                    item.get("package", name),
                    item.get("version"),
                    path.relative_to(root).as_posix(),
                )
            match = GITHUB.match(item.get("source", "")) or GITHUB.match(
                item.get("url", "")
            )
            if match:
                add(
                    "github",
                    match[1],
                    item.get("version"),
                    path.relative_to(root).as_posix(),
                )
    ai = json.loads((app / "ai-runtimes.json").read_text(encoding="utf-8-sig"))
    add(
        "github",
        "ggml-org/llama.cpp",
        ai["release"],
        "DNA_Software/Launcher/ai-runtimes.json",
    )
    # Compatibility builders pin public wheels by URL instead of pip syntax.
    for path in sorted((root / "DNA_Software/Start").glob("*.py")):
        text = path.read_text(encoding="utf-8-sig")
        for match in re.finditer(
            r"/([A-Za-z0-9_]+)-(\d+(?:\.\d+)+)-py3-none-any\.whl", text
        ):
            add("pypi", match[1], match[2], path.relative_to(root).as_posix())
    policy_path = root / "DNA_Software/Start/runtime-patches.json"
    if policy_path.is_file():
        for coordinate in json.loads(policy_path.read_bytes())["artifacts"]:
            group, artifact, version, *_classifier = coordinate.split(":")
            add(
                "maven",
                group + ":" + artifact,
                version,
                policy_path.relative_to(root).as_posix(),
            )
    # Host integrations and bundled service images are part of the scope even
    # though they are not installable genomics tools in on_demand.TOOLS.
    add("github", "libracoder/kiri", None, "local container host integration")
    compose = root / "DNA_Software/Start/containers-compose.yaml"
    services = re.findall(r"^\s+image:\s*(\S+)", compose.read_text(), re.MULTILINE)
    add(
        "github",
        "gramps-project/gramps-web-api",
        None,
        compose.relative_to(root).as_posix(),
    )
    add("github", "valkey-io/valkey", None, compose.relative_to(root).as_posix())
    package = root / "tools/quality/package.json"
    for name, pin in json.loads(package.read_text())["devDependencies"].items():
        add("npm", name, pin, "tools/quality/package.json")
    project = ET.parse(app / "DNAWorkbench.csproj")
    for item in project.findall(".//PackageReference"):
        add(
            "nuget",
            item.attrib["Include"],
            item.attrib["Version"],
            "DNA_Software/Launcher/DNAWorkbench.csproj",
        )
    # CI actions are pinned executable dependencies, too.
    for path in sorted((root / ".github/workflows").glob("*.yml")):
        text = path.read_text(encoding="utf-8-sig")
        for match in re.finditer(
            r"uses:\s*([\w.-]+/[\w.-]+)(?:/[\w./-]+)?@([\w.-]+)", text
        ):
            add("github", match[1], match[2], path.relative_to(root).as_posix())
        for match in GITHUB.finditer(text):
            add("github", match[1], None, path.relative_to(root).as_posix())
    return {
        "components": components,
        "tools": tool_rows,
        "artifacts": artifacts,
        "containers": containers,
        "service_images": services,
        "platform_artifacts": [
            {
                "id": name,
                "version": item.get("version"),
                "source": item.get("source") or item.get("url"),
                "sha256": item.get("expected_sha256"),
            }
            for name, item in platform_artifacts.items()
        ],
    }


def versioned(values):
    result = []
    for value in values:
        try:
            result.append((Version(value), value))
        except InvalidVersion:
            continue
    return sorted(result)


def channel_versions(values):
    ordered = versioned(values)
    stable = [
        raw
        for version, raw in ordered
        if not version.is_prerelease and not version.is_devrelease
    ]
    preview = [
        raw
        for version, raw in ordered
        if version.is_prerelease or version.is_devrelease
    ]
    return {
        "stable": stable[-1] if stable else None,
        "preview": preview[-1] if preview else None,
    }


def read_metadata(url):
    # Hosts/paths come from fixed registry endpoints and validated package names.
    validate_registry(url)
    request = urllib.request.Request(
        url, headers={"User-Agent": "DNA-Workbench-Upstream-Check/1"}
    )
    with urllib.request.build_opener(RegistryRedirect()).open(
        request, timeout=45
    ) as response:
        raw = response.read(24 * 1024 * 1024 + 1)
    if len(raw) > 24 * 1024 * 1024:
        raise ValueError("Registry response exceeds metadata limit")
    return raw


def read_json(url):
    return json.loads(read_metadata(url))


def validate_registry(url):
    parsed = urllib.parse.urlsplit(url)
    if (
        parsed.scheme != "https"
        or parsed.hostname
        not in {
            "pypi.org",
            "registry.npmjs.org",
            "api.nuget.org",
            "repo.maven.apache.org",
        }
        or parsed.username
        or parsed.password
        or parsed.port not in (None, 443)
    ):
        raise ValueError("Only the reviewed HTTPS package registries are allowed")


class RegistryRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        validate_registry(new_url)
        return super().redirect_request(request, fp, code, message, headers, new_url)


def github(gh, repo):
    def api(suffix, select=None):
        command = [gh, "api", "repos/" + repo + suffix]
        if select:
            command += ["--jq", select]
        call = subprocess.run(
            command, capture_output=True, text=True, encoding="utf-8", timeout=60
        )
        if call.returncode:
            raise RuntimeError("GitHub metadata unavailable: " + repo + suffix)
        return json.loads(call.stdout)

    window = (
        10
        if repo in {"astral-sh/python-build-standalone", "adoptium/temurin21-binaries"}
        else 100
    )
    releases = [
        row
        for row in api(
            f"/releases?per_page={window}",
            "[.[] | {tag_name,html_url,published_at,target_commitish,draft,prerelease}]",
        )
        if not row["draft"]
    ]
    stable = [row for row in releases if not row["prerelease"]]
    preview = [row for row in releases if row["prerelease"]]

    # Releases API is ordered by creation, not the numerical version. Keep both
    # dates and immutable target IDs; development is never called a tested release.
    def release(rows):
        if not rows:
            return None
        row = max(rows, key=lambda x: x.get("published_at") or "")
        return {
            key: row.get(key)
            for key in ("tag_name", "html_url", "published_at", "target_commitish")
        }

    # GitHub's recommended latest release avoids misidentifying a freshly
    # published maintenance release on an old major branch as an upgrade.
    if stable:
        recommended = api(
            "/releases/latest", "{tag_name,html_url,published_at,target_commitish}"
        )
    else:
        recommended = None
    head = api(
        "/commits?per_page=1",
        "[.[] | {sha,html_url,commit:{committer:.commit.committer}}]",
    )[0]
    tags = api("/tags?per_page=30")
    return {
        "stable": recommended,
        "preview": release(preview),
        "development": {
            "commit": head["sha"],
            "url": head["html_url"],
            "date": head["commit"]["committer"]["date"],
        },
        "recent_tags": [
            {"tag": row["name"], "commit": row["commit"]["sha"]} for row in tags
        ],
        "tag_channels": channel_versions(row["name"] for row in tags),
        "release_window": window,
        "source": "https://github.com/" + repo + "/releases",
    }


def query(row, gh):
    kind, name = row["ecosystem"], row["name"]
    quoted = urllib.parse.quote(name, safe="")
    if kind == "github":
        return github(gh, name)
    if kind == "pypi":
        url = "https://pypi.org/pypi/" + quoted + "/json"
        data = read_json(url)
        # Yanked-only releases must never be suggested as upgrade candidates.
        versions = [
            version
            for version, files in data["releases"].items()
            if files and any(not item.get("yanked", False) for item in files)
        ]
        return {
            **channel_versions(versions),
            "requires_python": data["info"].get("requires_python"),
            "latest_release_vulnerabilities": data.get("vulnerabilities", []),
            "source": url,
        }
    if kind == "npm":
        url = "https://registry.npmjs.org/" + quoted
        data = read_json(url)
        return {
            "dist_tags": data["dist-tags"],
            **channel_versions(data["versions"]),
            "source": url,
        }
    if kind == "nuget":
        url = "https://api.nuget.org/v3-flatcontainer/" + name.lower() + "/index.json"
        return {**channel_versions(read_json(url)["versions"]), "source": url}
    if kind == "maven":
        group, artifact = name.split(":")
        url = (
            "https://repo.maven.apache.org/maven2/"
            + group.replace(".", "/")
            + "/"
            + artifact
            + "/maven-metadata.xml"
        )
        metadata = ET.fromstring(read_metadata(url))
        versions = [
            item.text for item in metadata.findall("./versioning/versions/version")
        ]
        preview = [
            v for v in versions if re.search(r"alpha|beta|RC|SNAPSHOT|[.-]M\d", v, re.I)
        ]
        return {
            "stable": metadata.findtext("./versioning/release"),
            "latest": metadata.findtext("./versioning/latest"),
            "preview": preview[-1] if preview else None,
            "recent_versions": versions[-30:],
            "source": url,
        }
    raise ValueError("Unknown package ecosystem")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--inventory-only", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    data = inventory(root)
    data["checked_at"] = datetime.now(timezone.utc).isoformat()
    data["scope"] = (
        "Declared installable tools, download pins, Python lockfiles, browser packages, "
        "AI runtimes, NuGet, quality dependencies, CI actions and every local container recipe. "
        "Upstream metadata is not a vulnerability scan or a functional test. "
        "Container bases and data-only sources are inventoried; their updates need separate verification. "
        "No pins are changed, no binaries installed and no user data read."
    )
    errors = []
    if not args.inventory_only:
        gh = shutil.which("gh")
        if not gh:
            raise RuntimeError(
                "Install/authenticate GitHub CLI before checking GitHub sources"
            )
        with ThreadPoolExecutor(max_workers=6) as pool:
            futures = {
                pool.submit(query, row, gh): key
                for key, row in data["components"].items()
            }
            for future in as_completed(futures):
                key = futures[future]
                try:
                    data["components"][key]["upstream"] = future.result()
                except (
                    OSError,
                    ValueError,
                    RuntimeError,
                    subprocess.SubprocessError,
                    KeyError,
                    TypeError,
                    IndexError,
                    ET.ParseError,
                    DefusedXmlException,
                ) as error:
                    data["components"][key]["error"] = (
                        type(error).__name__ + ": " + str(error)
                    )
                    errors.append(key)
    data["errors"] = errors
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "tools": len(data["tools"]),
                "artifacts": len(data["artifacts"]),
                "container_recipes": len(data["containers"]),
                "components": len(data["components"]),
                "errors": errors,
                "output": str(args.output.resolve()),
            }
        )
    )
    return 2 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
