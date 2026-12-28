#requires -Version 7.4
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Workspace,
    [Parameter(Mandatory)][string]$TaskId,
    [string]$AssignmentOwner,
    [ValidateRange(0,10995116277760)][long]$GrowthBytes=0,
    [string]$Program,
    [string[]]$Arguments=@(),
    [ValidateRange(1,3600)][int]$IntervalSeconds=30
)
Set-StrictMode -Version Latest
$ErrorActionPreference='Stop'
$config=Get-Content "$PSScriptRoot\ValidationStorage.json" -Raw|ConvertFrom-Json
$run=Split-Path -Leaf $Workspace
if ($Workspace -ne (Join-Path $config.ValidationRoot $run) -or $run -cnotmatch '^[a-f0-9]{32}$') {
    throw 'Use the original managed workspace'
}
$resolve="$PSScriptRoot\Resolve-ValidationStorage.ps1"
$existing=& $resolve -Action Recover -Root $config.ValidationRoot -Run $run
$record=Get-Content $existing.Record -Raw|ConvertFrom-Json -AsHashtable
if ($record.Layout -ne 2 -or [string]$record['AssignmentOwner'] -cne $AssignmentOwner) {throw 'Original layout 2 admission and owner required'}
function Test-StageCapacity([long]$Growth) {
    $budget=& $resolve -Action Reuse -Run $run -TaskId $TaskId -AssignmentOwner $AssignmentOwner -EstimatedBytes $record.EstimatedBytes
    $row=$budget.Reservations | Where-Object Run -CEQ $run
    $sample=[ordered]@{utc=[datetime]::UtcNow;run=$run;allocated=$row.Classes;free=$budget.FreeBytes;remaining=$row.Remaining;projected=$budget.ProjectedBytes}
    if ($log) {$log.WriteLine(($sample|ConvertTo-Json -Compress));$log.Flush()}
    Write-Information ($sample|ConvertTo-Json -Compress) -InformationAction Continue
    if ($row.Uncertain -or $row.Actual+$row.ChildHeld+$Growth -gt $row.Peak -or (($Program -or $Growth) -and $budget.ProjectedBytes -lt $config.ManagedReserveGiB*1GB)) {
        throw 'Defer stage. Check growth, remaining grant and recovery headroom.'
    }
}
$lock=Get-Item -LiteralPath "$Workspace\stage.lock" -Force
if ($lock.LinkType -or ($lock.Attributes -band [IO.FileAttributes]::ReparsePoint)) {throw 'Linked stage guard'}
$guard=[IO.File]::Open($lock.FullName,'Open','ReadWrite','None')
$log=$null
try {
    $bytes=[byte[]]::new(8)
    $null=$guard.Read($bytes,0,8)
    if ($guard.Length -and ($guard.Length -ne 8 -or [Text.Encoding]::ASCII.GetString($bytes) -cne 'finished')) {
        throw 'Interrupted stage. Verify original process tree, inputs and evidence before recovery.'
    }
    # No evidence writes before validating admission and the active owner under the lock.
    Test-StageCapacity $GrowthBytes
    if (!$Program) {return}
    if (![IO.Path]::IsPathFullyQualified($Program) -or $GrowthBytes -le 0 -or $record.OutputKind -ne 'Project') {
        throw 'Specify an absolute executable, Project grant and positive stage growth'
    }
    if ($Program) {
        $file=Join-Path $existing.Evidence ("stage-"+[guid]::NewGuid().ToString('N')+".jsonl")
        $log=[IO.StreamWriter]::new([IO.File]::Open($file,'CreateNew','Write','Read'))
    }
    Test-StageCapacity $GrowthBytes
    $start=[Diagnostics.ProcessStartInfo]::new($Program)
    $start.UseShellExecute=$false
    $start.WorkingDirectory=$existing.Project
    $start.Environment['TEMP']=$start.Environment['TMP']="$Workspace\Scratch"
    foreach ($item in $Arguments) {$start.ArgumentList.Add($item)}
    $guard.Position=0
    $guard.Write([Text.Encoding]::ASCII.GetBytes('starting'))
    $guard.Flush($true)
    $process=[Diagnostics.Process]::Start($start)
    $log.WriteLine((@{pid=$process.Id;started=$process.StartTime.ToUniversalTime().Ticks}|ConvertTo-Json -Compress))
    $log.Flush()
    $problem=$null
    while (!$process.WaitForExit($IntervalSeconds*1000)) {
        try {Test-StageCapacity 0} catch {$problem=$_; Write-Warning $_}
    }
    $guard.Position=0
    $guard.Write([Text.Encoding]::ASCII.GetBytes('finished'))
    $guard.Flush($true)
    if ($problem) {throw $problem}
    Test-StageCapacity 0
    if ($process.ExitCode) {throw "Stage exited $($process.ExitCode)"}
} finally {
    if ($log) {$log.Dispose()}
    $guard.Dispose()
}
