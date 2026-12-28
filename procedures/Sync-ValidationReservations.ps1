#requires -Version 7.4
[CmdletBinding()]
param(
    [string]$Plan,
    [ValidatePattern('^[a-f0-9]{64}$')][string]$PlanHash,
    [switch]$Apply
)
Set-StrictMode -Version Latest
$ErrorActionPreference='Stop'
if ([bool]$Plan -ne [bool]$PlanHash) {throw 'Use an exact reviewed plan and digest'}
$globalLock=[Threading.Mutex]::new($false,'Global\Benci.Validation.Admission')
$localLock=[Threading.Mutex]::new($false,'Local\Benci.Validation.Admission')
$globalHeld=$localHeld=$false
try {
    try {$globalHeld=$globalLock.WaitOne(30000)} catch [Threading.AbandonedMutexException] {$globalHeld=$true}
    if (!$globalHeld) {throw 'Another admission is active'}
    try {$localHeld=$localLock.WaitOne(30000)} catch [Threading.AbandonedMutexException] {$localHeld=$true}
    if (!$localHeld) {throw 'Another admission is active'}
    $mode=if ($Apply) {'apply'} else {'preview'}
    $result=& python -I -B -X utf8 "$PSScriptRoot\reservation_lifecycle.py" $mode "$Plan" "$PlanHash"
    if ($LASTEXITCODE) {throw 'Reservation check failed. Retain unresolved grants and retry Sync.'}
    $result | ConvertFrom-Json -AsHashtable
} finally {
    if ($localHeld) {$localLock.ReleaseMutex()}
    if ($globalHeld) {$globalLock.ReleaseMutex()}
    $localLock.Dispose()
    $globalLock.Dispose()
}
