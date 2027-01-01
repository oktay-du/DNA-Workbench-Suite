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
 if($link.LinkType -notin @('Junction', 'SymbolicLink') -or -not $link.PSIsContainer -or @($link.Target).Count -ne 1){throw 'Shared reference junction missing; refusing a local copy.'}
 $actual=[IO.Path]::GetFullPath([string](@($link.Target)[0])).TrimEnd([char]92)
 if(-not $actual.Equals($expected,[StringComparison]::OrdinalIgnoreCase) -or -not(Test-Path -LiteralPath $expected -PathType Container)){throw 'Shared reference target unavailable or changed; download stopped.'}
 return $expected
}
function Assert-DnaDownloadPath([string]$Path,[string]$Boundary){
 $limit=$Boundary.TrimEnd([char]92)
 for($current=$Path;$current -and $current -ine $limit;$current=Split-Path -Parent $current){
  $entry=Get-Item -LiteralPath $current -Force -ErrorAction SilentlyContinue
  if($entry -and ($entry.Attributes -band [IO.FileAttributes]::ReparsePoint)){
   throw 'Linked files and folders are unsupported inside a download target.'
  }
 }
}
function Fetch($item){
 $target=Target $item.relative_path
 $boundary=$Root
 $reference=Target 'References'
 $referenceStore=$reference
 if($item.group -eq 'references' -or $target.StartsWith($reference+'\',[StringComparison]::OrdinalIgnoreCase)){
  $shared=Assert-DnaReferenceStorage
  if($shared -and $target.StartsWith($reference+'\',[StringComparison]::OrdinalIgnoreCase)){
   Assert-DnaDownloadPath $shared ([IO.Path]::GetPathRoot($shared))
   $target=Join-Path $shared $target.Substring($reference.Length+1)
   $boundary=$shared
   $referenceStore=$shared
  }
 }
 $part=$target+'.part'
 $lockPath=$target+'.download.lock'
 foreach($path in @($target,$part,$lockPath)){Assert-DnaDownloadPath $path $boundary}
 New-Item -ItemType Directory -Force -Path (Split-Path -Parent $target)|Out-Null
 # Use the same byte-range lock as the Windows Python downloader.
 $lock=[IO.File]::Open($lockPath,'OpenOrCreate','ReadWrite','ReadWrite')
 try {
  try {$lock.Lock(0,1)}catch [IO.IOException]{throw 'Another operation is using this asset. Retry when it finishes.'}
  return Invoke-DnaArchiveDownload $item $target $part $referenceStore
 }finally{$lock.Dispose()}
}
function Add-DnaStagedReference($item,[string]$target,[string]$referenceStore){
 if($item.group -ne 'references' -or $item.id -notmatch '^[A-Za-z0-9_-]{1,120}$' -or
    $item.id -match '^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])$' -or $item.expected_sha256 -notmatch '^[a-f0-9]{64}$'){return $false}
 $relative='Updates/'+$item.id+'/'+$item.expected_sha256.ToLowerInvariant()+'/'+[IO.Path]::GetFileName($target)
 $staged=Join-Path $referenceStore $relative
 try {
  Assert-DnaDownloadPath $staged $referenceStore
  if(-not(Test-Path -LiteralPath $staged -PathType Leaf)){return $false}
  if($item.expected_bytes -and (Get-Item -LiteralPath $staged).Length -ne [long]$item.expected_bytes){return $false}
  if((Get-DnaArchiveHash $staged 'SHA256') -ine $item.expected_sha256){return $false}
  $null=New-Item -ItemType HardLink -Path $target -Value $staged -ErrorAction Stop
  return $true
 }catch{
  if(Test-Path -LiteralPath $target){throw}
  return $false
 }
}
function Invoke-DnaArchiveDownload($item,[string]$target,[string]$part,[string]$referenceStore){
 $algorithm=if($item.expected_sha256){'SHA256'}else{'MD5'}
 $expected=if($item.expected_sha256){$item.expected_sha256}else{$item.expected_md5}
 $pattern=if($algorithm -eq 'SHA256'){'^[a-f0-9]{64}$'}else{'^[a-f0-9]{32}$'}
 if($expected -notmatch $pattern){throw ('A valid checksum is required for '+$item.name)}
 if(Test-Path -LiteralPath $target){
  if((Test-Path -LiteralPath $target -PathType Leaf) -and (Get-DnaArchiveHash $target $algorithm) -ieq $expected){return $target}
  throw ('Existing archive differs and was preserved. '+$target)
 }
 if(Add-DnaStagedReference $item $target $referenceStore){return $target}
 State 'Download' $item.name
 $expectedBytes=[long]$item.expected_bytes
 $volume=[IO.Path]::GetPathRoot($target)
 for($attempt=0;$attempt -lt 2;$attempt++){
  $wasPartial=Test-Path -LiteralPath $part -PathType Leaf
  $partLength=if($wasPartial){(Get-Item -LiteralPath $part).Length}else{0}
  if($wasPartial -and $expectedBytes -gt 0 -and $partLength -ge $expectedBytes){
   if($partLength -eq $expectedBytes -and (Get-DnaArchiveHash $part $algorithm) -ieq $expected){
    [IO.File]::Move($part,$target);return $target
   }
   [IO.File]::Delete($part)
   $wasPartial=$false
   $partLength=0
  }
  if($expectedBytes -gt 0 -and $volume -match '^[A-Za-z]:\\$'){
   $missing=$expectedBytes-$partLength-[IO.DriveInfo]::new($volume).AvailableFreeSpace
   if($missing -gt 0){throw ('The download folder needs '+$missing+' more free bytes.')}
  }
  $curlArgs=@('-q','--fail','--location','--proto','=https','--proto-redir','=https','--retry','3','--connect-timeout','30','--speed-limit','1','--speed-time','90','--output',$part,'--write-out','%{http_code}')
  if($expectedBytes -gt 0){$curlArgs+=@('--max-filesize',[string]$expectedBytes)}
  if($wasPartial){$curlArgs+=@('--continue-at','-')}
  $http=& curl.exe @curlArgs $item.url
  $downloadExit=$LASTEXITCODE
  $valid=$downloadExit -eq 0 -and (Test-Path -LiteralPath $part -PathType Leaf) -and
   (-not $expectedBytes -or (Get-Item -LiteralPath $part).Length -eq $expectedBytes) -and
   (Get-DnaArchiveHash $part $algorithm) -ieq $expected
  if($valid){[IO.File]::Move($part,$target);return $target}
  if($wasPartial -and ($downloadExit -eq 33 -or $http -eq '416' -or $downloadExit -eq 0)){
   [IO.File]::Delete($part)
   continue
  }
  if($downloadExit-ne 0){throw ('Download failed for '+$item.name)}
  [IO.File]::Delete($part)
  throw ('Download size or checksum mismatch for '+$item.name)
 }
 throw ('Download could not be verified for '+$item.name)
}
function Test-CoreRuntime([string]$Id,[string]$Directory){
 if(-not(Test-Path -LiteralPath $Directory -PathType Container)){return $false}
 if($Id -eq 'python-windows'){
  $python=Join-Path $Directory 'python.exe'
  if(-not(Test-Path -LiteralPath $python -PathType Leaf)){return $false}
  try { $null=& $python -I -c 'import sqlite3, ssl, zipfile, sys, pip; sys.exit(int(sys.version_info[:3] != (3,14,11) or not sys._is_gil_enabled() or sys.maxsize <= 2**32))' 2>$null; return $LASTEXITCODE -eq 0 }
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
   if($id-eq'python-windows'){& tar.exe -xf $archive -C $stage}else{& expand.exe '-F:*' $archive $stage|Out-Null}
   if($id -eq 'python-windows' -and $LASTEXITCODE -eq 0){
    $stagePython=Join-Path $stage 'python.exe'
    if(-not (Test-Path -LiteralPath $stagePython -PathType Leaf)){throw 'Missing staged Python.'}
    & $stagePython -I -B -m ensurepip --default-pip
   }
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
  # Keep the restart pending even if querying WSL or shutting it down fails.
  if($swapState.changed){
   New-Item -ItemType Directory -Force -Path (Split-Path -Parent $pending)|Out-Null
   @{swap=$swapState.path;reason='Windows-wide WSL restart pending'}|ConvertTo-Json|Set-Content -LiteralPath $pending
  }
  if(Stop-DnaIdleWsl){throw "WSL swap path has been prepared. Please quit ongoing WSL work and restart WSL; third-party distributions are not automatically stopped."}
  Remove-Item -LiteralPath $pending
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
 if($Mode-eq'References'){$null=Repair-DnaReferenceStorage $Root}
 if($Mode-in @('References','Sources')){$group=if($Mode-eq'References'){'references'}else{'sources'};foreach($item in $manifest.items|Where-Object group -eq $group){if($item.license_notice){State 'Ausgelassen' ($item.name+': '+$item.license_notice);continue};$null=Fetch $item}}
 State 'Complete' "Setup completed; optional tools remain selectable separately."
}catch{State 'Failed' $_.Exception.Message;Write-Error $_;exit 1}
finally{$setupLock.Dispose()}
