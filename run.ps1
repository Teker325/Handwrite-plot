$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$candidates = @(@(
    $env:HANDWRITE_PYTHON,
    (Join-Path $here ".venv\Scripts\python.exe"),
    (Join-Path (Split-Path -Parent $here) ".venv\Scripts\python.exe"),
    (Join-Path $env:USERPROFILE ".dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe")
) | Where-Object { $_ -and (Test-Path $_) })
if ($candidates.Count -gt 0) {
    $py = $candidates[0]
} else {
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) { $py = $cmd.Source } else { throw "Python not found. Install Python 3.11+ or set HANDWRITE_PYTHON." }
}
$libs = Join-Path (Split-Path -Parent $here) ".pylibs"
if (Test-Path $libs) { $env:PYTHONPATH = $libs }
$env:PYTHONIOENCODING = "utf-8"
Set-Location $here
Write-Host "Handwrite-plot: $py"
& $py server.py @args
