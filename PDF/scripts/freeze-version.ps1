# Fige l'état actuel du projet dans une archive datée (sans Git).
# Conserve le code, la config, le vivier indexé et la config Outlook.
# Les PDF de candidats et le venv ne sont pas copiés (trop volumineux, réinstallables).
param(
    [string]$Label = "",
    [string]$Destination = ""
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$version = (Get-Content (Join-Path $Root "VERSION") -Raw -ErrorAction SilentlyContinue).Trim()
if (-not $version) { $version = "snapshot" }

$stamp = Get-Date -Format "yyyyMMdd-HHmm"
$tag = if ($Label) { "$version-$Label" } else { $version }
$name = "tri-candidatures-$tag-$stamp"

$releasesDir = Join-Path $Root "_releases"
if (-not $Destination) {
    $Destination = $releasesDir
}
New-Item -ItemType Directory -Force -Path $Destination | Out-Null

$staging = Join-Path ([System.IO.Path]::GetTempPath()) $name
$zip = Join-Path $Destination "$name.zip"

# Environnements et caches uniquement.
$excludedDirs = @(
    ".venv", "__pycache__", ".git", ".pytest_cache", "node_modules", "_releases"
)
# Gros fichiers régénérables ou trop sensibles à dupliquer en masse.
$excludedFiles = @(
    "mcp.json"
)
$excludedExtensions = @(".log", ".bak", ".old")

Write-Host "Gel de la version $version..." -ForegroundColor Cyan
Write-Host "  Etiquette : $tag"

if (Test-Path $staging) { Remove-Item $staging -Recurse -Force }
New-Item -ItemType Directory -Path $staging | Out-Null

$copied = 0
Get-ChildItem -Path $Root -Recurse -File | ForEach-Object {
    $relative = $_.FullName.Substring($Root.Length).TrimStart("\")
    $parts = $relative -split "\\"

    if ($parts | Where-Object { $excludedDirs -contains $_ }) { return }
    if ($excludedFiles -contains $_.Name) { return }
    if ($_.Extension -eq ".pdf") { return }
    if ($_.Extension -in $excludedExtensions) { return }
    # Rapports JSON du tri 2026 : plusieurs Mo, rejouables.
    if ($parts -contains "reports" -and $_.Extension -eq ".json" -and $_.Name -match "tri-recrutement|tri-2026-orphan") { return }

    $target = Join-Path $staging $relative
    New-Item -ItemType Directory -Force -Path (Split-Path $target) | Out-Null
    Copy-Item $_.FullName $target
    $script:copied++
}

# Manifeste de cette version figée.
$manifest = @"
Version figée : $tag
Date          : $(Get-Date -Format "yyyy-MM-dd HH:mm:ss")
Machine       : $env:COMPUTERNAME
Utilisateur   : $env:USERNAME

Contenu :
  - Code source (scripts/, src/, config/, Installer.cmd)
  - Vivier indexé (data/reference-index.json)
  - Règles de tri (config/recruitment-rules.yaml)
  - Dossiers Outlook (data/outlook-folders.json)
  - Suivi vivier (data/vivier-tracking.json)

Non inclus (réinstallables ou régénérables) :
  - .venv, PDF des candidats, gros JSON de rapports 2026, journaux .log

Restaurer :
  1. Décompresser le ZIP dans un dossier
  2. Double-cliquer Installer.cmd (ou relancer setup.ps1)
"@
$manifest | Out-File (Join-Path $staging "FREEZE-MANIFEST.txt") -Encoding utf8

Write-Host "  $copied fichiers copiés"

if (Test-Path $zip) { Remove-Item $zip -Force }
Compress-Archive -Path (Join-Path $staging "*") -DestinationPath $zip
Remove-Item $staging -Recurse -Force

$sizeMb = [math]::Round((Get-Item $zip).Length / 1MB, 2)
Write-Host ""
Write-Host "Version figée :" -ForegroundColor Green
Write-Host "  $zip"
Write-Host "  ($sizeMb Mo, $copied fichiers)"
Write-Host ""
Write-Host "Pour refaire un gel plus tard :"
Write-Host "  powershell -ExecutionPolicy Bypass -File scripts\freeze-version.ps1"
