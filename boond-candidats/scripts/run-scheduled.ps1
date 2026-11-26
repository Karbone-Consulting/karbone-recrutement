# Orchestrateur quotidien : sync candidats + push Boond
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Reports = Join-Path $Root "data\reports"
$Log = Join-Path $Reports "scheduled.log"
$Node = $null
$packageRoot = Split-Path $Root -Parent
foreach ($candidate in @(
    (Get-Command node -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source),
    "$env:ProgramFiles\nodejs\node.exe",
    "$env:LOCALAPPDATA\Programs\nodejs\node.exe",
    (Join-Path $packageRoot "vendor\node\node.exe"),
    (Join-Path $Root "vendor\node\node.exe")
)) {
    if ($candidate -and (Test-Path $candidate)) { $Node = $candidate; break }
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

Write-Log "Début push Boond (sync + push)"
try {
    # Continue : stderr Node (warnings) ne doit pas tuer le pipeline PowerShell.
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    $out = & $Node (Join-Path $Root "scripts\push-boond.mjs") 2>&1 | ForEach-Object { "$_" } | Out-String
    $code = $LASTEXITCODE
    $ErrorActionPreference = $prevEap
    Write-Log ($out.Trim() -replace "\r?\n", " | ")
    if ($code -ne 0) {
        Write-Log "ERREUR push-boond (code=$code). Reconnectez : node scripts\outlook-login.mjs"
        exit 1
    }
    Write-Log "OK Boond à jour"
    exit 0
}
catch {
    Write-Log "ERREUR $($_.Exception.Message)"
    exit 1
}
