param([string]$Root=(Split-Path -Parent (Split-Path -Parent $PSScriptRoot)))
$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot 'Portable.ps1')
Initialize-DnaPortable $Root
$referenceStatus = try { Repair-DnaReferenceStorage $Root }
catch { @{error=$_.Exception.Message} }
$status = Get-DnaPortableStatus $Root
if ($referenceStatus) { $status.reference_storage = $referenceStatus }
$status | ConvertTo-Json -Depth 6
