# Record the signed installer and one Windows host for the Q05 two-machine exercise.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string] $Installer,
    [Parameter(Mandatory)][ValidatePattern('^[0-9A-Fa-f]{64}$')][string] $ExpectedSha256,
    [Parameter(Mandatory)][ValidatePattern('^[0-9A-Fa-f]{40}$')][string] $ExpectedSignerThumbprint
)
$ErrorActionPreference = 'Stop'
if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT) {
    throw 'Q05 requires an actual Windows host.'
}
$path = (Resolve-Path -LiteralPath $Installer).ProviderPath
$hash = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash
if ($hash -ne $ExpectedSha256) { throw 'The installer differs from the frozen candidate.' }
$signature = Get-AuthenticodeSignature -LiteralPath $path
if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Thumbprint -ne $ExpectedSignerThumbprint) {
    throw 'Windows could not verify the installer against the expected signer.'
}
$guid = (Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\Microsoft\Cryptography' -Name MachineGuid).MachineGuid
if (-not $guid) { throw 'Cannot identify this test host.' }
$sha = [Security.Cryptography.SHA256]::Create()
try {
    $identity = $sha.ComputeHash([Text.Encoding]::UTF8.GetBytes("$hash/$guid"))
} finally { $sha.Dispose() }
$versions = foreach ($key in @('HKLM:\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients',
                               'HKLM:\SOFTWARE\Microsoft\EdgeUpdate\Clients',
                               'HKCU:\Software\Microsoft\EdgeUpdate\Clients')) {
    if (Test-Path -LiteralPath $key) {
        Get-ChildItem -LiteralPath $key | Get-ItemProperty | Where-Object { $_.name -match 'WebView2' } |
            ForEach-Object { $_.pv }
    }
}
[ordered]@{
    scope = 'Q05 candidate and host identity'
    timeUtc = [DateTimeOffset]::UtcNow.ToString('o')
    hostDigest = [BitConverter]::ToString($identity).Replace('-','').ToLowerInvariant()
    operatingSystem = (Get-CimInstance Win32_OperatingSystem | Select-Object Caption, Version, BuildNumber, OSArchitecture)
    webView2Versions = @($versions | Sort-Object -Unique)
    installer = [IO.Path]::GetFileName($path)
    sha256 = $hash.ToLowerInvariant()
    signatureStatus = [string]$signature.Status
    publisher = $signature.SignerCertificate.Subject
    signerThumbprint = $signature.SignerCertificate.Thumbprint
} | ConvertTo-Json -Depth 4
