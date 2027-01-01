# DNA Workbench Suite 2.1.10 | Windows x64

Private source snapshot. Version source is `DNA_Software/Launcher/install-lock.json → app_version`. It must match Version in `scripts/sharedsetup-profile.json`. Desktop entry is `DNA_Launcher.exe`. The CLI and MCP adapters are included. SharedSetup v3 client changes are integrated into the source. Packaging uses the pinned SharedSetup v2 engine. A v3 registry approval is optional for building.

## Prerequisites

Use Windows x64, CPython 3.14.11 x64 with the GIL as python.exe on PATH, Git for Windows and PowerShell 7 as pwsh. Use a clean source extraction outside the dependency and output directories. No private build dependencies are known. External toolchains and cached binary packages are not shipped. No signing key, user profile, model or account is required for the app folder.

The x64 launcher needs .NET Framework 4.8 with Framework64 v4.0.30319 csc.exe, System.Drawing, WinForms and PowerShell 7. Use a short writable extraction path. The launcher script generates an icon, assembles the core payload and compiles DNA_Launcher.exe. WebView2 Runtime is needed to use the desktop. The alternative Tauri and Rust projects are included but are not the standard x64 launcher.

Prepare C:\stage\deps with the following unchanged files.

- python-full.zip is the Windows x64 archive from the python-windows item in DNA_Software/Launcher/install-lock.json, renamed locally. Check expected_sha256.
- wheels\ must contain every wheel in scripts/sharedsetup-dna-wheels.json by exact filename and SHA-256. Use the corresponding PyPI package release files.
- On first build DNA_Software/Launcher/fetch_webview_sdk.py reads the pinned Microsoft.Web.WebView2 1.0.4443.33 SDK from NuGet and verifies its hash. For offline use pre-stage the verified SDK output in DNA_Software/Launcher/WebView2 including SDK-LICENSE.txt. No SDK binaries are embedded here.

## Build the app folder before creating an installer

Run in PowerShell from the extracted directory containing BUILD.md. Use an existing dependency folder and a new output directory. Git is used for the local file inventory only. Initialize the index once in this clean copy. This creates no commit or remote.

```powershell
$ErrorActionPreference = 'Stop'
git init -q
if ($LASTEXITCODE) { throw 'Git init failed' }
git -c core.autocrlf=false add -f -N -- .
if ($LASTEXITCODE) { throw 'Git inventory failed' }
$env:PYTHONUTF8 = '1'
$env:PYTHON_JIT = '1'
python -B .\scripts\Build-WindowsPackage.py --dependencies C:\stage\deps --output C:\stage\DNA-Workbench-Suite-2.1.10 --payload-only
if ($LASTEXITCODE) { throw 'App build failed' }
```

The complete pre-installer directory is `C:\stage\DNA-Workbench-Suite-2.1.10\app`. Launch `DNA_Launcher.exe` inside it. The parent contains profile.json, payload-sha256.json and build.lock.json. Keep the entire app directory together.

## Installer integration

The installer uses the same program for setup and updates. Preserve the profile's Entry, Id, Folder, Preserve and license entries. Keep both scripts/sharedsetup-baseline files. The engine is an external input from https://github.com/oktay-du/SharedSetup/releases/download/v2/SharedSetup-win-x64.zip . Its SHA-256 is `20f0a15ff538a1cf357650c1f1ef338d671fe5a5f34de6fb9a9b8a8bc17f5398`. The builder verifies the ZIP and the engine. A local archive can be supplied with --setup-zip.

This snapshot contains changes after the previous build of the same version. The historical installer lock is in installer-reference/previous-build.lock.json. It is not a lock for this changed payload. Before packaging for distribution increase the app version and matching profile version, refresh generated version metadata and use a new output directory. The following command is for that next version. The guard rejects a changed payload at the previous version.

```powershell
python -B .\scripts\Build-WindowsPackage.py --dependencies C:\stage\deps --output C:\stage\dna-next --setup-zip C:\stage\deps\SharedSetup-win-x64.zip --previous-lock .\installer-reference\previous-build.lock.json
if ($LASTEXITCODE) { throw 'Installer build failed' }
```

Installer name pattern is `dna-workbench-suite-<Version>-x64.exe`. No installer is shipped in this source archive.

## Verification

SOURCE-SHA256SUMS covers every other archive member. The fingerprint of the 732 application source files before adding handover documents and any Git-ignored setup inputs is `6abf6c3518bdef90cc544e2248a4829c4347946b78087554ce7fe14f2ef2f9b1`. The build lock generated after extraction also accounts for the indexed handover files.
