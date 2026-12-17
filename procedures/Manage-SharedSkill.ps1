#requires -Version 7.2
[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [ValidateSet('Install', 'Verify', 'Backup', 'Rollback', 'Restore')]
    [string]$Action,

    [Parameter(Mandatory)]
    [ValidatePattern('^[a-z0-9]+(?:-[a-z0-9]+)*$')]
    [ValidateLength(1, 64)]
    [string]$SkillName,

    [Parameter(Mandatory)]
    [string]$SkillsRoot,

    [string]$BackupDirectory,
    [string[]]$OtherSkillRoots = @()
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Get-RegularDirectory([string]$Path) {
    $entry = Get-Item -LiteralPath $Path -Force
    if ($entry -isnot [IO.DirectoryInfo] -or ($entry.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Expected a regular filesystem directory at $Path."
    }
    $entry.FullName
}

function Get-DeclaredName([string]$Path) {
    $document = Get-Content -LiteralPath $Path -Raw
    if ($document -match '\A---[^\S\r\n]*\r?\n(?<header>[\s\S]*?)\r?\n---(?:\r?\n|\z)') {
        $header = $Matches.header
        if ($header -match '(?m)^name[ \t]*:[ \t]*["'']?(?<name>[a-zA-Z0-9-]+)["'']?[ \t]*(?:#.*)?\r?$') {
            $Matches.name
        }
    }
}

function Get-SkillFingerprint([string]$Path) {
    $root = Get-RegularDirectory $Path
    $documents = Get-ChildItem -LiteralPath $root -Force -Recurse | Sort-Object FullName
    $entries = foreach ($item in $documents) {
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw "A link is outside the supported skill package format: $($item.FullName)"
        }
        $relativePath = [IO.Path]::GetRelativePath($root, $item.FullName)
        if ($item.PSIsContainer) {
            "Directory $relativePath"
        } else {
            $hash = (Get-FileHash -LiteralPath $item.FullName -Algorithm SHA256).Hash
            "File $hash $relativePath"
        }
    }
    $skillFile = Join-Path $root 'SKILL.md'
    if ((Get-DeclaredName $skillFile) -cne $SkillName) {
        throw "Expected skill name '$SkillName' in $skillFile."
    }
    $entries -join "`n"
}

function Copy-Skill([string]$Source, [string]$Destination, [string]$StageParent, [string]$Expected) {
    $stagePath = Join-Path $StageParent ('.devagents-skill-' + [Guid]::NewGuid().ToString('N'))
    $null = New-Item -Path $stagePath -ItemType Directory
    try {
        foreach ($entry in (Get-ChildItem -LiteralPath $Source -Force)) {
            Copy-Item -LiteralPath $entry.FullName -Destination $stagePath -Recurse -Force
        }
        if ((Get-SkillFingerprint $stagePath) -cne $Expected) {
            throw 'Copied skill does not match the source inventory and SHA-256 hashes.'
        }
        [IO.Directory]::Move($stagePath, $Destination)
    } finally {
        if (Test-Path -LiteralPath $stagePath) {
            $resolvedStage = Get-RegularDirectory $stagePath
            if ($resolvedStage -cne $stagePath -or (Split-Path -Parent $resolvedStage) -cne $StageParent) {
                throw "Scratch directory escaped its expected parent: $resolvedStage"
            }
            Remove-Item -LiteralPath $resolvedStage -Recurse -Force
        }
    }
}

$rootPath = Get-RegularDirectory $SkillsRoot
$otherRoots = @($OtherSkillRoots | ForEach-Object { Get-RegularDirectory $_ })
$targetPath = Join-Path $rootPath $SkillName
$sourcePath = Join-Path (Split-Path -Parent $PSScriptRoot) "skills/$SkillName"
$requiresBackup = $Action -in @('Backup', 'Rollback', 'Restore')
if ($requiresBackup -ne [bool]$BackupDirectory) {
    throw 'Provide -BackupDirectory for Backup, Rollback, or Restore only.'
}

if ($requiresBackup) {
    $backupPath = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($BackupDirectory)
    $backupParent = Get-RegularDirectory (Split-Path -Parent $backupPath)
    $backupPath = Join-Path $backupParent (Split-Path -Leaf $backupPath)
    foreach ($scanRoot in (@($rootPath) + $otherRoots)) {
        $relativeBackup = [IO.Path]::GetRelativePath($scanRoot, $backupPath)
        if (-not [IO.Path]::IsPathRooted($relativeBackup) -and $relativeBackup -notmatch '^\.\.(?:[\\/]|$)') {
            throw 'Place the backup outside all supplied skills roots.'
        }
    }
}

if ($Action -in @('Install', 'Verify', 'Restore')) {
    $expectedMarker = Join-Path $targetPath 'SKILL.md'
    foreach ($scanRoot in (@($rootPath) + $otherRoots | Sort-Object -Unique)) {
        foreach ($entry in (Get-ChildItem -LiteralPath $scanRoot -Force -Recurse)) {
            if ($entry.Attributes -band [IO.FileAttributes]::ReparsePoint) {
                Write-Warning "Check the Codex skill catalog for linked content at $($entry.FullName)."
            } elseif (-not $entry.PSIsContainer -and $entry.Name -ieq 'SKILL.md' -and
                $entry.FullName -ne $expectedMarker) {
                $declaredName = Get-DeclaredName $entry.FullName
                if ($declaredName -eq $SkillName) {
                    throw "Skill name '$SkillName' is already declared at $($entry.FullName)."
                }
                if (-not $declaredName) {
                    Write-Warning "Check the Codex catalog for the skill declaration at $($entry.FullName)."
                }
            }
        }
    }
}

switch ($Action) {
    { $_ -in @('Install', 'Verify', 'Restore') } {
        $inputPath = if ($Action -eq 'Restore') { $backupPath } else { $sourcePath }
        $inputFingerprint = Get-SkillFingerprint $inputPath
        if (Get-Item -LiteralPath $targetPath -Force -ErrorAction SilentlyContinue) {
            if ((Get-SkillFingerprint $targetPath) -cne $inputFingerprint) {
                throw "Existing skill differs at $targetPath. Contents preserved."
            }
            "Verified $SkillName at $targetPath"
        } elseif ($Action -eq 'Verify') {
            throw "Skill is missing at $targetPath."
        } else {
            Copy-Skill $inputPath $targetPath (Get-RegularDirectory (Split-Path -Parent $rootPath)) $inputFingerprint
            "$Action completed for $SkillName at $targetPath"
        }
    }
    'Backup' {
        $installedFingerprint = Get-SkillFingerprint $targetPath
        Copy-Skill $targetPath $backupPath $backupParent $installedFingerprint
        "Backed up $SkillName to $backupPath"
    }
    'Rollback' {
        $sourceFingerprint = Get-SkillFingerprint $sourcePath
        if ((Get-SkillFingerprint $targetPath) -cne $sourceFingerprint) {
            throw "Existing skill differs at $targetPath. Contents preserved."
        }
        [IO.Directory]::Move($targetPath, $backupPath)
        "Moved $SkillName out of discovery to $backupPath"
    }
}
