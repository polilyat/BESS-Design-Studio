#Requires -Version 7.0
[CmdletBinding()]
param(
    [string]$Destination = (Join-Path $PSScriptRoot '.state/backups'),
    [string]$ProjectName = $(if ($env:COMPOSE_PROJECT_NAME) { $env:COMPOSE_PROJECT_NAME } else { 'bess-design-studio' }),
    [switch]$CheckRestore
)

$ErrorActionPreference = 'Stop'
$composeFile = Join-Path $PSScriptRoot '../compose.yaml'
$unique = [guid]::NewGuid().ToString('N')
$stamp = [DateTime]::UtcNow.ToString('yyyyMMdd-HHmmss')
$temporaryDump = "/tmp/bess-$unique.dump"
$checkDb = "bess_check_$unique"
New-Item -ItemType Directory -Force -Path $Destination | Out-Null
$output = Join-Path (Resolve-Path -LiteralPath $Destination).Path "bess-studio-$stamp-$($unique.Substring(0, 8)).dump"

function Invoke-Compose([string[]]$Arguments) {
    & docker compose --project-name $ProjectName --file $composeFile @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Docker Compose failed with exit code $LASTEXITCODE."
    }
}

try {
    Invoke-Compose @('exec', '-T', 'postgres', 'pg_dump', '-U', 'postgres', '-d', 'bess_studio', '-Fc', '-f', $temporaryDump)
    Invoke-Compose @('exec', '-T', 'postgres', 'pg_restore', '--list', $temporaryDump) | Out-Null
    if ($CheckRestore) {
        Invoke-Compose @('exec', '-T', 'postgres', 'createdb', '-U', 'postgres', '-O', 'bess_app', $checkDb)
        try {
            Invoke-Compose @('exec', '-T', 'postgres', 'pg_restore', '-U', 'postgres', '-d', $checkDb, '--single-transaction', $temporaryDump)
        } finally {
            Invoke-Compose @('exec', '-T', 'postgres', 'dropdb', '-U', 'postgres', '--if-exists', $checkDb)
        }
    }
    Invoke-Compose @('cp', "postgres:$temporaryDump", $output)
    Get-FileHash -Algorithm SHA256 -LiteralPath $output
} finally {
    & docker compose --project-name $ProjectName --file $composeFile exec -T postgres rm -f $temporaryDump
}
