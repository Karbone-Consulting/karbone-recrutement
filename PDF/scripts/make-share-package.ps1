# Fabrique le ZIP à envoyer aux collègues.
# Tout ce qui touche aux candidats reste ici : seul le vivier anonymisé part.
param(
    [string]$Destination = [Environment]::GetFolderPath("Desktop")
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$stamp = Get-Date -Format "yyyyMMdd"
$name = "tri-candidatures-$stamp"
$staging = Join-Path ([System.IO.Path]::GetTempPath()) $name
$zip = Join-Path $Destination "$name.zip"

# Dossiers jamais copiés : environnements, caches, données de candidats.
$excludedDirs = @(
    ".venv", "__pycache__", ".git", ".pytest_cache",
    "inbox-cvs", "reference-cvs", "reports", "move-batches", "node_modules"
)
# Fichiers propres à cette boîte mail ou à ces candidats.
$excludedFiles = @(
    "reference-index.json",
    "reference-index.share.json",
    "outlook-folders.json",
    "vivier-tracking.json",
    "interview-invited-manifest.json",
    "mcp.json"
)

Write-Host "Préparation du paquet..." -ForegroundColor Cyan

if (Test-Path $staging) { Remove-Item $staging -Recurse -Force }
New-Item -ItemType Directory -Path $staging | Out-Null

$copied = 0
Get-ChildItem -Path $Root -Recurse -File | ForEach-Object {
    $relative = $_.FullName.Substring($Root.Length).TrimStart("\")
    $parts = $relative -split "\\"

    if ($parts | Where-Object { $excludedDirs -contains $_ }) { return }
    if ($excludedFiles -contains $_.Name) { return }
    if ($_.Extension -in ".pdf", ".log", ".bak") { return }

    $target = Join-Path $staging $relative
    New-Item -ItemType Directory -Force -Path (Split-Path $target) | Out-Null
    Copy-Item $_.FullName $target
    $script:copied++
}
Write-Host "  $copied fichiers copiés"

# Arborescence de données vide mais présente, sinon les scripts échouent.
foreach ($dir in @("data\inbox-cvs", "data\reference-cvs\vivier", "data\reports")) {
    $path = Join-Path $staging $dir
    New-Item -ItemType Directory -Force -Path $path | Out-Null
    New-Item -ItemType File -Force -Path (Join-Path $path ".gitkeep") | Out-Null
}

# Vivier anonymisé : critères conservés, aucun nom de candidat.
Write-Host "Génération du vivier anonymisé..." -ForegroundColor Cyan
$venvPython = Join-Path $Root ".venv\Scripts\python.exe"
$seedTarget = Join-Path $staging "data\reference-index.seed.json"
& $venvPython -m src.agent export-index --output $seedTarget
if ($LASTEXITCODE -ne 0) { throw "Export de l'index impossible." }

# --- Contrôle final ---------------------------------------------------------
Write-Host "Contrôle du contenu..." -ForegroundColor Cyan
$problems = @()

$pdfs = Get-ChildItem $staging -Recurse -File -Include *.pdf
if ($pdfs) { $problems += "$($pdfs.Count) PDF de candidat(s) présent(s)" }

# Le nom d'utilisateur vient de l'environnement : le motif ne doit pas être
# écrit en dur, sinon ce script se signalerait lui-même.
$userPattern = [regex]::Escape($env:USERNAME)
$textExt = @(".md", ".json", ".yaml", ".yml", ".ps1", ".mjs", ".py", ".cmd", ".txt")
$leaks = Get-ChildItem $staging -Recurse -File | Where-Object { $_.Extension -in $textExt } | ForEach-Object {
    $content = Get-Content $_.FullName -Raw -ErrorAction SilentlyContinue
    if ($content -and $content -match $userPattern) {
        $_.FullName.Substring($staging.Length).TrimStart("\")
    }
}
if ($leaks) { $problems += "chemin personnel dans : $($leaks -join ', ')" }

$seedContent = Get-Content $seedTarget -Raw
if ($seedContent -match '"path":\s*"[^"]+"') {
    $problems += "chemins de CV présents dans le vivier anonymisé"
}

if ($problems) {
    Write-Host ""
    Write-Host "PAQUET REFUSÉ :" -ForegroundColor Red
    $problems | ForEach-Object { Write-Host "  - $_" -ForegroundColor Red }
    Remove-Item $staging -Recurse -Force
    exit 1
}
Write-Host "  Aucun PDF, aucun chemin personnel, vivier anonymisé" -ForegroundColor Green

if (Test-Path $zip) { Remove-Item $zip -Force }
Compress-Archive -Path (Join-Path $staging "*") -DestinationPath $zip
Remove-Item $staging -Recurse -Force

$sizeMb = [math]::Round((Get-Item $zip).Length / 1MB, 2)
Write-Host ""
Write-Host "Paquet prêt : $zip ($sizeMb Mo)" -ForegroundColor Green
Write-Host ""
Write-Host "À dire au collègue :"
Write-Host "  1. Décompresser le ZIP (clic droit, Extraire tout)"
Write-Host "  2. Double-cliquer Installer.cmd"
Write-Host "  3. Se laisser guider : connexion Outlook, puis choix du dossier"
