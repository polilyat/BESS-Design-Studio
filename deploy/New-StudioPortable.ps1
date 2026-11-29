[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [string] $ReleaseDirectory,
    [Parameter(Mandatory)]
    [string] $OutputDirectory
)

$ErrorActionPreference = 'Stop'
$release = (Resolve-Path -LiteralPath $ReleaseDirectory).Path
if (Test-Path -LiteralPath $OutputDirectory) {
    throw 'Provide a new output directory.'
}

$configuration = Join-Path $PSScriptRoot '../apps/desktop/src-tauri/tauri.conf.json'
$resources = (Get-Content -LiteralPath $configuration -Raw | ConvertFrom-Json).bundle.resources
$paths = @('bess-design-studio.exe', 'bess-core.exe') + @($resources.PSObject.Properties.Value)
foreach ($path in $paths) {
    if (!(Test-Path -LiteralPath (Join-Path $release $path))) {
        throw "Native build output is missing $path"
    }
}

$output = (New-Item -ItemType Directory -Path $OutputDirectory).FullName
foreach ($path in $paths) {
    $source = Get-Item -LiteralPath (Join-Path $release $path)
    $target = Join-Path $output $path.TrimEnd('/')
    New-Item -ItemType Directory -Path (Split-Path -Parent $target) -Force | Out-Null
    Copy-Item -LiteralPath $source.FullName -Destination $target -Recurse:$source.PSIsContainer
}

foreach ($launcher in @('Start-Studio.cmd', 'Start-Studio.ps1')) {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot "portable/$launcher") -Destination $output
}
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'studio_profile_recovery.py') -Destination $output

Write-Output $output
