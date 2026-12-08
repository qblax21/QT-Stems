# Put back a weekly backup made by weekly_backup.py. By default only what is missing is restored and nothing is
# replaced or deleted; add -Overwrite to replace existing files (the old copies are kept as *.before-restore-<time>).
#   .\restore-weekly.ps1                      list the backups in the backup folder
#   .\restore-weekly.ps1 qt-weekly-....zip -DryRun
#   .\restore-weekly.ps1 qt-weekly-....zip
param([string]$Zip, [switch]$Overwrite, [switch]$DryRun)
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$py = $env:QT_PYTHON
if (-not $py) {
    $conda = Join-Path $env:USERPROFILE 'miniconda3\envs\demucs311\python.exe'
    $venv = Join-Path $root 'venv\Scripts\python.exe'
    $py = if (Test-Path $conda) { $conda } elseif (Test-Path $venv) { $venv } else { 'python' }
}
$script = Join-Path $root 'weekly_backup.py'
if (-not $Zip) { & $py $script where; exit $LASTEXITCODE }
$extra = @()
if ($Overwrite) { $extra += '--overwrite' }
if ($DryRun) { $extra += '--dry-run' }
& $py $script restore $Zip @extra
exit $LASTEXITCODE
