param([string]$Root=(Split-Path -Parent (Split-Path -Parent $PSScriptRoot)),[ValidateSet('Plan','Core','Linux','Tools','References','Sources')][string]$Mode='Plan',[switch]$InstallWslHost)
$ErrorActionPreference='Stop'
$Root=[IO.Path]::GetFullPath($Root)
. (Join-Path $PSScriptRoot 'Portable.ps1')
Initialize-DnaPortable $Root
$taskDistro=Get-DnaDistroName $Root
$manifest=Get-Content -LiteralPath (Join-Path $PSScriptRoot 'install-lock.json') -Raw | ConvertFrom-Json
$nativeArchitecture=if($env:PROCESSOR_ARCHITEW6432){$env:PROCESSOR_ARCHITEW6432}else{$env:PROCESSOR_ARCHITECTURE}
$armDesktop=$env:DNA_WORKBENCH_WINDOWS_ARCH -eq 'arm64' -or (-not $env:DNA_WORKBENCH_WINDOWS_ARCH -and $nativeArchitecture -eq 'arm64')
$armPackages=if($armDesktop -or $nativeArchitecture -eq 'arm64'){Get-Content -LiteralPath (Join-Path $PSScriptRoot 'windows-arm64-packages.json') -Raw | ConvertFrom-Json}
$corePython=if($armDesktop){$armPackages.'python-windows'}else{$manifest.items|Where-Object id -eq 'python-windows'}
$ubuntuPackage=if($nativeArchitecture -eq 'arm64'){$armPackages.'ubuntu-wsl'}else{$manifest.items|Where-Object id -eq 'ubuntu-wsl'}
$logDir=Join-Path $Root 'DNA_Software/Logs/Setup';New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$stateFile=Join-Path $logDir 'status.json'
function State([string]$stage,[string]$detail){
 $temporary=$stateFile+'.tmp'
 @{stage=$stage;detail=$detail;mode=$Mode;updated=(Get-Date).ToString('o');root=$Root}|ConvertTo-Json|Set-Content -LiteralPath $temporary -Encoding UTF8
 if([IO.File]::Exists($stateFile)){[IO.File]::Replace($temporary,$stateFile,[NullString]::Value)}else{[IO.File]::Move($temporary,$stateFile)}
 Write-Host ($stage+': '+$detail)
}
function Target([string]$relative){if([IO.Path]::IsPathRooted($relative)-or$relative.Split([char[]]'/\').Contains('..')){throw "Inadmissible destination path."};$p=[IO.Path]::GetFullPath((Join-Path $Root $relative));if(-not$p.StartsWith($Root.TrimEnd('\')+'\',[StringComparison]::OrdinalIgnoreCase)){throw "Target outside of the app folder."};return $p}
function Get-DnaArchiveHash([string]$Path,[string]$Algorithm){
 $stream=[IO.File]::OpenRead($Path);$hash=[Security.Cryptography.HashAlgorithm]::Create($Algorithm)
 try{return [BitConverter]::ToString($hash.ComputeHash($stream)).Replace('-','')}finally{$hash.Dispose();$stream.Dispose()}
}
function Assert-DnaReferenceStorage {
 $settings=Join-Path $Root 'DNA_Software/UserData/Launcher/reference-location.json'
 if(-not(Test-Path -LiteralPath $settings -PathType Leaf)){return}
 $config=Get-Content -LiteralPath $settings -Raw | ConvertFrom-Json
 if($config.schema -ne 1 -or -not $config.target -or -not [IO.Path]::IsPathRooted([string]$config.target)){throw 'Invalid shared reference configuration.'}
 $reference=Join-Path $Root 'References'
 $link=Get-Item -LiteralPath $reference -Force -ErrorAction Stop
 $expected=[IO.Path]::GetFullPath([string]$config.target).TrimEnd([char]92)
 if($link.LinkType -ne 'Junction' -or @($link.Target).Count -ne 1){throw 'Shared reference junction missing; refusing a local copy.'}
 $actual=[IO.Path]::GetFullPath([string](@($link.Target)[0])).TrimEnd([char]92)
 if(-not $actual.Equals($expected,[StringComparison]::OrdinalIgnoreCase) -or -not(Test-Path -LiteralPath $expected -PathType Container)){throw 'Shared reference target unavailable or changed; download stopped.'}
}
function Fetch($item){
 if($item.group -eq 'references' -or $item.relative_path.StartsWith('References/')){Assert-DnaReferenceStorage}
 $target=Target $item.relative_path;New-Item -ItemType Directory -Force -Path (Split-Path -Parent $target)|Out-Null
 if(-not $item.expected_sha256 -and -not $item.expected_md5){throw ("No specified test value for:"+$item.name+"Check the source in the dependency menu.")}
 $algorithm=if($item.expected_sha256){'SHA256'}else{'MD5'};$expected=if($item.expected_sha256){$item.expected_sha256}else{$item.expected_md5}
 if(Test-Path -LiteralPath $target){
  if((Get-DnaArchiveHash $target $algorithm) -ieq $expected){return $target}
  throw ("Existing file differs; no override:"+$target)
 }
 State 'Download' $item.name
 $part=$target+'.part'
 $wasPartial=Test-Path -LiteralPath $part -PathType Leaf
 $partLength=if($wasPartial){(Get-Item -LiteralPath $part).Length}else{0}
 if($wasPartial -and $item.expected_bytes -and $partLength -ge [long]$item.expected_bytes){
  if($partLength -eq [long]$item.expected_bytes -and (Get-DnaArchiveHash $part $algorithm) -ieq $expected){
   Move-Item -LiteralPath $part -Destination $target
   return $target
  }
  Remove-Item -LiteralPath $part
  $wasPartial=$false
 }
 $curlArgs=@('--fail','--location','--proto','=https','--proto-redir','=https','--retry','3','--connect-timeout','30','--speed-limit','1','--speed-time','90','--output',$part)
 if($wasPartial){$curlArgs+=@('--continue-at','-')}
 & curl.exe @curlArgs $item.url
 $downloadExit=$LASTEXITCODE
 $valid=$downloadExit -eq 0 -and (Test-Path -LiteralPath $part -PathType Leaf) -and
  (-not $item.expected_bytes -or (Get-Item -LiteralPath $part).Length -eq [long]$item.expected_bytes) -and
  (Get-DnaArchiveHash $part $algorithm) -ieq $expected
 if($wasPartial -and ($downloadExit -eq 33 -or ($downloadExit -eq 0 -and -not $valid))){
  Remove-Item -LiteralPath $part -ErrorAction SilentlyContinue
  return Fetch $item
 }
 if($downloadExit-ne 0){throw ('Download failed: '+$item.name)}
 if(-not $valid){
  if(Test-Path -LiteralPath $part -PathType Leaf){Remove-Item -LiteralPath $part}
  throw ("Download size or checksum mismatch: "+$item.name)
 }
 Move-Item -LiteralPath $part -Destination $target;return $target
}
function Test-CoreRuntime([string]$Id,[string]$Directory){
 if(-not(Test-Path -LiteralPath $Directory -PathType Container)){return $false}
 if($Id -eq 'python-windows'){
  $python=Join-Path $Directory 'python.exe'
  if(-not(Test-Path -LiteralPath $python -PathType Leaf)){return $false}
  try { $null=& $python -I -c 'import sqlite3, ssl, zipfile' 2>$null; return $LASTEXITCODE -eq 0 }
  catch { return $false }
 }
 return [bool](Get-ChildItem -LiteralPath $Directory -Filter msedgewebview2.exe -File -Recurse | Select-Object -First 1)
}
function InstallCore{
 $items=@($corePython)
 if(-not $armDesktop){$items+=@($manifest.items|Where-Object id -eq 'webview2-runtime')}
 foreach($item in $items){
  $id=$item.id
  $dest=Target $item.target
  if(Test-CoreRuntime $id $dest){State 'Already installed' $id;continue}
  $archive=Fetch $item
  $stage=$dest+'.installing-'+[guid]::NewGuid().ToString('N')
  $previous=$dest+'.previous-'+[guid]::NewGuid().ToString('N')
  New-Item -ItemType Directory -Force -Path $stage | Out-Null
  try {
   State 'Extract' $id
   if($id-eq'python-windows'){& tar.exe -xzf $archive --strip-components=1 -C $stage}else{& expand.exe '-F:*' $archive $stage|Out-Null}
   if($LASTEXITCODE-ne 0 -or -not(Test-CoreRuntime $id $stage)){throw ('Runtime extraction or verification failed: '+$id)}
   if(Test-Path -LiteralPath $dest){Move-Item -LiteralPath $dest -Destination $previous}
   try {Move-Item -LiteralPath $stage -Destination $dest}
   catch {
    if(Test-Path -LiteralPath $previous){Move-Item -LiteralPath $previous -Destination $dest}
    throw
   }
   if(Test-Path -LiteralPath $previous){State 'Backup' $previous}
  }finally{
   if(Test-Path -LiteralPath $stage){
    $actual=(Resolve-Path -LiteralPath $stage).Path
    if($actual -eq $stage -and (Split-Path -Parent $actual) -eq (Split-Path -Parent $dest)){
     Remove-Item -LiteralPath $actual -Recurse -Force
    }
   }
  }
 }
}
function EnsureLinux{
 $wsl=Get-Command wsl.exe -ErrorAction SilentlyContinue
 if(-not$wsl){throw "WSL is not available on this Windows."}
 & wsl.exe --status *> $null
 if($LASTEXITCODE-ne 0){
  if(-not$InstallWslHost){throw "WSL host missing. Start setup with WSL installation enabled; administrative privileges and restart required if applicable."}
  $p=Start-Process -FilePath wsl.exe -ArgumentList '--install','--no-distribution' -Verb RunAs -WindowStyle Hidden -Wait -PassThru
  if($p.ExitCode-notin @(0,3010)){throw ('WSL-Hostinstallation: '+$p.ExitCode)}
  State "Check the restart" "WSL system components are set up. After a required restart, restart the app."
  & wsl.exe --status *> $null;if($LASTEXITCODE-ne 0){throw "Windows restart required. No distribution overwritten."}
 }
 $swapState=Set-DnaSwapFile $Root
 if($swapState.changed){State 'WSL-Swap' "Path is in the app folder. Change applies Windows-wide; current distributions are not terminated."}
 $pending=Join-Path $Root 'DNA_Software/UserData/Launcher/swap-restart.json'
 if($swapState.changed -or (Test-Path -LiteralPath $pending)){
  $active=(@(& wsl.exe --list --running --quiet)-join "`n").Replace([string][char]0,'').Trim()
  if($active){New-Item -ItemType Directory -Force -Path (Split-Path -Parent $pending)|Out-Null;@{swap=$swapState.path;reason='Windows-wide WSL restart pending'}|ConvertTo-Json|Set-Content -LiteralPath $pending;throw "WSL swap path has been prepared. Please quit ongoing WSL work and restart WSL; third-party distributions are not automatically stopped."}
  & wsl.exe --shutdown
  if($LASTEXITCODE-ne 0){throw "WSL configuration could not be reloaded."}
  if(Test-Path -LiteralPath $pending){Remove-Item -LiteralPath $pending}
 }
 $target=Target 'DNA_Linux/DNA-SSD';$disk=Join-Path $target 'ext4.vhdx'
 $existing=@();$reg='HKCU:/Software/Microsoft/Windows/CurrentVersion/Lxss'
 if(Test-Path $reg){$existing=@(Get-ChildItem $reg|ForEach-Object{Get-ItemProperty $_.PSPath}|Where-Object DistributionName -eq $taskDistro)}
 if($existing.Count){$base=([string]$existing[0].BasePath)-replace '^\\\\\?\\','';if([IO.Path]::GetFullPath($base).TrimEnd('\')-ine$target.TrimEnd('\')){throw 'DNA-SSD ist an einem anderen Ort registriert. Nichts wurde entfernt.'}}
 elseif(Test-Path -LiteralPath $disk){& wsl.exe --import-in-place $taskDistro $disk;if($LASTEXITCODE-ne 0){throw "Existing SSD distribution could not be registered."}}
 else{$archive=Fetch $ubuntuPackage;New-Item -ItemType Directory -Force -Path $target|Out-Null;& wsl.exe --import $taskDistro $target $archive --version 2;if($LASTEXITCODE-ne 0){throw 'Ubuntu-Import fehlgeschlagen.'}}
 $guestArchitecture=& wsl.exe -d $taskDistro -u root -- dpkg --print-architecture
 if($LASTEXITCODE-ne 0 -or ([string]$guestArchitecture).Trim() -ine $(if($nativeArchitecture -eq 'arm64'){'arm64'}else{'amd64'})){
  throw "The existing Ubuntu workspace does not match the host CPU architecture. Use a separate workspace folder for this architecture."
 }
 $mount=(Get-DnaLinuxRoot $Root).TrimEnd('/')
 & wsl.exe -d $taskDistro -u root -- test -x /opt/dna/envs/analysis/bin/python
 if($LASTEXITCODE-ne 0){& wsl.exe -d $taskDistro -u root -- bash ($mount+'/DNA_Software/Launcher/setup-linux-public.sh') $mount;if($LASTEXITCODE-ne 0){throw 'Linux-Basiseinrichtung fehlgeschlagen. Siehe Installationsprotokoll.'}}
 & wsl.exe -d $taskDistro -u root -- python3 ($mount+'/DNA_Software/Start/relocate-linux.py') $mount
 if($LASTEXITCODE-ne 0){throw "Portable Linux shortcut could not be set up."}
}
$setupLock=try{[IO.File]::Open((Join-Path $logDir 'setup.lock'),'OpenOrCreate','Write','None')}
catch [IO.IOException]{throw 'Setup is already running for this app folder.'}
try{
 State "Test test" ('App-Verzeichnis '+$Root)
 if($Mode-eq'Plan'){@{root=$Root;mode='Plan';actions=@("Core: portable Python and WebView2",'Linux: WSL-Host bei Bedarf, Ubuntu-VHDX unter App-Verzeichnis','Tools: Linux-Basiswerkzeuge',"References / Sources: versioned public downloads");host_changes="WSL system components and registry are host-side. Linux setup only puts swapFile in .wslconfig on the app folder; backup and obtaining other settings. No stopping ongoing outside WSL work.";artifacts=$manifest.items.Count}|ConvertTo-Json -Depth 5;exit 0}
 if($Mode-in @('Core','Linux','Tools')){InstallCore}
 if($Mode-in @('Linux','Tools')){EnsureLinux}
 if($Mode-eq'Tools'){
  $py=Join-Path (Target $corePython.target) 'python.exe'
  & $py (Join-Path $PSScriptRoot 'dependency_manager.py') install-foundation
  if($LASTEXITCODE-ne 0){throw "tool device not completely."}
 }
 if($Mode-in @('References','Sources')){$group=if($Mode-eq'References'){'references'}else{'sources'};foreach($item in $manifest.items|Where-Object group -eq $group){if($item.license_notice){State 'Ausgelassen' ($item.name+': '+$item.license_notice);continue};$null=Fetch $item}}
 State 'Complete' "Setup completed; optional tools remain selectable separately."
}catch{State 'Failed' $_.Exception.Message;Write-Error $_;exit 1}
finally{$setupLock.Dispose()}
