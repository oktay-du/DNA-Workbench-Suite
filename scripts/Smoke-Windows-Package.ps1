# Synthetic smoke checks for a staged Windows x64 DNA Workbench package.
# Intended for CI or a clean host after Expand-Archive of the release ZIP.
param(
    [Parameter(Mandatory = $true)][string]$PackageRoot,
    [string]$PreviousVersion = "1.0.13",
    [string]$ReportPath = ""
)

$ErrorActionPreference = "Stop"
$PackageRoot = (Resolve-Path -LiteralPath $PackageRoot).Path
$exe = Join-Path $PackageRoot "DNA_Launcher.exe"
$launcher = Join-Path $PackageRoot "DNA_Software/Launcher"
$report = if ($ReportPath) { $ReportPath } else { Join-Path $PackageRoot "windows-package-smoke.json" }

$checks = @()
function Add-Check([string]$Name, [bool]$Ok, [string]$Detail) {
    $script:checks += [ordered]@{ name = $Name; ok = $Ok; detail = $Detail }
    if (-not $Ok) { Write-Error "$Name failed: $Detail" }
}

Add-Check "launcher-exe" (Test-Path -LiteralPath $exe) $exe
Add-Check "launcher-folder" (Test-Path -LiteralPath $launcher) $launcher
Add-Check "suite-v2-module" (Test-Path -LiteralPath (Join-Path $launcher "suite_v2.py")) "suite_v2.py"
Add-Check "report-fts-module" (Test-Path -LiteralPath (Join-Path $launcher "report_fts.py")) "report_fts.py"
Add-Check "report-model-module" (Test-Path -LiteralPath (Join-Path $launcher "report_model.py")) "report_model.py"
Add-Check "release-integrity" (Test-Path -LiteralPath (Join-Path $launcher "release-integrity.json")) "release-integrity.json"

$integrity = Get-Content -LiteralPath (Join-Path $launcher "release-integrity.json") -Raw | ConvertFrom-Json
Add-Check "integrity-version-present" ([string]::IsNullOrWhiteSpace($integrity.version) -eq $false) $integrity.version

# Upgrade note: packages remain side-by-side; this smoke does not mutate a 1.0.13 install.
$upgrade = [ordered]@{
    from = $PreviousVersion
    to = $integrity.version
    strategy = "side-by-side-extract-then-copy-UserData"
    dialogs = "legacy C#/WebView2 dialogs remain default until Tauri replacement is proven"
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
exit 0
