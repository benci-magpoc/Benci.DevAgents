[CmdletBinding()]
param(
    [ValidateSet('Status','Admit','Recover')][string]$Action='Status',
    [string]$Root,
    [string]$ArchiveRoot,
    [ValidatePattern('^[a-f0-9]{32}$')][string]$Run,
    [ValidateRange(0,10995116277760)][long]$EstimatedBytes=10GB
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
$free=$drive.AvailableFreeSpace
$reserved=0L
foreach ($folder in Get-ChildItem -LiteralPath $Root -Directory -Force) {
    if ($folder.Name -notmatch '^[a-f0-9]{32}$') {continue}
    Assert-LocalPath $folder.FullName
    $file=Join-Path $folder.FullName 'ACTIVE.json'
    Assert-LocalPath $file
    $record=Get-Content -LiteralPath $file -Raw|ConvertFrom-Json
    if ($record.Run -cne $folder.Name) {throw "Invalid identity $file"}
    if ($record.PSObject.Properties['EstimatedBytes']) {
        $done=Join-Path $folder.FullName 'COMPLETE.json'
        if (Test-Path -LiteralPath $done) {
            Assert-LocalPath $done
            $receipt=Get-Content -LiteralPath $done -Raw|ConvertFrom-Json
            if ($receipt.run -ceq $record.Run -and $receipt.marker -eq (Get-FileHash -LiteralPath $file).Hash) {continue}
        }
        if ([long]$record.EstimatedBytes -lt 0) {throw "Invalid estimate $file"}
        $reserved+=[long]$record.EstimatedBytes
    }
}
$budget=$free-$reserved
$state=if ($budget -lt $config.StopGiB*1GB -or $budget-$EstimatedBytes -lt $config.ReserveGiB*1GB) {'Blocked'}
       elseif ($budget -lt $config.StrongGiB*1GB) {'Strong warning'}
       elseif ($budget -lt $config.AdvisoryGiB*1GB) {'Advisory'} else {'Healthy'}
if ($Action -eq 'Admit' -and $state -ne 'Healthy') {
    $message="$state on $Root. Free $free bytes, reserved $reserved, requested $EstimatedBytes. Review completed runs and capacity."
    if ($state -eq 'Blocked') {throw $message}
    Write-Warning $message
}
[pscustomobject]@{ValidationRoot=$base.FullName;ArchiveRoot=$ArchiveRoot;ArchiveAvailable=(Test-Path -LiteralPath $ArchiveRoot -PathType Container);FreeBytes=$free;ReservedBytes=$reserved;State=$state;StopGiB=$config.StopGiB;StrongGiB=$config.StrongGiB;AdvisoryGiB=$config.AdvisoryGiB}
