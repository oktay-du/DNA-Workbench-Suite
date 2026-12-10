"""Local, version-bound repairs for managed tools; never scans profiles or references."""

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile
import threading
import time
import zipfile

import security_paths

ROOT = Path(__file__).resolve().parents[2]
START = ROOT / "DNA_Software/Start"
POLICY = START / "runtime-patches.json"
TOOLS = {"pharmcat", "gatk", "igv", "nextflow"}
LOCK = threading.RLock()
THREAD = None
METADATA_LIMIT = 256 * 1024


def backend():
    spec = importlib.util.spec_from_file_location(
        "dna_runtime_patch", START / "runtime_patch.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def policy():
    return json.loads(POLICY.read_bytes())


def identity(tool):
    helper = backend()
    return helper.policy_identity(
        policy(), tool, helper.sha256(START / "runtime_patch.py")
    )


def state_path():
    return security_paths.contained(
        ROOT, "DNA_Software/UserData/Launcher/runtime-security.json"
    )


def read_metadata(path):
    with path.open("rb") as stream:
        raw = stream.read(METADATA_LIMIT + 1)
    if len(raw) > METADATA_LIMIT:
        raise ValueError("Runtime repair metadata exceeds the supported size.")
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError("Invalid runtime repair metadata.")
    return value


def status():
    try:
        value = read_metadata(state_path())
        if value.get("schema") == 1 and isinstance(value.get("tools"), dict):
            value["tools"] = {
                tool: row
                for tool, row in value["tools"].items()
                if isinstance(row, dict)
            }
            return value
    except (OSError, ValueError, RecursionError):
        pass
    return {"schema": 1, "tools": {}}


def record(tool, **values):
    with LOCK:
        path = state_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with backend().locked(path.with_suffix(".lock")):
            data = status()
            row = data.setdefault("tools", {}).setdefault(tool, {})
            row.update(values, checked_at=int(time.time()))
            temporary = path.with_suffix(".part")
            backend().no_links(temporary)
            temporary.write_bytes(json.dumps(data, indent=2).encode())
            os.replace(temporary, path)


def cached(tool, *, verify=False):
    recipe = policy()["tools"][tool]
    policy_digest = identity(tool)
    relative = "DNA_Software/Tools/Security/" + tool + "/" + policy_digest + "/"
    output = security_paths.contained(ROOT, relative + recipe["output_name"])
    marker = security_paths.contained(ROOT, relative + "receipt.json")
    if not output.is_file() or not marker.is_file():
        return None
    try:
        receipt = read_metadata(marker)
    except (OSError, ValueError, RecursionError):
        return None
    expected = receipt.get("output_sha256")
    if (
        receipt.get("policy_sha256") != policy_digest
        or not isinstance(expected, str)
        or not re.fullmatch(r"[a-f0-9]{64}", expected)
    ):
        return None
    if verify and backend().sha256(output) != expected:
        raise ValueError("Prepared tool security repair changed on disk")
    return output


def prepared(tool):
    import on_demand

    with LOCK:
        recipe = policy()["tools"][tool]
        original = on_demand.fetch(recipe["artifact_id"])
        store = security_paths.contained(ROOT, "DNA_Software/Tools/Security")
        store.mkdir(parents=True, exist_ok=True)
        if recipe.get("backport") and os.name == "nt":
            runtime = ROOT / "DNA_Software/Windows/Java21" / on_demand.JAVA_VERSION
            choices = list(runtime.glob("*/bin/java.exe"))
            if not choices:
                on_demand.install("java-windows")
                choices = list(runtime.glob("*/bin/java.exe"))
            if len(choices) != 1:
                raise ValueError(
                    "The pinned Java runtime is required for the local repair"
                )
            previous = os.environ.get("DNA_REPAIR_JAVA")
            try:
                os.environ["DNA_REPAIR_JAVA"] = str(choices[0])
                result = backend().build(POLICY, tool, original, store)
            finally:
                if previous is None:
                    os.environ.pop("DNA_REPAIR_JAVA", None)
                else:
                    os.environ["DNA_REPAIR_JAVA"] = previous
        else:
            result = backend().build(POLICY, tool, original, store)
        record(tool, policy=identity(tool), prepared=True, error="")
        return result


def wrapper_bytes(tool):
    import on_demand
    import portable_paths
    import system_tools

    if os.name == "nt":
        if not on_demand.linux_state()["running"]:
            return None
        path = "/opt/dna/bin/" + tool
        args = [
            system_tools.windows_executable("wsl.exe"),
            "-d",
            portable_paths.distro_name(ROOT),
            "-u",
            "dna",
            "--",
            "cat",
            "--",
            path,
        ]
        result = subprocess.run(
            args,
            capture_output=True,
            timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return result.stdout if result.returncode == 0 else None
    if tool == "nextflow":
        path = on_demand.native_nextflow_path()
    else:
        path = ROOT / "DNA_Software/Linux/bin" / tool
    return path.read_bytes() if path.is_file() else None


def active(tool, *, verify=False):
    """Check only managed launchers, not unrelated host installations."""
    if tool not in TOOLS:
        return True
    row = status()["tools"].get(tool, {})
    if row.get("policy") != identity(tool) or not row.get("active"):
        return False
    if not verify:
        return True
    output = cached(tool, verify=True)
    if output is None:
        return False
    if row.get("backend") == "kiri":
        import system_tools

        return (
            tool == "nextflow"
            and system_tools.kiri_sequence_tool("nextflow") is not None
        )
    if tool == "igv":
        with zipfile.ZipFile(output) as source:
            recipe = policy()["tools"][tool]
            for name in {**recipe["replacements"], **recipe.get("additional_jars", {})}:
                target = security_paths.contained(
                    ROOT, "DNA_Software/Windows/IGV/" + name
                )
                if (
                    not target.is_file()
                    or backend().sha256(target)
                    != hashlib.sha256(source.read(name)).hexdigest()
                ):
                    return False
        return True
    raw = wrapper_bytes(tool)
    return raw is not None and hashlib.sha256(raw).hexdigest() == row.get(
        "launcher_sha256"
    )


def mark_installed(tool):
    if tool not in TOOLS:
        return
    with LOCK:
        output = cached(tool, verify=True)
        if output is None:
            raise ValueError("Tool installation did not activate a reviewed repair")
        raw = wrapper_bytes(tool) if tool != "igv" else b""
        if raw is None and tool == "nextflow":
            import system_tools

            if system_tools.kiri_sequence_tool("nextflow"):
                record(
                    tool, policy=identity(tool), active=True, backend="kiri", error=""
                )
                return
        if raw is None:
            raise ValueError("The managed tool launcher is unavailable after repair")
        if tool in {"gatk", "pharmcat"}:
            import on_demand

            if on_demand.linux_path(output).encode() not in raw:
                raise ValueError("The tool launcher still refers to an unrepaired JAR")
        if tool == "nextflow" and hashlib.sha256(raw).hexdigest() != backend().sha256(
            output
        ):
            raise ValueError("The Nextflow launcher is not the repaired version")
        record(
            tool,
            policy=identity(tool),
            active=True,
            backend="host",
            launcher_sha256=hashlib.sha256(raw).hexdigest(),
            error="",
        )
        if not active(tool, verify=True):
            record(tool, active=False)
            raise ValueError("The installed tool repair could not be verified")


def repair(tool):
    import on_demand

    if tool not in TOOLS:
        raise ValueError("Unknown local security repair")
    if tool == "igv" and os.name != "nt":
        raise ValueError(
            "This IGV repair targets the managed Windows archive; update the host IGV package separately"
        )
    with LOCK:
        if (
            tool in {"gatk", "pharmcat"}
            and on_demand.uses_host_tool_packages()
            and on_demand.host_tool_available(tool)
            and wrapper_bytes(tool) is None
        ):
            return host_managed(tool)
        if active(tool, verify=True):
            return {"tool": tool, "state": "verified"}
        record(tool, active=False, error="", state="repairing")
        try:
            if (
                tool == "igv"
                and (ROOT / "DNA_Software/Windows/IGV/IGV_2.19.9/lib/igv.jar").is_file()
            ):
                repair_igv_libraries()
                mark_installed(tool)
            else:
                check_launcher(tool)
                on_demand.install(tool)
            record(tool, state="verified")
        except Exception as error:
            record(tool, active=False, state="blocked", error=str(error))
            raise
        return {"tool": tool, "state": "verified"}


def host_managed(tool):
    """Keep package-manager installations usable without claiming a local patch."""
    record(
        tool,
        active=False,
        state="host-managed",
        error="Update this host-owned installation with its package manager; no suite repair was applied.",
    )
    return {"tool": tool, "state": "host-managed"}


def check_launcher(tool):
    """Preserve unrecognized local launcher customizations during automatic repair."""
    import on_demand

    raw = wrapper_bytes(tool)
    if raw is None:
        return
    digest = hashlib.sha256(raw).hexdigest()
    if digest == status()["tools"].get(tool, {}).get("launcher_sha256"):
        return
    recipe = policy()["tools"][tool]
    known = {recipe["input_sha256"], *recipe.get("legacy_sha256", [])}
    if tool == "nextflow" and digest in known:
        return
    if tool == "gatk":
        bodies = [
            'exec /usr/bin/java -jar /opt/dna/tools/gatk-4.7.0.0/gatk-package-4.7.0.0-local.jar "$@"'
        ]
    else:
        item = next(
            i for i in on_demand.LOCK["items"] if i["id"] == recipe["artifact_id"]
        )
        paths = [ROOT / item["relative_path"]]
        if tool == "nextflow":
            paths.append(ROOT / "DNA_Software/Downloads/Nextflow/nextflow-26.10.7-dist")
        bodies = [
            ("exec java -jar " if tool == "pharmcat" else "exec ")
            + shlex.quote(on_demand.linux_path(path))
            + ' "$@"'
            for path in paths
        ]
    if raw not in {("#!/usr/bin/env bash\n" + body + "\n").encode() for body in bodies}:
        raise ValueError(
            "Managed launcher has unrecognized local changes; automatic repair stopped"
        )


def repair_igv_libraries():
    import on_demand

    recipe = policy()["tools"]["igv"]
    original = on_demand.fetch(recipe["artifact_id"])
    output = prepared("igv")
    # Preserve user JVM options and other files: replace only the reviewed JARs.
    with zipfile.ZipFile(original) as before, zipfile.ZipFile(output) as after:
        changes = []
        for name in {**recipe["replacements"], **recipe.get("additional_jars", {})}:
            target = security_paths.contained(ROOT, "DNA_Software/Windows/IGV/" + name)
            if not target.is_file() and name not in recipe.get("additional_jars", {}):
                raise ValueError("Managed IGV library is missing")
            old = before.read(name) if name in before.namelist() else None
            new = after.read(name)
            digest = backend().sha256(target) if target.is_file() else None
            if digest == hashlib.sha256(new).hexdigest():
                continue
            if digest != (hashlib.sha256(old).hexdigest() if old is not None else None):
                raise ValueError(
                    "IGV library has unrecognized local changes; original retained"
                )
            changes.append((target, new))
        for target, new in changes:
            fd, temporary = tempfile.mkstemp(prefix=".security-", dir=target.parent)
            try:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(new)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temporary, target)
            finally:
                Path(temporary).unlink(missing_ok=True)


def ensure_action(task):
    """Run from the job worker after preview, before any external tool executes."""
    import on_demand
    import system_tools

    mapping = {
        "pharmcat": "pharmcat",
        "gatk_validate": "gatk",
        "sarek": "nextflow",
        "pgs": "nextflow",
        "deepvariant": "deepvariant",
    }
    tool = (
        "igv"
        if os.name == "nt"
        and task.get("action") == "launch"
        and task.get("core") == "IGV"
        else mapping.get(task.get("action"))
    )
    if tool is None:
        return
    if tool == "igv":
        repair(tool)
        return
    # Match Job.run's route selection: a working GPU route has priority, then
    # the native/WSL installation, then Kiri. Do not repair a different engine.
    if tool == "deepvariant" and system_tools.windows_deepvariant_gpu():
        return
    if on_demand.status(task["id"], allow_kiri=False)["ready"]:
        if tool != "deepvariant":
            repair(tool)
        return
    route_name = "gatk_validate" if tool == "gatk" else tool
    # A newly versioned managed image contains the same repair recipe. It does
    # not need an unrelated host JAR installation as well.
    if tool != "igv" and system_tools.kiri_sequence_tool(route_name):
        if tool == "nextflow":
            prepared(tool)
        return
    local = system_tools.kiri_docker() if tool != "igv" else None
    if local:
        image, recipe = {
            "gatk": (system_tools.KIRI_GATK_IMAGE, "kiri-gatk.Dockerfile"),
            "pharmcat": (system_tools.KIRI_PHARMCAT_IMAGE, "kiri-pharmcat.Dockerfile"),
            "nextflow": (system_tools.KIRI_NEXTFLOW_IMAGE, "kiri-nextflow.Dockerfile"),
            "deepvariant": (
                system_tools.KIRI_DEEPVARIANT_IMAGE,
                "kiri-deepvariant.Dockerfile",
            ),
        }[tool]
        on_demand.install_kiri_image(*local, recipe, image, START)
        if not system_tools.kiri_sequence_tool(route_name):
            raise ValueError("The repaired container is unavailable on this computer")
        if tool == "nextflow":
            prepared(tool)
        return
    if tool == "deepvariant":
        on_demand.install(tool)
    else:
        repair(tool)


def update_installed_images():
    """Rebuild only known previous managed images on an already available host."""
    import on_demand
    import system_tools

    local = system_tools.kiri_docker()
    if not local:
        return
    prefix, environment = local
    result = subprocess.run(
        [*prefix, "image", "ls", "--format", "{{.Repository}}:{{.Tag}}"],
        env=environment,
        capture_output=True,
        timeout=15,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode:
        return
    installed = set(result.stdout.decode("utf-8", errors="replace").splitlines())
    images = {
        "gatk": system_tools.KIRI_GATK_IMAGE,
        "pharmcat": system_tools.KIRI_PHARMCAT_IMAGE,
        "nextflow": system_tools.KIRI_NEXTFLOW_IMAGE,
        "deepvariant": system_tools.KIRI_DEEPVARIANT_IMAGE,
        "vep": system_tools.KIRI_VEP_IMAGE,
        "alignment-qc": system_tools.KIRI_ALIGNMENT_IMAGE,
    }
    for tool, image in images.items():
        previous = {
            "dna-workbench/" + tool + ":" + version
            for version in ("security-20261203", "security-1.0.11", "security-1.0.12")
        }
        if not (previous & installed) or image in installed:
            continue
        record(tool, active=False, state="repairing", image=image, error="")
        try:
            on_demand.install_kiri_image(
                *local, f"kiri-{tool}.Dockerfile", image, START
            )
            record(tool, active=True, state="prepared-image", image=image)
        except Exception as error:
            record(tool, active=False, state="blocked", image=image, error=str(error))


def startup():
    """Check installed managed tools only. Never starts WSL or imports DNA."""
    for tool in sorted(TOOLS):
        if tool == "igv" and os.name != "nt":
            continue
        try:
            installed = (
                (ROOT / "DNA_Software/Windows/IGV/IGV_2.19.9/lib/igv.jar").is_file()
                if tool == "igv"
                else wrapper_bytes(tool) is not None
            )
            if installed:
                repair(tool)
        except Exception as error:
            record(tool, active=False, state="blocked", error=str(error))
    try:
        update_installed_images()
    except Exception as error:
        record("containers", active=False, state="blocked", error=str(error))


def start_in_background():
    global THREAD
    if THREAD is None or not THREAD.is_alive():
        THREAD = threading.Thread(target=startup, name="tool-security", daemon=True)
        THREAD.start()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repair", choices=sorted(TOOLS))
    args = parser.parse_args()
    print(json.dumps(repair(args.repair) if args.repair else status()))


if __name__ == "__main__":
    main()
