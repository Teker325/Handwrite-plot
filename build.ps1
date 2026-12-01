# Builds Handwrite-plot for Windows x64: Python sidecar, Electron app,
# portable ZIP and (when Inno Setup is installed) a setup EXE.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$py = "C:\Users\user\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
if (-not (Test-Path $py)) { $py = "python" }
$libs = Join-Path (Split-Path -Parent $root) ".pylibs"
if (Test-Path $libs) { $env:PYTHONPATH = $libs }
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
Compress-Archive -Path $appDir -DestinationPath $portable -CompressionLevel Optimal
Write-Host "Portable: $portable"

# 4. Installer ---------------------------------------------------------------
$iscc = "C:\Users\user\AppData\Local\Programs\Inno Setup 6\ISCC.exe"
if (Test-Path $iscc) {
    & $iscc (Join-Path $root "packaging\installer.iss")
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }
    Write-Host "Installer: $(Join-Path $root 'installer\Handwrite-plot-1.0.1-setup.exe')"
} else {
    Write-Host "Inno Setup not found; installer skipped. Install JRSoftware.InnoSetup."
}
