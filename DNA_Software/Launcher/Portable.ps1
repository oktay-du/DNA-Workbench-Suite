# Shared portable paths. Dot-source this file, then call Initialize-DnaPortable.
function Initialize-DnaPortable([string]$AppRoot){
 $script:DnaRoot=[IO.Path]::GetFullPath($AppRoot);$base=Join-Path $script:DnaRoot 'DNA_Software/UserData'
 if(!$env:DNA_SHARED_LOCALAPPDATA -and $env:LOCALAPPDATA){$env:DNA_SHARED_LOCALAPPDATA=$env:LOCALAPPDATA}
 if ($env:PYTHON_JIT -ne '0') { $env:PYTHON_JIT='1' }
 $env:PYTHONHOME=$null
 $env:PYTHONPATH=$null
 $dirs=@{TEMP='Temp';TMP='Temp';TMPDIR='Temp';XDG_CACHE_HOME='Cache';XDG_DATA_HOME='Data';XDG_CONFIG_HOME='Config';PIP_CACHE_DIR='Cache/pip';UV_CACHE_DIR='Cache/uv';HF_HOME='Cache/huggingface';TORCH_HOME='Cache/torch';MPLCONFIGDIR='Cache/matplotlib';npm_config_cache='Cache/npm';APPDATA='AppData/Roaming';LOCALAPPDATA='AppData/Local';JUPYTER_CONFIG_DIR='Jupyter/config';JUPYTER_DATA_DIR='Jupyter/data';JUPYTER_RUNTIME_DIR='Jupyter/runtime'}
 foreach($key in $dirs.Keys){$path=Join-Path $base $dirs[$key];New-Item -ItemType Directory -Path $path -Force|Out-Null;[Environment]::SetEnvironmentVariable($key,$path,'Process')}
 $env:DNA_SUITE_ROOT=$script:DnaRoot;$env:PYTHONNOUSERSITE='1'
 Set-Location -LiteralPath $script:DnaRoot
}
function Get-DnaLinuxRoot([string]$AppRoot){
 $path=[IO.Path]::GetFullPath($AppRoot)
 if($path -notmatch '^[A-Za-z]:\\'){throw 'WSL requires a local Windows drive path.'}
 return ('/mnt/'+$path.Substring(0,1).ToLowerInvariant()+'/'+$path.Substring(3).Replace('\','/').TrimEnd('/')).TrimEnd('/')
}
function Get-DnaDistroName([string]$AppRoot){
 $expected=[IO.Path]::GetFullPath((Join-Path $AppRoot 'DNA_Linux/DNA-SSD')).TrimEnd('\')
 $registry='HKCU:/Software/Microsoft/Windows/CurrentVersion/Lxss'
 if(Test-Path $registry){foreach($child in Get-ChildItem $registry){$entry=Get-ItemProperty $child.PSPath;$base=([string]$entry.BasePath)-replace '^\\\\\?\\','';if($base -and [IO.Path]::GetFullPath($base).TrimEnd('\') -ieq $expected){return [string]$entry.DistributionName}}}
 $canonical=[IO.Path]::GetFullPath($AppRoot).TrimEnd([char[]]'\/').ToLowerInvariant();$sha=[Security.Cryptography.SHA256]::Create()
 try{$hash=[BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($canonical))).Replace('-','').ToLowerInvariant()}finally{$sha.Dispose()}
 return 'DNA-WB-'+$hash.Substring(0,12)
}
function Get-DnaRunningDistributions {
 $lines = @(& wsl.exe --list --running --quiet)
 if ($LASTEXITCODE -ne 0) { throw "Cannot determine running WSL distributions (exit $LASTEXITCODE). WSL shutdown skipped." }
 # Windows PowerShell may decode the UTF-16 output with embedded NULs.
 foreach ($line in $lines) {
  $name = $line.Replace([string][char]0, '').Trim()
  if ($name) { $name }
 }
}
function Stop-DnaIdleWsl {
 $running = @(Get-DnaRunningDistributions)
 if ($running.Count) { return $running }
 & wsl.exe --shutdown | Out-Host
 if ($LASTEXITCODE -ne 0) { throw "WSL shutdown failed (exit $LASTEXITCODE)." }
}
function Set-DnaSwapFile([string]$AppRoot,[string]$HostConfig=(Join-Path $env:USERPROFILE '.wslconfig')){
 $target=Join-Path ([IO.Path]::GetFullPath($AppRoot)) 'DNA_Linux/WSL_Swap/dna-swap.vhdx';New-Item -ItemType Directory -Path (Split-Path -Parent $target) -Force|Out-Null
 $old=if(Test-Path -LiteralPath $HostConfig){[IO.File]::ReadAllText($HostConfig)}else{''};$escaped=$target.Replace('\','\\');$lines=New-Object 'Collections.Generic.List[string]';$inside=$false;$found=$false;$section=$false
 foreach($line in ($old -split '\r?\n')){
  if($line -match '^\s*\['){if($inside -and -not$found){$lines.Add('swapFile='+$escaped);$found=$true};$inside=$line -match '^\s*\[wsl2\]\s*$';if($inside){$section=$true}}
  if($inside -and $line -match '^\s*swapFile\s*='){if(-not$found){$lines.Add('swapFile='+$escaped);$found=$true}}else{$lines.Add($line)}
 }
 if(-not$section){$lines.Add('[wsl2]')};if(-not$found){$lines.Add('swapFile='+$escaped)}
 $new=($lines -join "`r`n").TrimEnd()+"`r`n"
 if($old.TrimEnd() -ne $new.TrimEnd()){
  $backup=Join-Path $AppRoot ('DNA_Software/UserData/HostBackups/wslconfig_'+(Get-Date -Format yyyyMMdd_HHmmss_fff)+'.txt');New-Item -ItemType Directory -Path (Split-Path -Parent $backup) -Force|Out-Null
  if(Test-Path -LiteralPath $HostConfig){Copy-Item -LiteralPath $HostConfig -Destination $backup}
  [IO.File]::WriteAllText($HostConfig,$new,(New-Object Text.UTF8Encoding($false)))
  return @{path=$target;changed=$true;restart_required=$true;scope='All WSL2 distributions; no running distribution was stopped';backup=$backup}
 };return @{path=$target;changed=$false;restart_required=$false;scope='All WSL2 distributions'}
}
function Get-DnaPortableStatus([string]$AppRoot){
 $name=Get-DnaDistroName $AppRoot;$disk=Join-Path $AppRoot 'DNA_Linux/DNA-SSD/ext4.vhdx';$hostReady=$false
 if(Get-Command wsl.exe -ErrorAction SilentlyContinue){& wsl.exe --status *> $null;$hostReady=$LASTEXITCODE-eq 0}
 return @{root=[IO.Path]::GetFullPath($AppRoot);mount=(Get-DnaLinuxRoot $AppRoot).TrimEnd('/');distro=$name;wsl_host_ready=$hostReady;disk=$disk;disk_present=(Test-Path -LiteralPath $disk);cache=(Join-Path $AppRoot 'DNA_Software/UserData/Cache');swap=(Join-Path $AppRoot 'DNA_Linux/WSL_Swap/dna-swap.vhdx')}
}

# Only the explicitly configured, shared References mount is eligible for repair.
function Get-DnaReferencePath([string]$Path) {
 if ($Path -notmatch '^[A-Za-z]:[\\/]' -or $Path.Substring(2).Contains(':')) {
  throw 'Shared references require a local Windows drive path.'
 }
 return [IO.Path]::GetFullPath($Path).TrimEnd([char]92)
}
function Assert-DnaPlainReferencePath([string]$Path) {
 for ($current = $Path; $current -and $current -notmatch '^[A-Za-z]:\\?$'; $current = Split-Path -Parent $current) {
  $entry = Get-Item -LiteralPath $current -Force -ErrorAction SilentlyContinue
  if ($entry -and ($entry.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
   throw 'The shared reference target or its parent is a linked path.'
  }
 }
}
function Get-DnaReferenceStoreId([string]$Directory) {
 $marker = Join-Path $Directory '.dna-workbench-reference-id'
 Assert-DnaPlainReferencePath $marker
 if (-not [IO.File]::Exists($marker)) { return }
 if ((Get-Item -LiteralPath $marker).Length -gt 64) { throw 'Invalid reference storage identifier.' }
 $id = [IO.File]::ReadAllText($marker).Trim()
 if ($id -notmatch '^[0-9a-f]{32}$') { throw 'Invalid reference storage identifier.' }
 return $id
}
function Repair-DnaReferenceStorage([string]$AppRoot) {
 $AppRoot = [IO.Path]::GetFullPath($AppRoot)
 $reference = Join-Path $AppRoot 'References'
 $settings = Join-Path $AppRoot 'DNA_Software/UserData/Launcher/reference-location.json'
 if (-not [IO.File]::Exists($settings)) { return }
 Assert-DnaPlainReferencePath $settings
 if ((Get-Item -LiteralPath $settings).Length -gt 65536) { throw 'Invalid shared reference configuration.' }
 $lockPath = $settings + '.lock'
 Assert-DnaPlainReferencePath $lockPath
 $lock = [IO.File]::Open($lockPath, 'OpenOrCreate', 'ReadWrite', 'None')
 try {
  $config = [IO.File]::ReadAllText($settings) | ConvertFrom-Json
  if ($config.schema -ne 1 -or $config.target -isnot [string] -or
      ($config.store_id -and ($config.store_id -isnot [string] -or $config.store_id -notmatch '^[0-9a-f]{32}$'))) {
   throw 'Invalid shared reference configuration.'
  }
  $oldTarget = Get-DnaReferencePath $config.target
  if ($oldTarget -match '^[A-Za-z]:$' -or $oldTarget -ieq $reference -or $oldTarget.StartsWith($reference + '\', [StringComparison]::OrdinalIgnoreCase)) {
   throw 'Shared references must use a separate data directory.'
  }

  $link = Get-ChildItem -LiteralPath $AppRoot -Force -Filter 'References' |
   Where-Object Name -eq 'References' | Select-Object -First 1
  $actual = $null
  if ($link) {
   if ($link.LinkType -notin @('Junction', 'SymbolicLink') -or -not $link.PSIsContainer -or @($link.Target).Count -ne 1) {
    throw 'The existing References entry is not a managed junction; it was preserved.'
   }
   $actual = Get-DnaReferencePath ([string](@($link.Target)[0]))
  }

  $target = $null
  if ([IO.Directory]::Exists($oldTarget)) {
   try {
    $id = Get-DnaReferenceStoreId $oldTarget
    if (-not $config.store_id -or $config.store_id -ieq $id) { $target = $oldTarget }
   } catch {
    if (-not $config.store_id) { throw }
   }
  }
  if (-not $target) {
   $suffix = $oldTarget.Substring(3)
   $matches = @(
    foreach ($drive in [IO.DriveInfo]::GetDrives()) {
     if ($drive.DriveType -notin @('Fixed', 'Removable') -or -not $drive.IsReady -or
         $drive.Name -notmatch '^[A-Za-z]:\\$') { continue }
     $candidate = Join-Path $drive.Name $suffix
     if ($candidate -ieq $oldTarget -or $candidate -ieq $reference -or
         $candidate.StartsWith($reference + '\', [StringComparison]::OrdinalIgnoreCase) -or
         -not [IO.Directory]::Exists($candidate)) { continue }
     try {
      Assert-DnaPlainReferencePath $candidate
      $candidateId = Get-DnaReferenceStoreId $candidate
      if (-not $config.store_id -or $candidateId -ieq $config.store_id) { $candidate }
     } catch { continue }
    }
   )
   if ($matches.Count -ne 1) {
    throw 'Shared reference storage is unavailable or ambiguous. Connect the configured data volume.'
   }
   $target = $matches[0]
  }
  if ($actual -and $actual -ine $oldTarget -and $actual -ine $target -and [IO.Directory]::Exists($actual)) {
   throw 'The References junction points to a different directory; it was preserved.'
  }

  $id = Get-DnaReferenceStoreId $target
  if (-not $id) {
   $id = [Guid]::NewGuid().ToString('N')
   $marker = Join-Path $target '.dna-workbench-reference-id'
   try {
    $stream = [IO.File]::Open($marker, 'CreateNew', 'Write', 'None')
    try {
     $bytes = [Text.Encoding]::ASCII.GetBytes($id)
     $stream.Write($bytes, 0, $bytes.Length)
    } finally { $stream.Dispose() }
   } catch [IO.IOException] {
    $existingId = Get-DnaReferenceStoreId $target
    if (-not $existingId) { throw }
    $id = $existingId
   }
  }

  $changed = $actual -ine $target
  if ($changed) {
   $token = [Guid]::NewGuid().ToString('N')
   $newLink = Join-Path $AppRoot ('.reference-link-' + $token)
   $oldLink = Join-Path $AppRoot ('.reference-old-' + $token)
   $null = New-Item -ItemType Junction -Path $newLink -Value $target
   $moved = $false
   try {
    if ($link) {
     [IO.Directory]::Move($reference, $oldLink)
     $moved = $true
    }
    [IO.Directory]::Move($newLink, $reference)
   } catch {
    if ($moved) { [IO.Directory]::Move($oldLink, $reference) }
    throw
   } finally {
    if (Get-Item -LiteralPath $newLink -Force -ErrorAction SilentlyContinue) { [IO.Directory]::Delete($newLink) }
   }
   if ($moved) { [IO.Directory]::Delete($oldLink) }
  }
  if ($target -ine $oldTarget -or -not $config.store_id) {
   $previous = @($config.previous_targets | Where-Object { $_ -is [string] -and $_ -ine $target })
   if ($target -ine $oldTarget -and $oldTarget -notin $previous) { $previous += $oldTarget }
   $temporary = $settings + '.' + [Guid]::NewGuid().ToString('N') + '.tmp'
   try {
    $data = @{schema=1; target=$target; store_id=$id; previous_targets=$previous} | ConvertTo-Json
    [IO.File]::WriteAllText($temporary, $data, [Text.UTF8Encoding]::new($false))
    [IO.File]::Replace($temporary, $settings, [NullString]::Value)
   } finally { [IO.File]::Delete($temporary) }
  }
  return @{target=$target; repaired=$changed}
 } finally { $lock.Dispose() }
}
