$ErrorActionPreference = 'Stop'

function Test-SameImage($Left, $Right) {
    if ($Left -eq $Right) {
        return $true
    }

    # Win32 normalizes junctions, symlinks, and short names through the open file.
    Add-Type -TypeDefinition @'
using System.ComponentModel;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using Microsoft.Win32.SafeHandles;

public static class StudioImagePath {
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern uint GetFinalPathNameByHandle(
        SafeFileHandle file, StringBuilder path, uint capacity, uint flags);

    public static string Resolve(string path) {
        using (var file = File.Open(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete)) {
            var result = new StringBuilder(32768);
            if (GetFinalPathNameByHandle(file.SafeFileHandle, result, (uint)result.Capacity, 0) == 0) {
                throw new Win32Exception(Marshal.GetLastWin32Error());
            }
            return result.ToString();
        }
    }
}
'@
    return [StudioImagePath]::Resolve($Left) -eq [StudioImagePath]::Resolve($Right)
}

$applicationPath = Join-Path $PSScriptRoot 'bess-design-studio.exe'
$profileDirectory = [IO.Directory]::CreateDirectory((Join-Path $PSScriptRoot 'profile')).FullName
$lockPath = Join-Path $profileDirectory '.studio-launch.lock'
$recordPath = Join-Path $profileDirectory '.studio-process.json'
$lockDeadline = [DateTime]::UtcNow.AddSeconds(15)

# Lock the profile on disk so alternate paths to the same directory share the lock.
while ($true) {
    try {
        $launchLock = [IO.File]::Open($lockPath, 'OpenOrCreate', 'ReadWrite', 'None')
        break
    } catch [IO.IOException] {
        if (($_.Exception.HResult -band 0xFFFF) -ne 32 -or [DateTime]::UtcNow -ge $lockDeadline) {
            throw
        }
        Start-Sleep -Milliseconds 100
    }
}

try {
    if (Test-Path -LiteralPath $recordPath) {
        $recordText = Get-Content -LiteralPath $recordPath -Raw
        $record = $null
        if ($recordText) {
            try { $record = ConvertFrom-Json -InputObject $recordText } catch {}
        }
        if ($record.processId -is [int] -and $record.processId -gt 0 -and
            $record.startTicks -is [long] -and $record.imagePath -is [string]) {
            $running = Get-Process -Id $record.processId -ErrorAction SilentlyContinue
            if ($running) {
                try {
                    if ($running.StartTime.ToUniversalTime().Ticks -eq $record.startTicks -and
                        $running.MainModule.FileName -eq $record.imagePath -and
                        (Test-SameImage $record.imagePath $applicationPath) -and !$running.HasExited) {
                        return
                    }
                } catch {
                    if (!$running.HasExited) {
                        throw
                    }
                } finally {
                    $running.Dispose()
                }
            }
        }
    }

    $env:BESS_STUDIO_DATA_DIR = $profileDirectory
    $env:WEBVIEW2_USER_DATA_FOLDER = Join-Path $profileDirectory 'WebView2'
    $studio = Start-Process -FilePath $applicationPath -WorkingDirectory $PSScriptRoot -PassThru
    try {
        $identity = @{
            processId = $studio.Id
            startTicks = $studio.StartTime.ToUniversalTime().Ticks
            imagePath = $studio.MainModule.FileName
        } | ConvertTo-Json -Compress
        $pendingPath = "$recordPath.pending"
        [IO.File]::WriteAllText($pendingPath, $identity)
        if ([IO.File]::Exists($recordPath)) {
            [IO.File]::Replace($pendingPath, $recordPath, [NullString]::Value)
        } else {
            [IO.File]::Move($pendingPath, $recordPath)
        }
    } finally {
        $studio.Dispose()
    }
} finally {
    $launchLock.Dispose()
}
