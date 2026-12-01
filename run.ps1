$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$py = "C:\Users\user\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
if (-not (Test-Path $py)) {
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) { $py = $cmd.Source } else { throw "Python not found. Install Python 3.11+ or edit run.ps1." }
}
$env:PYTHONIOENCODING = "utf-8"
Set-Location $here
Write-Host "PERO: $py"
& $py server.py @args
