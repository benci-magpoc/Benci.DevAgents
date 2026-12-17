[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [ValidateSet('Install', 'Verify', 'Backup', 'Rollback')]
    [string]$Action,

    [string]$CodexHome,
    [string]$BackupFile,
    [switch]$RestoreAbsent
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

if ($RestoreAbsent -and $Action -ne 'Rollback') {
    throw '-RestoreAbsent is only valid for Rollback.'
}
if ($BackupFile -and $Action -notin @('Backup', 'Rollback')) {
    throw '-BackupFile is only valid for Backup or Rollback.'
}
if ($Action -eq 'Backup' -and -not $BackupFile) {
    throw 'Specify a new -BackupFile in an existing backup directory.'
}
if ($Action -eq 'Rollback' -and ([bool]$BackupFile -eq [bool]$RestoreAbsent)) {
    throw 'Specify exactly one of -BackupFile or -RestoreAbsent for Rollback.'
}

if (-not $CodexHome) {
    $CodexHome = [Environment]::GetEnvironmentVariable('CODEX_HOME')
    if (-not $CodexHome) {
        $CodexHome = Join-Path ([Environment]::GetFolderPath('UserProfile')) '.codex'
    }
}

$codexDirectory = Get-Item -LiteralPath $CodexHome -Force
if ($codexDirectory -isnot [IO.DirectoryInfo]) {
    throw 'Specify an existing Codex home directory.'
}

$repoRoot = Split-Path -Parent $PSScriptRoot
$sourcePath = Join-Path $repoRoot 'AGENTS.md'
$targetPath = Join-Path $codexDirectory.FullName 'AGENTS.md'
$overridePath = Join-Path $codexDirectory.FullName 'AGENTS.override.md'
$installedFile = Get-Item -LiteralPath $targetPath -Force -ErrorAction SilentlyContinue

if ($installedFile -and ($installedFile -isnot [IO.FileInfo] -or
        ($installedFile.Attributes -band [IO.FileAttributes]::ReparsePoint))) {
    throw "Expected a regular file at $targetPath. Existing item preserved."
}

if ($Action -in @('Install', 'Verify')) {
    if (Get-Item -LiteralPath $overridePath -Force -ErrorAction SilentlyContinue) {
        throw "Review $overridePath before installing or verifying global guidance. It was preserved."
    }
}

if ($BackupFile) {
    $resolvedBackup = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($BackupFile)
}

if ($Action -eq 'Backup') {
    if (-not $installedFile) {
        throw 'Global AGENTS.md is absent. Record absence as the rollback state.'
    }
    [IO.File]::Copy($targetPath, $resolvedBackup, $false)
    "Backed up $targetPath to $resolvedBackup"
    return
}

$sourceHash = (Get-FileHash -LiteralPath $sourcePath -Algorithm SHA256).Hash
$installedHash = if ($installedFile) {
    (Get-FileHash -LiteralPath $targetPath -Algorithm SHA256).Hash
}

if ($Action -eq 'Rollback' -and $BackupFile) {
    $backupHash = (Get-FileHash -LiteralPath $resolvedBackup -Algorithm SHA256).Hash
    if ($installedHash -eq $backupHash) {
        "Global guidance already matches the backup at $resolvedBackup"
        return
    }
}

if ($installedFile -and $installedHash -ne $sourceHash) {
    throw "Global guidance differs from this revision at $targetPath. Existing file preserved."
}

switch ($Action) {
    'Install' {
        if (-not $installedFile) {
            [IO.File]::Copy($sourcePath, $targetPath, $false)
        }
        "Installed global guidance at $targetPath (SHA-256 $sourceHash)"
    }
    'Verify' {
        if (-not $installedFile) {
            throw "Global AGENTS.md is missing at $targetPath."
        }
        "Verified global guidance at $targetPath (SHA-256 $installedHash)"
    }
    'Rollback' {
        if ($RestoreAbsent) {
            if ($installedFile) {
                [IO.File]::Delete($targetPath)
            }
            "Verified absence of global AGENTS.md at $targetPath"
            return
        }
        if (-not $installedFile) {
            [IO.File]::Copy($resolvedBackup, $targetPath, $false)
        } else {
            $stagePath = Join-Path $codexDirectory.FullName ('.devagents-' + [Guid]::NewGuid() + '.tmp')
            try {
                [IO.File]::Copy($resolvedBackup, $stagePath, $false)
                [IO.File]::Replace($stagePath, $targetPath, [NullString]::Value)
            } finally {
                [IO.File]::Delete($stagePath)
            }
        }
        if ((Get-FileHash -LiteralPath $targetPath -Algorithm SHA256).Hash -ne $backupHash) {
            throw "Restored guidance at $targetPath failed the backup hash check."
        }
        "Restored global guidance from $resolvedBackup"
    }
}
