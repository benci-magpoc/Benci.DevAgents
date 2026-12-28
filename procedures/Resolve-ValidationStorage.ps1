[CmdletBinding()]
param(
    [ValidateSet('Status','Admit','Reuse','Recover','Placement','Preview','Locate','History')][string]$Action='Status',
    [string]$Root,
    [string]$ArchiveRoot,
    [ValidatePattern('^[a-f0-9]{32}$')][string]$Run,
    [ValidateRange(0,10995116277760)][long]$EstimatedBytes=10GB,
    [string]$Role='Validation',
    [ValidatePattern('^[A-Za-z0-9][A-Za-z0-9_-]*$')][string]$ArchiveName,
    [ValidatePattern('^[a-f0-9]{64}$')][string]$IndexHash,
    [string]$TaskId,
    [string]$AssignmentOwner
)
$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
$config=Get-Content -LiteralPath "$PSScriptRoot\ValidationStorage.json" -Raw | ConvertFrom-Json
if (!$ArchiveRoot) { $ArchiveRoot=$config.ArchiveRoot }
function Assert-LocalPath([string]$Path) {
    if ($Path -notmatch '^[a-z]:[\\/]' -or $Path -match '(^|[\\/])\.\.([\\/]|$)') {throw "Unsafe path $Path"}
    $entry=Get-Item -LiteralPath $Path -Force
    while ($entry) {
        if ($entry.Attributes -band [IO.FileAttributes]::ReparsePoint) {throw "Linked path $Path"}
        if ($entry -is [IO.FileInfo]) {$entry=$entry.Directory} else {$entry=$entry.Parent}
    }
}

# History is provenance-only. Never return this as a live Recover or Reuse result.
if ($Action -eq 'History') {
    if (!$Run -or $Root -or $ArchiveName -or $IndexHash -or $PSBoundParameters.ContainsKey('ArchiveRoot')) {
        throw 'History requires a run and the configured archive only'
    }
    $saved = $config.History
    $item = & $PSCommandPath -Action Locate -Run $Run -ArchiveName $saved.Archive -IndexHash $saved.IndexHash
    if ($item.Original -cne [IO.Path]::Combine($saved.OriginalRoot,$Run)) {
        throw 'Unexpected historical source'
    }
    return $item
}

if ($Action -eq 'Locate') {
    if (!$Run -or !$IndexHash -or !$ArchiveName) {throw 'Specify -Run, -ArchiveName and independent -IndexHash'}
    Assert-LocalPath $ArchiveRoot
    $folder = Join-Path $ArchiveRoot $ArchiveName
    $index = Join-Path $folder 'index.json'
    Assert-LocalPath $index
    if ((Get-FileHash -LiteralPath $index).Hash -ne $IndexHash) {throw 'Archive index drift'}
    $catalogs = (Get-Content -LiteralPath $index -Raw | ConvertFrom-Json).catalogs
    $entries = @($catalogs.PSObject.Properties | Where-Object {
        [IO.Path]::GetFileName($_.Value.source) -ceq $Run
    })
    if ($entries.Count -ne 1 -or $entries[0].Name -notmatch '^[0-9]{3,}\.jsonl$') {throw 'Missing or ambiguous catalog'}
    $catalog = Join-Path $folder $entries[0].Name
    Assert-LocalPath $catalog
    if ((Get-FileHash -LiteralPath $catalog).Hash -ne $entries[0].Value.sha256) {throw 'Catalog drift'}
    return [pscustomobject]@{Original=$entries[0].Value.source;Catalog=$catalog;Archive=$folder;OfflineOnly=$true;Run=$Run}
}
if ($Action -eq 'Placement') {
    $classes = @($config.Placement.PSObject.Properties | Where-Object { $_.Value -contains $Role })
    if ($classes.Count -ne 1) { throw 'Specify a known storage role' }
    $kind = $classes[0].Name
    if ($kind -eq 'ActiveWorkersRoot') {
        if ($Root) {throw 'Use registered workers only'}
        $registered = (Get-Content -LiteralPath "$HOME\.agents\GWF-01\current.json" -Raw | ConvertFrom-Json).workers
        $parent = Join-Path $config.ActiveWorkersRoot $Role
        $matchesFound = @($registered | Where-Object { (Split-Path -Parent $_) -eq $parent })
        if (!$matchesFound.Count) { throw 'No registered worker' }
        foreach ($dir in $matchesFound) { Assert-LocalPath $dir }
        return [pscustomobject]@{Role=$Role;Location=$matchesFound;Kind=$kind;RequiresAdmission=$false}
    }
    if ($kind -in @('Project','Evidence')) {
        $place = if ($Root) {$Root} else {$config.ValidationRoot}
        $mode = if ($Run) {'Reuse'} else {'Admit'}
        $argsForRun = @{Role=$Role}
        if ($Run) { $argsForRun = @{Role=$Role;Run=$Run; TaskId=$TaskId; AssignmentOwner=$AssignmentOwner} }
        $policy = & $PSCommandPath -Action $mode -Root $place -EstimatedBytes $EstimatedBytes @argsForRun
        return [pscustomobject]@{Role=$Role;Location=$policy.ValidationRoot;Admission=$policy;Kind=$kind;RequiresAdmission=$true}
    }
    $place = if ($Root) {$Root} elseif ($kind -eq 'ArchiveRoot') {$ArchiveRoot} else {$config.$kind}
    Assert-LocalPath $place
    if (!(Test-Path -LiteralPath $place -PathType Container)) {throw 'Storage directory required'}
    $disk = [IO.DriveInfo]::new([IO.Path]::GetPathRoot($place))
    if ($disk.DriveType -ne 'Fixed' -or $disk.DriveFormat -ne 'NTFS') {throw 'Local fixed NTFS required'}
    if ($disk.Name -ne [IO.Path]::GetPathRoot($config.ValidationRoot)) {throw 'Managed outputs require the configured D volume'}
    $null = & $PSCommandPath -Action Admit -Role $Role -EstimatedBytes $EstimatedBytes
    return [pscustomobject]@{Role=$Role;Location=$place;Kind=$kind;RequiresAdmission=$true}
}

if ($Action -eq 'Recover') {
    if (!$Run) {throw 'Specify -Run'}
    $roots=if ($Root) {@($Root)} else {@($config.ValidationRoot)+@($config.LegacyRoots)}
    $matchesFound=@(foreach ($location in $roots) {
        if (!(Test-Path -LiteralPath $location)) {continue}
        Assert-LocalPath $location
        if ((Split-Path $location -Leaf) -ne 'CodexValidation') {throw 'Unexpected root'}
        $path=Join-Path $location $Run
        if (!(Test-Path -LiteralPath $path)) {continue}
        foreach ($child in 'ACTIVE.json','Evidence','Project') {Assert-LocalPath (Join-Path $path $child)}
        $marker=Get-Content -LiteralPath "$path\ACTIVE.json" -Raw|ConvertFrom-Json
        if ($marker.Run -cne $Run -or $marker.InitialState -ne 'Active' -or $marker.CleanupAuthorized) {throw 'Invalid workspace identity'}
        if ($marker.PSObject.Properties['ValidationRoot'] -and $marker.ValidationRoot -ne (Get-Item $location).FullName) {throw 'Workspace moved'}
        [pscustomobject]@{Workspace=$path;Project="$path\Project";Evidence="$path\Evidence";Record="$path\ACTIVE.json"}
    })
    if ($matchesFound.Count -ne 1) {throw 'Missing or ambiguous run. Specify the original -Root.'}
    return $matchesFound[0]
}
if (!$Root) {$Root=$config.ValidationRoot}
Assert-LocalPath $Root
$base=Get-Item -LiteralPath $Root
if (!$base.PSIsContainer -or $base.Name -ne 'CodexValidation') {throw 'Use a dedicated CodexValidation directory'}
$drive=[IO.DriveInfo]::new($base.Root.FullName)
if ($drive.DriveType -ne 'Fixed' -or $drive.DriveFormat -ne 'NTFS') {throw 'Use fixed local NTFS storage'}
$mutex=[Threading.Mutex]::new($false,'Local\Benci.Validation.Admission')
$held=$false
try {
    try {$held=$mutex.WaitOne(30000)} catch [Threading.AbandonedMutexException] {$held=$true}
    if (!$held) {throw 'Another admission is in progress'}
    $before=$drive.AvailableFreeSpace
    $account=python -I -B "$PSScriptRoot\storage_budget.py" $base.FullName | ConvertFrom-Json
    if ($LASTEXITCODE -or !$account) {throw 'Reservation inventory unavailable'}
    $reserved=[long]$account.ReservedBytes
    $extra=$EstimatedBytes
    $own=0L
    if ($Action -in 'Admit','Reuse' -and $drive.Name -ne [IO.Path]::GetPathRoot($config.ValidationRoot)) {
        throw 'New grants require the managed volume'
    }
    if ($Action -eq 'Reuse') {
        if (!$Run -or !$TaskId) {throw 'Supply the task and admitted run'}
        $existing=& $PSCommandPath -Action Recover -Root $base.FullName -Run $Run
        $row=@($account.Reservations | Where-Object Run -CEQ $Run)
        $record=Get-Content -LiteralPath $existing.Record -Raw | ConvertFrom-Json
        if ($row.Count -ne 1 -or $row[0].Task -cne $TaskId -or $row[0].Peak -ne $EstimatedBytes -or
            $row[0].Marker -ne (Get-FileHash -LiteralPath $existing.Record).Hash -or
            ($row[0].AssignmentOwner -and $row[0].AssignmentOwner -cne $AssignmentOwner) -or
            $record.Owner -ne [Security.Principal.WindowsIdentity]::GetCurrent().Name) {
            throw 'Existing reservation identity or peak mismatch'
        }
        if ($row[0].Uncertain -or $row[0].Actual+$row[0].ChildHeld -gt $row[0].Peak) {throw 'Unverified or excessive job growth'}
        if (!$row[0].AssignmentOwner -and (!$record.PSObject.Properties['Layout'] -or $AssignmentOwner)) {
            throw 'Restore verified private legacy ownership integration before reuse'
        }
        $own=$row[0].Remaining
        $extra=0L
    }
    # Child peaks partition a parent budget across ALL fixture roots. They never add a volume grant.
    $partition=$null
    $parent=$base.Parent
    while ($parent -and $parent.Parent -and $Action -in 'Admit','Reuse') {
        if ($parent.Parent.Name -eq 'CodexValidation' -and $parent.Name -match '^[a-f0-9]{32}$') {
            $outer=& $PSCommandPath -Action Recover -Root $parent.Parent.FullName -Run $parent.Name
            $limit=Get-Content -LiteralPath $outer.Record -Raw | ConvertFrom-Json
            if (!$base.FullName.StartsWith($outer.Project+'\',[StringComparison]::OrdinalIgnoreCase) -or
                (Test-Path -LiteralPath "$parent\COMPLETE.json") -or
                $limit.Owner -ne [Security.Principal.WindowsIdentity]::GetCurrent().Name) {
                throw 'Inactive or mismatched enclosing workspace'
            }
            if (!$partition) {
                $partition=$outer.Project
                $remaining=python -I -B "$PSScriptRoot\storage_budget.py" $parent.FullName --parent | ConvertFrom-Json
                if ($LASTEXITCODE -or !$remaining -or $remaining.Run -cne $parent.Name) {throw 'Parent grant unavailable'}
                $parts=@{}
                $subtotal=0L
                foreach ($item in Get-ChildItem -LiteralPath $partition -Filter '.validation-part-*.json' -Force) {
                    Assert-LocalPath $item.FullName
                    $part=Get-Content -LiteralPath $item.FullName -Raw | ConvertFrom-Json
                    if ($part.Bytes -le 0 -or $part.ParentRun -cne $parent.Name -or
                        $item.Name -cne ".validation-part-$($part.Run).json") {throw 'Invalid child budget'}
                    $parts.Add($part.Run,$part)
                    $subtotal+=[long]$part.Bytes
                }
                foreach ($entry in $account.Reservations) {
                    if (!$parts.ContainsKey($entry.Run) -or $parts[$entry.Run].Bytes -ne $entry.Peak -or
                        $parts[$entry.Run].Root -ne $base.FullName) {throw 'Unverified nested grant'}
                }
                if ($limit.PSObject.Properties['Layout']) {
                    if ($limit.OutputKind -ne 'Project' -or $remaining.Uncertain -or
                        $remaining.Actual+$remaining.ChildHeld+$extra -gt $remaining.Peak) {
                        throw 'Child peaks exceed protected parent or parent state uncertain'
                    }
                } elseif ($subtotal+$extra -gt $remaining.Remaining) {throw 'Child peaks exceed parent'}
            }
        }
        $parent=$parent.Parent
    }
    if (($base.FullName -ne $config.ValidationRoot) -and
        (!$partition -or !$base.FullName.StartsWith($config.ValidationRoot+'\',[StringComparison]::OrdinalIgnoreCase)) -and
        $drive.Name -eq [IO.Path]::GetPathRoot($config.ValidationRoot) -and $Action -in 'Admit','Reuse') {
        throw 'Use the managed root on this volume or a budgeted child inside its Project'
    }
    $free=[Math]::Min($before,$drive.AvailableFreeSpace)
    if ($Action -eq 'Preview') {
        # An elapsed interval invites review only. It never authorizes removal.
        $review = foreach ($folder in Get-ChildItem -LiteralPath $Root -Directory -Force) {
            if ($folder.Name -notmatch '^[a-f0-9]{32}$') {continue}
            $state = 'Reserved or protected'
            $done = Join-Path $folder.FullName 'COMPLETE.json'
            $marker = Join-Path $folder.FullName 'ACTIVE.json'
            if (Test-Path -LiteralPath $done) {
                $receipt = Get-Content -LiteralPath $done -Raw | ConvertFrom-Json
                if ($receipt.run -ceq $folder.Name -and $receipt.marker -eq (Get-FileHash -LiteralPath $marker).Hash) {
                    $state = 'Completed, retained'
                    if ((Get-Item -LiteralPath $done).LastWriteTimeUtc -lt [datetime]::UtcNow.AddDays(-$config.ReviewAfterDays)) {
                        $state = 'Due for evidence and cache review'
                    }
                }
            }
            [pscustomobject]@{Run=$folder.Name;Lifecycle=$state;CleanupAuthorized=$false;Root=$folder.FullName}
        }
        return @($review)
    }

    $scratch=[long]$account.ScratchBytes
    $limit=$config.ScratchGiB*1GB
    if ($limit -le 0 -or $config.ManagedReserveGiB -le 0 -or
        $config.WarnPercent -le 0 -or $config.WarnPercent -ge $config.ReviewPercent -or
        $config.ReviewPercent -ge 100) {throw 'Invalid managed limits'}
    $newGrant=$Action -eq 'Admit' -and !$partition
    if ($newGrant -and $Role -in $config.Placement.Project) {
        $scratch+=$extra
        if ($scratch -gt $limit) {throw "Scratch capacity exceeded ($scratch of $limit). Defer this allocation."}
    }
    $pressure=if ($scratch*100 -ge $limit*$config.ReviewPercent) {'Review'} elseif (
        $scratch*100 -ge $limit*$config.WarnPercent) {'Warning'} else {'Healthy'}
    if ($newGrant -and $pressure -ne 'Healthy') {Write-Warning "Scratch $pressure at $scratch bytes. No removal authorized."}
    if ($newGrant -and $account.Classes.Builds -ge $config.BuildWarningGiB*1GB) {Write-Warning 'Retained builds need review'}
    $budget=$free-$reserved
    $projected=$budget-$extra
    $state=if ($projected -lt $config.StopGiB*1GB -or $projected -lt $config.ReserveGiB*1GB) {'Blocked'}
           elseif ($projected -lt $config.StrongGiB*1GB) {'Strong warning'}
           elseif ($projected -lt $config.AdvisoryGiB*1GB) {'Advisory'} else {'Healthy'}
    if ($newGrant -and $projected -lt $config.ManagedReserveGiB*1GB) {$state='Blocked'}
    # Reopening unchanged work consumes no new grant. Preserve the physical stop.
    if ($Action -eq 'Reuse' -and $state -eq 'Blocked' -and
        $free -ge [math]::Max([long]($config.StopGiB*1GB),[long]($config.ReserveGiB*1GB))) {
        $state='Strong warning'
    }
    if ($Action -in 'Admit','Reuse' -and $state -ne 'Healthy') {
        $message="$state on $Root. Free $free bytes, reserved $reserved, additional $extra. Review completed runs and capacity."
        if ($state -eq 'Blocked') {throw $message}
        Write-Warning $message
    }
    [pscustomobject]@{ValidationRoot=$base.FullName;ArchiveRoot=$ArchiveRoot;ArchiveAvailable=(Test-Path -LiteralPath $ArchiveRoot -PathType Container);FreeBytes=$free;ReservedBytes=$reserved;
        ScratchBytes=$scratch;ScratchPressure=$pressure;Classes=$account.Classes;ManagedReserveGiB=$config.ManagedReserveGiB
        EstimatedPeakBytes=$account.EstimatedPeakBytes;ConsumedBytes=$account.ConsumedBytes;Reservations=$account.Reservations
        Partition=$partition;OwnRemainingBytes=$own;AdditionalBytes=$extra;ProjectedBytes=$projected;State=$state;StopGiB=$config.StopGiB;StrongGiB=$config.StrongGiB;AdvisoryGiB=$config.AdvisoryGiB}
} finally {
    if ($held) {$mutex.ReleaseMutex()}
    $mutex.Dispose()
}
