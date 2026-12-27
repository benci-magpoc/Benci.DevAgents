#requires -Version 7.4
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Operation,
    [Parameter(Mandatory)][string]$Repository,
    [Parameter(Mandatory)][string]$Database,
    [string]$Request
)
$ErrorActionPreference='Stop'
$cli = @('-I','-B','-X','utf8', (Join-Path $PSScriptRoot 'gwf.py'), $Operation, $Repository, $Database)
if ($Request) { $cli += $Request }
& python @cli
if ($LASTEXITCODE) { throw "GWF operation failed ($LASTEXITCODE)" }
