import io, tempfile, unittest, hashlib, json, os, threading, time
from pathlib import Path
from unittest.mock import MagicMock, patch
import dependency_manager as dm, public_package
import on_demand


class DependencyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.state = self.base / "state"
        self.state.mkdir()
        self.item = {
            "id": "demo",
            "name": "demo.bin",
            "relative_path": "DNA_Software/Downloads/demo.bin",
            "url": "https://example.org/demo.bin",
            "source": "https://example.org/",
            "group": "tools",
            "version": "1.0",
            "expected_sha256": hashlib.sha256(b"test artifact").hexdigest(),
            "expected_bytes": 13,
        }
        self.patches = [
            patch.object(dm, "ROOT", self.base),
            patch.object(dm, "STATE", self.state),
            patch.object(dm, "LOCK", {"app_version": "test", "items": [self.item]}),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.temp.cleanup()

    def test_archive_not_claimed_installed(self):
        p = self.base / self.item["relative_path"]
        p.parent.mkdir(parents=True)
        p.write_bytes(b"test artifact")
        row = next(r for r in dm.snapshot()["items"] if r["id"] == "demo")
        self.assertIn("not confirmed as a running tool", row["status"])

    def test_stage_immutable(self):
        with patch.object(dm, "get", return_value=io.BytesIO(b"test artifact")):
            r = dm.stage(["demo"])["items"][0]
        self.assertTrue(Path(r["path"]).is_file())
        self.assertFalse((self.base / self.item["relative_path"]).exists())
        self.assertTrue(r["publisher_hash_verified"])

    def test_stage_still_checks_a_legacy_publisher_md5(self):
        body = b"test artifact"
        self.item["expected_md5"] = hashlib.md5(body, usedforsecurity=False).hexdigest()
        with patch.object(dm, "get", return_value=io.BytesIO(body)):
            self.assertIn("path", dm.stage(["demo"])["items"][0])

        self.item["expected_md5"] = "0" * 32
        with patch.object(dm, "get", return_value=io.BytesIO(body)):
            result = dm.stage(["demo"])["items"][0]
        self.assertIn("MD5", result["error"])
        self.assertNotIn("path", result)

    def test_reference_update_stays_in_reference_store_and_reuses_checksum(self):
        self.item.update(group="references", relative_path="References/Demo/demo.bin")
        with patch.object(
            dm.network_io, "open_https", return_value=io.BytesIO(b"test artifact")
        ) as get:
            first = dm.stage(["demo"])["items"][0]
            self.assertEqual(get.call_count, 1)
        self.assertTrue(
            Path(first["path"]).is_relative_to(self.base / "References/Updates")
        )
        with patch.object(
            dm.network_io,
            "open_https",
            side_effect=AssertionError("Redundant download"),
        ):
            second = dm.stage(["demo"])["items"][0]
        self.assertEqual(first["path"], second["path"])
        self.assertIn("reused", second["status"])
        self.assertFalse((self.base / "DNA_Software/Updates").exists())

    def test_reference_update_reuses_installed_pinned_file(self):
        self.item.update(group="references", relative_path="References/Demo/demo.bin")
        reference = self.base / self.item["relative_path"]
        reference.parent.mkdir(parents=True)
        reference.write_bytes(b"test artifact")
        with patch.object(dm, "get", side_effect=AssertionError("Redundant download")):
            result = dm.stage(["demo"])["items"][0]
        self.assertEqual(Path(result["path"]), reference)
        self.assertIn("reused", result["status"])

    def test_installer_reuses_staged_reference_without_copying_its_bytes(self):
        self.item.update(group="references", relative_path="References/Demo/demo.bin")
        with patch.object(
            dm.network_io, "open_https", return_value=io.BytesIO(b"test artifact")
        ):
            staged = Path(dm.stage(["demo"])["items"][0]["path"])
        with (
            patch.object(on_demand, "ROOT", self.base),
            patch.object(on_demand, "LOCK", {"items": [self.item]}),
            patch.object(
                dm.network_io,
                "open_https",
                side_effect=AssertionError("Redundant download"),
            ),
        ):
            cached = on_demand.fetch("demo")
        self.assertEqual(cached, self.base / self.item["relative_path"])
        self.assertTrue(cached.samefile(staged))
        self.assertEqual(cached.read_bytes(), b"test artifact")

    def test_reference_staging_shares_the_catalog_download_lock(self):
        self.item.update(group="references", relative_path="References/Demo/demo.bin")
        with (
            on_demand.archive_lock(self.base / self.item["relative_path"]),
            patch.object(dm.network_io, "open_https") as network,
        ):
            result = dm.stage(["demo"])["items"][0]
        self.assertEqual(result["status"], "Failed")
        self.assertIn("Another operation", result["error"])
        network.assert_not_called()

    def test_checksum_mismatch_never_activated(self):
        with patch.object(dm, "get", return_value=io.BytesIO(b"bad artifact!")):
            r = dm.stage(["demo"])["items"][0]
        self.assertEqual(r["status"], "Failed")
        self.assertFalse((self.base / self.item["relative_path"]).exists())
        self.assertFalse(list(self.base.rglob("*.part")))

    def test_tool_update_stops_an_oversized_transfer_before_writing_more(self):
        class TooLarge(io.BytesIO):
            def read(self, size=-1):
                if self.tell():
                    raise AssertionError("Size limit did not stop the transfer")
                return super().read(size)

        with patch.object(
            dm, "get", return_value=TooLarge(b"data above pinned length")
        ):
            result = dm.stage(["demo"])["items"][0]
        self.assertEqual(result["status"], "Failed")
        self.assertIn("exceeded its published size", result["error"])
        self.assertFalse(list(self.base.rglob("*.part")))
        self.assertFalse(list(self.base.rglob("demo.bin")))

    def test_restricted_license_not_downloaded(self):
        self.item["license_notice"] = "restricted"
        with patch.object(dm, "get") as get:
            r = dm.stage(["demo"])["items"][0]
            get.assert_not_called()
        self.assertEqual(r["status"], "Failed")

    def test_public_allowlist_has_no_private_directories(self):
        for _, name in public_package.entries():
            self.assertNotIn("DNA_Archiv", name)
            self.assertNotIn("UserData", name)
            self.assertNotIn("Projects", name)
            self.assertNotIn("Logs", name)

    def test_public_allowlist_no_binaries_or_genotypes(self):
        import sample_data

        folder = public_package.HERE / "Public/Samples"
        if not (folder / "manifest.json").exists():
            folder = public_package.ROOT / "Samples"
        approved = {x["path"] for x in sample_data.validate(folder)["files"]}
        for _, name in public_package.entries():
            if name.startswith("Samples/"):
                self.assertIn(
                    name.removeprefix("Samples/"), approved | {"manifest.json"}
                )
            else:
                self.assertNotIn(
                    Path(name).suffix.lower(),
                    [".sqlite", ".vcf", ".bam", ".cram", ".exe", ".vhdx"],
                )

    def test_downgrade_not_offered(self):
        self.assertLess(dm.version("v1.9.9"), dm.version("v1.10.0"))
        self.assertLess(dm.app_version("v2.0.0-rc.9"), dm.app_version("2.0.0"))
        self.assertLess(dm.app_version("v2.0.0-rc.9"), dm.app_version("2.0.0-rc.10"))

    def test_app_stage_requires_fresh_verified_release(self):
        dm.LOCK.update(app_version="1.0.13", release_repository="example/suite")
        with patch.object(dm, "app_get") as request:
            result = dm.stage(["app"])["items"][0]
        request.assert_not_called()
        self.assertIn("Check for a newer Windows application release", result["error"])

    def test_reviewed_update_requires_consent_and_matching_channel(self):
        review = {"latest": "v2.0.0-rc.4", "digest": "sha256:" + "a" * 64}
        with (
            patch.object(
                dm, "update_status", return_value={"installed": "test", "blocked": ""}
            ),
            patch.object(dm, "assert_workspace_idle"),
            patch.object(dm, "UPDATE_REVIEW", {True: review}),
            patch.object(dm.threading, "Thread") as worker,
        ):
            with self.assertRaisesRegex(ValueError, "Confirm"):
                dm.install_reviewed_update(True, "v2.0.0-rc.4", False)
            with self.assertRaisesRegex(ValueError, "Check for updates"):
                dm.install_reviewed_update(False, "v2.0.0-rc.4", True)
            with self.assertRaisesRegex(ValueError, "Check for updates"):
                dm.install_reviewed_update(True, "v2.0.0-rc.3", True)
        worker.assert_not_called()

    def test_reviewed_update_rejects_expired_and_replaced_receipts(self):
        receipt = {
            "latest": "v2.0.0-rc.6",
            "id": "newer",
            "expires": time.monotonic() + 60,
        }
        with (
            patch.object(
                dm, "update_status", return_value={"installed": "test", "blocked": ""}
            ),
            patch.object(dm, "assert_workspace_idle"),
            patch.object(dm, "UPDATE_REVIEW", {True: receipt}),
            patch.object(dm.threading, "Thread") as worker,
        ):
            with self.assertRaisesRegex(ValueError, "Check for updates"):
                dm.install_reviewed_update(True, receipt["latest"], True, "older")
            receipt["expires"] = time.monotonic() - 1
            with self.assertRaisesRegex(ValueError, "Check for updates"):
                dm.install_reviewed_update(True, receipt["latest"], True, receipt["id"])
        worker.assert_not_called()

    def test_update_releases_state_when_its_thread_cannot_start(self):
        info = {"installed": "test", "blocked": ""}
        review = {"latest": "v2.2.0", "id": "fixture", "expires": time.monotonic() + 60}
        job = {}
        with (
            patch.object(dm, "update_status", return_value=info),
            patch.object(dm, "assert_workspace_idle"),
            patch.object(dm, "UPDATE_REVIEW", {False: review}),
            patch.object(dm, "UPDATE_JOB", job),
            patch.object(dm.threading, "Thread", side_effect=RuntimeError("No worker")),
        ):
            with self.assertRaisesRegex(RuntimeError, "No worker"):
                dm.install_reviewed_update(False, review["latest"], True, review["id"])
        self.assertEqual(job["phase"], "failed")
        self.assertEqual(job["error"], "No worker")

    def test_update_refuses_to_start_during_a_profile_transfer(self):
        with patch("profile_transfer.has_active_worker", return_value=True):
            with self.assertRaisesRegex(RuntimeError, "profile transfers"):
                dm.assert_workspace_idle()

    def test_update_check_clears_failed_job_and_describes_new_offer(self):
        asset = {"size": 1048576, "digest": "sha256:" + "a" * 64}
        latest = "v2.0.0-rc.6"
        checked = {
            "items": {
                "app": {
                    "status": "Newer version available",
                    "latest": latest,
                    "assets": [asset],
                }
            }
        }
        info = {"installed": "test", "blocked": "", "instance": "current"}
        previous = {"phase": "failed", "target": "old", "error": "previous failure"}
        reviews = {}
        with (
            patch.object(dm, "update_status", return_value=info),
            patch.object(dm, "UPDATE_JOB", previous),
            patch.object(dm, "UPDATE_REVIEW", reviews),
            patch.object(dm, "check_updates", return_value=checked),
        ):
            result = dm.review_update(True)
        self.assertEqual(previous, {})
        self.assertEqual(result["instance"], "current")
        self.assertEqual(
            (result["size"], result["digest"]), (asset["size"], asset["digest"])
        )
        self.assertEqual(reviews[True]["id"], result["review_id"])

    @unittest.skipUnless(os.name == "nt", "Windows launcher upgrade")
    def test_reviewed_update_rejects_changed_size_before_download(self):
        (self.base / "DNA_Launcher.exe").write_bytes(b"synthetic launcher")
        tag, digest = "v2.0.0-rc.6", "sha256:" + "a" * 64
        result = {
            "items": {
                "app": {
                    "status": "Newer version available",
                    "latest": tag,
                    "assets": [{"digest": digest, "size": 12}],
                }
            }
        }
        with (
            patch.object(dm, "launcher_machine", return_value=0x8664),
            patch.object(dm, "check_updates", return_value=result),
            patch.object(dm, "stage") as stage,
        ):
            with self.assertRaisesRegex(ValueError, "available update changed"):
                dm.upgrade_app(
                    True, reviewed={"latest": tag, "digest": digest, "size": 13}
                )
        stage.assert_not_called()

    def test_update_check_does_not_overlap_and_clears_pending_on_failure(self):
        info = {"installed": "test", "blocked": "", "instance": "current"}

        def failing_check(*_):
            with self.assertRaisesRegex(ValueError, "check is already running"):
                dm.review_update(True)
            return {"items": {"app": {"status": "Online verification failed: TLS"}}}

        with (
            patch.object(dm, "update_status", return_value=info),
            patch.object(dm, "UPDATE_REVIEW", {True: {"id": "old"}}),
            patch.object(dm, "check_updates", side_effect=failing_check),
        ):
            with self.assertRaisesRegex(ValueError, "TLS"):
                dm.review_update(True)
            self.assertFalse(dm.UPDATE_REVIEW)
            self.assertFalse(dm.UPDATE_CHECKING)

    def test_missing_install_version_blocks_update(self):
        with patch.object(dm, "APP", self.base):
            status = dm.update_status()
        self.assertEqual(status["installed"], "")
        self.assertIn("could not be verified", status["blocked"])

    @unittest.skipUnless(os.name == "nt", "Windows launcher upgrade")
    def test_reviewed_update_rechecks_digest_before_download(self):
        launcher = self.base / "DNA_Launcher.exe"
        launcher.write_bytes(b"synthetic launcher")
        result = {
            "items": {
                "app": {
                    "status": "Newer version available",
                    "latest": "v2.0.0-rc.4",
                    "assets": [{"digest": "sha256:" + "b" * 64}],
                }
            }
        }
        with (
            patch.object(dm, "launcher_machine", return_value=0x8664),
            patch.object(dm, "check_updates", return_value=result),
            patch.object(dm, "stage") as stage,
        ):
            with self.assertRaisesRegex(ValueError, "available update changed"):
                dm.upgrade_app(
                    True,
                    reviewed={"latest": "v2.0.0-rc.4", "digest": "sha256:" + "a" * 64},
                )
        stage.assert_not_called()
        self.assertEqual(launcher.read_bytes(), b"synthetic launcher")

    def test_windows_release_transport_redirection_uses_one_verified_argv_per_host(
        self,
    ):
        replies = []
        for payload in (
            b"HTTP/1.1 302 Found\r\nLocation: https://release-assets.githubusercontent.com/test\r\n\r\n",
            b"HTTP/1.1 200 OK\r\nContent-Length: 7\r\n\r\nfixture",
        ):
            process = MagicMock()
            process.__enter__.return_value = process
            process.stdout = io.BytesIO(payload)
            process.poll.return_value = 0
            process.wait.return_value = 0
            replies.append(process)
        with (
            patch.object(dm.network_io, "public_addresses", return_value=["1.1.1.1"]),
            patch.object(dm.network_io, "windows_executable", return_value="curl.exe"),
            patch.object(dm.network_io.subprocess, "CREATE_NO_WINDOW", 0, create=True),
            patch.object(
                dm.network_io.subprocess, "Popen", side_effect=replies
            ) as launch,
            dm.network_io.open_windows_release(
                "https://github.com/example/fixture"
            ) as body,
        ):
            self.assertEqual(body.read(), b"fixture")
        self.assertEqual(launch.call_count, 2)
        for call, host in zip(
            launch.call_args_list,
            ("github.com", "release-assets.githubusercontent.com"),
        ):
            argv = call.args[0]
            self.assertIn("--globoff", argv)
            self.assertIn(host + ":443:1.1.1.1", argv)
            self.assertFalse(call.kwargs.get("shell", False))

    def test_preview_discovery_and_launcher_staging(self):
        dm.LOCK.update(app_version="1.0.13", release_repository="example/suite")
        data = b"synthetic launcher"
        url = "https://github.com/example/suite/releases/download/v2.0.0-rc.3/DNA_Launcher.exe"
        preview = {
            "tag_name": "v2.0.0-rc.3",
            "prerelease": True,
            "assets": [
                {
                    "name": "DNA_Launcher.exe",
                    "browser_download_url": url,
                    "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
                    "size": len(data),
                }
            ],
        }
        stable = {"tag_name": "v1.0.13", "prerelease": False}

        def fetch(endpoint):
            if endpoint.endswith("/releases/latest"):
                return io.BytesIO(json.dumps(stable).encode())
            if endpoint.endswith("/releases?per_page=20"):
                return io.BytesIO(json.dumps([stable, preview]).encode())
            self.assertEqual(endpoint, url)
            return io.BytesIO(data)

        with (
            patch.object(dm, "app_get", side_effect=fetch),
            patch.object(hashlib, "md5", side_effect=AssertionError("Unnecessary MD5")),
        ):
            default = dm.check_updates(["app"])["items"]["app"]
            self.assertEqual(default["status"], "No newer stable release found")
            offered = dm.check_updates(["app"], include_preview=True)["items"]["app"]
            self.assertEqual(offered["latest"], preview["tag_name"])
            result = dm.stage(["app"])["items"][0]
        self.assertTrue(result["publisher_hash_verified"])
        self.assertEqual(Path(result["path"]).read_bytes(), data)
        self.assertFalse((self.base / "DNA_Launcher.exe").exists())

    def test_preview_prefers_a_verified_windows_asset_over_a_newer_missing_one(self):
        dm.LOCK.update(app_version="2.1.2", release_repository="example/suite")
        stable = "v2.1.3"
        url = f"https://github.com/example/suite/releases/download/{stable}/DNA_Launcher.exe"
        releases = [
            None,
            {"tag_name": "v2.2.0-rc.1", "prerelease": True, "assets": []},
            {
                "tag_name": stable,
                "assets": [
                    None,
                    {
                        "name": "DNA_Launcher.exe",
                        "browser_download_url": url,
                        "digest": 123,
                        "size": 42,
                    },
                    {
                        "name": "DNA_Launcher.exe",
                        "browser_download_url": url,
                        "digest": "sha256:" + "a" * 64,
                        "size": 42,
                    },
                ],
            },
        ]
        with patch.object(
            dm, "app_get", return_value=io.BytesIO(json.dumps(releases).encode())
        ):
            result = dm.check_updates(["app"], include_preview=True)["items"]["app"]
        self.assertEqual(result["latest"], stable)
        self.assertEqual(result["assets"][0]["size"], 42)

    def test_app_check_limits_release_metadata(self):
        dm.LOCK.update(app_version="2.1.2", release_repository="example/suite")
        with patch.object(
            dm, "app_get", return_value=io.BytesIO(b" " * (4 * 1024 * 1024 + 1))
        ):
            result = dm.check_updates(["app"])["items"]["app"]
        self.assertIn("metadata exceeds", result["status"])

    def test_checks_distinct_repositories_concurrently_in_catalog_order(self):
        dm.LOCK["items"] = [
            dict(self.item, id="first", source="https://github.com/Owner/Shared"),
            dict(self.item, id="second", source="https://github.com/owner/other"),
            dict(self.item, id="third", source="https://github.com/owner/shared/"),
        ]
        requests_started = threading.Barrier(2)

        def fetch(url):
            requests_started.wait(timeout=5)
            return io.BytesIO(
                json.dumps({"tag_name": "v99.0.0", "html_url": url}).encode()
            )

        with patch.object(dm, "get", side_effect=fetch) as get:
            items = dm.check_updates(["third", "second", "first"])["items"]

        self.assertEqual(list(items), ["first", "second", "third"])
        self.assertEqual(get.call_count, 2)
        self.assertEqual(
            {row["status"] for row in items.values()}, {"Newer version available"}
        )
        self.assertEqual(items["first"]["release_url"], items["third"]["release_url"])

    def test_failed_release_lookup_is_shared_by_packages_in_one_repository(self):
        source = "https://github.com/owner/shared"
        dm.LOCK["items"] = [
            dict(self.item, id=key, source=source) for key in ["first", "second"]
        ]

        with patch.object(
            dm, "get", side_effect=TimeoutError("synthetic timeout")
        ) as get:
            items = dm.check_updates(["first", "second"])["items"]

        get.assert_called_once()
        self.assertTrue(
            all("synthetic timeout" in row["status"] for row in items.values())
        )

    def test_external_release_metadata_read_is_bounded(self):
        dm.LOCK["items"] = [
            dict(self.item, id="tool", source="https://github.com/owner/tool")
        ]
        limit = 128
        response = io.BytesIO(b" " * (limit * 2))
        with (
            patch.object(dm, "RELEASE_METADATA_LIMIT", limit),
            patch.object(response, "read", wraps=response.read) as read,
            patch.object(dm, "get", return_value=response),
        ):
            result = dm.check_updates(["tool"])["items"]["tool"]

        self.assertIn("metadata exceeds", result["status"])
        read.assert_called_once_with(limit + 1)

    def test_overlapping_checks_merge_different_package_results(self):
        standby = threading.Event()
        go = threading.Event()
        first = dict(
            self.item, id="first", group="references", url="https://example.org/first"
        )
        second = dict(
            self.item, id="second", group="references", url="https://example.org/second"
        )
        dm.LOCK["items"] = [first, second]

        def fetch(url, _method):
            if url == first["url"]:
                standby.set()
                if not go.wait(5):
                    raise TimeoutError("Synthetic check did not resume")
            response = io.BytesIO()
            response.headers = {"ETag": url}
            return response

        with patch.object(dm, "get", side_effect=fetch):
            worker = threading.Thread(target=dm.check_updates, args=(["first"],))
            worker.start()
            try:
                self.assertTrue(standby.wait(5))
                dm.check_updates(["second"])
            finally:
                go.set()
                worker.join(timeout=5)
        self.assertFalse(worker.is_alive())
        items = dm.load(self.state / "updates.json", {})["items"]
        self.assertEqual(
            {key: value["etag"] for key, value in items.items()},
            {
                "first": first["url"],
                "second": second["url"],
            },
        )

    def test_app_stage_rejects_mismatched_body_and_discards_partial_file(self):
        dm.LOCK.update(app_version="1.0.13", release_repository="example/suite")
        dm.write(
            self.state / "updates.json",
            {
                "items": {
                    "app": {
                        "latest": "v2.0.0-rc.3",
                        "status": "Newer version available",
                        "assets": [
                            {
                                "name": "DNA_Launcher.exe",
                                "size": 4,
                                "digest": "sha256:"
                                + hashlib.sha256(b"good").hexdigest(),
                                "browser_download_url": "https://github.com/example/suite/releases/download/v2.0.0-rc.3/DNA_Launcher.exe",
                            }
                        ],
                    }
                }
            },
        )
        with patch.object(dm, "app_get", return_value=io.BytesIO(b"oops")):
            result = dm.stage(["app"])["items"][0]
        self.assertEqual(result["status"], "Failed")
        self.assertIn("SHA256", result["error"])
        self.assertFalse(list(self.base.rglob("*.part")))
        self.assertFalse(list(self.base.rglob("*.exe")))

    @unittest.skipUnless(os.name == "nt", "Windows launcher upgrade")
    def test_app_upgrade_restores_launcher_when_bootstrap_fails(self):
        header = bytearray(64)
        header[:2] = b"MZ"
        header[60:64] = (64).to_bytes(4, "little")
        pe = bytes(header) + b"PE\0\0\x64\x86"
        original, new = pe + b"original", pe + b"candidate"
        launcher = self.base / "DNA_Launcher.exe"
        launcher.write_bytes(original)
        staged = self.base / "stage" / "DNA_Launcher.exe"
        staged.parent.mkdir()
        staged.write_bytes(new)
        result = {
            "path": str(staged),
            "sha256": hashlib.sha256(new).hexdigest(),
            "publisher_hash_verified": True,
        }
        boots = []

        def boot(executable):
            boots.append(executable.read_bytes())
            if len(boots) == 1:
                raise RuntimeError("Synthetic bootstrap failure")

        with (
            patch.object(dm, "APP", self.base),
            patch.object(
                dm,
                "check_updates",
                return_value={
                    "items": {
                        "app": {
                            "status": "Newer version available",
                            "latest": "v2.0.0-rc.3",
                        }
                    }
                },
            ),
            patch.object(dm, "stage", return_value={"items": [result]}),
            patch.object(dm, "bootstrap_launcher", side_effect=boot),
        ):
            dm.write(self.base / "install-lock.json", {"app_version": "2.0.0-rc.2"})
            with self.assertRaisesRegex(RuntimeError, "Synthetic bootstrap failure"):
                dm.upgrade_app(include_preview=True)
        self.assertEqual(boots, [new, original])
        self.assertEqual(launcher.read_bytes(), original)

    def test_app_activation_and_recovery_outcomes(self):
        scenarios = {
            "invalid installed version": ("not a version", "", None),
            "already installed": ("2.0.2", "", None),
            "hard links unavailable": ("2.0.1", "", "Application upgraded"),
            "backup unavailable": (
                "2.0.1",
                "Could not replace",
                "Application upgrade could not start",
            ),
            "backup corrupted": (
                "2.0.1",
                "recovery launcher failed",
                "Application upgrade could not start",
            ),
            "swap blocked": (
                "2.0.1",
                "Could not replace",
                "Application upgrade could not start",
            ),
            "wrong installed version": (
                "2.0.1",
                "previous version was restored",
                "Application update rolled back",
            ),
            "backup changed during install": (
                "2.0.1",
                "Recovery could not be verified",
                "Application recovery required",
            ),
            "wrong restored version": (
                "2.0.1",
                "could not be restored",
                "Application recovery required",
            ),
            "manifest write failed": ("2.0.1", "", "Application upgraded"),
        }
        for name, (installed, message, status) in scenarios.items():
            with (
                self.subTest(name=name),
                tempfile.TemporaryDirectory(dir=self.base) as directory,
            ):
                root = Path(directory)
                launcher = root / "launcher.exe"
                staged = root / "candidate.exe"
                backup = root / "DNA_Launcher.previous.exe"
                manifest = root / "manifest.json"
                lock = root / "install-lock.json"
                launcher.write_bytes(b"old")
                staged.write_bytes(b"new")
                dm.write(lock, {"app_version": installed})
                real_link, real_replace = os.link, Path.replace

                def link(source, target):
                    if name == "hard links unavailable":
                        raise OSError("No support for hard links")
                    if name == "backup unavailable":
                        raise FileExistsError(str(target))
                    if name in {"backup corrupted", "backup changed during install"}:
                        target.write_bytes(
                            b"bad"
                            if name == "backup corrupted"
                            else source.read_bytes()
                        )
                        return
                    real_link(source, target)

                def replace(source, target):
                    if name == "swap blocked" and source == staged:
                        raise PermissionError("Launcher held open")
                    return real_replace(source, target)

                real_write = dm.write

                def write(path, value):
                    if name == "manifest write failed" and path == manifest:
                        raise PermissionError("Manifest held open")
                    return real_write(path, value)

                def boot(path):
                    if path.read_bytes() == b"new":
                        if name == "backup changed during install":
                            backup.write_bytes(b"damaged")
                        bad_version = name in {
                            "wrong installed version",
                            "backup changed during install",
                            "wrong restored version",
                        }
                        dm.write(
                            lock, {"app_version": "2.0.3" if bad_version else "2.0.2"}
                        )
                    elif name != "wrong restored version":
                        dm.write(lock, {"app_version": "2.0.1"})

                result = {}
                with (
                    patch.object(dm, "APP", root),
                    patch.object(dm.os, "link", side_effect=link),
                    patch.object(Path, "replace", replace),
                    patch.object(dm, "write", side_effect=write),
                    patch.object(dm, "bootstrap_launcher", side_effect=boot),
                ):
                    args = (launcher, staged, {"latest": "v2.0.2"}, result)
                    if status is None:
                        with self.assertRaises(ValueError):
                            dm.activate_launcher(*args)
                    elif message:
                        with self.assertRaisesRegex(RuntimeError, message):
                            dm.activate_launcher(*args)
                    else:
                        dm.activate_launcher(*args)

                self.assertEqual(result.get("status"), status)
                expected = (
                    b"new"
                    if status == "Application upgraded"
                    or name == "backup changed during install"
                    else b"old"
                )
                self.assertEqual(launcher.read_bytes(), expected)
                if name == "manifest write failed":
                    self.assertIn("Manifest held open", result["manifest_warning"])
                elif status is not None:
                    self.assertEqual(dm.load(manifest, {})["status"], status)
                if name in {
                    "wrong installed version",
                    "wrong restored version",
                    "swap blocked",
                    "hard links unavailable",
                }:
                    self.assertEqual(backup.read_bytes(), b"old")

    def test_clinvar_md5_is_not_claimed_as_publisher_authentication(self):
        import gzip

        base = "https://ftp.ncbi.nlm.nih.gov/pub/clinvar/vcf_GRCh38/clinvar.vcf.gz"
        content = {
            base: gzip.compress(b"##fileformat=VCFv4.2\n"),
            base + ".tbi": b"synthetic index",
        }

        def response(url):
            if url.endswith(".md5"):
                return io.BytesIO(
                    hashlib.md5(content[url[:-4]], usedforsecurity=False)
                    .hexdigest()
                    .encode()
                )
            return io.BytesIO(content[url])

        with patch.object(dm, "get", side_effect=response):
            result = dm.stage_clinvar({"id": "clinvar", "url": base})
        self.assertTrue(result["publisher_md5_matches"])
        self.assertFalse(result["publisher_hash_verified"])
        self.assertEqual(len(result["artifacts"]), 2)
        self.assertIn("not independently publisher-verified", result["integrity_note"])

        stale_part = Path(result["path"]) / "clinvar.vcf.gz.part"
        stale_part.write_bytes(b"interrupted download from an earlier request")

        def metadata_only(url):
            self.assertTrue(
                url.endswith(".md5"), "Cached ClinVar payload downloaded again"
            )
            return response(url)

        with patch.object(dm, "get", side_effect=metadata_only):
            repeated = dm.stage_clinvar({"id": "clinvar", "url": base})
        self.assertEqual(repeated["path"], result["path"])
        self.assertEqual(
            (Path(result["path"]) / "clinvar.vcf.gz").read_bytes(), content[base]
        )
        self.assertTrue(Path(result["path"]).is_relative_to(self.base / "References"))

    def test_clinvar_retry_reuses_verified_payload_after_failed_index(self):
        import gzip

        base = "https://ftp.ncbi.nlm.nih.gov/pub/clinvar/vcf_GRCh38/clinvar.vcf.gz"
        item = {"id": "clinvar", "url": base}
        vcf = gzip.compress(b"##fileformat=VCFv4.2\n")
        index = b"synthetic index bytes"
        content = {base: vcf, base + ".tbi": index}

        def response(url):
            if url.endswith(".md5"):
                return io.BytesIO(
                    hashlib.md5(content[url[:-4]], usedforsecurity=False)
                    .hexdigest()
                    .encode()
                )
            return io.BytesIO(content[url])

        def broken_index(url):
            return (
                io.BytesIO(b"partial response")
                if url == base + ".tbi"
                else response(url)
            )

        with patch.object(dm, "get", side_effect=broken_index):
            with self.assertRaisesRegex(ValueError, "publisher MD5 differs"):
                dm.stage_clinvar(item)
        payload = next(self.base.rglob("clinvar.vcf.gz"))
        self.assertEqual(payload.read_bytes(), vcf)
        self.assertFalse((payload.parent / "manifest.json").exists())
        self.assertFalse((payload.parent / "clinvar.vcf.gz.tbi").exists())
        self.assertFalse(list(payload.parent.glob("tmp*")))

        def retry(url):
            self.assertNotEqual(url, base, "Previously verified VCF must be reused")
            return response(url)

        with patch.object(dm, "get", side_effect=retry):
            result = dm.stage_clinvar(item)
        self.assertTrue((payload.parent / "manifest.json").is_file())
        self.assertEqual(len(result["artifacts"]), 2)
        self.assertEqual((payload.parent / "clinvar.vcf.gz.tbi").read_bytes(), index)

    def test_clinvar_enforces_space_and_size_before_publishing_a_download(self):
        from types import SimpleNamespace

        base = "https://ftp.ncbi.nlm.nih.gov/pub/clinvar/vcf_GRCh38/clinvar.vcf.gz"
        item = {"id": "clinvar", "url": base}
        content = b"synthetic clinvar bytes"
        checksum = hashlib.md5(content, usedforsecurity=False).hexdigest().encode()
        cases = [
            (str(len(content)), 1, "more free bytes", OSError),
            (None, 1, "more free bytes", OSError),
            (str(len(content) + 1), 100, "differs from", ValueError),
            (str(len(content) - 1), 100, "exceeded", ValueError),
        ]
        for length, available, error_text, error_type in cases:
            with self.subTest(length=length, available=available):
                payload = io.BytesIO(content)
                payload.headers = {} if length is None else {"Content-Length": length}

                def response(url):
                    return io.BytesIO(checksum) if url.endswith(".md5") else payload

                with (
                    patch.object(dm, "get", side_effect=response),
                    patch.object(
                        dm.shutil,
                        "disk_usage",
                        return_value=SimpleNamespace(free=available),
                    ),
                    self.assertRaisesRegex(error_type, error_text),
                ):
                    dm.stage_clinvar(item)
                references = self.base / "References"
                self.assertFalse(list(references.rglob("clinvar.vcf.gz")))
                self.assertFalse(list(references.rglob("manifest.json")))
                self.assertFalse(list(references.rglob("tmp*")))


class PackageTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.app = self.root / "DNA_Software/Launcher"
        self.app.mkdir(parents=True)
        self.enterContext(patch.multiple(public_package, ROOT=self.root, HERE=self.app))
        (self.app / "install-lock.json").write_text('{"app_version":"synthetic"}')
        self.integrity = self.root / public_package.INTEGRITY_TARGET
        self.integrity.write_bytes(b'{"version":"checkout","files":[]}')
        self.entries = [(self.integrity, public_package.INTEGRITY_TARGET)]

    def assert_archive_integrity(self, bundle):
        manifest = json.loads(bundle.read(public_package.INTEGRITY_TARGET))
        self.assertEqual(manifest["version"], "synthetic")
        for item in manifest["files"]:
            self.assertEqual(
                hashlib.sha256(bundle.read(item["path"])).hexdigest(), item["sha256"]
            )
        self.assertEqual(
            self.integrity.read_bytes(), b'{"version":"checkout","files":[]}'
        )

    def test_source_checksums_match_files_after_script_normalization(self):
        import zipfile

        (self.app / "Public").mkdir()
        (self.app / "Public/FUNDING.yml").write_bytes(b"{}")
        powershell = self.app / "fixture.ps1"
        bash = self.app / "fixture.sh"
        powershell.write_bytes(b"Write-Output 'fixture'\r\n")
        bash.write_bytes(b"#!/bin/sh\r\n")
        self.entries.extend(
            (path, path.relative_to(self.root).as_posix())
            for path in (powershell, bash)
        )
        with patch.object(public_package, "entries", return_value=self.entries):
            public_package.package()
        with zipfile.ZipFile(self.root / "DNAWorkbench_Source.zip") as bundle:
            self.assert_archive_integrity(bundle)
            self.assertTrue(
                bundle.read("DNA_Software/Launcher/fixture.ps1").startswith(
                    b"\xef\xbb\xbf"
                )
            )
            self.assertEqual(
                bundle.read("DNA_Software/Launcher/fixture.sh"), b"#!/bin/sh\n"
            )

    def test_public_archive_ignores_docs_left_by_an_older_staging_run(self):
        import zipfile

        (self.app / "Public").mkdir()
        (self.app / "Public/FUNDING.yml").write_bytes(b"{}")
        dest = self.root / "DNAWorkbench_Source"
        dest.mkdir()
        (dest / "README.md").write_text("stale synthetic staging fixture")
        with patch.object(public_package, "entries", return_value=self.entries):
            public_package.package()
        with zipfile.ZipFile(self.root / "DNAWorkbench_Source.zip") as bundle:
            self.assertNotIn("README.md", bundle.namelist())
            listed = json.loads(bundle.read("source-manifest.json"))
            self.assertEqual(
                set(bundle.namelist()),
                {"source-manifest.json", *(entry["path"] for entry in listed)},
            )
            for entry in listed:
                self.assertEqual(
                    hashlib.sha256(bundle.read(entry["path"])).hexdigest(),
                    entry["sha256"],
                )

    def test_source_staging_directory_must_not_link_outside_the_build(self):
        dest = self.root / "DNAWorkbench_Source"
        unchanged = self.root / "existing"
        unchanged.mkdir()
        try:
            dest.symlink_to(unchanged, target_is_directory=True)
        except OSError:
            self.skipTest("Symbolic links are unavailable")
        with self.assertRaisesRegex(ValueError, "Linked paths"):
            public_package.package()
        self.assertEqual(list(unchanged.iterdir()), [])

    def test_windows_embedded_manifest_does_not_replace_the_source_manifest(self):
        import zipfile

        sdk = self.app / "WebView2"
        sdk.mkdir()
        for name in (
            "Microsoft.Web.WebView2.Core.dll",
            "Microsoft.Web.WebView2.WinForms.dll",
            "WebView2Loader.dll",
        ):
            (sdk / name).write_bytes(b"synthetic SDK fixture")
        native = self.root / "native.exe"
        native.write_bytes(b"synthetic binary fixture")
        self.entries.append((native, "bin/native.exe"))
        with patch.object(public_package, "entries", return_value=self.entries):
            public_package.payload()
        with zipfile.ZipFile(self.app / "core-payload.zip") as bundle:
            self.assert_archive_integrity(bundle)
            self.assertIn(
                b"bin/native.exe", bundle.read(public_package.INTEGRITY_TARGET)
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
