"""Start only the reviewed, local Gramps Web sandbox; never inspect family records."""

import argparse
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys

IMAGE = "ghcr.io/gramps-project/grampsweb@sha256:bf672745c0428ec37f398f51a89e07a0dabe4f2abc1038fd0952e358ae0228a3"
VALKEY = "valkey/valkey@sha256:2602ace2be6569bc2bbb06f873776516ab9089821525be34f4305c67eb9db02a"
CONTAINER_TMP = PurePosixPath("/", "tmp").as_posix()
FOLDERS = {
    "users": "/app/users",
    "index": "/app/indexdir",
    "thumbnails": "/app/thumbnail_cache",
    "cache": "/app/cache",
    "secret": "/app/secret",
    "database": "/home/gramps/.gramps/grampsdb",
    "media": "/app/media",
}


def data_paths(root):
    root = Path(root).resolve()
    base = root / "DNA_Software/Benutzerdaten/GrampsWeb"
    # The known legacy Benutzerdaten -> UserData alias may remain in place.
    legacy = root / "DNA_Software/Benutzerdaten"
    if (
        legacy.is_symlink() or getattr(legacy, "is_junction", lambda: False)()
    ) and legacy.resolve() != (root / "DNA_Software/UserData").resolve():
        raise ValueError("Unrecognized legacy Gramps data link")
    for path in [base, *(base / name for name in FOLDERS)]:
        if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
            raise ValueError("Gramps service directories must not be links")
    paths = {name: (base / name).resolve() for name in FOLDERS}
    if any(not p.is_relative_to(root) for p in paths.values()):
        raise ValueError("Gramps data link leaves the selected application folder")
    return paths


def prepare_data(root):
    """Create missing service folders; never chown, migrate or read existing records."""
    paths = data_paths(root)
    for path in paths.values():
        path.mkdir(parents=True, exist_ok=True)
        if not os.access(path, os.R_OK | os.W_OK | os.X_OK):
            raise ValueError(
                "Gramps data directory is not writable by the non-root service: "
                + str(path)
                + ". Existing ownership is preserved; no root fallback is allowed."
            )
    secret = paths["secret"] / "secret"
    if secret.is_symlink() or (secret.exists() and not os.access(secret, os.R_OK)):
        raise ValueError("Existing Gramps secret is not safely readable; retained")


def validate_config(config, root):
    """Reject host-network, privilege, mount and exposure changes before up."""
    services = config.get("services", {})
    if set(services) != {"grampsweb", "grampsweb-worker", "redis"}:
        raise ValueError("Unexpected Gramps service set")
    network = config.get("networks", {}).get("gramps-private", {})
    if (
        network.get("external")
        or network.get("driver_opts")
        or network.get("driver") not in (None, "bridge")
    ):
        raise ValueError("Gramps requires its dedicated bridge network")
    volumes = config.get("volumes", {})
    if (
        set(volumes) != {"gramps_tmp"}
        or any(volumes["gramps_tmp"].get(key) for key in ("external", "driver_opts"))
        or volumes["gramps_tmp"].get("driver") not in (None, "local")
    ):
        raise ValueError("Gramps temporary volume must remain local")
    expected = {str(path): FOLDERS[name] for name, path in data_paths(root).items()}
    for name, service in services.items():
        if service.get("image") != (VALKEY if name == "redis" else IMAGE):
            raise ValueError("Gramps image does not match the reviewed pin")
        if (
            service.get("read_only") is not True
            or set(service.get("cap_drop", [])) != {"ALL"}
            or set(service.get("security_opt", [])) != {"no-new-privileges:true"}
            or service.get("cap_add")
            or service.get("privileged")
            or service.get("devices")
            or service.get("pid")
            or service.get("ipc")
            or service.get("uts")
            or service.get("oom_kill_disable")
            or service.get("network_mode")
            or service.get("extra_hosts")
            or set(service.get("networks", {})) != {"gramps-private"}
            or not math.isfinite(float(service.get("cpus", 0)))
            or float(service.get("cpus", 0)) <= 0
            or int(service.get("mem_limit", 0)) <= 0
            or int(service.get("memswap_limit", 0)) != int(service.get("mem_limit", 0))
            or int(service.get("pids_limit", 0)) <= 0
        ):
            raise ValueError("Gramps isolation or resource limits were weakened")
        user = service.get("user", "")
        nofile = service.get("ulimits", {}).get("nofile", {})
        if not 0 < int(nofile.get("soft", 0)) <= int(nofile.get("hard", 0)):
            raise ValueError("Gramps file descriptor limits were weakened")
        if (name == "redis" and user != "valkey") or (
            name != "redis"
            and (
                len(user.split(":")) != 2
                or any(not part.isdigit() or int(part) == 0 for part in user.split(":"))
            )
        ):
            raise ValueError("Gramps services must not run as root")
        tmpfs = service.get("tmpfs", [])
        if name == "redis":
            expected_tmpfs = f"{CONTAINER_TMP}:rw,noexec,nosuid,nodev,size=16m"
        else:
            uid, gid = user.split(":")
            expected_tmpfs = (
                "/home/gramps/.gramps:rw,noexec,nosuid,nodev,size=64m,mode=0700,"
                + "uid="
                + uid
                + ",gid="
                + gid
            )
        if tmpfs != [expected_tmpfs]:
            raise ValueError("Unexpected writable system mount")
        if name != "redis":
            environment = service.get("environment", {})
            if (
                any(
                    environment.get(key) != value
                    for key, value in {
                        "GRAMPSHOME": "/home/gramps",
                        "GRAMPS_DATABASE_PATH": "/home/gramps/.gramps/grampsdb",
                    }.items()
                )
                or any(
                    int(environment.get(key, 0)) <= 0
                    for key in (
                        "GRAMPSWEB_MAX_CONTENT_LENGTH",
                        "GRAMPSWEB_MAX_MEDIA_ARCHIVE_UPLOAD_BYTES",
                        "GRAMPSWEB_MAX_THUMBNAIL_FILE_BYTES",
                        "GRAMPSWEB_PILLOW_MAX_IMAGE_PIXELS",
                    )
                )
                or json.loads(environment.get("GRAMPSWEB_TRUSTED_HOSTS", "[]"))
                != ["127.0.0.1", "localhost"]
                or json.loads(environment.get("GRAMPSWEB_CORS_ORIGINS", "[]"))
                != ["http://127.0.0.1:5055", "http://localhost:5055"]
            ):
                raise ValueError("Gramps HTTP/media safeguards were weakened")
        ports = service.get("ports", [])
        if name == "grampsweb":
            if len(ports) != 1 or any(
                ports[0].get(key) != value
                for key, value in {
                    "host_ip": "127.0.0.1",
                    "target": 5000,
                    "published": "5055",
                    "protocol": "tcp",
                }.items()
            ):
                raise ValueError("Gramps HTTP must bind only to 127.0.0.1:5055")
        elif ports:
            raise ValueError("Worker/broker ports must not be published")
        mounts = service.get("volumes", [])
        if name == "redis" and mounts:
            raise ValueError("The broker must not mount family data")
        seen = set()
        for mount in mounts:
            if mount.get("type") == "bind":
                source = str(Path(mount["source"]).resolve())
                if expected.get(source) != mount.get("target"):
                    raise ValueError("Unexpected Gramps host mount")
                seen.add(source)
            elif (
                mount.get("type") != "volume"
                or mount.get("source") != "gramps_tmp"
                or mount.get("target") != CONTAINER_TMP
            ):
                raise ValueError("Unexpected Gramps volume")
        if name != "redis" and seen != set(expected):
            raise ValueError("Gramps data mounts are incomplete")


def validate_runtime(containers):
    """Check actual daemon settings, not just accepted Compose syntax."""
    if len(containers) != 3:
        raise ValueError("Gramps did not start all three isolated services")
    found = set()
    swap_limited = True
    network_ids = set()
    for container in containers:
        service = (
            container["Config"].get("Labels", {}).get("com.docker.compose.service")
        )
        if (
            service not in {"grampsweb", "grampsweb-worker", "redis"}
            or service in found
        ):
            raise ValueError("Unexpected running Gramps service")
        found.add(service)
        host = container["HostConfig"]
        user = container["Config"].get("User", "")
        if user in ("", "0", "0:0", "root", "root:root") or (
            not host.get("ReadonlyRootfs")
            or set(host.get("CapDrop") or []) != {"ALL"}
            or "no-new-privileges:true" not in (host.get("SecurityOpt") or [])
            or host.get("Memory", 0) <= 0
            or host.get("NanoCpus", 0) <= 0
            or host.get("PidsLimit", 0) <= 0
        ):
            raise ValueError("Container host did not enforce required Gramps isolation")
        nofile = [
            limit for limit in host.get("Ulimits", []) if limit.get("Name") == "nofile"
        ]
        if len(nofile) != 1 or not 0 < nofile[0]["Soft"] <= nofile[0]["Hard"]:
            raise ValueError("Container host did not enforce file descriptor limits")
        ports = host.get("PortBindings") or {}
        if service == "grampsweb":
            binding = ports.get("5000/tcp") or []
            if (
                set(ports) != {"5000/tcp"}
                or len(binding) != 1
                or binding[0].get("HostIp") != "127.0.0.1"
            ):
                raise ValueError("Running Gramps HTTP port is not loopback-only")
        elif ports:
            raise ValueError("Running worker/broker publishes a host port")
        networks = container["NetworkSettings"].get("Networks", {})
        if len(networks) != 1:
            raise ValueError("Gramps has an unexpected running network")
        network_ids.update(n["NetworkID"] for n in networks.values())
        swap_limited &= host.get("MemorySwap") == host.get("Memory")
    if len(network_ids) != 1:
        raise ValueError("Gramps services do not share their isolated network")
    return swap_limited, network_ids.pop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    if sys.platform != "linux" or os.getuid() == 0:
        raise ValueError("Run this service setup as the local non-root Linux user")
    if root != Path(__file__).resolve().parents[2]:
        raise ValueError("Select the application folder containing this guard")
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("DOCKER_", "COMPOSE_", "DNA_GRAMPS_"))
    }
    env.update(
        DNA_GRAMPS_ROOT=str(root),
        DNA_GRAMPS_UID=str(os.getuid()),
        DNA_GRAMPS_GID=str(os.getgid()),
    )
    command = [
        "/usr/bin/docker",
        "--host",
        "unix:///run/docker-dna.sock",
        "compose",
        "--project-name",
        "dna-ssd",
        "--project-directory",
        str(root),
        "-f",
        str(Path(__file__).with_name("containers-compose.yaml")),
    ]
    check = subprocess.run(
        command + ["config", "--format", "json"],
        env=env,
        check=True,
        capture_output=True,
        timeout=30,
    )
    validate_config(json.loads(check.stdout), root)
    prepare_data(root)
    try:
        subprocess.run(
            command + ["up", "-d", "--force-recreate"], env=env, check=True, timeout=600
        )
        ids = (
            subprocess.run(
                command + ["ps", "-q"],
                env=env,
                check=True,
                capture_output=True,
                timeout=15,
            )
            .stdout.decode()
            .split()
        )
        if len(ids) != 3 or any(not re.fullmatch("[0-9a-f]{64}", item) for item in ids):
            raise ValueError("Could not identify all Gramps service containers")
        docker = command[:3]
        inspected = subprocess.run(
            docker + ["inspect", *ids],
            env=env,
            check=True,
            capture_output=True,
            timeout=15,
        )
        swap_limited, network_id = validate_runtime(json.loads(inspected.stdout))
        if not re.fullmatch("[0-9a-f]{64}", network_id):
            raise ValueError("Unexpected Gramps network identifier")
        network = subprocess.run(
            docker + ["network", "inspect", network_id],
            env=env,
            check=True,
            capture_output=True,
            timeout=15,
        )
        actual_network = json.loads(network.stdout)[0]
        if actual_network.get("Driver") != "bridge":
            raise ValueError("Gramps must use its dedicated bridge network")
    except Exception:
        try:
            subprocess.run(command + ["stop"], env=env, timeout=45, check=False)
        except (OSError, subprocess.TimeoutExpired):
            pass
        raise
    if not swap_limited:
        print(
            "Host cannot enforce container swap limits; host swap configuration is unchanged."
        )
    print("Gramps Web: local-only sandbox started; upstream package findings remain")


if __name__ == "__main__":
    main()
