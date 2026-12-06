# Builds Handwrite-plot for Windows x64: Python sidecar, Electron app,
# portable ZIP and (when Inno Setup is installed) a setup EXE.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$pyCandidates = @(@(
    $env:HANDWRITE_PYTHON,
    (Join-Path $root ".venv\Scripts\python.exe"),
    (Join-Path (Split-Path -Parent $root) ".venv\Scripts\python.exe"),
    (Join-Path $env:USERPROFILE ".dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe")
) | Where-Object { $_ -and (Test-Path $_) })
$py = if ($pyCandidates.Count -gt 0) { $pyCandidates[0] } else { "python" }
$libs = Join-Path (Split-Path -Parent $root) ".pylibs"
if (Test-Path $libs) { $env:PYTHONPATH = $libs }
$env:PYTHONIOENCODING = "utf-8"
Remove-Item Env:ELECTRON_RUN_AS_NODE -ErrorAction SilentlyContinue

# 1. Python sidecar -----------------------------------------------------------
& $py -m PyInstaller --noconfirm --clean --distpath dist-server Handwrite-server.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

$serverDir = Join-Path $root "dist-server\Handwrite-server"
$serverData = Join-Path $serverDir "data"
if (Test-Path $serverData) { Get-ChildItem $serverData -Force | Remove-Item -Recurse -Force }
New-Item -ItemType Directory -Force $serverData | Out-Null
Set-Content -Path (Join-Path $serverData ".keep") -Value "" -Encoding ascii
Remove-Item (Join-Path $serverDir "boot.log") -Force -ErrorAction SilentlyContinue

# 2. Electron shell -----------------------------------------------------------
Push-Location (Join-Path $root "electron")
try {
    if (-not (Test-Path "node_modules\electron\dist\electron.exe")) {
        & npm.cmd install --no-audit --no-fund
        if ($LASTEXITCODE -ne 0) { throw "npm install failed" }
        # npm's allowScripts policy can skip Electron's postinstall.
        if (-not (Test-Path "node_modules\electron\dist\electron.exe")) {
            & node "node_modules\electron\install.js"
        }
    }
    if (Test-Path "..\dist-electron") { Remove-Item "..\dist-electron" -Recurse -Force }
    & ".\node_modules\.bin\electron-packager.cmd" . Handwrite-plot `
        --platform=win32 --arch=x64 --out=..\dist-electron --overwrite `
        --icon=..\assets\app.ico --extra-resource=..\dist-server\Handwrite-server --asar
    if ($LASTEXITCODE -ne 0) { throw "electron-packager failed" }
} finally {
    Pop-Location
}

$appDir = Join-Path $root "dist-electron\Handwrite-plot-win32-x64"

# 3. Portable ZIP ------------------------------------------------------------
$portable = Join-Path $root "Handwrite-plot-1.0.1-portable.zip"
if (Test-Path $portable) { Remove-Item $portable -Force }
$tarCmd = Get-Command tar.exe -ErrorAction SilentlyContinue
if ($tarCmd) {
    Push-Location (Join-Path $root "dist-electron")
    try {
        & tar.exe -a -c -f $portable "Handwrite-plot-win32-x64"
        if ($LASTEXITCODE -ne 0) { throw "tar failed" }
    } finally {
        Pop-Location
    }
} else {
    Compress-Archive -Path $appDir -DestinationPath $portable -CompressionLevel Optimal
}
Write-Host "Portable: $portable"

# 4. Installer ---------------------------------------------------------------
$isccCmd = Get-Command ISCC.exe -ErrorAction SilentlyContinue
$isccCandidates = @(@(
    if ($isccCmd) { $isccCmd.Source },
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"),
    (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
    (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe")
) | Where-Object { $_ -and (Test-Path $_) })
if ($isccCandidates.Count -gt 0) {
    $iscc = $isccCandidates[0]
    & $iscc (Join-Path $root "packaging\installer.iss")
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }
    Write-Host "Installer: $(Join-Path $root 'installer\Handwrite-plot-1.0.1-setup.exe')"
} else {
    Write-Host "Inno Setup not found; installer skipped. Install JRSoftware.InnoSetup."
}
