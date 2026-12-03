param(
    [Parameter(Mandatory)][string]$Manifest,
    [Parameter(Mandatory)][string]$OutputDirectory,
    [string]$PackId,
    [string]$Step,
    [string]$Blender = "$env:ProgramFiles\Blender Foundation\Blender 5.2\blender.exe",
    [string]$FreeCadPython = "$env:ProgramFiles\FreeCAD 1.1\bin\python.exe"
)
$ErrorActionPreference = 'Stop'
$source = (Resolve-Path -LiteralPath $Manifest).Path
$output = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputDirectory)
$stepSource = if ($Step) { (Resolve-Path -LiteralPath $Step).Path } else { $null }
if (-not (Test-Path -LiteralPath $Blender -PathType Leaf)) { throw "Blender executable not found: $Blender" }
if ($stepSource -and -not (Test-Path -LiteralPath $FreeCadPython -PathType Leaf)) { throw "FreeCAD Python not found: $FreeCadPython" }
$arguments = @('--background', '--factory-startup', '--python-exit-code', '1', '--python',
    (Join-Path $PSScriptRoot 'render_powerstack.py'), '--', $source, $output)
if ($PackId) { $arguments += $PackId }
& $Blender @arguments
if ($LASTEXITCODE) { throw "Blender render failed (exit $LASTEXITCODE)." }
if ($stepSource) {
    & $FreeCadPython (Join-Path $PSScriptRoot 'import_powerstack.py') $stepSource $output
    if ($LASTEXITCODE) { throw "FreeCAD STEP import failed (exit $LASTEXITCODE)." }
}
