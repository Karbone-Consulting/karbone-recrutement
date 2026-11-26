# Installation boond-candidats (venv Python + dépendances).
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Update-PathFromRegistry {
    $machine = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $user = [Environment]::GetEnvironmentVariable("Path", "User")
    $env:Path = (@($machine, $user) | Where-Object { $_ }) -join ";"
}

function Get-NodeExe {
    Update-PathFromRegistry
    foreach ($c in @(
        (Get-Command node.exe -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source),
        "$env:ProgramFiles\nodejs\node.exe"
    )) {
        if ($c -and (Test-Path $c)) { return $c }
    }
    return $null
}

function Get-PythonExe {
    Update-PathFromRegistry
    foreach ($c in @(
        (Get-Command python.exe -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source),
        "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
    )) {
        if ($c -and (Test-Path $c) -and (Get-Item $c).Length -gt 0) { return $c }
    }
    return $null
}

Write-Host "=== Installation boond-candidats ===" -ForegroundColor Cyan
Write-Host "Dossier : $Root"

$Node = Get-NodeExe
if (-not $Node) {
    Write-Host "Node.js requis. Installez-le puis relancez Installer.cmd" -ForegroundColor Red
    exit 1
}
Write-Host "  OK  Node : $Node"

$Python = Get-PythonExe
if (-not $Python) {
    Write-Host "Python 3.10+ requis." -ForegroundColor Red
    exit 1
}
Write-Host "  OK  Python : $Python"

$venv = Join-Path $Root ".venv"
if (-not (Test-Path $venv)) {
    Write-Host "Création du venv..."
    & $Python -m venv $venv
}
$pip = Join-Path $venv "Scripts\pip.exe"
& $pip install -r (Join-Path $Root "requirements.txt") -q
Write-Host "  OK  Dépendances Python"

if (-not (Test-Path (Join-Path $Root "data\boond-credentials.json"))) {
    Copy-Item (Join-Path $Root "config\boond-credentials.example.json") `
        (Join-Path $Root "data\boond-credentials.json")
    Write-Host "  !   Copiez vos tokens Boond dans data\boond-credentials.json" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "Étapes suivantes :" -ForegroundColor White
Write-Host "  1. npm install -g msoutlook-mcp"
Write-Host "  2. node scripts\outlook-login.mjs"
Write-Host "  3. node scripts\setup-folders.mjs"
Write-Host "  4. Renseignez data\boond-credentials.json"
Write-Host "  5. python -m src.cli test-connection"
Write-Host "  6. node scripts\push-boond.mjs --dry-run"
Write-Host ""
Write-Host "Planification : même créneau que le tri CV (lun–ven 8h–19h)."
Write-Host "  Recommandé : powershell -File ..\PDF\scripts\install-scheduler.ps1"
Write-Host "  (installe Tri + Boond + Vivier)"
$installScheduler = Read-Host "Installer uniquement Karbone-Boond-Push (horaire) ? [o/N]"
if ($installScheduler -match '^[oOyY]') {
    & (Join-Path $Root "scripts\install-scheduler.ps1")
}
Write-Host "Terminé." -ForegroundColor Green
