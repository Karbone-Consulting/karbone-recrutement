# Installation complète, lancée par Installer.cmd.
# Pose les prérequis manquants, prépare l'environnement, puis enchaîne la
# connexion Outlook, le choix des dossiers et la tâche planifiée.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$MinNode = 20
$MinPython = [version]"3.10"

function Write-Step([string]$Message) {
    Write-Host ""
    Write-Host "=== $Message ===" -ForegroundColor Cyan
}

function Write-Ok([string]$Message) {
    Write-Host "  OK  $Message" -ForegroundColor Green
}

function Write-Warn([string]$Message) {
    Write-Host "  !   $Message" -ForegroundColor Yellow
}

function Fail([string]$Message) {
    Write-Host ""
    Write-Host "ECHEC : $Message" -ForegroundColor Red
    exit 1
}

# Après une installation winget, le PATH du processus courant est encore
# l'ancien : sans ce rechargement, node et python restent introuvables.
function Update-PathFromRegistry {
    $machine = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $user = [Environment]::GetEnvironmentVariable("Path", "User")
    $env:Path = (@($machine, $user) | Where-Object { $_ }) -join ";"
}

function Get-NodeExe {
    Update-PathFromRegistry
    foreach ($candidate in @(
        (Get-Command node.exe -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source),
        "$env:ProgramFiles\nodejs\node.exe",
        "$env:LOCALAPPDATA\Programs\nodejs\node.exe"
    )) {
        if ($candidate -and (Test-Path $candidate)) { return $candidate }
    }
    return $null
}

function Get-NodeMajor([string]$exe) {
    try {
        $v = & $exe --version 2>$null
        if ($v -match "v(\d+)\.") { return [int]$Matches[1] }
    }
    catch { }
    return 0
}

function Get-PythonExe {
    Update-PathFromRegistry
    foreach ($candidate in @(
        (Get-Command python.exe -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source),
        "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe"
    )) {
        if (-not $candidate -or -not (Test-Path $candidate)) { continue }
        # Les alias du Microsoft Store sont des stubs de 0 octet qui ouvrent le Store.
        if ((Get-Item $candidate).Length -eq 0) { continue }
        return $candidate
    }
    return $null
}

function Get-PythonVersion([string]$exe) {
    try {
        $v = & $exe --version 2>&1
        if ($v -match "(\d+)\.(\d+)") { return [version]"$($Matches[1]).$($Matches[2])" }
    }
    catch { }
    return [version]"0.0"
}

function Install-WithWinget([string]$Id, [string]$Label) {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        Fail @"
$Label est absent et winget n'est pas disponible sur ce poste.

Installez « Programme d'installation d'application » depuis le Microsoft Store,
puis relancez Installer.cmd. Ou installez $Label manuellement.
"@
    }
    Write-Host "  Installation de $Label via winget (une fenêtre peut demander une autorisation)..."
    winget install -e --id $Id --accept-package-agreements --accept-source-agreements --silent
    Update-PathFromRegistry
}

Write-Host ""
Write-Host "Installation du tri automatique des candidatures" -ForegroundColor White
Write-Host "Dossier : $Root"

# --- 0. Débloquer les fichiers issus du ZIP ---------------------------------
Write-Step "Déblocage des fichiers"
try {
    Get-ChildItem -Path $Root -Recurse -File -ErrorAction SilentlyContinue | Unblock-File -ErrorAction SilentlyContinue
    Write-Ok "Fichiers débloqués"
}
catch {
    Write-Warn "Déblocage partiel : $($_.Exception.Message)"
}

# --- 1. Node.js -------------------------------------------------------------
Write-Step "Node.js (version $MinNode ou plus)"
$node = Get-NodeExe
if ($node -and (Get-NodeMajor $node) -ge $MinNode) {
    Write-Ok "$node ($(& $node --version))"
}
else {
    if ($node) { Write-Warn "Version trop ancienne : $(& $node --version)" }
    Install-WithWinget "OpenJS.NodeJS.LTS" "Node.js"
    $node = Get-NodeExe
    if (-not $node -or (Get-NodeMajor $node) -lt $MinNode) {
        Fail "Node.js reste introuvable après installation. Fermez cette fenêtre, rouvrez une session et relancez Installer.cmd."
    }
    Write-Ok "$node ($(& $node --version))"
}

# --- 2. Python --------------------------------------------------------------
Write-Step "Python (version $MinPython ou plus)"
$python = Get-PythonExe
if ($python -and (Get-PythonVersion $python) -ge $MinPython) {
    Write-Ok "$python ($(& $python --version 2>&1))"
}
else {
    if ($python) { Write-Warn "Version trop ancienne : $(& $python --version 2>&1)" }
    Install-WithWinget "Python.Python.3.12" "Python"
    $python = Get-PythonExe
    if (-not $python -or (Get-PythonVersion $python) -lt $MinPython) {
        Fail "Python reste introuvable après installation. Fermez cette fenêtre, rouvrez une session et relancez Installer.cmd."
    }
    Write-Ok "$python ($(& $python --version 2>&1))"
}

# --- 3. Environnement Python ------------------------------------------------
Write-Step "Environnement Python du projet"
$venvPython = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    & $python -m venv (Join-Path $Root ".venv")
    if ($LASTEXITCODE -ne 0) { Fail "Création de l'environnement virtuel impossible." }
}
Write-Ok "Environnement virtuel prêt"

& $venvPython -m pip install --upgrade pip --quiet --disable-pip-version-check
& $venvPython -m pip install -r (Join-Path $Root "requirements.txt") --quiet --disable-pip-version-check
if ($LASTEXITCODE -ne 0) { Fail "Installation des dépendances Python impossible." }
Write-Ok "Dépendances Python installées"

# --- 4. Connecteur Outlook --------------------------------------------------
Write-Step "Connecteur Outlook"
$npm = Join-Path (Split-Path $node) "npm.cmd"
$probe = "import('./scripts/lib/owa-auth.mjs').then(m=>{m.resolveAuthModulePath();console.log('ok')}).catch(()=>process.exit(1))"
$found = & $node -e $probe 2>$null
if ($found -notmatch "ok") {
    Write-Host "  Installation de msoutlook-mcp..."
    & $npm install -g msoutlook-mcp
    if ($LASTEXITCODE -ne 0) { Fail "Installation de msoutlook-mcp impossible." }
}
Write-Ok "msoutlook-mcp disponible"

# --- 5. Vivier de départ ----------------------------------------------------
Write-Step "Vivier de référence"
$seed = Join-Path $Root "data\reference-index.seed.json"
$index = Join-Path $Root "data\reference-index.json"
if ((Test-Path $seed) -and -not (Test-Path $index)) {
    & $venvPython -m src.agent learn 2>&1 | Out-Null
}
if (Test-Path $index) {
    Write-Ok "Vivier prêt"
}
else {
    Write-Warn "Aucun vivier de référence : le tri utilisera les seules règles du YAML."
}

# --- 6. Connexion Outlook ---------------------------------------------------
Write-Step "Connexion à Outlook"
Write-Host "  Une fenêtre de navigateur peut s'ouvrir pour valider votre compte."
& $node (Join-Path $Root "scripts\outlook-login.mjs")
if ($LASTEXITCODE -ne 0) {
    Fail "Connexion Outlook impossible. Ouvrez Outlook dans Edge, puis relancez Installer.cmd."
}

# --- 7. Dossiers Outlook ----------------------------------------------------
Write-Step "Choix du dossier de candidatures"
& $node (Join-Path $Root "scripts\setup-folders.mjs")
if ($LASTEXITCODE -ne 0) { Fail "Configuration des dossiers Outlook interrompue." }

# --- 8. Tâches planifiées ---------------------------------------------------
Write-Step "Installation du tri automatique"
& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Root "scripts\install-scheduler.ps1")
if ($LASTEXITCODE -ne 0) { Fail "Installation des tâches planifiées impossible." }

# --- Récapitulatif ----------------------------------------------------------
Write-Host ""
Write-Host "================ Installation terminée ================" -ForegroundColor Green
& $node (Join-Path $Root "scripts\outlook-status.mjs")
Write-Host ""
Write-Host "Le tri tourne tout seul, du lundi au vendredi, de 8h à 19h."
Write-Host "Sur le même créneau, les fiches Boond (réunion Teams) sont créées."
Write-Host "Chaque soir à 19h30, les candidats auxquels vous avez répondu"
Write-Host "rejoignent votre vivier et affinent les critères."
Write-Host ""
Write-Host "Pour ajuster vos critères de tri :"
Write-Host "    config\recruitment-rules.yaml   (section manual)"
Write-Host ""
Write-Host "Journaux :"
Write-Host "    data\reports\tri-scheduled.log"
Write-Host "    ..\boond-candidats\data\reports\scheduled.log"
