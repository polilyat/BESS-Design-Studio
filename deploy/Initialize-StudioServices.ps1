#Requires -Version 7.0
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$state = Join-Path $PSScriptRoot '.state'
$secrets = Join-Path $state 'secrets'

if (-not (Test-Path -LiteralPath $state)) {
    New-Item -ItemType Directory -Path $state | Out-Null
}
if ($IsWindows) {
    $owner = [System.Security.Principal.WindowsIdentity]::GetCurrent().User
    $system = [System.Security.Principal.SecurityIdentifier]::new('S-1-5-18')
    $acl = Get-Acl -LiteralPath $state
    $acl.SetAccessRuleProtection($true, $false)
    foreach ($entry in @($acl.Access)) {
        $acl.RemoveAccessRuleSpecific($entry)
    }
    foreach ($identity in @($owner, $system)) {
        $rule = [System.Security.AccessControl.FileSystemAccessRule]::new(
            $identity, 'FullControl', 'ContainerInherit, ObjectInherit', 'None', 'Allow'
        )
        $acl.AddAccessRule($rule)
    }
    [System.IO.FileSystemAclExtensions]::SetAccessControl([System.IO.DirectoryInfo]::new($state), $acl)
}
if (-not (Test-Path -LiteralPath $secrets)) {
    New-Item -ItemType Directory -Path $secrets | Out-Null
}

function Get-OrCreateSecret([string]$Name) {
    $file = Join-Path $secrets $Name
    if (-not (Test-Path -LiteralPath $file)) {
        $value = [Convert]::ToHexString([System.Security.Cryptography.RandomNumberGenerator]::GetBytes(32)).ToLowerInvariant()
        [System.IO.File]::WriteAllText($file, $value)
    }
    $value = [System.IO.File]::ReadAllText($file).Trim()
    if ($value -cnotmatch '^[0-9a-f]{64}$') {
        throw "Invalid secret file: $Name"
    }
    return $value
}

function Write-DerivedSecret([string]$Name, [string]$Value) {
    $file = Join-Path $secrets $Name
    if (Test-Path -LiteralPath $file) {
        if ([System.IO.File]::ReadAllText($file) -cne $Value) {
            throw "Credentials do not match $Name. Restore the original files before starting Compose."
        }
    } else {
        [System.IO.File]::WriteAllText($file, $Value)
    }
}

$null = Get-OrCreateSecret 'postgres_admin_password'
$dbPassword = Get-OrCreateSecret 'postgres_app_password'
$null = Get-OrCreateSecret 'studio_bootstrap'
$redisPassword = Get-OrCreateSecret 'redis_password'
$redisHash = [Convert]::ToHexString([System.Security.Cryptography.SHA256]::HashData(
    [System.Text.Encoding]::UTF8.GetBytes($redisPassword)
)).ToLowerInvariant()
Write-DerivedSecret 'postgres_dsn' "postgresql://bess_app:${dbPassword}@postgres:5432/bess_studio"
Write-DerivedSecret 'redis_url' "redis://default:${redisPassword}@redis:6379/0"
Write-DerivedSecret 'redis_acl' "user default on #$redisHash resetkeys resetchannels &bess:wake -@all +ping +hello +client|setinfo +client|setname +select +publish +subscribe +unsubscribe`n"
$braveKeyFile = Join-Path $secrets 'brave_search_api_key'
if (-not (Test-Path -LiteralPath $braveKeyFile)) {
    [System.IO.File]::WriteAllText($braveKeyFile, '')
}

Write-Output "Studio service secrets are ready in $secrets"
