import hashlib, json, os, shutil, subprocess, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import portable_paths, portable_json


class PortableTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.root = self.base / "Suite with spaces"
        self.root.mkdir()
        self.env = patch.dict(os.environ)
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_process_caches_are_children_of_app(self):
        portable_paths.configure(self.root)
        for key in (
            "TEMP",
            "TMP",
            "PIP_CACHE_DIR",
            "HF_HOME",
            "APPDATA",
            "LOCALAPPDATA",
            "UV_CACHE_DIR",
            "JUPYTER_RUNTIME_DIR",
        ):
            self.assertTrue(Path(os.environ[key]).is_relative_to(self.root))
            self.assertTrue(Path(os.environ[key]).is_dir())

    def test_previous_roots_are_reread_when_the_record_changes(self):
        portable_paths.configure(self.root)
        renamed = self.base / "Renamed suite"
        self.root.rename(renamed)
        self.root = renamed
        portable_paths.configure(renamed)
        old = str(self.base / "Suite with spaces" / "Projects/p/calls.vcf")
        moved = portable_paths.rebase(old, renamed)
        self.assertEqual(moved, str(renamed / "Projects/p/calls.vcf"))
        self.assertEqual(portable_paths.rebase(old, renamed), moved)
        first = portable_json.loads('{"count": 1, "nested": {"ok": true}}')
        first["count"] = 9
        first["nested"]["ok"] = False
        second = portable_json.loads('{"count": 1, "nested": {"ok": true}}')
        self.assertEqual(second, {"count": 1, "nested": {"ok": True}})
        record = renamed / "DNA_Software/UserData/Launcher/portable-location.json"
        data = json.loads(record.read_text(encoding="utf-8"))
        data["previous_roots"] = []
        record.write_text(json.dumps(data), encoding="utf-8")
        portable_json._CACHE["sentinel"] = {"stale": True}
        self.assertEqual(portable_paths.rebase(old, renamed), old)
        self.assertNotIn("sentinel", portable_json._CACHE)

    def test_old_reference_drive_paths_follow_the_managed_store(self):
        settings = self.root / "DNA_Software/UserData/Launcher/reference-location.json"
        settings.parent.mkdir(parents=True)
        settings.write_text(
            json.dumps(
                {
                    "schema": 1,
                    "target": "G:/Shared/References",
                    "previous_targets": ["D:/Shared/References", "D:/Private"],
                }
            ),
            encoding="utf-8",
        )
        expected = str(self.root / "References" / "build" / "sample.fa")
        for path in (
            "D:/Shared/References/build/sample.fa",
            "/mnt/d/Shared/References/build/sample.fa",
        ):
            self.assertEqual(portable_paths.rebase(path, self.root, []), expected)
        for path in (
            "D:/Private/sample.fa",
            "D:/Shared/References-other/sample.fa",
            "D:/Shared/References/../sample.fa",
        ):
            self.assertEqual(portable_paths.rebase(path, self.root, []), path)

    @unittest.skipUnless(os.name == "nt", "Requires Windows junctions")
    def test_reference_repair_finds_the_marked_store_after_a_drive_change(self):
        launcher = Path(__file__).resolve().with_name("Portable.ps1")
        harness = self.base / "reference-repair.ps1"
        harness.write_text(
            r"""
param([string]$Portable, [string]$Root)
$ErrorActionPreference = 'Stop'
. $Portable
$target = Join-Path (Split-Path -Parent $Root) 'Shared References'
$reference = Join-Path $Root 'References'
$settings = Join-Path $Root 'DNA_Software/UserData/Launcher/reference-location.json'
$null = New-Item -ItemType Directory -Path $target, (Split-Path -Parent $settings) -Force
[IO.File]::WriteAllText((Join-Path $target 'test.txt'), 'synthetic')
@{schema=1; target=$target} | ConvertTo-Json | Set-Content -LiteralPath $settings
try {
 $healthy = Repair-DnaReferenceStorage $Root
 if (-not $healthy.repaired) { throw 'Missing junction was not created' }
 $config = Get-Content -LiteralPath $settings -Raw | ConvertFrom-Json
 if ($config.store_id -notmatch '^[0-9a-f]{32}$') { throw 'Store identifier was not persisted' }
 [IO.Directory]::Delete($reference)
 $unused = [string](([char[]]'ZYXWVUTSRQPONMLKJIHGFED' |
  Where-Object { -not [IO.Directory]::Exists(([string]$_ + ':\')) } |
  Select-Object -First 1))
 if (-not $unused) { throw 'No unused synthetic drive letter' }
 $previous = $unused + $target.Substring(1)
 $config.target = $previous
 $knownId = $config.store_id
 $config.store_id = [Guid]::NewGuid().ToString('N')
 $config | ConvertTo-Json | Set-Content -LiteralPath $settings
 try {
  $null = Repair-DnaReferenceStorage $Root
  throw 'A path match without the known identifier was selected'
 } catch {
  if ($_.Exception.Message -notlike '*unavailable or ambiguous*') { throw }
 }
 if ([IO.Directory]::Exists($reference)) { throw 'A local store was created' }
 $config.store_id = $knownId
 $config | ConvertTo-Json | Set-Content -LiteralPath $settings
 $moved = Repair-DnaReferenceStorage $Root
 if ($moved.target -ne $target -or -not $moved.repaired) { throw 'Moved store was not found' }
 $config = Get-Content -LiteralPath $settings -Raw | ConvertFrom-Json
 if ($previous -notin $config.previous_targets) { throw 'Old path not remembered' }
 if ((Repair-DnaReferenceStorage $Root).repaired) { throw 'Healthy mount was replaced' }
 if ([IO.File]::ReadAllText((Join-Path $reference 'test.txt')) -ne 'synthetic') {
  throw 'Reference access failed'
 }
 [IO.Directory]::Delete($reference)
 $retired = Join-Path (Split-Path -Parent $Root) 'Retired fixture directory'
 $null = New-Item -ItemType Directory -Path $retired
 $null = New-Item -ItemType Junction -Path $reference -Value $retired
 [IO.Directory]::Delete($retired)
 if (-not (Repair-DnaReferenceStorage $Root).repaired) { throw 'Dangling junction was not repaired' }
 [IO.Directory]::Delete($reference)
 $null = New-Item -ItemType Directory -Path $reference
 [IO.File]::WriteAllText((Join-Path $reference 'keep.txt'), 'preserved')
 try {
  $null = Repair-DnaReferenceStorage $Root
  throw 'Real directory was accepted as an app-managed link'
 } catch {
  if ($_.Exception.Message -notlike '*existing References entry*') { throw }
 }
 if ([IO.File]::ReadAllText((Join-Path $reference 'keep.txt')) -ne 'preserved') {
  throw 'Existing directory was modified'
 }
} finally {
 $entry = Get-Item -LiteralPath $reference -Force -ErrorAction SilentlyContinue
 if ($entry.LinkType -eq 'Junction') { [IO.Directory]::Delete($reference) }
}
""".lstrip(),
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                str(
                    Path(os.environ["SystemRoot"])
                    / "System32/WindowsPowerShell/v1.0/powershell.exe"
                ),
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(harness),
                str(launcher),
                str(self.root),
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_move_preserves_unknown_location_metadata(self):
        portable_paths.configure(self.root)
        record = self.root / "DNA_Software/UserData/Launcher/portable-location.json"
        original = json.loads(record.read_bytes())
        original["local_override"] = {"group": "Ö 1"}
        record.write_text(json.dumps(original), encoding="utf-8")
        new = self.base / "Neue Kopie"
        self.root.rename(new)
        moved = portable_paths.configure(new)
        self.assertEqual(moved["local_override"], original["local_override"])
        self.assertEqual(moved, portable_paths.configure(new))

    def test_move_records_old_location(self):
        portable_paths.configure(self.root)
        new = self.base / "Renamed suite"
        self.root.rename(new)
        data = portable_paths.configure(new)
        self.root = new
        self.assertEqual(data["previous_roots"], [str(self.base / "Suite with spaces")])

    def test_corrupt_location_remembers_the_last_valid_install_root(self):
        portable_paths.configure(self.root)
        previous = self.root
        self.root = self.base / "New Workspace"
        previous.rename(self.root)
        portable_paths.configure(self.root)
        record = self.root / "DNA_Software/UserData/Launcher/portable-location.json"
        backup = record.with_suffix(".json.bak")
        saved = backup.read_bytes()
        record.write_text("[false]", encoding="utf-8")

        result = portable_paths.configure(self.root)
        self.assertEqual(result["previous_roots"], [str(previous)])
        self.assertEqual(json.loads(record.read_bytes()), result)
        self.assertEqual(backup.read_bytes(), saved)
        self.assertEqual(
            portable_paths.rebase(str(previous / "Projects/reference"), self.root),
            str(self.root / "Projects/reference"),
        )

    def test_location_ignores_non_path_aliases_without_losing_valid_ones(self):
        portable_paths.configure(self.root)
        record = self.root / "DNA_Software/UserData/Launcher/portable-location.json"
        record.write_text(
            json.dumps(
                {
                    "root": str(self.root),
                    "previous_roots": [None, 42, "relative", "D:/Previous"],
                }
            ),
            encoding="utf-8",
        )
        self.assertEqual(
            portable_paths.configure(self.root)["previous_roots"], ["D:/Previous"]
        )
        self.assertEqual(portable_paths.remembered_roots(self.root), ["D:/Previous"])

    def test_linux_alias_comparison_respects_directory_case(self):
        alias = "/opt/Original Suite"
        mismatched = "/opt/original suite/Projects/profile/check.txt"
        actual = alias + "/Projects/profile/check.txt"
        self.assertEqual(
            portable_paths.rebase(mismatched, self.root, [alias]), mismatched
        )
        self.assertEqual(
            portable_paths.rebase(actual, self.root, [alias]),
            str(self.root / "Projects/profile/check.txt"),
        )

    def test_rebase_only_internal_paths(self):
        root = self.root
        old = "F:\\Previous Suite"
        value = {
            "path": old + "\\Projects\\p\\job\\Results\\calls.vcf",
            "outside": "F:\\Other Documents\\report.pdf",
            "note": "See " + old + "\\DNA_Archiv",
            "count": 20,
        }
        result = portable_paths.rebase(value, root, [old])
        self.assertEqual(result["path"], str(root / "Projects/p/job/Results/calls.vcf"))
        self.assertEqual(result["outside"], value["outside"])
        self.assertEqual(result["note"], value["note"])

    def test_rebase_does_not_change_evidence_bytes(self):
        (self.root / "DNA_Archiv").mkdir()
        p = self.root / "manifest.json"
        p.write_text(json.dumps({"path": "F:\\Old\\DNA_Archiv\\p\\calls.vcf"}))
        before = hashlib.sha256(p.read_bytes()).hexdigest()
        with patch.object(
            portable_json,
            "rebase",
            side_effect=lambda v: portable_paths.rebase(v, self.root, ["F:\\Old"]),
        ):
            value = portable_json.loads(p.read_text())
        self.assertTrue(Path(value["path"]).is_relative_to(self.root))
        self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(), before)

    def test_external_private_archive_is_not_claimed_by_relocated_app(self):
        path = "D:/DNA_Archiv/01_Originaldownloads/person/raw.txt"
        self.assertEqual(portable_paths.rebase(path, self.root, ["D:/"]), path)

    def test_traversal_is_not_rebased(self):
        value = "F:\\Old\\DNA_Archiv\\..\\..\\external.txt"
        self.assertEqual(portable_paths.rebase(value, self.root, ["F:\\Old"]), value)

    def test_move_into_old_root_does_not_double_prefix_current_paths(self):
        new = self.base / "Projects/New Suite"
        value = str(new / "DNA_Archiv/p/input.vcf")
        self.assertEqual(portable_paths.rebase(value, new, [str(self.base)]), value)

    def powershell(self, script, **env):
        p = subprocess.run(
            [
                "powershell.exe" if os.name == "nt" else "pwsh",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-Command",
                script,
            ],
            capture_output=True,
            timeout=30,
            env=dict(
                os.environ,
                TEST_PS=str(Path(__file__).with_name("Portable.ps1")),
                TEST_ROOT=str(self.root),
                **env,
            ),
        )
        self.assertEqual(p.returncode, 0, p.stderr.decode(errors="replace"))
        return p.stdout.decode("utf-8-sig", errors="replace").strip()

    @unittest.skipUnless(os.name == "nt" or shutil.which("pwsh"), "PowerShell")
    def test_automatic_wsl_shutdown_requires_confirmed_idle_state(self):
        result = self.powershell(
            r"""
$ErrorActionPreference = 'Stop'
. $env:TEST_PS
$script:shutdowns = 0
function wsl.exe {
    switch ($args -join ' ') {
        '--list --running --quiet' {
            $global:LASTEXITCODE = $listCode
            if ($active) { "U`0b`0u`0n`0t`0u`0`r"; 'Other distro' }
            "`0`r"
        }
        '--shutdown' {
            $script:shutdowns++
            $global:LASTEXITCODE = $shutdownCode
        }
        default { throw 'Unexpected WSL command' }
    }
}
$listCode = 1
$shutdownCode = 0
$active = $false
try { Stop-DnaIdleWsl } catch { "list error: $script:shutdowns" }
$listCode = 0
$active = $true
Stop-DnaIdleWsl
"busy: $script:shutdowns"
$active = $false
Stop-DnaIdleWsl
"idle: $script:shutdowns"
$shutdownCode = 1
try { Stop-DnaIdleWsl } catch { "shutdown error: $script:shutdowns" }
"""
        )
        self.assertEqual(
            result.splitlines(),
            [
                "list error: 0",
                "Ubuntu",
                "Other distro",
                "busy: 0",
                "idle: 1",
                "shutdown error: 2",
            ],
        )

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell")
    def test_mount_retains_nested_folder_and_spaces(self):
        output = self.powershell(". $env:TEST_PS; Get-DnaLinuxRoot $env:TEST_ROOT")
        expected = "/mnt/" + self.root.drive[0].lower() + self.root.as_posix()[2:]
        self.assertEqual(output, expected)

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell")
    def test_distro_identity_matches_powershell(self):
        with patch.object(portable_paths, "registered", return_value=[]):
            expected = portable_paths.distro_name(self.root)
        self.assertEqual(
            self.powershell(". $env:TEST_PS; Get-DnaDistroName $env:TEST_ROOT"),
            expected,
        )

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell")
    def test_swap_update_preserves_other_host_settings(self):
        config = self.base / "fake.wslconfig"
        config.write_text(
            "# keep comment\n[wsl2]\nmemory=9GB\nswap=4GB\nswapFile=C:\\\\old.vhdx\n[experimental]\nfoo=keep\n"
        )
        self.powershell(
            ". $env:TEST_PS; Set-DnaSwapFile $env:TEST_ROOT $env:TEST_CONFIG | ConvertTo-Json",
            TEST_CONFIG=str(config),
        )
        content = config.read_text()
        for item in ("# keep comment", "memory=9GB", "swap=4GB", "foo=keep"):
            self.assertIn(item, content)
        self.assertEqual(content.lower().count("swapfile="), 1)
        self.assertIn(str(self.root).replace("\\", "\\\\"), content)
        self.assertTrue(
            list((self.root / "DNA_Software/UserData/HostBackups").glob("*"))
        )
        self.assertFalse(
            json.loads(
                self.powershell(
                    ". $env:TEST_PS; Set-DnaSwapFile $env:TEST_ROOT $env:TEST_CONFIG | ConvertTo-Json",
                    TEST_CONFIG=str(config),
                )
            )["changed"]
        )

    def test_shell_scripts_are_not_bound_to_drive_d(self):
        base = Path(__file__).resolve().parent.parent / "Start"
        for name in (
            "DNA.ps1",
            "profile-dna.sh",
            "docker-dna.sh",
            "linux-launch.sh",
            "containers-compose.yaml",
        ):
            text = (base / name).read_text(encoding="utf-8-sig")
            self.assertNotIn("/mnt/d", text, name)


if __name__ == "__main__":
    unittest.main()
