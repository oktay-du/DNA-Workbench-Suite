import hashlib
import io
import os
import subprocess
import tarfile
import tempfile
import unittest
import zipfile
from urllib.error import HTTPError
from pathlib import Path
from unittest.mock import Mock, patch
import on_demand as demand
import system_tools
import runtime_security


def pinned(payload):
    return {
        "url": "https://example.invalid/cache.tar.gz",
        "expected_bytes": len(payload),
        "expected_sha256": hashlib.sha256(payload).hexdigest(),
    }


def archive_body(payload, status=200, **headers):
    response = io.BytesIO(payload)
    response.status = status
    response.headers = headers
    return response


@unittest.skipUnless(os.name == "nt", "Requires Windows PowerShell")
class WindowsSetupDownloadTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.target = self.root / "Downloads/fixture.zip"
        self.target.parent.mkdir()

    def run_setup(self, scenario):
        harness = self.root / "download-fixture.ps1"
        harness.write_text(
            r"""
param([string]$Setup,[string]$Root)
$ErrorActionPreference='Stop'
$errors=$null
$tokens=$null
$parsed=[System.Management.Automation.Language.Parser]::ParseFile($Setup,[ref]$tokens,[ref]$errors)
if($errors){throw ($errors | Out-String)}
$wanted=@('Target','Get-DnaArchiveHash','Assert-DnaReferenceStorage','Assert-DnaDownloadPath','Fetch','Add-DnaStagedReference','Invoke-DnaArchiveDownload')
$definitions=$parsed.FindAll({
 param($node)
 $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -in $wanted
},$false)
if($definitions.Count -ne $wanted.Count){throw 'Setup download functions missing'}
foreach($definition in $definitions){. ([scriptblock]::Create($definition.Extent.Text))}
function State([string]$stage,[string]$detail){}
$data=[Text.Encoding]::ASCII.GetBytes('synthetic archive')
$sha=[Security.Cryptography.SHA256]::Create()
$item=@{
 id='fixture';name='fixture.zip';group='tools';relative_path='Downloads/fixture.zip';expected_bytes=$data.Length
 expected_sha256=[BitConverter]::ToString($sha.ComputeHash($data)).Replace('-','')
 url='https://example.invalid/fixture.zip'
}
$target=Join-Path $Root $item.relative_path
"""
            + scenario,
            encoding="utf-8",
        )
        setup = Path(demand.__file__).with_name("setup.ps1")
        result = subprocess.run(
            [
                system_tools.windows_executable("powershell.exe"),
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(harness),
                str(setup),
                str(self.root),
            ],
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_powershell_restarts_a_refused_range_once_and_verifies_the_result(self):
        self.target.with_suffix(".zip.part").write_bytes(b"old")
        self.run_setup(
            r"""
$script:attempts=0
function curl.exe {
 $script:attempts++
 $out=$args[[Array]::IndexOf($args,'--output')+1]
 if($args[0] -ne '-q'){throw 'Curl configuration should be ignored'}
 if($args[[Array]::IndexOf($args,'--max-filesize')+1] -ne [string]$data.Length){throw 'Missing size bound'}
 if($script:attempts -eq 1){
  if($args -notcontains '--continue-at'){throw 'First attempt must resume'}
  $global:LASTEXITCODE=22
  return '416'
 }
 if($args -contains '--continue-at'){throw 'Second attempt must restart'}
 [IO.File]::WriteAllBytes($out,$data)
 $global:LASTEXITCODE=0
 return '200'
}
if((Fetch $item) -ne $target){throw 'Wrong destination'}
if((Fetch $item) -ne $target -or $script:attempts -ne 2){throw 'Unexpected extra download'}
"""
        )
        self.assertEqual(self.target.read_bytes(), b"synthetic archive")
        self.assertFalse(self.target.with_suffix(".zip.part").exists())

    def test_powershell_and_python_hold_the_same_windows_archive_lock(self):
        with demand.archive_lock(self.target):
            self.run_setup(
                r"""
function curl.exe {throw 'Another writer is holding the lock'}
try {
 $null=Fetch $item
 throw 'Lock did not prevent the second writer'
}catch{
 if($_.Exception.Message -notlike 'Another operation is using this asset*'){throw}
}
"""
            )
        self.assertFalse(self.target.exists())

    def test_powershell_uses_the_configured_reference_volume(self):
        self.run_setup(
            r"""
$item.relative_path='References/Demo/fixture.zip'
$item.group='references'
$common=Join-Path $Root 'external-reference-test'
$reference=Join-Path $Root 'References'
$settings=Join-Path $Root 'DNA_Software/UserData/Launcher/reference-location.json'
$null=New-Item -ItemType Directory -Path $common,(Split-Path -Parent $settings) -Force
@{schema=1;target=$common}|ConvertTo-Json|Set-Content -LiteralPath $settings
$null=New-Item -ItemType Junction -Path $reference -Value $common
try {
 function curl.exe {
  $out=$args[[Array]::IndexOf($args,'--output')+1]
  if($out -ne (Join-Path $common 'Demo/fixture.zip.part')){throw 'Download did not resolve to the configured target'}
  [IO.File]::WriteAllBytes($out,$data)
  $global:LASTEXITCODE=0
  return '200'
 }
 $saved=Fetch $item
 if($saved -ne (Join-Path $common 'Demo/fixture.zip')){throw 'Archive was not published to the configured target'}
}finally{
 [IO.Directory]::Delete($reference)
}
"""
        )
        saved = self.root / "external-reference-test/Demo/fixture.zip"
        self.assertEqual(saved.read_bytes(), b"synthetic archive")

    def test_powershell_reuses_a_verified_staged_reference(self):
        self.run_setup(
            r"""
$item.relative_path='References/Demo/fixture.zip'
$item.group='references'
$stagedFolder=Join-Path $Root ('References/Updates/fixture/'+$item.expected_sha256.ToLowerInvariant())
$null=New-Item -ItemType Directory -Path $stagedFolder -Force
[IO.File]::WriteAllBytes((Join-Path $stagedFolder 'fixture.zip'),$data)
function curl.exe {throw 'Reference was already verified'}
if((Fetch $item) -ne (Join-Path $Root 'References/Demo/fixture.zip')){throw 'Wrong reference cache location'}
"""
        )
        cached = self.root / "References/Demo/fixture.zip"
        staged = next((self.root / "References/Updates").rglob("fixture.zip"))
        self.assertTrue(cached.samefile(staged))


class DemandTests(unittest.TestCase):
    def test_vep_cache_streams_and_publishes_only_after_space_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root / "References/VEP"
            archive = root / "cache.tar.gz"
            assembly = "homo_sapiens/116_GRCh38"
            cache.mkdir(parents=True)
            with tarfile.open(archive, "w:gz") as packed:
                for relative, data in (
                    ("info.txt", b"test assembly\n"),
                    ("1/1-1000.gz", b"test cache data"),
                ):
                    member = tarfile.TarInfo(f"{assembly}/{relative}")
                    member.size = len(data)
                    packed.addfile(member, io.BytesIO(data))

            with (
                patch.object(demand, "ROOT", root),
                patch.object(demand, "fetch", return_value=archive) as fetch,
            ):
                with patch.object(
                    demand.shutil, "disk_usage", return_value=Mock(free=0)
                ):
                    with self.assertRaisesRegex(OSError, "more free bytes"):
                        demand.install_vep_cache()
                self.assertFalse((cache / assembly).exists())
                installed = demand.install_vep_cache()
                self.assertEqual(installed["path"], str(cache))
                self.assertEqual(
                    (cache / assembly / "info.txt").read_bytes(), b"test assembly\n"
                )
                self.assertEqual(demand.install_vep_cache(), installed)
                self.assertEqual(fetch.call_count, 2)

    def test_zip_members_are_streamed_without_loading_the_whole_entry(self):
        data = b"synthetic archive content\n" * 150000
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "archive.zip"
            with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zipped:
                zipped.writestr("tool/data.dat", data)
            target = root / "installed"
            with patch.object(
                zipfile.ZipFile, "read", side_effect=AssertionError("Whole-member read")
            ):
                demand.place_archive(archive, target)
            self.assertEqual((target / "tool/data.dat").read_bytes(), data)

    def test_interrupted_member_keeps_existing_extracted_file(self):
        class Interrupted(io.BytesIO):
            def read(self, size=-1):
                if self.tell():
                    raise zipfile.BadZipFile("Synthetic damaged member")
                return super().read(3)

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "data.dat"
            target.write_bytes(b"existing working file")
            packed = Mock()
            packed.open.return_value = Interrupted(b"new entry bytes")
            entry = zipfile.ZipInfo("data.dat")
            entry.file_size = 15
            with self.assertRaises(zipfile.BadZipFile):
                demand._copy_zip_member(packed, entry, target)
            self.assertEqual(target.read_bytes(), b"existing working file")
            self.assertEqual(list(target.parent.iterdir()), [target])

    def test_fresh_archive_never_exposes_a_partially_extracted_installation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "archive.zip"
            with zipfile.ZipFile(archive, "w") as zipped:
                zipped.writestr("first.txt", b"verified")
                zipped.writestr("second.txt", b"fixture")
            target = root / "installed"
            original = demand._copy_zip_member

            def extract(packed, entry, path):
                self.assertFalse(target.exists())
                if entry.filename == "second.txt":
                    raise zipfile.BadZipFile("Synthetic damaged member")
                original(packed, entry, path)

            with patch.object(demand, "_copy_zip_member", side_effect=extract):
                with self.assertRaises(zipfile.BadZipFile):
                    demand.place_archive(archive, target)
            self.assertFalse(target.exists())
            self.assertFalse(list(root.glob("tmp*")))
            demand.place_archive(archive, target)
            self.assertEqual((target / "first.txt").read_bytes(), b"verified")
            self.assertEqual((target / "second.txt").read_bytes(), b"fixture")

    def test_extraction_detects_low_space_before_opening_the_member(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "data.dat"
            target.write_bytes(b"existing working file")
            packed = Mock()
            entry = zipfile.ZipInfo("data.dat")
            entry.file_size = 8 * 1024 * 1024 + 5
            with (
                patch.object(
                    demand.shutil, "disk_usage", return_value=Mock(free=8 * 1024 * 1024)
                ),
                self.assertRaisesRegex(OSError, "needs 5 more free bytes"),
            ):
                demand._copy_zip_member(packed, entry, target)
            packed.open.assert_not_called()
            self.assertEqual(target.read_bytes(), b"existing working file")

    def test_system_executable_is_wrapped_without_changing_its_permissions(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "system/plink1.9"
            source.parent.mkdir()
            source.write_bytes(b"synthetic host executable")
            with (
                patch.object(demand, "ROOT", root / "workspace"),
                patch.object(demand.os, "access", return_value=True),
                patch.object(Path, "chmod", autospec=True) as chmod,
            ):
                target = demand.publish_linux_bin(source, "plink19")
            self.assertIn(str(source), target.read_text())
            self.assertFalse(
                any(call.args[0] == source for call in chmod.call_args_list)
            )

    def test_verified_reference_download_resumes_and_checks_entire_archive(self):
        data = b"reference archive"
        with tempfile.TemporaryDirectory() as tmp:
            destination = Path(tmp) / "cache.tar.gz"
            part = destination.with_suffix(".gz.part")
            part.write_bytes(data[:5])
            response = archive_body(
                data[5:],
                206,
                **{"Content-Range": f"bytes 5-{len(data) - 1}/{len(data)}"},
            )
            with patch.object(
                demand.network_io, "open_https", return_value=response
            ) as download:
                demand.fetch_verified(pinned(data), destination)
            self.assertEqual(download.call_args.args[0].get_header("Range"), "bytes=5-")
            self.assertEqual(destination.read_bytes(), data)
            self.assertFalse(part.exists())

    def test_download_lock_prevents_a_second_transfer_using_the_same_partial(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "reference.gz"
            part = path.with_suffix(".gz.part")
            part.write_bytes(b"data")
            with (
                demand.archive_lock(path),
                patch.object(demand.network_io, "open_https") as network,
                self.assertRaisesRegex(BlockingIOError, "Another operation"),
            ):
                demand.fetch_verified(pinned(b"database"), path)
            network.assert_not_called()
            self.assertEqual(part.read_bytes(), b"data")

    def test_capped_partial_response_can_resume_in_separate_requests(self):
        data = b"0123456789"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "reference.gz"
            part = path.with_suffix(".gz.part")
            part.write_bytes(data[:2])
            first = archive_body(data[2:5], 206, **{"Content-Range": "bytes 2-4/10"})
            second = archive_body(data[5:], 206, **{"Content-Range": "bytes 5-9/10"})
            with patch.object(
                demand.network_io, "open_https", side_effect=[first, second]
            ) as network:
                with self.assertRaisesRegex(ValueError, "Incomplete download"):
                    demand.fetch_verified(pinned(data), path)
                self.assertEqual(part.read_bytes(), data[:5])
                demand.fetch_verified(pinned(data), path)
            self.assertEqual(network.call_args.args[0].get_header("Range"), "bytes=5-")
            self.assertEqual(path.read_bytes(), data)
            self.assertFalse(part.exists())

    def test_provider_returning_full_body_restarts_partial(self):
        data = b"reference data"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "reference.gz"
            part = path.with_suffix(".gz.part")
            part.write_bytes(b"old")
            with patch.object(
                demand.network_io, "open_https", return_value=archive_body(data)
            ):
                demand.fetch_verified(pinned(data), path)
            self.assertEqual(path.read_bytes(), data)
            self.assertFalse(part.exists())

    def test_provider_rejecting_a_range_gets_one_full_retry(self):
        data = b"pinned download"
        item = pinned(data)
        ranges = []

        def open_request(request, *, timeout):
            ranges.append(request.get_header("Range"))
            if len(ranges) == 1:
                raise HTTPError(item["url"], 416, "Range unavailable", {}, io.BytesIO())
            return archive_body(data)

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "reference.gz"
            path.with_suffix(".gz.part").write_bytes(data[:4])
            demand.fetch_verified(item, path, opener=open_request)
            self.assertEqual(path.read_bytes(), data)
        self.assertEqual(ranges, ["bytes=4-", None])

    def test_invalid_range_and_html_response_preserve_partial(self):
        data = b"reference data"
        for body, message in (
            (archive_body(b"wrong", 206, **{"Content-Range": "bytes 0-4/14"}), "range"),
            (
                archive_body(b"<html>", **{"Content-Type": "text/html; charset=utf-8"}),
                "web page",
            ),
        ):
            with self.subTest(message=message), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "reference.gz"
                part = path.with_suffix(".gz.part")
                part.write_bytes(data[:3])
                with (
                    patch.object(demand.network_io, "open_https", return_value=body),
                    self.assertRaisesRegex(ValueError, message),
                ):
                    demand.fetch_verified(pinned(data), path)
                self.assertEqual(part.read_bytes(), data[:3])
                self.assertFalse(path.exists())

    def test_overlong_range_discards_only_the_new_bytes(self):
        data = b"0123456789"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "reference.gz"
            part = path.with_suffix(".gz.part")
            part.write_bytes(data[:2])
            body = Mock()
            body.__enter__ = Mock(return_value=body)
            body.__exit__ = Mock(return_value=False)
            body.status = 206
            body.headers = {"Content-Range": "bytes 2-4/10"}
            body.read.side_effect = [b"23", b"456", b""]
            with (
                patch.object(demand.network_io, "open_https", return_value=body),
                self.assertRaisesRegex(ValueError, "exceeded"),
            ):
                demand.fetch_verified(pinned(data), path)
            self.assertEqual(part.read_bytes(), data[:2])
            self.assertFalse(path.exists())

    def test_publication_never_replaces_bytes_that_appeared_during_download(self):
        data = b"verified"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "reference.gz"

            def download(*_, **__):
                path.write_bytes(b"other")
                return archive_body(data)

            with self.assertRaisesRegex(ValueError, "nothing overwritten"):
                demand.fetch_verified(pinned(data), path, opener=download)
            self.assertEqual(path.read_bytes(), b"other")
            self.assertEqual(path.with_suffix(".gz.part").read_bytes(), data)

    def test_oversized_partial_is_restarted_without_requesting_a_range(self):
        data = b"pinned"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "reference.gz"
            path.with_suffix(".gz.part").write_bytes(b"too many bytes")
            with patch.object(
                demand.network_io, "open_https", return_value=archive_body(data)
            ) as network:
                demand.fetch_verified(pinned(data), path)
            self.assertIsNone(network.call_args.args[0].get_header("Range"))
            self.assertEqual(path.read_bytes(), data)

    def test_space_check_counts_only_missing_bytes_and_preserves_the_partial(self):
        data = b"123456789"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "reference.gz"
            part = path.with_suffix(".gz.part")
            part.write_bytes(data[:4])
            with (
                patch.object(
                    demand.shutil, "disk_usage", return_value=Mock(free=4)
                ) as disk,
                patch.object(demand.network_io, "open_https") as network,
                self.assertRaisesRegex(OSError, "needs 1 more free bytes"),
            ):
                demand.fetch_verified(pinned(data), path)
            disk.assert_called_once_with(path.parent)
            network.assert_not_called()
            self.assertEqual(part.read_bytes(), data[:4])

            response = archive_body(data[4:], 206, **{"Content-Range": "bytes 4-8/9"})
            with (
                patch.object(demand.shutil, "disk_usage", return_value=Mock(free=5)),
                patch.object(demand.network_io, "open_https", return_value=response),
            ):
                demand.fetch_verified(pinned(data), path)
            self.assertEqual(path.read_bytes(), data)

    def test_native_pipeline_skips_unresponsive_sockets_and_remote_context(self):
        with (
            patch.object(demand.sys, "platform", "linux"),
            patch.object(demand, "host_command", return_value="/usr/bin/docker"),
            patch.object(Path, "is_socket", return_value=True),
            patch.dict(
                os.environ, {"DOCKER_CONTEXT": "remote", "DOCKER_HOST": "tcp://remote"}
            ),
            patch.object(
                demand.subprocess,
                "run",
                side_effect=[
                    subprocess.TimeoutExpired("docker", 3),
                    Mock(returncode=0, stdout="linux\n"),
                ],
            ) as run,
        ):
            socket = demand.native_pipeline_docker_socket()
        self.assertEqual(socket, str(Path.home() / ".docker/desktop/docker.sock"))
        self.assertEqual(run.call_count, 2)
        self.assertEqual(run.call_args.args[0][1:3], ["--host", "unix://" + socket])
        self.assertNotIn("DOCKER_CONTEXT", run.call_args.kwargs["env"])
        self.assertNotIn("DOCKER_HOST", run.call_args.kwargs["env"])

    def test_nextflow_install_uses_the_verified_standalone_download(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            path_type = type(folder)
            source = folder / "download"
            source.write_bytes(b"verified nextflow distribution")
            with (
                patch.object(demand, "LOG", folder),
                patch.object(demand, "Path", path_type),
                patch.object(demand.os, "name", "posix"),
                patch.object(demand, "fetch", return_value=source) as fetch,
                patch.object(
                    runtime_security,
                    "prepared",
                    side_effect=lambda tool: demand.fetch("nextflow-dist"),
                ),
                patch.object(runtime_security, "mark_installed") as mark,
            ):
                path = path_type(demand.install("nextflow")["path"])
                self.assertEqual(demand.host_command("nextflow"), str(path))
            fetch.assert_called_once_with("nextflow-dist")
            mark.assert_called_once_with("nextflow")
            self.assertEqual(path.read_bytes(), source.read_bytes())
            self.assertTrue(os.access(path, os.X_OK))

    def test_windows_kiri_pipeline_requires_both_images_on_the_same_platform(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "main.nf").touch()
            launcher = folder / "nextflow"
            launcher.touch()
            route = system_tools.KiriRoute(["docker"], {}, "linux/amd64", "nextflow")
            prep = route._replace(image="plink")
            for platform in ("linux/amd64", "linux/arm64"):
                with (
                    self.subTest(platform=platform),
                    patch.object(demand.os, "name", "nt"),
                    patch.object(demand, "ROOT", folder),
                    patch.dict(demand.NEXTFLOW_DIST, {"relative_path": "nextflow"}),
                    patch.object(demand, "native_pipeline_source", return_value=folder),
                    patch.object(runtime_security, "cached", return_value=launcher),
                    patch.object(
                        demand,
                        "kiri_sequence_tool",
                        side_effect=[route, prep._replace(platform=platform)],
                    ),
                ):
                    setup = demand.windows_kiri_pipeline("pgs")
                if platform == "linux/amd64":
                    self.assertEqual(setup, (route, prep, folder, launcher))
                else:
                    self.assertIsNone(setup)

    def test_wsl_list_handles_utf8_utf16_and_names_with_spaces(self):
        text = "  Local Kiri  \r\n DNA-Workbench \r\n"
        wanted = {"local kiri", "dna-workbench"}
        for encoding in ("utf-8-sig", "utf-16le", "utf-16"):
            with self.subTest(encoding=encoding):
                self.assertEqual(demand._wsl_names(text.encode(encoding)), wanted)

    def test_installed_shared_opencravat_models_do_not_need_a_container(self):
        with (
            tempfile.TemporaryDirectory() as scratch,
            patch.object(
                demand, "kiri_opencravat_modules", return_value=Path("shared")
            ),
            patch.object(demand, "kiri_docker", side_effect=AssertionError),
            patch.object(demand, "ROOT", Path(scratch)),
        ):
            self.assertEqual(demand.install("opencravat-models")["path"], "shared")

    def test_opencravat_module_install_uses_shared_interprocess_lock(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            modules = root / "References/OpenCRAVAT/modules"
            prefix, env = ["fixture-docker"], {}
            route = system_tools.KiriRoute(prefix, env, "linux/amd64", "fixture")
            with (
                patch.object(demand, "ROOT", root),
                patch.object(demand, "kiri_sequence_tool", return_value=route),
                patch.object(demand, "kiri_opencravat_modules", return_value=None),
                patch.object(demand.subprocess, "run") as run,
                demand.archive_lock(modules.parent / "install-modules"),
            ):
                with self.assertRaisesRegex(BlockingIOError, "Another operation"):
                    demand.install_opencravat_models((prefix, env))
            run.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "Windows dependency status")
    def test_native_opencravat_uses_shared_references_when_its_local_modules_are_absent(
        self,
    ):
        from subprocess import CompletedProcess

        with (
            patch.object(demand, "linux_state", return_value={"running": True}),
            patch.object(demand, "distro_name", return_value="FixtureLinux"),
            patch.object(
                demand, "kiri_opencravat_modules", return_value=Path("shared")
            ),
            patch.object(
                demand.subprocess,
                "run",
                return_value=CompletedProcess(
                    [], 0, b'{"open-cravat": true, "opencravat-models": false}'
                ),
            ) as probe,
        ):
            self.assertTrue(demand.status("opencravat_run", allow_kiri=False)["ready"])
        self.assertEqual(
            probe.call_args.kwargs["creationflags"], demand.subprocess.CREATE_NO_WINDOW
        )

    @unittest.skipUnless(os.name == "nt", "Windows dependency status")
    def test_wsl_probe_does_not_trust_non_boolean_or_non_object_results(self):
        from subprocess import CompletedProcess

        for payload in (b'["samtools"]', b'{"samtools":"false"}'):
            with (
                self.subTest(payload=payload),
                patch.object(demand, "linux_state", return_value={"running": True}),
                patch.object(demand, "distro_name", return_value="FixtureLinux"),
                patch.object(
                    demand.subprocess,
                    "run",
                    return_value=CompletedProcess([], 0, payload),
                ),
            ):
                report = demand.status("vcf_qc", allow_kiri=False)
                self.assertFalse(report["ready"])
                self.assertIsNone(report["requirements"][0]["installed"])

    def test_internal_features_do_not_probe_linux(self):
        tasks = [
            t
            for t in demand.CAT["tasks"]
            if t.get("platform") != "WSL" and t.get("kind") != "launch"
        ]
        with patch.object(
            demand, "linux_state", side_effect=AssertionError("Unexpected Linux probe")
        ):
            for task in tasks:
                self.assertFalse(demand.status(task["id"])["needs_linux"])

    @unittest.skipUnless(
        os.name == "nt",
        "Stopped-WSL probe semantics apply on Windows; native Linux checks host tools",
    )
    def test_stopped_linux_not_started_or_probed_by_status(self):
        task = next(t["id"] for t in demand.CAT["tasks"] if t.get("action") == "vcf_qc")
        with (
            patch.object(system_tools, "kiri_windows_pipe_exists", return_value=False),
            patch.object(Path, "is_socket", return_value=False),
            patch.object(
                demand,
                "linux_state",
                return_value={"running": False, "disk": True, "state": "Linux starten"},
            ),
            patch.object(
                demand.subprocess,
                "run",
                side_effect=AssertionError("Unexpected process launch"),
            ),
        ):
            report = demand.status(task)
            self.assertFalse(report["ready"])
            self.assertIsNone(report["requirements"][0]["installed"])

    def test_rfmix_license_required_before_installer(self):
        with (
            patch.object(demand, "rfmix_license_reviewed", return_value=False),
            patch.object(
                demand,
                "linux_state",
                side_effect=AssertionError("Must reject before probing"),
            ),
        ):
            with self.assertRaisesRegex(ValueError, "Stanford"):
                demand.install("rfmix")

    @unittest.skipUnless(os.name == "nt", "Windows WSL installer route")
    def test_deepvariant_wsl_setup_builds_the_managed_cpu_recipe(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(demand, "LOG", Path(folder)),
            patch.object(demand, "kiri_docker", return_value=None),
            patch.object(demand.hardware, "windows_arm64", return_value=False),
            patch.object(demand, "linux_state", return_value={"running": True}),
            patch.object(
                demand, "shell", return_value="synthetic installer log"
            ) as shell,
        ):
            record = demand.install("deepvariant")
        script = "\n".join(shell.call_args.args[0])
        self.assertIn("kiri-deepvariant.Dockerfile", script)
        self.assertIn(demand.KIRI_DEEPVARIANT_IMAGE, script)
        self.assertIn("--network=none", script)
        self.assertEqual(record["tool"], "deepvariant")
        self.assertNotEqual(demand.TOOLS["deepvariant"][2], "manual")

    def test_deepvariant_setup_does_not_claim_an_unusable_image_is_ready(self):
        with (
            patch.object(demand, "kiri_docker", return_value=(["docker"], {})),
            patch.object(demand, "kiri_sequence_tool", return_value=None),
            patch.object(demand, "install_kiri_image") as build,
        ):
            with self.assertRaisesRegex(RuntimeError, "not runnable"):
                demand.install("deepvariant")
        build.assert_called_once()

    def test_cpu_deepvariant_image_needs_no_gpu_probe(self):
        with (
            patch.object(demand.os, "name", "posix"),
            patch.object(demand.platform, "machine", return_value="x86_64"),
            patch.object(
                demand, "deepvariant_docker_socket", return_value="/run/docker-dna.sock"
            ),
            patch.object(
                demand.subprocess,
                "run",
                return_value=subprocess.CompletedProcess([], 0, "linux/amd64", ""),
            ) as run,
        ):
            self.assertTrue(demand.deepvariant_regular_image({}))
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.args[0][-1], demand.KIRI_DEEPVARIANT_IMAGE)

    def test_requirement_mapping_has_no_unknown_tool(self):
        for task in demand.CAT["tasks"]:
            for name in demand.mapped(task["id"]):
                self.assertIn(name, demand.TOOLS)

    def test_linux_pip_install_uses_the_suite_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with (
                patch.object(demand, "ROOT", root),
                patch.object(demand.os, "name", "posix"),
                patch.object(demand.subprocess, "run") as run,
            ):
                result = demand.install("snps")
        self.assertIn("suite package", result["status"])
        command = run.call_args.args[0]
        self.assertIn("--target", command)
        self.assertIn("snps==2.12.1", command)
        self.assertTrue(any(part.endswith("PythonPackages") for part in command))

    def test_linux_multiqc_wrapper_calls_the_suite_module(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with (
                patch.object(demand, "ROOT", root),
                patch.object(demand.os, "name", "posix"),
                patch.object(demand.subprocess, "run"),
            ):
                demand.install("multiqc")
            text = (root / "DNA_Software/Linux/bin/multiqc").read_text()
        self.assertIn("python3 -m multiqc", text)
        self.assertIn("PythonPackages", text)

    def test_linux_plink19_names_the_package_when_it_is_missing(self):
        with (
            patch.object(demand.os, "name", "posix"),
            patch.object(demand.shutil, "which", return_value=None),
        ):
            with self.assertRaisesRegex(ValueError, "plink1.9"):
                demand.install("plink19")

    def test_linux_plink_not_windows_executable(self):
        self.assertEqual(demand.TOOLS["plink2"][1], "plink2-linux")
        item = next(i for i in demand.LOCK["items"] if i["id"] == "plink2-linux")
        self.assertIn("linux", item["url"])
        self.assertTrue(item["expected_sha256"])


if __name__ == "__main__":
    unittest.main()
