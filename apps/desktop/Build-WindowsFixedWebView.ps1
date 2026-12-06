# Build the x64 preview with an app-owned Microsoft Fixed Version Runtime.
param(
    [string]$CacheDirectory = (Join-Path $env:LOCALAPPDATA 'DNAWorkbenchBuild/WebView2'),
    [switch]$DebugBuild
)

$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT' -or $env:PROCESSOR_ARCHITECTURE -ne 'AMD64') {
    throw 'This fixed-runtime package requires a Windows x64 build host.'
}

$runtimeName = 'Microsoft.WebView2.FixedVersionRuntime.158.0.4370.61.x64'
$runtimeHash = '46F5D06FA2D0709513F0E92DF5ECE1D95ACD22B2748BB17385BD35E8B0514567'
$browserHash = 'D59FA85F4B244C71D4349203E72A78A923162DD2D503DF66BDAB93412035F786'
$runtimeUrl = "https://msedge.sf.dl.delivery.mp.microsoft.com/filestreamingservice/files/fb04cb1e-4719-4b6d-adbd-c0733f160944/$runtimeName.cab"
$tauriDirectory = Join-Path $PSScriptRoot 'src-tauri'
$runtimeDirectory = Join-Path $tauriDirectory 'WebView2Fixed'
$runtimeExecutable = Join-Path $runtimeDirectory 'msedgewebview2.exe'
New-Item -ItemType Directory -Path $CacheDirectory -Force | Out-Null
$cabinet = Join-Path $CacheDirectory "$runtimeName.cab"

if (!(Test-Path -LiteralPath $cabinet -PathType Leaf)) {
    $partial = "$cabinet.partial"
    curl.exe --fail --location --proto '=https' --retry 2 --silent --show-error --output $partial $runtimeUrl
    if ($LASTEXITCODE -ne 0) { throw 'Could not download the fixed WebView2 cabinet.' }
    if ((Get-FileHash -LiteralPath $partial -Algorithm SHA256).Hash -ne $runtimeHash) {
        throw 'The downloaded WebView2 cabinet does not match the pinned SHA-256.'
    }
    Move-Item -LiteralPath $partial -Destination $cabinet
}

if ((Get-FileHash -LiteralPath $cabinet -Algorithm SHA256).Hash -ne $runtimeHash) {
    throw 'The cached WebView2 cabinet does not match the pinned SHA-256.'
}
$signature = Get-AuthenticodeSignature -LiteralPath $cabinet
if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'CN=Microsoft Corporation(?:,|$)') {
    throw 'Expected a valid Microsoft Authenticode signature on the WebView2 cabinet.'
}

if (!(Test-Path -LiteralPath $runtimeDirectory)) {
    $scratch = Join-Path $tauriDirectory ('target/webview-expand-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $scratch -Force | Out-Null
    expand.exe $cabinet '-F:*' $scratch | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Could not expand the fixed WebView2 cabinet.' }
    $expanded = (Resolve-Path -LiteralPath (Join-Path $scratch $runtimeName)).Path
    $destinationParent = (Resolve-Path -LiteralPath $tauriDirectory).Path
    if ((Split-Path $expanded -Parent) -ne (Resolve-Path -LiteralPath $scratch).Path -or
        (Split-Path $runtimeDirectory -Parent) -ne $destinationParent) {
        throw 'WebView2 staging paths are outside the Tauri build directory.'
    }
    Move-Item -LiteralPath $expanded -Destination $runtimeDirectory
}

$browser = Get-Item -LiteralPath $runtimeExecutable
if ($browser.VersionInfo.ProductVersion -ne '158.0.4370.61' -or
    (Get-FileHash -LiteralPath $runtimeExecutable -Algorithm SHA256).Hash -ne $browserHash) {
    throw 'The staged WebView2 binary does not match the pinned runtime version.'
}

$buildArgs = @('tauri', 'build', '--bundles', 'nsis', '--config', 'src-tauri/windows.fixed-webview.conf.json')
if ($DebugBuild) {
    # Avoid lengthy LZMA compression during local installer smoke builds.
    $buildArgs += @('--debug', '--config', '{"bundle":{"windows":{"nsis":{"compression":"zlib"}}}}')
}
Push-Location -LiteralPath $PSScriptRoot
try {
    bun @buildArgs
    if ($LASTEXITCODE -ne 0) { throw 'The fixed-WebView2 NSIS build failed.' }
} finally {
    Pop-Location
}
