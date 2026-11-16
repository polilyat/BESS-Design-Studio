#Requires -Version 7.0
[CmdletBinding(SupportsShouldProcess, ConfirmImpact = 'High')]
param([switch]$LeaveStopped)

$ErrorActionPreference = 'Stop'
if (!$PSCmdlet.ShouldProcess('Studio PostgreSQL and this Windows profile', 'Back up and clear all design data')) { return }

$compose = @('compose', '--profile', 'solvers', '--profile', 'cell-research')
$backup = Join-Path $PSScriptRoot ('.state/backups/design-reset-' + [datetime]::UtcNow.ToString('yyyyMMdd-HHmmss') + '-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
$windowsBackup = Join-Path $backup 'windows'
$appData = [IO.Path]::GetFullPath((Join-Path $env:LOCALAPPDATA 'com.bessdesign.studio'))
$installed = Join-Path $env:LOCALAPPDATA 'Programs/BESS Design Studio'
$running = @()
$completed = $false

Push-Location (Join-Path $PSScriptRoot '..')
try {
    $running = @(& docker @compose ps --status running --services | Where-Object { $_ -in @('api','agent-worker','openfoam-worker','pybamm-worker') })
    if ($LASTEXITCODE) { throw 'Could not inspect Studio services.' }
    if ($running) {
        & docker @compose stop @running
        if ($LASTEXITCODE) { throw 'Could not stop Studio services.' }
    }

    Get-Process -Name 'bess-design-studio' -ErrorAction SilentlyContinue | Where-Object {
        $_.Path -eq (Join-Path $installed 'bess-design-studio.exe')
    } | ForEach-Object {
        [void]$_.CloseMainWindow()
        if (!$_.WaitForExit(12000)) { throw 'Studio did not close.' }
    }
    Get-Process -Name 'bess-core' -ErrorAction SilentlyContinue | Where-Object {
        $_.Path -eq (Join-Path $installed 'bess-core.exe')
    } | ForEach-Object {
        if (!$_.WaitForExit(12000)) { throw 'An installed Studio sidecar is still running.' }
    }

    & "$PSScriptRoot/Backup-StudioDatabase.ps1" -Destination $backup -CheckRestore
    New-Item -ItemType Directory -Path $windowsBackup | Out-Null
    $paths = foreach ($name in @('studio.sqlite3','studio.sqlite3-wal','studio.sqlite3-shm',
                                'concept-analysis','powerstack-renders','simscape-module','simscape-artifacts')) {
        $local = [IO.Path]::GetFullPath((Join-Path $appData $name))
        if (!$local.StartsWith($appData + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
            throw 'A reset path escaped the Studio data directory.'
        }
        if (!(Test-Path -LiteralPath $local)) { continue }
        foreach ($entry in @((Get-Item -LiteralPath $appData), (Get-Item -LiteralPath $local)) + @(Get-ChildItem -LiteralPath $local -Recurse -Force)) {
            if ($entry.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'A reset path contains a reparse point.' }
        }
        $copy = Join-Path $windowsBackup $name
        Copy-Item -LiteralPath $local -Destination $copy -Recurse -Force
        $files = if (Test-Path -LiteralPath $local -PathType Container) { Get-ChildItem -LiteralPath $local -Recurse -Force -File }
                 else { Get-Item -LiteralPath $local }
        foreach ($file in $files) {
            $relativePath = [IO.Path]::GetRelativePath($appData, $file.FullName)
            if ((Get-FileHash -LiteralPath $file.FullName).Hash -ne (Get-FileHash -LiteralPath (Join-Path $windowsBackup $relativePath)).Hash) {
                throw "Windows backup hash did not match $relativePath."
            }
        }
        $local
    }

    @'
BEGIN;
CREATE TEMP TABLE auth_counts ON COMMIT DROP AS
SELECT (SELECT count(*) FROM bess_studio.users) AS users,
       (SELECT count(*) FROM bess_studio.sessions) AS sessions,
       (SELECT count(*) FROM bess_studio.codes) AS codes;
TRUNCATE bess_studio.chat_attachments, bess_studio.component_versions, bess_studio.concept_analysis,
  bess_studio.concept_briefs, bess_studio.concept_questions, bess_studio.concept_refinements,
  bess_studio.concept_step_assets, bess_studio.design_briefs, bess_studio.events, bess_studio.jobs,
  bess_studio.members, bess_studio.messages, bess_studio.module_cooling_results, bess_studio.module_workflows,
  bess_studio.pack_runs, bess_studio.projects, bess_studio.runs,
  public.checkpoint_blobs, public.checkpoint_writes, public.checkpoints;
DO $$
DECLARE row record;
DECLARE n bigint;
BEGIN
  FOR row IN SELECT nspname FROM pg_namespace WHERE nspname ~ '^project_[0-9a-f]{32}$' LOOP
    EXECUTE format('DROP SCHEMA %I CASCADE', row.nspname);
  END LOOP;
  FOR row IN SELECT schemaname, tablename FROM pg_tables
             WHERE (schemaname='bess_studio' AND tablename NOT IN ('users','sessions','codes'))
               OR (schemaname='public' AND tablename LIKE 'checkpoint%' AND tablename<>'checkpoint_migrations') LOOP
    EXECUTE format('SELECT count(*) FROM %I.%I', row.schemaname, row.tablename) INTO n;
    IF n<>0 THEN RAISE EXCEPTION 'Design data remains in %.%', row.schemaname, row.tablename; END IF;
  END LOOP;
  IF NOT EXISTS (SELECT 1 FROM auth_counts WHERE users=(SELECT count(*) FROM bess_studio.users)
      AND sessions=(SELECT count(*) FROM bess_studio.sessions) AND codes=(SELECT count(*) FROM bess_studio.codes)) THEN
    RAISE EXCEPTION 'Studio authentication data changed during reset';
  END IF;
END $$;
COMMIT;
'@ | & docker @compose exec -T postgres psql -X -v ON_ERROR_STOP=1 -v VERBOSITY=terse -U postgres -d bess_studio
    if ($LASTEXITCODE) { throw 'The PostgreSQL reset failed.' }

    foreach ($path in $paths) { Remove-Item -LiteralPath $path -Recurse -Force }
    if ($paths | Where-Object { Test-Path -LiteralPath $_ }) { throw 'Some Studio design paths still exist.' }
    $completed = $true
    Write-Output "Verified PostgreSQL reset and Windows artifact cleanup. Backups are in $backup"
} finally {
    try {
        if ($running -and (!$LeaveStopped -or !$completed)) {
            & docker @compose start @running
            if ($LASTEXITCODE) { throw 'Could not restart Studio services.' }
        }
    } finally { Pop-Location }
}
