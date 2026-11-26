# Boucle quotidienne du vivier : collecter les candidats contactés, puis
# réapprendre les critères. Lancé une fois par jour par la tâche planifiée.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Reports = Join-Path $Root "data\reports"
$Log = Join-Path $Reports "vivier-scheduled.log"
$Python = Join-Path $Root ".venv\Scripts\python.exe"
$Node = $null
$packageRoot = Split-Path $Root -Parent
foreach ($candidate in @(
    (Get-Command node -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source),
    "$env:ProgramFiles\nodejs\node.exe",
    "$env:LOCALAPPDATA\Programs\nodejs\node.exe",
    (Join-Path $packageRoot "vendor\node\node.exe"),
    (Join-Path $Root "vendor\node\node.exe")
)) {
    if ($candidate -and (Test-Path $candidate)) {
        $Node = $candidate
        break
    }
}

New-Item -ItemType Directory -Force -Path $Reports | Out-Null
if ((Test-Path $Log) -and ((Get-Item $Log).Length -gt 2MB)) {
    Move-Item $Log "$Log.old" -Force
}

function Write-Log([string]$Message) {
    $line = "{0:yyyy-MM-dd HH:mm:ss} {1}" -f (Get-Date), $Message
    Add-Content -Path $Log -Value $line -Encoding utf8
    Write-Host $line
}

if (-not $Node) {
    Write-Log "ERREUR Node.js introuvable."
    exit 1
}
if (-not (Test-Path $Python)) {
    Write-Log "ERREUR Python venv introuvable : $Python"
    exit 1
}

$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
Write-Log "Début de la collecte du vivier"
try {
    $collect = & $Node (Join-Path $Root "scripts\collect-vivier.mjs") 2>&1 | Out-String
    Write-Log ($collect.Trim() -replace "\r?\n", " | ")
    if ($LASTEXITCODE -ne 0) {
        Write-Log "ERREUR collecte vivier. Reconnectez-vous : node scripts\outlook-login.mjs (code=$LASTEXITCODE)"
        exit 1
    }

    # Réapprentissage : compétences et expérience s'appliquent seules, les
    # écoles restent proposées tant que personne n'a lancé --accept-schools.
    $learn = & $Python -m src.agent learn 2>&1 | Out-String
    Write-Log ($learn.Trim() -replace "\r?\n", " | ")
    if ($LASTEXITCODE -ne 0) {
        Write-Log "ERREUR apprentissage. code=$LASTEXITCODE"
        exit 1
    }

    Write-Log "OK vivier à jour"
    exit 0
}
catch {
    Write-Log "ERREUR $($_.Exception.Message)"
    exit 1
}
