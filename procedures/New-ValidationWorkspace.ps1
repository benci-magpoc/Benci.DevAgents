[CmdletBinding(SupportsShouldProcess)]
param(
    [Parameter(Mandatory)]
    [ValidatePattern('^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$')]
    [string]$TaskId,
    [Parameter(Mandatory)]
    [string]$Source,
    [string]$Destination = $Source,
    [string]$Root,
    [ValidateRange(1,10995116277760)][long]$EstimatedBytes=10GB,
    [string]$Role,
    [ValidatePattern('^[a-f0-9]{32}$')][string]$AdmissionId,
    [ValidatePattern('^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$')][string]$AssignmentOwner
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Get-ValidationDirectory([string]$Path) {
    if ($Path -notmatch '^[a-zA-Z]:[\\/]' -or $Path -match '(^|[\\/])\.\.([\\/]|$)') {
        throw 'Choose an absolute local directory without parent traversal.'
    }
    $item = Get-Item -LiteralPath $Path -Force
    if ($item -isnot [IO.DirectoryInfo]) { throw 'Expected a directory.' }
    for ($parent = $item; $null -ne $parent; $parent = $parent.Parent) {
        if ($parent.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw 'A linked directory is not a validation location.'
        }
    }
    return $item
}

$mutex=[Threading.Mutex]::new($false,'Local\Benci.Validation.Admission')
$globalLock=[Threading.Mutex]::new($false,'Global\Benci.Validation.Admission')
$parentLock=$null
$globalHeld=$false
$held=$false
try {
    try {$globalHeld=$globalLock.WaitOne(30000)} catch [Threading.AbandonedMutexException] {$globalHeld=$true}
    if (!$globalHeld) {throw 'Another session is admitting a workspace'}
    try {$held=$mutex.WaitOne(30000)} catch [Threading.AbandonedMutexException] {$held=$true}
    if (!$held) {throw 'Another admission is in progress'}
    if (!$Role) {
        $Role = if ($TaskId -match '(^|-)QA($|-)') {'GameplayQA'} else {'Validation'}
    }
    $retry=@{}
    if ([bool]$AssignmentOwner -ne [bool]$AdmissionId) {throw 'Specify both -AssignmentOwner and the saved -AdmissionId'}
    if ($AdmissionId) {
        $AdmissionId=$AdmissionId.ToLowerInvariant()
        if (!$Root) {$Root=(Get-Content "$PSScriptRoot\ValidationStorage.json" -Raw | ConvertFrom-Json).ValidationRoot}
        $folder=Get-ValidationDirectory $Root
        if (Test-Path -LiteralPath (Join-Path $folder.FullName $AdmissionId)) {
            $retry=@{Run=$AdmissionId;TaskId=$TaskId;AssignmentOwner=$AssignmentOwner}
        }
    }
    $config = Get-Content "$PSScriptRoot\ValidationStorage.json" -Raw | ConvertFrom-Json
    if (!$WhatIfPreference -and (!$Root -or $Root -eq $config.ValidationRoot)) {
        try {
            $null = & "$PSScriptRoot\Sync-ValidationReservations.ps1" -Apply
        } catch {Write-Warning "Capacity retained for unresolved assignments. Retry Sync-ValidationReservations. $_"}
    }
    $placement = & "$PSScriptRoot\Resolve-ValidationStorage.ps1" -Action Placement -Role $Role -Root $Root -EstimatedBytes $EstimatedBytes @retry
    if ($placement.Kind -notin 'Project','Evidence') {throw 'Select a validation or evidence workload'}
    $policy=$placement.Admission
    $base = Get-ValidationDirectory $policy.ValidationRoot
    $from = Get-ValidationDirectory $Source
    $to = Get-ValidationDirectory $Destination
    if ($base.Name -ne 'CodexValidation' -or (Test-Path -LiteralPath (Join-Path $base.FullName '.git'))) {
        throw 'Use a dedicated CodexValidation directory.'
    }
    $drive = [IO.DriveInfo]::new($base.Root.FullName)
    if ($drive.DriveType -ne 'Fixed' -or $drive.DriveFormat -ne 'NTFS') {
        throw 'The validation directory must be on a fixed NTFS volume.'
    }
    foreach ($path in @($from, $to)) {
        $a = $path.FullName.TrimEnd('\') + '\'
        $b = $base.FullName.TrimEnd('\') + '\'
        if ($a.StartsWith($b, [StringComparison]::OrdinalIgnoreCase) -or
            $b.StartsWith($a, [StringComparison]::OrdinalIgnoreCase)) {
            throw 'Validation storage overlaps the source or destination.'
        }
    }
    for ($folder = $base; $null -ne $folder; $folder = $folder.Parent) {
        if ((Test-Path -LiteralPath (Join-Path $folder.FullName '.git')) -or
            (Test-Path -LiteralPath (Join-Path $folder.FullName 'ProjectSettings\ProjectVersion.txt'))) {
            throw 'Validation storage cannot be inside a project.'
        }
    }

    foreach ($entry in $policy.Reservations) {
        if ((!$policy.Partition -or $AssignmentOwner -or $entry.AssignmentOwner) -and $entry.Task -eq $TaskId -and $entry.Run -ne $AdmissionId) {
            throw 'Task already admitted. Recover its original run.'
        }
    }
    $runId = if ($AdmissionId) {$AdmissionId} else {[Guid]::NewGuid().ToString('N')}
    $target = Join-Path $base.FullName $runId
    $record = [ordered]@{
        Task = $TaskId
        Role = $Role
        OutputKind = $placement.Kind
        Run = $runId
        Owner = [Security.Principal.WindowsIdentity]::GetCurrent().Name
        Source = $from.FullName
        Destination = $to.FullName
        CreatedUtc = [DateTime]::UtcNow.ToString('o')
        ValidationRoot = $base.FullName
        EstimatedBytes = $EstimatedBytes
        StopGiB = $policy.StopGiB
        StrongGiB = $policy.StrongGiB
        FreeBytesBefore = $drive.AvailableFreeSpace
        InitialState = 'Active'
        Layout = 2
        CapacityPolicy = 'capacity-v1'
        ScratchPolicy = 'reproducible-scratch-v1'
        InitialAllocatedBytes = 0
        Retention = @{
            Project='Protected active work until verified handoff and separate disposition'
            Scratch='Reproducible only with exact producer manifest, inactive proof and separate approval'
            Evidence='Retain for recovery and verification'
            Review='Retain pending owner decision'
            Builds='Retain pending build disposition'
        }
        CleanupAuthorized = $false
    }
    if ($AssignmentOwner) {$record.AssignmentOwner=$AssignmentOwner}
    if ($retry.Count) {
        $file=Join-Path $target 'ACTIVE.json'
        $original=Get-Content -LiteralPath $file -Raw | ConvertFrom-Json -AsHashtable
        foreach ($key in 'Source','Destination','Role','OutputKind','AssignmentOwner') {
            if ($original[$key] -cne $record[$key]) {throw "Recovery mismatch $key"}
        }
        return [pscustomobject]@{
            Workspace=$target
            Output=if ($Role -eq 'ReviewPackage' -and $original['Layout'] -eq 2) {"$target\Review"} else {Join-Path $target $placement.Kind}
            Scratch="$target\Scratch";Review="$target\Review";Builds="$target\Builds"
            Project="$target\Project";Evidence="$target\Evidence";Record=$file
        }
    }
    if ($PSCmdlet.ShouldProcess($target, 'Create a new protected validation workspace')) {
        if ($policy.Partition) {
            $parentPath=Split-Path -Parent $policy.Partition
            $parentInfo=Get-Content -LiteralPath "$parentPath\ACTIVE.json" -Raw|ConvertFrom-Json
            if ($parentInfo.PSObject.Properties['Layout']) {
                $lock=Get-Item -LiteralPath "$parentPath\stage.lock" -Force
                if ($lock.LinkType -or ($lock.Attributes -band [IO.FileAttributes]::ReparsePoint)) {throw 'Linked guard'}
                $parentLock=[IO.File]::Open($lock.FullName,'Open','ReadWrite','None')
                $bytes=[byte[]]::new(8)
                $null=$parentLock.Read($bytes,0,8)
                if ($parentLock.Length -and ($parentLock.Length -ne 8 -or [Text.Encoding]::ASCII.GetString($bytes) -cne 'finished')) {
                    throw 'Interrupted parent'
                }
                $again=& "$PSScriptRoot\Resolve-ValidationStorage.ps1" -Action Placement -Role $Role -Root $Root -EstimatedBytes $EstimatedBytes
                if ($again.Admission.Partition -ne $policy.Partition) {throw 'Changed partition'}
            }
            $part=Join-Path $policy.Partition ".validation-part-$runId.json"
            $parentRun=(Get-Item -LiteralPath $policy.Partition).Parent.Name
            $cap=@{ParentRun=$parentRun;Run=$runId;Root=$base.FullName;Bytes=$EstimatedBytes}
            $data=[Text.UTF8Encoding]::new($false).GetBytes(($cap | ConvertTo-Json))
            $stream=[IO.File]::Open($part,'CreateNew','Write','None')
            try {$stream.Write($data,0,$data.Length);$stream.Flush($true)} finally {$stream.Dispose()}
        }
        # No writer can receive an incomplete run. Interrupted staging contains only metadata.
        $pending = Join-Path $base.FullName ".creating-$runId"
        $null = New-Item -ItemType Directory -Path $pending
        $file = Join-Path $pending 'ACTIVE.json'
        $stream = [IO.File]::Open($file, 'CreateNew', 'Write', 'None')
        try {
            $data = [Text.UTF8Encoding]::new($false).GetBytes(($record | ConvertTo-Json))
            $stream.Write($data, 0, $data.Length)
        } finally { $stream.Dispose() }
        foreach ($name in 'Project','Evidence','Review','Scratch','Builds') {
            $null = New-Item -ItemType Directory -Path (Join-Path $pending $name)
        }
        if ($AssignmentOwner -and $placement.Kind -eq 'Project') {
            # Scope the ACL to the new, empty Scratch folder. Never modify an existing job.
            $dir = Get-Item -LiteralPath "$pending\Scratch"
            if ($dir.Attributes -band [IO.FileAttributes]::ReparsePoint) {throw 'Linked scratch'}
            $acl = [Security.AccessControl.DirectorySecurity]::new()
            $acl.SetAccessRuleProtection($true,$false)
            $me = [Security.Principal.WindowsIdentity]::GetCurrent().User
            $existing = [IO.FileSystemAclExtensions]::GetAccessControl($dir)
            if ($existing.GetOwner([Security.Principal.SecurityIdentifier]) -ne $me) {throw 'Unexpected scratch owner'}
            foreach ($sid in $me.Value,'S-1-5-18','S-1-5-32-544') {
                $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
                    [Security.Principal.SecurityIdentifier]::new($sid),'FullControl',
                    'ContainerInherit,ObjectInherit','None','Allow'))
            }
            [IO.FileSystemAclExtensions]::SetAccessControl($dir,$acl)
            $verified = [IO.FileSystemAclExtensions]::GetAccessControl($dir)
            if (!$verified.AreAccessRulesProtected -or $verified.GetOwner([Security.Principal.SecurityIdentifier]) -ne $me) {
                throw 'Private scratch access required'
            }
        }
        [IO.File]::Open((Join-Path $pending 'stage.lock'),'CreateNew').Dispose()
        [IO.Directory]::Move($pending,$target)
        $file=Join-Path $target 'ACTIVE.json'
        [pscustomobject]@{
            Scratch="$target\Scratch";Review="$target\Review";Builds="$target\Builds"
            Workspace = $target
            Output = if ($Role -eq 'ReviewPackage') {Join-Path $target 'Review'} else {Join-Path $target $placement.Kind}
            Project = Join-Path $target 'Project'
            Evidence = Join-Path $target 'Evidence'
            Record = $file
        }
    }
} finally {
    if ($parentLock) {$parentLock.Dispose()}
    if ($held) {$mutex.ReleaseMutex()}
    $mutex.Dispose()
    if ($globalHeld) {$globalLock.ReleaseMutex()}
    $globalLock.Dispose()
}
