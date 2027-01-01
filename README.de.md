# DNA Workbench Suite

[![Latest release](https://img.shields.io/github/v/release/oktay-du/DNA-Workbench-Suite)](https://github.com/oktay-du/DNA-Workbench-Suite/releases/latest) [![Downloads](https://img.shields.io/github/downloads/oktay-du/DNA-Workbench-Suite/total)](https://github.com/oktay-du/DNA-Workbench-Suite/releases) [![Quality](https://github.com/oktay-du/DNA-Workbench-Suite/actions/workflows/quality.yml/badge.svg?branch=main)](https://github.com/oktay-du/DNA-Workbench-Suite/actions/workflows/quality.yml) [![CodeQL](https://github.com/oktay-du/DNA-Workbench-Suite/actions/workflows/codeql.yml/badge.svg?branch=main)](https://github.com/oktay-du/DNA-Workbench-Suite/actions/workflows/codeql.yml)

**DNA-Daten im Stammbaum vergleichen**

Ordne DNA-Dateien den Personen in deinem Stammbaum zu. Vergleiche gemeinsame Abschnitte und prüfe für jeden Befund, aus welcher Datei er stammt.

[Windows x64 · EXE](https://github.com/oktay-du/DNA-Workbench-Suite/releases/download/v2.1.10-build.4/dna-workbench-suite-2.1.10-x64.exe) · [Debian · DEB](https://github.com/oktay-du/DNA-Workbench-Suite/releases/download/v2.1.10-build.4/dna-workbench_2.1.10-4_all.deb)

[Projektseite](https://oktay-du.github.io/DNA-Workbench-Suite/) · [Release v2.1.10-build.4](https://github.com/oktay-du/DNA-Workbench-Suite/releases/tag/v2.1.10-build.4) · [SHA-256](https://github.com/oktay-du/DNA-Workbench-Suite/releases/download/v2.1.10-build.4/SHA256SUMS.txt) · [English](README.md)

[![DNA Workbench Suite · Windows](docs/images/workspace-view-1.png)](https://oktay-du.github.io/DNA-Workbench-Suite/#tour)

## Funktionen

<details>
<summary>Stammbaum, Profile und gemeinsame Abschnitte</summary>

<p>Probiere den Stammbaum mit Alex, Robin, Sam und Taylor Example aus. Für jede Person kannst du ein Profil anlegen, Quellen zuordnen und gemeinsame DNA-Abschnitte vergleichen. Gramps Desktop und Gramps Web unterstützen die Familienforschung und den Austausch über GEDCOM. Der Vergleich nutzt deine lokalen Profile. Er durchsucht keine kommerziellen Datenbanken und beweist keine Verwandtschaft.</p>
</details>

<details>
<summary>Dateien zuordnen und widersprüchliche Angaben prüfen</summary>

<p>Prüfe vor dem Kopieren oder Verschieben, zu wem die Dateien eines Ordners oder Archivs gehören. Die Dateiverwaltung zeigt Anbieterberichte, Dokumente und Ergebnisse pro Person. Bei Widersprüchen kannst du Anbieter, Referenzversion und Prüfsummen vergleichen. BestDataset speichert die Auswahl mit einer Versionsnummer und kennzeichnet Messwerte und Schätzungen getrennt. Frühere Ergebnisse bleiben einsehbar. Gelöschte Einträge lassen sich aus dem Profilpapierkorb zurückholen.</p>
</details>

<details>
<summary>Herkunftsschätzungen, Familienlinien und Vererbung</summary>

<p>Auf der Karte siehst du, welche Herkunftsschätzungen zu einem Profil vorliegen. PLINK und Peddy unterstützen Vergleiche innerhalb der Familie. Beagle, WhatsHap und hap-IBD helfen bei der Zuordnung und beim Vergleich von Chromosomenabschnitten. Haplogrep und yhaplo liefern Hinweise zu mütterlichen und väterlichen Linien. RFMix und ADMIXTOOLS vergleichen Referenzgruppen. Die Auswahl der Vergleichsdaten beeinflusst die Ergebnisse.</p>
</details>

<details>
<summary>Datenansichten, Diagramme und der GenoCAT-Katalog</summary>

<p>IGV und JBrowse stellen mehrere Datenspuren nebeneinander dar. UGENE und SeqViz bieten Sequenzansichten. GenomeSpy und Plotly zeigen interaktive Diagramme, JupyterLab öffnet Notizbücher. Im historischen GenoCAT-Katalog kannst du Programme nach Namen, Dateiformat oder Ansicht suchen. Nur für eingebundene Programme gibt es eine direkte Steuerung in der Suite.</p>
</details>

<details>
<summary>Optionale Programme für Datenqualität und Forschung</summary>

<p>Die Werkzeugbibliothek zeigt verfügbare Programme, Versionen und nötige Downloads. SAMtools und BCFtools prüfen Dateien. fastp und mosdepth liefern Berichte zu Qualität und Abdeckung, MultiQC führt Berichte zusammen. GATK und Truvari unterstützen Prüfungen und Vergleiche. Der Katalog führt außerdem Nextflow, nf-core Sarek und DeepVariant für Forschungsaufgaben. Manche Programme benötigen zusätzliche Datensätze, Linux-Werkzeuge, Java oder eine Containerumgebung.</p>
</details>

<details>
<summary>Forschungsberichte, Dokumente und kreative Exporte</summary>

<p>Öffne zu einem Befund die ursprüngliche Datei, den Anbieterbericht oder die eigene Notiz. OpenCRAVAT, Ensembl VEP, PharmCAT und der PGS Catalog Calculator sind optionale Forschungswerkzeuge. Berichte erlauben keine Diagnose oder Therapieentscheidung. Exportiere Ergebnisse mit ihren Quellen oder gestalte eine bebilderte PDF zur Familienlinie, eine 3D-Helix oder eine Porträtvorlage auf Basis eines eigenen Fotos.</p>
</details>

<details>
<summary>Lokale KI, Notizen und Datenschutz</summary>

<p>Die optionale lokale KI mit llama.cpp kann Berichte erläutern und Notizen zu einem bestimmten Profil speichern. Für Dokumente stehen Texterkennung und Übersetzung zur Verfügung. KI-Vorschläge bleiben von den Quellen getrennt. Prüfe vor der Nutzung externer KI-Dienste die Freigaben und kontrolliere Exporte auf persönliche Angaben.</p>
</details>

<details>
<summary>CLI, MCP und zentrale KI-Steuerung im Heimnetz</summary>

<p>Im Windows-Installationsordner zeigt <code>&amp; ".\DNA.cmd" commands</code> die Befehle. Mit <code>&amp; ".\DNA.cmd" schema sample.info</code> prüfst du die Eingaben für die Beispielprofile. <code>&amp; ".\DNA.cmd" mcp</code> startet den lokalen MCP-Server über die Standardein- und -ausgabe. Ein KI-Client kann über <code>capabilities</code> Funktionen abfragen und mit <code>dna_sample__info</code> bei laufendem App-Dienst die Übersicht der Beispieldaten lesen. Für den Stammbaum muss die Oberfläche verbunden sein. Unter Debian heißen die Aufrufe <code>dna-workbench commands</code> und <code>dna-workbench mcp</code>.</p>
<p><strong>Ein KI-Client für die Suite.</strong> Die optionale SharedApps-Anbindung von <a href="https://github.com/oktay-du/SharedSetup">SharedSetup</a> bündelt die lokalen Werkzeuge. Mit <code>apps_find</code> und der App-Kennung <code>dna</code> findest du die Funktionen. Im Heimnetz wählst du einen gekoppelten Windows-PC ausdrücklich aus, um den App-Status abzurufen oder einen Start anzufordern. Freigaben und Bestätigungen am Zielrechner gelten weiterhin. Die einzelnen MCP-Werkzeuge der App bleiben lokal.</p>
</details>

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
