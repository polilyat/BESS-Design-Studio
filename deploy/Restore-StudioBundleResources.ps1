[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [string] $StudioDirectory
)

$ErrorActionPreference = 'Stop'
$repository = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$payload = (Resolve-Path -LiteralPath $StudioDirectory).Path
$manifest = Join-Path $PSScriptRoot 'windows-studio-0.9.7-resources.sha256'
$solverResources = @{}
foreach ($line in Get-Content -LiteralPath (Join-Path $PSScriptRoot 'workspace-solver-resources.sha256')) {
    $hash, $path = $line -split '  ', 2
    $solverResources[$path] = $hash
}

$files = foreach ($record in Get-Content -LiteralPath $manifest) {
    $expected, $relative = $record -split '  ', 2
    $source = Join-Path $payload $relative
    $target = Join-Path $repository $relative
    if ($solverResources.ContainsKey($relative)) {
        if (!(Test-Path -LiteralPath $target -PathType Leaf) -or (Get-FileHash -LiteralPath $target).Hash -ne $solverResources[$relative]) {
            throw "Missing or different source-controlled solver resource: $relative"
        }
        [pscustomobject] @{ Source = $target; Target = $target; Exists = $true }
        continue
    }
    if (!(Test-Path -LiteralPath $source -PathType Leaf) -or (Get-FileHash -LiteralPath $source).Hash -ne $expected) {
        throw "Missing or different Studio 0.9.7 bundle resource: $relative"
    }
    $exists = Test-Path -LiteralPath $target
    if ($exists -and (Get-FileHash -LiteralPath $target).Hash -ne $expected) {
        throw "Worktree has a different resource at $relative. Preserve it and restore in a clean worktree."
    }
    [pscustomobject] @{ Source = $source; Target = $target; Exists = $exists }
}

foreach ($file in $files | Where-Object { !$_.Exists }) {
    $parent = Split-Path -Parent $file.Target
    New-Item -ItemType Directory -Path $parent -Force | Out-Null
    Copy-Item -LiteralPath $file.Source -Destination $file.Target
}
Write-Output "Verified $($files.Count) Windows bundle resources."
