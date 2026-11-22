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

@'
@echo off
setlocal
set "BESS_STUDIO_DATA_DIR=%~dp0profile"
set "WEBVIEW2_USER_DATA_FOLDER=%~dp0profile\WebView2"
start "" "%~dp0bess-design-studio.exe"
'@ | Set-Content -LiteralPath (Join-Path $output 'Start-Studio.cmd') -Encoding ascii

Write-Output $output
