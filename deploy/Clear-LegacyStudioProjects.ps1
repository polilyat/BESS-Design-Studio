#Requires -Version 7.0
[CmdletBinding()]
param([Parameter(Mandatory)][guid[]]$ProjectId)

$ErrorActionPreference = 'Stop'
$projectList = ($ProjectId | Select-Object -Unique | ForEach-Object { "('$_'::uuid)" }) -join ','
Push-Location (Join-Path $PSScriptRoot '..')
$solvers = @('--profile', 'solvers', '--profile', 'cell-research')
$running = @()
try {
    $running = @(docker compose @solvers ps --status running --services | Where-Object { $_ -in @('api','agent-worker','openfoam-worker','pybamm-worker') })
    if ($LASTEXITCODE) { throw 'Could not check the Studio services.' }
    if ($running) {
        docker compose @solvers stop @running
        if ($LASTEXITCODE) { throw 'Could not stop the Studio services.' }
    }
    & "$PSScriptRoot/Backup-StudioDatabase.ps1" -CheckRestore
    $artifacts = @"
SELECT 'simscape-artifacts|' || id FROM bess_studio.runs WHERE project_id IN (VALUES $projectList)
UNION ALL
SELECT 'simscape-module|' || id FROM bess_studio.module_workflows WHERE project_id IN (VALUES $projectList)
UNION ALL
SELECT 'simscape-module|' || p.id FROM bess_studio.pack_runs p JOIN bess_studio.module_workflows w ON w.id=p.workflow_id
WHERE w.project_id IN (VALUES $projectList)
UNION ALL
SELECT 'concept-analysis|' || a.id FROM bess_studio.concept_analysis a JOIN bess_studio.module_workflows w ON w.id=a.workflow_id
WHERE w.project_id IN (VALUES $projectList);
"@ | docker compose exec -T postgres psql -X -At -v ON_ERROR_STOP=1 -U postgres -d bess_studio
    if ($LASTEXITCODE) { throw 'Could not inventory the project artifacts.' }

    $backupPath = Join-Path $PSScriptRoot ('.state/backups/legacy-solver-files-' + [guid]::NewGuid().ToString('N'))
    $studioPath = [IO.Path]::GetFullPath((Join-Path $env:LOCALAPPDATA 'com.bessdesign.studio'))
    $remove = foreach ($line in $artifacts) {
        $folder, $item = $line -split '\|', 2
        if ($folder -notin @('simscape-module','simscape-artifacts','concept-analysis') -or $item -cnotmatch '^[a-f0-9-]{36}$') {
            throw 'Unexpected artifact path from the database.'
        }
        $path = [IO.Path]::GetFullPath((Join-Path $studioPath "$folder/$item"))
        if (!$path.StartsWith($studioPath + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
            throw 'Artifact path escaped the Studio data directory.'
        }
        if (Test-Path -LiteralPath $path -PathType Container) {
            foreach ($segment in @($studioPath, (Join-Path $studioPath $folder), $path)) {
                if ((Get-Item -LiteralPath $segment).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Artifact folder is a link.' }
            }
            $destination = Join-Path $backupPath $folder
            New-Item -ItemType Directory -Force -Path $destination | Out-Null
            Copy-Item -LiteralPath $path -Destination $destination -Recurse
            $path
        }
    }

    @"
BEGIN;
CREATE TEMP TABLE removed_projects (id uuid PRIMARY KEY) ON COMMIT DROP;
INSERT INTO removed_projects VALUES $projectList;
DO `$`$
BEGIN
  IF EXISTS (SELECT 1 FROM bess_studio.runs WHERE project_id IN (SELECT id FROM removed_projects) AND status IN ('queued','running','awaiting_model','awaiting_input'))
     OR EXISTS (SELECT 1 FROM bess_studio.module_workflows WHERE project_id IN (SELECT id FROM removed_projects) AND status IN ('queued','running')) THEN
    RAISE EXCEPTION 'A target project still has active work';
  END IF;
END `$`$;
DELETE FROM public.checkpoint_writes WHERE split_part(thread_id, ':', 1) IN (SELECT id::text FROM removed_projects);
DELETE FROM public.checkpoint_blobs WHERE split_part(thread_id, ':', 1) IN (SELECT id::text FROM removed_projects);
DELETE FROM public.checkpoints WHERE split_part(thread_id, ':', 1) IN (SELECT id::text FROM removed_projects);
DELETE FROM bess_studio.jobs WHERE run_id IN (SELECT id FROM bess_studio.runs WHERE project_id IN (SELECT id FROM removed_projects));
DELETE FROM bess_studio.events WHERE project_id IN (SELECT id FROM removed_projects);
DELETE FROM bess_studio.messages WHERE project_id IN (SELECT id FROM removed_projects);
DELETE FROM bess_studio.concept_refinements WHERE run_id IN (SELECT id FROM bess_studio.runs WHERE project_id IN (SELECT id FROM removed_projects));
DELETE FROM bess_studio.module_workflows WHERE project_id IN (SELECT id FROM removed_projects);
DELETE FROM bess_studio.concept_briefs WHERE project_id IN (SELECT id FROM removed_projects);
DELETE FROM bess_studio.component_versions WHERE project_id IN (SELECT id FROM removed_projects);
DO `$`$
DECLARE target record;
BEGIN
  IF to_regclass('bess_studio.design_briefs') IS NOT NULL THEN
    DELETE FROM bess_studio.design_briefs WHERE project_id IN (SELECT id FROM removed_projects);
  END IF;
  FOR target IN SELECT id FROM removed_projects LOOP
    EXECUTE format('DROP SCHEMA IF EXISTS %I CASCADE', 'project_' || replace(target.id::text, '-', ''));
  END LOOP;
END `$`$;
DELETE FROM bess_studio.runs WHERE project_id IN (SELECT id FROM removed_projects);
DELETE FROM bess_studio.members WHERE project_id IN (SELECT id FROM removed_projects);
DELETE FROM bess_studio.projects WHERE id IN (SELECT id FROM removed_projects);
SELECT count(*) AS remaining_projects FROM bess_studio.projects;
COMMIT;
"@ | docker compose exec -T postgres psql -X -v ON_ERROR_STOP=1 -U postgres -d bess_studio
    if ($LASTEXITCODE) { throw 'The PostgreSQL cleanup failed.' }
    foreach ($path in $remove) { Remove-Item -LiteralPath $path -Recurse }
    if ($remove) { Write-Output "Copied Windows artifacts to $backupPath" }
} finally {
    try {
        if ($running) {
            docker compose @solvers start @running
            if ($LASTEXITCODE) { throw 'Could not restart the Studio services.' }
        }
    } finally {
        Pop-Location
    }
}
