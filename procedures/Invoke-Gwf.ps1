#requires -Version 7.4
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Operation,
    [Parameter(Mandatory)][string]$Repository,
    [string]$Database,
    [string]$Request
)
$ErrorActionPreference='Stop'
$managed = $Operation -notin @('status','runtime')
if ($managed -or !$Database) {
    $config = Join-Path $HOME '.agents/GWF-01/current.json'
    $installed = Get-Content -LiteralPath $config -Raw | ConvertFrom-Json -AsHashtable
    $root = (Get-Item -LiteralPath $Repository).FullName
    if ($root -notin $installed.workers -or ($Database -and $Database -ne $installed.database)) {
        throw 'Use the assigned local worker and its shared reservation database'
    }
    $Database = $installed.database
    if (!(Test-Path -LiteralPath $Database -PathType Leaf)) { throw 'Missing shared database' }
    $trusted = Join-Path $installed.foundation 'procedures'
    foreach ($entry in $installed.pins.GetEnumerator()) {
        $file = Get-Item -LiteralPath (Join-Path $trusted $entry.Key)
        if ($file.LinkType -or (Get-FileHash -LiteralPath $file.FullName).Hash -ne $entry.Value) {
            throw 'Installed continuity tool drift'
        }
    }
    if ($Operation -eq 'begin') {
        $job = Get-Content -LiteralPath $Request -Raw | ConvertFrom-Json
        if ($Operation -eq 'begin' -and $job.worker -ne (Split-Path (Split-Path $root) -Leaf)) {
            throw 'Worker does not match assignment'
        }
    }
    $cliRoot = $trusted
} else {
    $cliRoot = $PSScriptRoot
}

$cli = @('-I','-B','-X','utf8', (Join-Path $cliRoot 'gwf.py'), $Operation, $Repository, $Database)
if ($Request) { $cli += $Request }
& python @cli
if ($LASTEXITCODE) { throw "GWF operation failed ($LASTEXITCODE)" }
