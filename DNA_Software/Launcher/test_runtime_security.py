"""Synthetic integrity and activation regressions; no vendor download or DNA input."""

import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import copy
import unittest
from unittest.mock import patch
import zipfile

import runtime_security

START = Path(__file__).resolve().parents[1] / "Start"


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, START / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


builder = load("test_local_runtime_builder", "runtime_patch.py")
compat = load("test_deepvariant_compat", "deepvariant_compat.py")
gramps_guard = load("test_gramps_guard", "gramps_web_guard.py")


def archive(entries, prefix=b""):
    stream = io.BytesIO(prefix)
    stream.seek(len(prefix))
    with zipfile.ZipFile(stream, "a", zipfile.ZIP_DEFLATED) as output:
        for name, value in entries.items():
            output.writestr(name, value)
    return stream.getvalue()


class RuntimeRepairTests(unittest.TestCase):
    def test_validation_profile_refuses_an_unreviewed_embedded_copy(self):
        with tempfile.TemporaryDirectory() as temp:
            path, original, store = self.fixture(Path(temp))
            with zipfile.ZipFile(original, "a") as source:
                source.writestr("another/shaded/jetty/Server.class", b"disabled copy")
            config = json.loads(path.read_bytes())
            config["tools"]["pharmcat"].update(
                input_sha256=builder.sha256(original),
                forbidden_class_tokens=["/jetty/"],
            )
            path.write_text(json.dumps(config))
            with self.assertRaisesRegex(ValueError, "still contains"):
                builder.build(path, "pharmcat", original, store)

    def test_validation_profile_removes_code_and_metadata_but_preserves_original(self):
        with tempfile.TemporaryDirectory() as temp:
            path, original, store = self.fixture(Path(temp))
            with zipfile.ZipFile(original, "a") as source:
                source.writestr(
                    "org/sparkproject/jetty/server/Server.class", b"disabled"
                )
                source.writestr(
                    "META-INF/versions/9/org/eclipse/jetty/http/HttpParser.class",
                    b"disabled",
                )
                source.writestr(
                    "META-INF/maven/org.eclipse.jetty/jetty-http/pom.properties",
                    b"disabled",
                )
                source.writestr("META-INF/NOTICE.jetty", b"retain notice")
            config = json.loads(path.read_bytes())
            config["tools"]["pharmcat"].update(
                input_sha256=builder.sha256(original),
                profile="synthetic-validation-only",
                excluded_prefixes=[
                    "org/sparkproject/jetty/",
                    "org/eclipse/jetty/",
                    "META-INF/maven/org.eclipse.jetty/",
                ],
            )
            path.write_text(json.dumps(config))
            before = original.read_bytes()
            output = builder.build(path, "pharmcat", original, store)
            self.assertEqual(original.read_bytes(), before)
            with zipfile.ZipFile(output) as package:
                self.assertFalse(
                    any(
                        "/jetty/" in n or "maven/org.eclipse.jetty/" in n
                        for n in package.namelist()
                    )
                )
                self.assertEqual(package.read("app/Main.class"), b"application")
                self.assertEqual(
                    package.read("META-INF/NOTICE.jetty"), b"retain notice"
                )
                self.assertEqual(
                    json.loads(package.read("META-INF/dna-workbench-security.json"))[
                        "restricted_profile"
                    ],
                    "synthetic-validation-only",
                )

    def fixture(self, root, *, signed=False):
        coordinate = "commons-beanutils:commons-beanutils:1.11.0"
        library = archive(
            {
                "org/apache/commons/beanutils/Test.class": b"fixed",
                "META-INF/LICENSE.txt": b"Synthetic fixture license",
            }
        )
        digest = hashlib.sha256(library).hexdigest()
        cache = root / "store/libraries"
        cache.mkdir(parents=True)
        (cache / (digest + ".jar")).write_bytes(library)
        entries = {
            "app/Main.class": b"application",
            "org/apache/commons/beanutils/Test.class": b"old",
        }
        if signed:
            entries["META-INF/VENDOR.SF"] = b"signed fixture"
        original = root / "original.jar"
        original.write_bytes(archive(entries, b"#!/bin/sh\n"))
        policy = {
            "schema": 1,
            "artifacts": {
                coordinate: {
                    "url": "https://repo.maven.apache.org/maven2/synthetic.jar",
                    "bytes": len(library),
                    "sha256": digest,
                }
            },
            "tools": {
                "pharmcat": {
                    "kind": "fat-jar",
                    "input_sha256": builder.sha256(original),
                    "libraries": [coordinate],
                    "output_name": "repaired.jar",
                }
            },
        }
        path = root / "policy.json"
        path.write_text(json.dumps(policy))
        return path, original, root / "store"

    def test_repairs_copy_preserving_original_prefix_and_notices(self):
        with tempfile.TemporaryDirectory() as temp:
            args = self.fixture(Path(temp))
            original = args[1].read_bytes()
            output = builder.build(args[0], "pharmcat", *args[1:])
            self.assertEqual(args[1].read_bytes(), original)
            self.assertTrue(output.read_bytes().startswith(b"#!/bin/sh\n"))
            with zipfile.ZipFile(output) as package:
                self.assertEqual(
                    package.read("org/apache/commons/beanutils/Test.class"), b"fixed"
                )
                self.assertEqual(package.read("app/Main.class"), b"application")
                self.assertTrue(
                    any("dna-security-notices/" in name for name in package.namelist())
                )
            before = output.stat().st_mtime_ns
            self.assertEqual(builder.build(args[0], "pharmcat", *args[1:]), output)
            self.assertEqual(output.stat().st_mtime_ns, before)
            output.write_bytes(b"tampered output")
            with self.assertRaisesRegex(ValueError, "integrity"):
                builder.build(args[0], "pharmcat", *args[1:])

    def test_rejects_modified_vendor_or_signed_archive(self):
        for signed in (False, True):
            with self.subTest(signed=signed), tempfile.TemporaryDirectory() as temp:
                args = self.fixture(Path(temp), signed=signed)
                if not signed:
                    args[1].write_bytes(args[1].read_bytes() + b"modified")
                with self.assertRaisesRegex(ValueError, "Signed|Original"):
                    builder.build(args[0], "pharmcat", *args[1:])

    def test_rejects_cache_tampering_and_unreviewed_urls(self):
        with tempfile.TemporaryDirectory() as temp:
            args = self.fixture(Path(temp))
            next((args[2] / "libraries").glob("*.jar")).write_bytes(
                b"tampered dependency"
            )
            with self.assertRaisesRegex(ValueError, "checksum"):
                builder.build(args[0], "pharmcat", *args[1:])
        for url in (
            "http://repo.maven.apache.org/x",
            "https://evil.invalid/x",
            "https://repo.maven.apache.org@evil.invalid/x",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                builder.validate_url(url)

    def test_archive_paths_and_crc_are_checked(self):
        for name in ("../escape", "/absolute", "C:/absolute", "a\\escape"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                builder.safe_name(name)
        raw = archive({"app.txt": b"synthetic"})
        with zipfile.ZipFile(io.BytesIO(raw)) as package:
            entry = package.infolist()[0]
            self.assertEqual(builder.vendor_entry(package, entry), b"synthetic")
            entry.CRC ^= 1
            with self.assertRaisesRegex(ValueError, "CRC"):
                builder.vendor_entry(package, entry)

    def test_unrelated_policy_recipe_does_not_duplicate_cached_tool(self):
        policy = {
            "tools": {"a": {"libraries": [], "output_name": "a"}},
            "artifacts": {},
        }
        original = builder.policy_identity(policy, "a", "builder")
        policy["tools"]["b"] = {"libraries": []}
        self.assertEqual(builder.policy_identity(policy, "a", "builder"), original)
        self.assertNotEqual(
            builder.policy_identity(policy, "a", "changed-builder"), original
        )

    def test_nested_distribution_adds_required_module(self):
        with tempfile.TemporaryDirectory() as temp:
            path, original, store = self.fixture(Path(temp))
            config = json.loads(path.read_bytes())
            coordinate = next(iter(config["artifacts"]))
            recipe = config["tools"]["pharmcat"]
            original.write_bytes(
                archive({"lib/old.jar": b"old library", "user.config": b"preserve"})
            )
            recipe.update(
                kind="nested-jars",
                input_sha256=builder.sha256(original),
                replacements={"lib/old.jar": coordinate},
                additional_jars={"lib/needed.jar": coordinate},
            )
            recipe.pop("libraries")
            path.write_text(json.dumps(config))
            output = builder.build(path, "pharmcat", original, store)
            with zipfile.ZipFile(output) as package:
                self.assertEqual(
                    package.read("lib/old.jar"), package.read("lib/needed.jar")
                )
                self.assertEqual(package.read("user.config"), b"preserve")

    def test_automatic_repair_does_not_overwrite_unknown_launcher(self):
        import on_demand

        with (
            patch.object(runtime_security, "active", return_value=False),
            patch.object(
                runtime_security, "wrapper_bytes", return_value=b"custom launcher"
            ),
            patch.object(
                runtime_security, "status", return_value={"schema": 1, "tools": {}}
            ),
            patch.object(runtime_security, "record"),
            patch.object(on_demand, "install") as install,
        ):
            with self.assertRaisesRegex(ValueError, "unrecognized local changes"):
                runtime_security.repair("pharmcat")
            install.assert_not_called()

    def test_shared_command_rejects_shell_text_as_a_tool_name(self):
        import command_bus

        with patch.object(runtime_security, "repair") as repair:
            with self.assertRaises(command_bus.CommandError):
                command_bus.execute("app.repair_runtime", {"tool": "gatk; unexpected"})
            repair.assert_not_called()

    def test_protobuf_backport_is_exact_idempotent_and_rejects_unknown_file(self):
        # Use a synthetic file with the same vulnerable statement; substituting
        # its known hash exercises the exact-match guard without vendor code.
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "json_format.py"
            raw = ("# synthetic\n" + compat.OLD).encode()
            source.write_bytes(raw)
            with patch.object(
                compat, "PROTOBUF_SHA256", hashlib.sha256(raw).hexdigest()
            ):
                digest = compat.patch_protobuf(source)
                self.assertIn(compat.NEW.encode(), source.read_bytes())
                self.assertEqual(compat.patch_protobuf(source), digest)
                source.write_bytes(source.read_bytes() + b"unknown modification")
                with self.assertRaisesRegex(ValueError, "Unrecognized"):
                    compat.patch_protobuf(source)

    def test_startup_with_no_managed_tools_downloads_nothing(self):
        with tempfile.TemporaryDirectory() as temp:
            with (
                patch.object(runtime_security, "ROOT", Path(temp)),
                patch.object(runtime_security, "wrapper_bytes", return_value=None),
                patch.object(runtime_security, "repair") as repair,
                patch.object(runtime_security, "update_installed_images"),
            ):
                runtime_security.startup()
                repair.assert_not_called()


class GrampsContainmentTests(unittest.TestCase):
    def test_running_daemon_limits_are_checked_and_unsupported_swap_is_reported(self):
        rows = []
        for name in ("grampsweb", "grampsweb-worker", "redis"):
            rows.append(
                {
                    "Config": {
                        "User": "1000:1000",
                        "Labels": {"com.docker.compose.service": name},
                    },
                    "HostConfig": {
                        "ReadonlyRootfs": True,
                        "CapDrop": ["ALL"],
                        "SecurityOpt": ["no-new-privileges:true"],
                        "Memory": 1024**3,
                        "MemorySwap": 1024**3,
                        "NanoCpus": 2_000_000_000,
                        "PidsLimit": 256,
                        "Ulimits": [{"Name": "nofile", "Soft": 1024, "Hard": 1024}],
                        "PortBindings": {
                            "5000/tcp": [{"HostIp": "127.0.0.1", "HostPort": "5055"}]
                        }
                        if name == "grampsweb"
                        else {},
                    },
                    "NetworkSettings": {
                        "Networks": {"private": {"NetworkID": "a" * 64}}
                    },
                }
            )
        self.assertEqual(gramps_guard.validate_runtime(rows), (True, "a" * 64))
        rows[0]["HostConfig"]["MemorySwap"] = -1
        self.assertEqual(gramps_guard.validate_runtime(rows), (False, "a" * 64))
        for key, value in [
            ("ReadonlyRootfs", False),
            ("Memory", 0),
            ("PidsLimit", 0),
            ("NanoCpus", 0),
            ("CapDrop", []),
        ]:
            changed = copy.deepcopy(rows)
            changed[0]["HostConfig"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                gramps_guard.validate_runtime(changed)
        changed = copy.deepcopy(rows)
        changed[0]["HostConfig"]["PortBindings"]["5000/tcp"][0]["HostIp"] = "0.0.0.0"
        with self.assertRaises(ValueError):
            gramps_guard.validate_runtime(changed)

    def config(self, root):
        service = {
            "image": gramps_guard.IMAGE,
            "user": "1000:1000",
            "read_only": True,
            "cap_drop": ["ALL"],
            "security_opt": ["no-new-privileges:true"],
            "cpus": 2,
            "mem_limit": 1024**3,
            "memswap_limit": 1024**3,
            "pids_limit": 256,
            "dns": ["127.0.0.1"],
            "networks": {"gramps-private": None},
            "ulimits": {"nofile": {"soft": 1024, "hard": 1024}},
            "tmpfs": [
                "/home/gramps/.gramps:rw,noexec,nosuid,nodev,size=64m,mode=0700,uid=1000,gid=1000"
            ],
            "environment": {
                "GRAMPSHOME": "/home/gramps",
                "GRAMPS_DATABASE_PATH": "/home/gramps/.gramps/grampsdb",
                "GRAMPSWEB_DISABLE_TELEMETRY": "true",
                "GRAMPSWEB_SENTRY_DSN": "",
                "GRAMPSWEB_MAX_CONTENT_LENGTH": "104857600",
                "GRAMPSWEB_MAX_THUMBNAIL_FILE_BYTES": "16777216",
                "GRAMPSWEB_PILLOW_MAX_IMAGE_PIXELS": "16000000",
                "GRAMPSWEB_TRUSTED_HOSTS": '["127.0.0.1", "localhost"]',
                "GRAMPSWEB_CORS_ORIGINS": '["http://127.0.0.1:5055", "http://localhost:5055"]',
            },
            "volumes": [
                {
                    "type": "bind",
                    "source": str(path),
                    "target": gramps_guard.FOLDERS[name],
                }
                for name, path in gramps_guard.data_paths(root).items()
            ]
            + [{"type": "volume", "source": "gramps_tmp", "target": "/tmp"}],
        }
        worker = copy.deepcopy(service)
        broker = copy.deepcopy(service)
        broker.update(
            image=gramps_guard.VALKEY,
            user="valkey",
            volumes=[],
            tmpfs=["/tmp:rw,noexec,nosuid,nodev,size=16m"],
        )
        service["ports"] = [
            {
                "host_ip": "127.0.0.1",
                "target": 5000,
                "published": "5055",
                "protocol": "tcp",
            }
        ]
        return {
            "services": {
                "grampsweb": service,
                "grampsweb-worker": worker,
                "redis": broker,
            },
            "networks": {"gramps-private": {"internal": True}},
            "volumes": {"gramps_tmp": {}},
        }

    def test_refuses_weakened_network_privileges_limits_and_root(self):
        with tempfile.TemporaryDirectory() as temp:
            config = self.config(Path(temp))
            gramps_guard.validate_config(config, temp)
            for key, value in [
                ("read_only", False),
                ("privileged", True),
                ("cap_add", ["SYS_ADMIN"]),
                ("security_opt", ["no-new-privileges:true", "seccomp=unconfined"]),
                ("network_mode", "host"),
                ("pid", "host"),
                ("devices", ["/dev/sda"]),
                ("tmpfs", ["/etc:rw"]),
                ("mem_limit", 0),
                ("memswap_limit", -1),
                ("pids_limit", 0),
                ("cpus", 0),
                ("dns", ["8.8.8.8"]),
                ("user", "0:0"),
                ("user", "1000:0"),
                (
                    "ports",
                    [
                        {
                            "host_ip": "0.0.0.0",
                            "target": 5000,
                            "published": "5055",
                            "protocol": "tcp",
                        }
                    ],
                ),
                (
                    "volumes",
                    [
                        {
                            "type": "bind",
                            "source": "/var/run/docker.sock",
                            "target": "/var/run/docker.sock",
                        }
                    ],
                ),
            ]:
                changed = copy.deepcopy(config)
                changed["services"]["grampsweb"][key] = value
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    gramps_guard.validate_config(changed, temp)

    def test_refuses_cross_origin_hosts_and_remote_volume_overrides(self):
        with tempfile.TemporaryDirectory() as temp:
            config = self.config(Path(temp))
            for key, value in [
                ("GRAMPSWEB_TRUSTED_HOSTS", '["*"]'),
                ("GRAMPSWEB_CORS_ORIGINS", '["*"]'),
                ("GRAMPSWEB_MAX_CONTENT_LENGTH", "0"),
            ]:
                changed = copy.deepcopy(config)
                changed["services"]["grampsweb"]["environment"][key] = value
                with self.subTest(key=key), self.assertRaises(ValueError):
                    gramps_guard.validate_config(changed, temp)
            for field in ("internal", "external"):
                changed = copy.deepcopy(config)
                changed["networks"]["gramps-private"][field] = field == "external"
                with self.subTest(field=field), self.assertRaises(ValueError):
                    gramps_guard.validate_config(changed, temp)
            changed = copy.deepcopy(config)
            changed["volumes"]["gramps_tmp"]["driver_opts"] = {
                "type": "nfs",
                "device": ":/external",
            }
            with self.assertRaises(ValueError):
                gramps_guard.validate_config(changed, temp)

    def test_preflight_preserves_existing_data_and_refuses_permission_fallback(self):
        with tempfile.TemporaryDirectory() as temp:
            paths = gramps_guard.data_paths(temp)
            paths["database"].mkdir(parents=True)
            original = paths["database"] / "synthetic.keep"
            original.write_bytes(b"synthetic existing database placeholder")
            gramps_guard.prepare_data(temp)
            self.assertEqual(
                original.read_bytes(), b"synthetic existing database placeholder"
            )
            with (
                patch.object(gramps_guard.os, "access", return_value=False),
                self.assertRaisesRegex(ValueError, "ownership is preserved"),
            ):
                gramps_guard.prepare_data(temp)


if __name__ == "__main__":
    unittest.main()
