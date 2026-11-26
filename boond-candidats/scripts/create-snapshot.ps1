# Crée une archive zip figée du projet (code + config, sans secrets ni venv).
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Version = (Get-Content (Join-Path $Root "VERSION") -Raw).Trim().Split("`n")[0].Trim()
$Date = Get-Date -Format "yyyy-MM-dd"
$ReleaseDir = Join-Path $Root "releases"
$ZipName = "boond-candidats-$Version-$Date.zip"
$ZipPath = Join-Path $ReleaseDir $ZipName
$Staging = Join-Path $env:TEMP "boond-candidats-snapshot-$Date"

if (Test-Path $Staging) { Remove-Item $Staging -Recurse -Force }
New-Item -ItemType Directory -Force -Path $Staging | Out-Null
New-Item -ItemType Directory -Force -Path $ReleaseDir | Out-Null

$ExcludeDirs = @(".venv", "releases", "__pycache__", "node_modules", "cvs", "reports", "tmp")
$ExcludeFiles = @(
    "boond-credentials.json",
    "cr-credentials.json",
    "tracking.json",
    "outlook-folders.json",
    "boond-dictionary-cache.json",
    "vassily-berard.json",
    "meriem-haddaoui.json",
    "test-one.json"
)

function Copy-ProjectTree {
    param([string]$Src, [string]$Dst)
    Get-ChildItem -LiteralPath $Src -Force | ForEach-Object {
        if ($_.PSIsContainer) {
            if ($ExcludeDirs -contains $_.Name) { return }
            $target = Join-Path $Dst $_.Name
            New-Item -ItemType Directory -Force -Path $target | Out-Null
            Copy-ProjectTree -Src $_.FullName -Dst $target
        } else {
            if ($ExcludeFiles -contains $_.Name) { return }
            if ($_.Extension -in ".pdf", ".log", ".pyc") { return }
            Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $Dst $_.Name) -Force
        }
    }
}

Copy-ProjectTree -Src $Root -Dst $Staging

foreach ($dir in @("data\cvs", "data\reports", "data\tmp")) {
    $path = Join-Path $Staging $dir
    New-Item -ItemType Directory -Force -Path $path | Out-Null
    New-Item -ItemType File -Force -Path (Join-Path $path ".gitkeep") | Out-Null
}

if (Test-Path $ZipPath) { Remove-Item $ZipPath -Force }
Compress-Archive -Path (Join-Path $Staging "*") -DestinationPath $ZipPath -CompressionLevel Optimal
Remove-Item $Staging -Recurse -Force

Write-Host "Snapshot créé : $ZipPath"
Write-Host "Pour le package collègues unifié (Tri+Boond) : ..\karbone-recrutement\scripts\make-unified-package.ps1"
