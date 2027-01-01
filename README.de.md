# DNA Workbench Suite

[![Latest release](https://img.shields.io/github/v/release/oktay-du/DNA-Workbench-Suite)](https://github.com/oktay-du/DNA-Workbench-Suite/releases/latest) [![Downloads](https://img.shields.io/github/downloads/oktay-du/DNA-Workbench-Suite/total)](https://github.com/oktay-du/DNA-Workbench-Suite/releases) [![Quality](https://github.com/oktay-du/DNA-Workbench-Suite/actions/workflows/quality.yml/badge.svg?branch=main)](https://github.com/oktay-du/DNA-Workbench-Suite/actions/workflows/quality.yml) [![CodeQL](https://github.com/oktay-du/DNA-Workbench-Suite/actions/workflows/codeql.yml/badge.svg?branch=main)](https://github.com/oktay-du/DNA-Workbench-Suite/actions/workflows/codeql.yml)

**DNA-Daten im Stammbaum vergleichen**

Ordne DNA-Dateien den Personen in deinem Stammbaum zu. Vergleiche gemeinsame Abschnitte und prüfe für jeden Befund, aus welcher Datei er stammt.

[Windows x64 · EXE](https://github.com/oktay-du/DNA-Workbench-Suite/releases/download/v2.1.10-build.4/dna-workbench-suite-2.1.10-x64.exe) · [Debian · DEB](https://github.com/oktay-du/DNA-Workbench-Suite/releases/download/v2.1.10-build.4/dna-workbench_2.1.10-4_all.deb)

[Projektseite](https://oktay-du.github.io/DNA-Workbench-Suite/) · [Release v2.1.10-build.4](https://github.com/oktay-du/DNA-Workbench-Suite/releases/tag/v2.1.10-build.4) · [SHA-256](https://github.com/oktay-du/DNA-Workbench-Suite/releases/download/v2.1.10-build.4/SHA256SUMS.txt) · [English](README.md)

[![DNA Workbench Suite · Windows](docs/images/workspace-view-1.png)](https://oktay-du.github.io/DNA-Workbench-Suite/#tour)

## Windows

Öffne die EXE und bestätige in SharedSetup den Zielordner und die Lizenzen. Für ein Update schließt du die App und öffnest die neue EXE. Desktop, CLI und MCP sind im selben Paket enthalten. Wenn du keine Netzwerkverwaltung brauchst, entferne das Häkchen bei „SharedSetup Network“. Die Option richtet einen Autostart für dein Benutzerkonto ein.

Öffne zunächst die Beispieldaten. Für persönliche Dateien brauchst du die Zustimmung der betroffenen Personen. Lade sensible Daten und Berichte nicht in öffentliche Issues hoch.

Starte die Befehle einzeln in PowerShell im Installationsordner. Die zweite Zeile startet den MCP-Server.

```powershell
& ".\DNA.cmd" commands
& ".\DNA.cmd" mcp
```

## Debian

CLI und MCP enthalten die Befehlsübersicht und den lokalen Dienst. Einige Analysen benötigen zusätzliche Laufzeiten und Daten. Die Windows-Oberfläche ist separat.

```sh
sudo apt install ./dna-workbench_2.1.10-4_all.deb
dna-workbench commands
dna-workbench mcp
```

[Debian · CLI & MCP](packaging-deb/HOWTO.md)

<details>
<summary>Mit CLI oder MCP installieren und aktualisieren</summary>

Prüfe im Downloadordner den Plan für einen leeren Zielordner.

```powershell
$setup = ".\dna-workbench-suite-2.1.10-x64.exe"
$ziel = "$env:LOCALAPPDATA\Programs\DNA-Workbench-Suite"
$env:SHAREDSETUP_REPORT = "$env:TEMP\workspace-plan.txt"
Start-Process $setup -Wait -ArgumentList "--plan install `"$ziel`" --no-network"
Get-Content $env:SHAREDSETUP_REPORT
```

Erst nach Prüfung und Zustimmung zu den Lizenzen im Assistenten ausführen.

```powershell
Start-Process $setup -Wait -PassThru -ArgumentList "--apply install `"$ziel`" --confirm --accept --no-network"
```

Für ein Update verwende den registrierten Ordner und ersetze in beiden Befehlen `install` durch `update`. Starte für MCP die Setup-EXE mit `--setup-mcp`. `setup_plan` zeigt die Aktion an. `setup_install` / `setup_update` führen sie nach lokaler Bestätigung aus.

</details>

[Tour · 36 languages](https://oktay-du.github.io/DNA-Workbench-Suite/guide.html#tour) · [Translations](docs/readme/) · [Privacy](docs/PRIVACY.md) · [Command reference](docs/reference/APP_CONTROL.md)

<details>
<summary>Quellcode und Paketbau</summary>

Alle Windows-Releases verwenden SharedSetup. Für den Paketbau gelten die versionierten Vorgaben im [SharedSetup catalog](https://github.com/oktay-du/SharedSetup/tree/fa5fb37b516e22ccc8295265cbfc7be0e0c46109/catalog). Der Debian-Build liest seine Abhängigkeiten mit `SHAREDSETUP_COMMIT=fa5fb37b516e22ccc8295265cbfc7be0e0c46109`.

[Feature list](docs/reference/FEATURES.md)

[Development](docs/DEVELOPMENT.md)

</details>

[License](LICENSE) · [Issues](https://github.com/oktay-du/DNA-Workbench-Suite/issues) · [Security](https://github.com/oktay-du/DNA-Workbench-Suite/security/policy)
