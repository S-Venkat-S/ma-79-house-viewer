param(
    [string]$Message = "Update 3D model",
    [switch]$NoPush
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

# 1. Locate blender.exe (Steam install + common fallbacks)
$BlenderExe = @(
    "E:\SteamLibrary\steamapps\common\Blender\blender.exe",
    (Get-Command blender -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -ErrorAction SilentlyContinue)
) | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1

if (-not $BlenderExe) {
    $BlenderExe = Get-ChildItem "C:\Program Files\Blender Foundation" -Filter "blender.exe" -Recurse -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending |
        Select-Object -First 1 -ExpandProperty FullName
}

if (-not $BlenderExe) {
    throw "Could not find blender.exe. Update the path in publish.ps1."
}

Write-Host "Exporting GLB + manifest headlessly using: $BlenderExe" -ForegroundColor Cyan
& $BlenderExe --background "$PSScriptRoot\MA_79_house.blend" --python "$PSScriptRoot\export_viewer.py"
if ($LASTEXITCODE -ne 0) {
    throw "Blender export failed with exit code $LASTEXITCODE"
}

if ($NoPush) {
    Write-Host "Export complete (skipped git push due to -NoPush)." -ForegroundColor Green
    exit 0
}

# 2. Commit and push viewer/ to GitHub Pages
git add viewer/
$pending = git status --porcelain viewer/
if (-not $pending) {
    Write-Host "No changes in viewer/ to push." -ForegroundColor Yellow
    exit 0
}

git commit -m $Message
git push origin main
Write-Host "Pushed! Live viewer: https://s-venkat-s.github.io/ma-79-house-viewer/" -ForegroundColor Green
