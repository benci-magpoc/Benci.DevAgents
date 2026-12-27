#requires -Version 7.4
[CmdletBinding()]
param(
    [ValidateSet('Status','Preview','Preflight','Handoff','Integration','Closeout','Audit')]
    [string]$Mode = 'Status',
    [string]$Repository = (Get-Location).Path,
    [string]$TaskId,
    [string]$ProposedTask,
    [string[]]$Peer = @(
        "Benci.DevAgents=$(Split-Path -Parent $PSScriptRoot)"
        "GameAssetStudio=$HOME/source/repos/GameAssetStudio"
        "RogueAndExile=$HOME/.codex/worktrees/rae-map01-consolidated/RogueAndExile"
    ),
    [ValidateNotNullOrEmpty()][string]$ProtectedIntake
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false

# Pass exactly the validated bytes as UTF-8 JSON. No project script is dot-sourced.
function Read-LedgerItem([string]$Path, [bool]$Directory) {
    $item = Get-Item -LiteralPath $Path -Force
    if ($item.PSIsContainer -ne $Directory -or $item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
        throw "Unexpected ledger entry at $Path"
    }
    if ($Directory) { return $item.FullName }
    [IO.File]::ReadAllText($item.FullName, [Text.UTF8Encoding]::new($false,$true))
}

try {
    $root = Read-LedgerItem $Repository $true
    $docs = Read-LedgerItem (Join-Path $root 'Documentation') $true
    $ledger = Read-LedgerItem (Join-Path $docs 'Development') $true
    $tasks = Read-LedgerItem (Join-Path $ledger 'Tasks') $true
    $project = Read-LedgerItem (Join-Path $ledger 'Project.json') $false
    $records = foreach ($entry in (Get-ChildItem -LiteralPath $tasks -Force | Sort-Object Name)) {
        if ($entry.Extension -cne '.json') { throw "Unexpected task file $($entry.Name)" }
        Read-LedgerItem $entry.FullName $false
    }
    if ($Mode -eq 'Preview') {
        if (-not $ProposedTask -or -not $TaskId) { throw 'Preview needs ProposedTask and TaskId' }
        $records = @($records) + @(Read-LedgerItem $ProposedTask $false)
    } elseif ($ProposedTask) {
        throw 'ProposedTask is restricted to read-only Preview'
    }
    $bundle = '{"project":' + $project + ',"tasks":[' + ($records -join ',') + ']}'
    $schema = Join-Path $PSScriptRoot 'continuity/ledger-v1.schema.json'
    if (-not (Test-Json -Json $bundle -SchemaFile $schema)) { throw 'Invalid ledger schema' }
    $OutputEncoding = [Text.UTF8Encoding]::new($false)
    $bundle | & python -I -B -X utf8 (Join-Path $PSScriptRoot 'continuity/check.py') $root $Mode "id=$TaskId" "intake=$ProtectedIntake" @Peer
    exit $LASTEXITCODE
} catch {
    [Console]::Error.WriteLine("Continuity input blocked: $($_.Exception.Message)")
    exit 2
}
