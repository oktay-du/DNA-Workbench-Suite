"""Build local dependency repairs from checksum-pinned public originals.

Original archives are never modified. This module has no profile/reference access.
Only recipes shipped with the application can select replacement libraries.
"""

import argparse
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import struct
import subprocess
import tempfile
import urllib.parse
import urllib.request
import zipfile
import zlib


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def safe_name(name):
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name:
        raise ValueError("Invalid archive entry")
    return name


def no_links(path):
    for candidate in (path, *path.parents):
        if candidate.is_symlink() or getattr(candidate, "is_junction", lambda: False)():
            raise ValueError("Linked repair paths are not supported")


def policy_identity(policy, tool, builder_digest):
    recipe = policy["tools"][tool]
    coordinates = list(recipe.get("libraries", recipe.get("replacements", {}).values()))
    coordinates += list(recipe.get("additional_jars", {}).values())
    if recipe.get("backport"):
        patch = recipe["backport"]
        coordinates += [patch["source"], patch["compiler"], *patch["classpath"]]
    selected = {
        "tool": tool,
        "recipe": recipe,
        "builder_sha256": builder_digest,
        "artifacts": {c: policy["artifacts"][c] for c in sorted(set(coordinates))},
    }
    return hashlib.sha256(json.dumps(selected, sort_keys=True).encode()).hexdigest()


class PinnedRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        validate_url(new_url)
        return super().redirect_request(request, fp, code, message, headers, new_url)


def validate_url(url):
    parsed = urllib.parse.urlsplit(url)
    if (
        parsed.scheme != "https"
        or parsed.hostname != "repo.maven.apache.org"
        or parsed.username
        or parsed.password
        or parsed.port not in (None, 443)
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Repair libraries must use the pinned Maven Central host")


def library(spec, cache):
    no_links(cache)
    validate_url(spec["url"])
    digest = spec["sha256"]
    if not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError("Missing library checksum")
    cache.mkdir(parents=True, exist_ok=True)
    target = cache / (digest + ".jar")
    if target.is_symlink():
        raise ValueError("Linked repair library")
    if target.exists():
        if target.stat().st_size != spec["bytes"] or sha256(target) != digest:
            raise ValueError("Cached repair library checksum mismatch")
        return target
    fd, temporary = tempfile.mkstemp(prefix=".library-", dir=cache)
    try:
        with (
            os.fdopen(fd, "wb") as stream,
            urllib.request.build_opener(PinnedRedirect).open(
                spec["url"], timeout=60
            ) as response,
        ):
            remaining = spec["bytes"]
            while remaining:
                block = response.read(min(1024 * 1024, remaining))
                if not block:
                    raise ValueError("Truncated repair library")
                stream.write(block)
                remaining -= len(block)
            if response.read(1):
                raise ValueError("Repair library exceeds its pinned size")
            stream.flush()
            os.fsync(stream.fileno())
        if sha256(temporary) != digest:
            raise ValueError("Repair library checksum mismatch")
        # Two tools can request the same pinned library concurrently. Publish
        # without overwriting an existing file, then verify whichever won.
        try:
            os.link(temporary, target)
        except FileExistsError:
            no_links(target)
            if target.stat().st_size != spec["bytes"] or sha256(target) != digest:
                raise ValueError("Concurrent repair library checksum mismatch")
    finally:
        Path(temporary).unlink(missing_ok=True)
    return target


@contextlib.contextmanager
def locked(path):
    no_links(path)
    with path.open("a+b") as stream:
        if stream.tell() == 0:
            stream.write(b"1")
            stream.flush()
        stream.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(stream, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(stream, fcntl.LOCK_UN)


def relocate_class(data, source, destination):
    """Relocate constant-pool UTF8 names without changing instruction offsets."""
    if data[:4] != b"\xca\xfe\xba\xbe":
        raise ValueError("Invalid Java class")
    count = struct.unpack_from(">H", data, 8)[0]
    output = bytearray(data[:10])
    offset, index = 10, 1
    widths = {
        3: 4,
        4: 4,
        5: 8,
        6: 8,
        7: 2,
        8: 2,
        9: 4,
        10: 4,
        11: 4,
        12: 4,
        15: 3,
        16: 2,
        17: 4,
        18: 4,
        19: 2,
        20: 2,
    }
    while index < count:
        tag = data[offset]
        offset += 1
        output.append(tag)
        if tag == 1:
            size = struct.unpack_from(">H", data, offset)[0]
            value = data[offset + 2 : offset + 2 + size]
            offset += 2 + size
            for old, new in (
                (source, destination),
                (source.replace("/", "."), destination.replace("/", ".")),
            ):
                if re.fullmatch(rb"[A-Za-z0-9_$/;.<>:\[\]()^+\-]+", value):
                    value = value.replace(old.encode(), new.encode())
            if len(value) > 65535:
                raise ValueError("Relocated Java constant exceeds its format limit")
            output.extend(struct.pack(">H", len(value)))
            output.extend(value)
        else:
            width = widths.get(tag)
            if width is None:
                raise ValueError("Unsupported Java constant-pool tag")
            output.extend(data[offset : offset + width])
            offset += width
            if tag in (5, 6):
                index += 1
        index += 1
    output.extend(data[offset:])
    return bytes(output)


ROOTS = {
    "com.google.guava": ("com/google/common/", "com/google/thirdparty/"),
    "commons-beanutils": ("org/apache/commons/beanutils/",),
    "io.netty": (
        "io/netty/buffer/",
        "io/netty/channel/",
        "io/netty/handler/",
        "io/netty/resolver/",
        "io/netty/util/",
        "io/netty/bootstrap/",
    ),
    "com.fasterxml.jackson": ("com/fasterxml/jackson/",),
    "io.airlift": ("io/airlift/compress/",),
    "com.google.protobuf": ("com/google/protobuf/",),
    "net.minidev": ("net/minidev/",),
    "org.ow2.asm": ("org/objectweb/asm/",),
    "org.apache.kerby": ("org/apache/kerby/",),
    "org.apache.spark": ("org/apache/spark/", "org/sparkproject/"),
    "org.eclipse.jetty": ("org/eclipse/jetty/",),
    "org.apache.zookeeper": ("org/apache/zookeeper/",),
    "org.jline": ("org/jline/",),
}


def class_path(name):
    return re.sub(r"^META-INF/versions/[0-9]+/", "", name)


def merge_service(old, new):
    lines = dict.fromkeys((old + b"\n" + new).splitlines())
    return b"\n".join(line for line in lines if line.strip()) + b"\n"


def vendor_entry(archive, entry):
    # The input SHA is checked before this reader is used. Nextflow's official
    # executable JAR aliases resource ranges; parse bounded data and check CRC
    # instead of disabling zipfile's overlap checks for arbitrary archives.
    stream = archive.fp
    stream.seek(entry.header_offset)
    header = stream.read(30)
    if len(header) != 30 or header[:4] != b"PK\x03\x04":
        raise ValueError("Invalid vendor ZIP header")
    fields = struct.unpack("<4s5H3I2H", header)
    if fields[2] & 1 or fields[3] != entry.compress_type:
        raise ValueError("Unsupported vendor ZIP encoding")
    if entry.file_size > 512 * 1024**2 or entry.compress_size > 512 * 1024**2:
        raise ValueError("Vendor entry exceeds its review limit")
    stream.seek(fields[-2] + fields[-1], 1)
    compressed = stream.read(entry.compress_size)
    if len(compressed) != entry.compress_size:
        raise ValueError("Truncated vendor ZIP entry")
    if entry.compress_type == zipfile.ZIP_STORED:
        raw = compressed
    elif entry.compress_type == zipfile.ZIP_DEFLATED:
        decoder = zlib.decompressobj(-15)
        raw = decoder.decompress(compressed, entry.file_size + 1)
        if not decoder.eof:
            raise ValueError("Invalid vendor ZIP deflate stream")
    else:
        raise ValueError("Unsupported vendor ZIP compression")
    if len(raw) != entry.file_size or zlib.crc32(raw) != entry.CRC:
        raise ValueError("Vendor entry CRC/size check failed")
    return raw


def fat_jar(original, output, recipe, libraries, provenance):
    roots, metadata, additions = set(), set(), {}
    for coordinate in recipe["libraries"]:
        path = libraries[coordinate]
        group, artifact, _version, *_classifier = coordinate.split(":")
        matched = next(
            (v for k, v in ROOTS.items() if group == k or group.startswith(k + ".")),
            None,
        )
        if matched is None:
            raise ValueError("Unreviewed Java dependency family")
        roots.update(matched)
        metadata.add("META-INF/maven/" + group + "/" + artifact + "/")
        with zipfile.ZipFile(path) as jar:
            for entry in jar.infolist():
                name = safe_name(entry.filename)
                if entry.is_dir() or name.endswith("module-info.class"):
                    continue
                if name.startswith("META-INF/") and not name.startswith(
                    (
                        "META-INF/maven/",
                        "META-INF/services/",
                        "META-INF/native/",
                        "META-INF/versions/",
                    )
                ):
                    if any(
                        token in name.upper()
                        for token in ("LICENSE", "NOTICE", "COPYING")
                    ):
                        name = (
                            "META-INF/dna-security-notices/"
                            + coordinate.replace(":", "/")
                            + "/"
                            + name
                        )
                    elif name == "META-INF/io.netty.versions.properties":
                        pass
                    else:
                        continue
                raw = jar.read(entry)
                if (
                    coordinate.startswith("org.apache.spark:")
                    and name.startswith("META-INF/maven/")
                    and not name.startswith("META-INF/maven/org.apache.spark/")
                ):
                    # Preserve Spark's separate, relocated dependency inventory.
                    name = "org/sparkproject/" + name
                if (
                    name.startswith("META-INF/services/")
                    or name == "META-INF/io.netty.versions.properties"
                ):
                    additions[name] = merge_service(additions.get(name, b""), raw)
                else:
                    if name in additions and additions[name] != raw:
                        owner = next(
                            (
                                value
                                for prefix, value in recipe.get(
                                    "resource_owners", {}
                                ).items()
                                if name.startswith(prefix)
                            ),
                            None,
                        )
                        if owner and not coordinate.startswith(owner + ":"):
                            continue
                        if owner:
                            additions[name] = raw
                            continue
                        raise ValueError(
                            "Conflicting replacement dependency entries: " + name
                        )
                    additions[name] = raw
    relocations = recipe.get("relocations", [])
    for relocation in relocations:
        old, new = relocation["source"], relocation["target"]
        roots.add(new.rstrip("/") + "/")
        for name, raw in list(additions.items()):
            if name.startswith(old + "/"):
                relocated = new + name[len(old) :]
                additions[relocated] = (
                    relocate_class(raw, old, new) if name.endswith(".class") else raw
                )
        for name, raw in list(additions.items()):
            if name.startswith(
                "META-INF/maven/"
                + relocation.get("metadata_group", "com.fasterxml.jackson")
            ):
                additions[relocation["metadata_prefix"] + name] = raw
                metadata.add(
                    relocation["metadata_prefix"] + name.rsplit("/", 1)[0] + "/"
                )
    backport = recipe.get("backport")
    if backport:
        additions.update(compile_backport(backport, libraries))
    excluded = tuple(
        safe_name(prefix.rstrip("/")) + "/"
        for prefix in recipe.get("excluded_prefixes", [])
    )
    additions = {
        name: raw
        for name, raw in additions.items()
        if not name.startswith(excluded) and not class_path(name).startswith(excluded)
    }
    if excluded:
        provenance["restricted_profile"] = recipe["profile"]
        provenance["excluded_prefixes"] = list(excluded)
    with zipfile.ZipFile(original) as source:
        if any(
            re.fullmatch(r"META-INF/[^/]+\.(?:SF|RSA|DSA|EC)", n, re.I)
            for n in source.namelist()
        ):
            raise ValueError("Signed application JAR requires an upstream rebuild")
        prefix_size = min(entry.header_offset for entry in source.infolist())
        original.seek(0)
        prefix = original.read(prefix_size)
        with output.open("wb") as stream:
            stream.write(prefix)
        with zipfile.ZipFile(
            output, "a", zipfile.ZIP_DEFLATED, compresslevel=6
        ) as target:
            written = set()
            for entry in source.infolist():
                name = safe_name(entry.filename)
                if (
                    name in written
                    or name.startswith(excluded)
                    or class_path(name).startswith(excluded)
                    or name.startswith(tuple(metadata))
                    or class_path(name).startswith(tuple(roots))
                ):
                    continue
                if name == "META-INF/dna-workbench-security.json":
                    continue
                raw = vendor_entry(source, entry)
                if name in additions:
                    if name.startswith("META-INF/services/"):
                        additions[name] = merge_service(raw, additions[name])
                    continue
                target.writestr(entry, raw)
                written.add(name)
            for name, raw in sorted(additions.items()):
                target.writestr(name, raw)
            target.writestr(
                "META-INF/dna-workbench-security.json",
                json.dumps(provenance, sort_keys=True),
            )
    return bool(prefix)


def compile_backport(spec, libraries):
    """Keep Spark's old Guava ABI; bound its deserialization allocation locally."""
    java = os.environ.get("DNA_REPAIR_JAVA") or shutil.which("java")
    if not java or not Path(java).is_absolute():
        raise ValueError("A Java runtime is required for the reviewed source backport")
    with tempfile.TemporaryDirectory(prefix="dna-java-security-") as temporary:
        root = Path(temporary)
        with zipfile.ZipFile(libraries[spec["source"]]) as source:
            text = source.read(spec["member"]).decode("utf-8")
        if text.count(spec["old"]) != 1:
            raise ValueError("The upstream source no longer matches the backport")
        text = text.replace(spec["old"], spec["new"])
        source_file = root / Path(spec["member"]).name
        source_file.write_text(text, encoding="utf-8")
        output = root / "classes"
        output.mkdir()
        command = [
            java,
            "-jar",
            str(libraries[spec["compiler"]]),
            "-source",
            "8",
            "-target",
            "8",
            "-warn:none",
            "-classpath",
            os.pathsep.join(str(libraries[c]) for c in spec["classpath"]),
            "-d",
            str(output),
            str(source_file),
        ]
        result = subprocess.run(command, capture_output=True, timeout=120)
        if result.returncode:
            raise RuntimeError(
                "The reviewed Java source backport failed: "
                + result.stderr.decode(errors="replace")[-1500:]
            )
        additions = {}
        for path in output.rglob("*.class"):
            name = path.relative_to(output).as_posix()
            if not name.startswith(spec["class_prefix"]):
                raise ValueError("Unexpected source-backport output class")
            target = name.replace(spec["relocate_from"], spec["relocate_to"], 1)
            additions[target] = relocate_class(
                path.read_bytes(), spec["relocate_from"], spec["relocate_to"]
            )
        if not additions:
            raise ValueError("The source backport produced no classes")
        return additions


def build(policy_path, tool, original, store):
    policy_path, original, store = Path(policy_path), Path(original), Path(store)
    policy_bytes = policy_path.read_bytes()
    policy = json.loads(policy_bytes)
    if policy.get("schema") != 1:
        raise ValueError("Unsupported repair policy")
    recipe = policy["tools"][tool]
    if sha256(original) != recipe["input_sha256"]:
        raise ValueError("Original tool does not match the reviewed repair recipe")
    builder_digest = sha256(__file__)
    identity = policy_identity(policy, tool, builder_digest)
    no_links(store.absolute())
    destination = store.resolve() / safe_name(tool) / identity
    no_links(destination)
    destination.mkdir(parents=True, exist_ok=True)
    target = destination / safe_name(recipe["output_name"])
    marker = destination / "receipt.json"
    no_links(target)
    no_links(marker)
    with locked(destination / "repair.lock"):
        if target.exists() and marker.exists():
            receipt = json.loads(marker.read_bytes())
            if (
                receipt["policy_sha256"] != identity
                or sha256(target) != receipt["output_sha256"]
            ):
                raise ValueError("Prepared repair integrity check failed")
            return target
        coordinates = recipe.get(
            "libraries", list(recipe.get("replacements", {}).values())
        )
        coordinates = list(coordinates)
        coordinates += list(recipe.get("additional_jars", {}).values())
        if recipe.get("backport"):
            patch = recipe["backport"]
            coordinates.extend(
                [patch["source"], patch["compiler"], *patch["classpath"]]
            )
        libraries = {
            c: library(policy["artifacts"][c], store / "libraries")
            for c in dict.fromkeys(coordinates)
        }
        provenance = {
            "builder_sha256": builder_digest,
            "tool": tool,
            "policy_sha256": identity,
            "original_sha256": recipe["input_sha256"],
            "libraries": {c: policy["artifacts"][c]["sha256"] for c in libraries},
        }
        fd, temporary = tempfile.mkstemp(
            prefix=".repair-",
            suffix=".zip" if recipe["kind"] == "nested-jars" else ".jar",
            dir=destination,
        )
        os.close(fd)
        temporary = Path(temporary)
        try:
            if recipe["kind"] == "nested-jars":
                with (
                    zipfile.ZipFile(original) as source,
                    zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as output,
                ):
                    missing = set(recipe["replacements"]) - set(source.namelist())
                    if missing:
                        raise ValueError("The original distribution layout changed")
                    for entry in source.infolist():
                        name = safe_name(entry.filename)
                        replacement = recipe["replacements"].get(name)
                        output.writestr(
                            entry,
                            libraries[replacement].read_bytes()
                            if replacement
                            else source.read(entry),
                        )
                    for name, coordinate in recipe.get("additional_jars", {}).items():
                        if name in source.namelist():
                            raise ValueError(
                                "An additional library already exists in the vendor archive"
                            )
                        output.writestr(
                            safe_name(name), libraries[coordinate].read_bytes()
                        )
                executable = False
            else:
                with contextlib.ExitStack() as stack:
                    if recipe.get("member"):
                        source = stack.enter_context(zipfile.ZipFile(original))
                        data = source.read(recipe["member"])
                        stream = io.BytesIO(data)
                    else:
                        stream = stack.enter_context(original.open("rb"))
                    executable = fat_jar(
                        stream, temporary, recipe, libraries, provenance
                    )
            forbidden = tuple(recipe.get("forbidden_class_tokens", []))
            if forbidden:
                with zipfile.ZipFile(temporary) as package:
                    if any(
                        name.endswith(".class")
                        and any(token in "/" + class_path(name) for token in forbidden)
                        for name in package.namelist()
                    ):
                        raise ValueError(
                            "Restricted profile still contains a disabled library"
                        )
            if recipe.get("backport"):
                verify_backport(recipe["backport"], libraries, temporary)
                provenance["backport_regression"] = (
                    "bounded-map-deserialization-64m:passed"
                )
            os.chmod(temporary, 0o755 if executable else 0o644)
            digest = sha256(temporary)
            os.replace(temporary, target)
            receipt = dict(provenance, output_sha256=digest)
            marker_temporary = marker.with_suffix(".part")
            no_links(marker_temporary)
            marker_temporary.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
            os.replace(marker_temporary, marker)
        finally:
            temporary.unlink(missing_ok=True)
        return target


def verify_backport(spec, libraries, jar):
    """Verify the actual relocated class before publishing each locally built JAR."""
    java = os.environ.get("DNA_REPAIR_JAVA") or shutil.which("java")
    if not java or not Path(java).is_absolute():
        raise ValueError("The Java backport validation requires a Java runtime")
    source = """import java.io.*;
import java.util.concurrent.ConcurrentMap;
public class DnaGuavaAllocationCheck {
 static class Input extends ObjectInputStream {
  boolean replaced=false;
  Input(InputStream in) throws IOException {super(in);}
  public int readInt() throws IOException {
   int value=super.readInt();
   if (!replaced) {replaced=true;return Integer.MAX_VALUE;}
   return value;
  }
 }
 public static void main(String[] args) throws Exception {
  org.sparkproject.guava.collect.MapMaker maker=new org.sparkproject.guava.collect.MapMaker();
  ConcurrentMap<Object,Object> map=maker.weakKeys().makeMap();
  String key=new String("synthetic-key");map.put(key,"synthetic-value");
  ByteArrayOutputStream data=new ByteArrayOutputStream();
  try(ObjectOutputStream out=new ObjectOutputStream(data)){out.writeObject(map);}
  try(Input in=new Input(new ByteArrayInputStream(data.toByteArray()))){
   Object restored=in.readObject();
   if(!in.replaced || !(restored instanceof ConcurrentMap) || ((ConcurrentMap<?,?>)restored).size()!=1)
    throw new AssertionError("Map proxy was not exercised");
  }
 }
}"""
    with tempfile.TemporaryDirectory(prefix="dna-java-security-check-") as temporary:
        root = Path(temporary)
        path = root / "DnaGuavaAllocationCheck.java"
        path.write_text(source, encoding="utf-8")
        subprocess.run(
            [
                java,
                "-jar",
                str(libraries[spec["compiler"]]),
                "-source",
                "8",
                "-target",
                "8",
                "-warn:none",
                "-classpath",
                str(jar),
                "-d",
                str(root),
                str(path),
            ],
            check=True,
            capture_output=True,
            timeout=120,
        )
        subprocess.run(
            [
                java,
                "-Xmx64m",
                "-cp",
                str(jar) + os.pathsep + str(root),
                "DnaGuavaAllocationCheck",
            ],
            check=True,
            capture_output=True,
            timeout=30,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--policy", type=Path, default=Path(__file__).with_name("runtime-patches.json")
    )
    parser.add_argument(
        "--tool", required=True, choices=("pharmcat", "gatk", "igv", "nextflow")
    )
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--store", type=Path, required=True)
    args = parser.parse_args()
    print(build(args.policy, args.tool, args.input, args.store))


if __name__ == "__main__":
    main()
