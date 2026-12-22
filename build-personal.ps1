# Builds the personal edition: public app + Nikita4/Zahar/Dima seeded into
# the portable data/fonts folder. The personal fonts live in personal/fonts and
# are intentionally excluded from Git.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$version = "1.0.3"
$appSrc = Join-Path $root "dist-electron\Handwrite-plot-win32-x64"
$releaseRoot = Join-Path $root "release-personal"
$appDir = Join-Path $releaseRoot "Handwrite-plot-win32-x64"
$packFile = Join-Path $root "personal\pack.json"
$fontSrc = Join-Path $root "personal\fonts"

if (-not (Test-Path (Join-Path $appSrc "Handwrite-plot.exe"))) {
    throw "Public build not found. Run .\build.ps1 first."
}
if (-not (Test-Path $packFile)) {
    throw "personal/pack.json not found."
}

if (Test-Path $releaseRoot) { Remove-Item $releaseRoot -Recurse -Force }
New-Item -ItemType Directory -Force $releaseRoot | Out-Null
& robocopy $appSrc $appDir /E /NFL /NDL /NJH /NJS /R:2 /W:2 | Out-Null
if ($LASTEXITCODE -gt 7) { throw "robocopy failed: $LASTEXITCODE" }

$dataFonts = Join-Path $appDir "resources\Handwrite-server\data\fonts"
if (Test-Path $dataFonts) { Get-ChildItem $dataFonts -Force | Remove-Item -Recurse -Force }
New-Item -ItemType Directory -Force $dataFonts | Out-Null
[IO.File]::WriteAllText((Join-Path $appDir "resources\Handwrite-server\data\edition.json"), '{"edition":"personal"}', (New-Object System.Text.UTF8Encoding($false)))

$pack = Get-Content $packFile -Raw -Encoding UTF8 | ConvertFrom-Json
foreach ($item in $pack) {
    $src = Join-Path $fontSrc $item.file
    if (-not (Test-Path $src)) { throw "Missing personal font: $src" }
    Copy-Item $src (Join-Path $dataFonts ($item.id + ".svg")) -Force
    $variants = [IO.Path]::ChangeExtension($src, ".variants.json")
    if (Test-Path $variants) {
        Copy-Item $variants (Join-Path $dataFonts ($item.id + ".variants.json")) -Force
    }
    $meta = [ordered]@{ name = $item.name; desc = $item.desc; tag = $item.tag }
    $metaJson = $meta | ConvertTo-Json -Compress
    [IO.File]::WriteAllText((Join-Path $dataFonts ($item.id + ".json")), $metaJson, (New-Object System.Text.UTF8Encoding($false)))
}

$portable = Join-Path $root "Handwrite-plot-personal-$version-portable.zip"
Remove-Item $portable -Force -ErrorAction SilentlyContinue
Push-Location $releaseRoot
try {
    & tar.exe -a -c -f $portable "Handwrite-plot-win32-x64"
    if ($LASTEXITCODE -ne 0) { throw "tar failed" }
} finally {
    Pop-Location
}
Write-Host "Personal portable: $portable"

$baseIss = Get-Content (Join-Path $root "packaging\installer.iss") -Raw -Encoding UTF8
$iss = $baseIss
$iss = $iss.Replace('#define MyAppName "Handwrite-plot"', '#define MyAppName "Handwrite-plot Personal"')
$iss = $iss.Replace('DefaultDirName={localappdata}\Programs\Handwrite-plot', 'DefaultDirName={localappdata}\Programs\Handwrite-plot-personal')
$iss = $iss.Replace("Source: `"..\dist-electron\Handwrite-plot-win32-x64\*`"", "Source: `"..\release-personal\Handwrite-plot-win32-x64\*`"")
$iss = $iss.Replace('OutputBaseFilename=Handwrite-plot-{#MyAppVersion}-setup', 'OutputBaseFilename=Handwrite-plot-personal-{#MyAppVersion}-setup')
$iss = $iss -replace 'AppId=\{\{[0-9A-Fa-f-]+\}', 'AppId={{9F2B7C61-7D4E-4A2B-9C3D-5E6F708192A3}'
$issPath = Join-Path $root "packaging\installer-personal.iss"
$iss | Set-Content $issPath -Encoding utf8

$isccCmd = Get-Command ISCC.exe -ErrorAction SilentlyContinue
$isccCandidates = @(@(
    if ($isccCmd) { $isccCmd.Source },
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"),
    (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
    (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe")
) | Where-Object { $_ -and (Test-Path $_) })
if ($isccCandidates.Count -gt 0) {
    $iscc = $isccCandidates[0]
    & $iscc $issPath
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }
    Write-Host "Personal installer: $(Join-Path $root "installer\Handwrite-plot-personal-$version-setup.exe")"
} else {
    Write-Host "Inno Setup not found; personal installer skipped."
}
