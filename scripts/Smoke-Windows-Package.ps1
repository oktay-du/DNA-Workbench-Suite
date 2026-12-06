# Synthetic smoke checks for a staged Windows x64 DNA Workbench package.
# Intended for CI or a clean host after Expand-Archive of the release ZIP,
# or against the DNAWorkbench_Release/<version> staging folder.
param(
    [Parameter(Mandatory = $true)][string]$PackageRoot,
    [string]$PreviousVersion = "1.0.13",
    [string]$ReportPath = ""
)

$ErrorActionPreference = "Stop"
$PackageRoot = (Resolve-Path -LiteralPath $PackageRoot).Path
$exe = Join-Path $PackageRoot "DNA_Launcher.exe"
$report = if ($ReportPath) { $ReportPath } else { Join-Path $PackageRoot "windows-package-smoke.json" }

$checks = @()
function Add-Check([string]$Name, [bool]$Ok, [string]$Detail) {
    $script:checks += [ordered]@{ name = $Name; ok = $Ok; detail = $Detail }
    if (-not $Ok) { Write-Error "$Name failed: $Detail" }
}

$extractRoot = $null
try {
    Add-Check "launcher-exe" (Test-Path -LiteralPath $exe) $exe

    # Windows release layout keeps Python under DNAWorkbench_Source.zip (and inside the
    # EXE core payload). Prefer an extracted tree when present; otherwise expand the
    # source archive into a temp folder outside PackageRoot so RC checksums stay clean.
    $launcher = Join-Path $PackageRoot "DNA_Software/Launcher"
    $sourceZip = Join-Path $PackageRoot "DNAWorkbench_Source.zip"
    $extractedSource = $false
    if (-not (Test-Path -LiteralPath $launcher)) {
        Add-Check "source-zip" (Test-Path -LiteralPath $sourceZip) $sourceZip
        $tempBase = if ($env:RUNNER_TEMP) { $env:RUNNER_TEMP } else { [System.IO.Path]::GetTempPath() }
        $extractRoot = Join-Path $tempBase ("dna-win-smoke-source-" + [guid]::NewGuid().ToString("N"))
        New-Item -ItemType Directory -Path $extractRoot | Out-Null
        Expand-Archive -LiteralPath $sourceZip -DestinationPath $extractRoot
        $launcher = Join-Path $extractRoot "DNA_Software/Launcher"
        $extractedSource = $true
    }

    Add-Check "launcher-folder" (Test-Path -LiteralPath $launcher) $launcher
    Add-Check "suite-v2-module" (Test-Path -LiteralPath (Join-Path $launcher "suite_v2.py")) "suite_v2.py"
    Add-Check "report-fts-module" (Test-Path -LiteralPath (Join-Path $launcher "report_fts.py")) "report_fts.py"
    Add-Check "report-model-module" (Test-Path -LiteralPath (Join-Path $launcher "report_model.py")) "report_model.py"
    $suiteRoot = Split-Path -Parent (Split-Path -Parent $launcher)
    Add-Check "bundled-workspace-preview" (Test-Path -LiteralPath (Join-Path $suiteRoot "apps/web/dist/assets/main.js")) "apps/web/dist/assets/main.js"
    Add-Check "release-integrity" (Test-Path -LiteralPath (Join-Path $launcher "release-integrity.json")) "release-integrity.json"

    $integrity = Get-Content -LiteralPath (Join-Path $launcher "release-integrity.json") -Raw | ConvertFrom-Json
    Add-Check "integrity-version-present" ([string]::IsNullOrWhiteSpace($integrity.version) -eq $false) $integrity.version

    # Upgrade note: packages remain side-by-side; this smoke does not mutate a 1.0.13 install.
    $upgrade = [ordered]@{
        from = $PreviousVersion
        to = $integrity.version
        strategy = "side-by-side-extract-then-copy-UserData"
        dialogs = "legacy C#/WebView2 dialogs remain default until Tauri replacement is proven"
        source_layout = $(if ($extractedSource) { "DNAWorkbench_Source.zip" } else { "extracted-tree" })
    }

    python (Join-Path $launcher "dna_cli.py") commands --search reports | Out-Null
    Add-Check "cli-reports-commands" ($LASTEXITCODE -eq 0) "dna_cli.py commands --search reports"

    $result = [ordered]@{
        package_root = $PackageRoot
        generated_at = (Get-Date).ToString("o")
        upgrade = $upgrade
        checks = $checks
    }
    $result | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $report -Encoding utf8
    Write-Host "Wrote $report"
}
finally {
    if ($extractRoot -and (Test-Path -LiteralPath $extractRoot)) {
        Remove-Item -LiteralPath $extractRoot -Recurse -Force
    }
}
exit 0
