[CmdletBinding(SupportsShouldProcess)]
param(
    [Parameter(Mandatory)]
    [ValidatePattern('^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$')]
    [string]$TaskId,
    [Parameter(Mandatory)]
    [string]$Source,
    [string]$Destination = $Source,
    [string]$Root = 'E:\CodexValidation'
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

$base = Get-ValidationDirectory $Root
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

$runId = [Guid]::NewGuid().ToString('N')
$target = Join-Path $base.FullName $runId
$record = [ordered]@{
    Task = $TaskId
    Run = $runId
    Owner = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    Source = $from.FullName
    Destination = $to.FullName
    CreatedUtc = [DateTime]::UtcNow.ToString('o')
    FreeBytesBefore = $drive.AvailableFreeSpace
    InitialState = 'Active'
    CleanupAuthorized = $false
}
if ($PSCmdlet.ShouldProcess($target, 'Create a new protected validation workspace')) {
    $null = New-Item -ItemType Directory -Path $target
    $file = Join-Path $target 'ACTIVE.json'
    $stream = [IO.File]::Open($file, 'CreateNew', 'Write', 'None')
    try {
        $data = [Text.UTF8Encoding]::new($false).GetBytes(($record | ConvertTo-Json))
        $stream.Write($data, 0, $data.Length)
    } finally { $stream.Dispose() }
    foreach ($name in 'Project', 'Evidence') {
        $null = New-Item -ItemType Directory -Path (Join-Path $target $name)
    }
    [pscustomobject]@{
        Workspace = $target
        Project = Join-Path $target 'Project'
        Evidence = Join-Path $target 'Evidence'
        Record = $file
    }
}
