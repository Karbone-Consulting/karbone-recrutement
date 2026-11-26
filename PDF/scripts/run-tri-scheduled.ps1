# Orchestrateur du tri horaire : lister → scorer → déplacer.
# Ne met à jour le watermark que si toutes les étapes réussissent.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Reports = Join-Path $Root "data\reports"
$Log = Join-Path $Reports "tri-scheduled.log"
$Watermark = Join-Path $Reports "tri-watermark.json"
$JobPath = Join-Path $Root "data\inbox-cvs\tri-new-job.json"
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

function Save-Watermark($listed, $withPdf, $moved, $counts) {
    $ts = [DateTime]::UtcNow.ToString("yyyy-MM-ddTHH:mm:ssZ")
    $contact = [int]$counts.contact
    $revoir = [int]$counts.revoir
    $rejeter = [int]$counts.rejeter
    $json = @"
{
  "last_success": "$ts",
  "updated_at": "$ts",
  "listed": $listed,
  "with_pdf": $withPdf,
  "moved": $moved,
  "counts": {
    "contact": $contact,
    "revoir": $revoir,
    "rejeter": $rejeter
  }
}
"@
    [System.IO.File]::WriteAllText($Watermark, $json.Trim() + "`n", [System.Text.UTF8Encoding]::new($false))
}

if (-not $Node) {
    Write-Log "ERREUR Node.js introuvable."
    exit 1
}
if (-not (Test-Path $Python)) {
    Write-Log "ERREUR Python venv introuvable : $Python"
    exit 1
}
$FoldersPath = Join-Path $Root "data\outlook-folders.json"
if (-not (Test-Path $FoldersPath)) {
    Write-Log "ERREUR dossiers Outlook non configures. Lancez : node scripts\setup-folders.mjs"
    exit 1
}

Write-Log "Début du tri incrémental"
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
try {
    & $Node (Join-Path $Root "scripts\list-new-cvs.mjs")
    if ($LASTEXITCODE -ne 0) {
        Write-Log "ERREUR listing Outlook. Reconnectez-vous : node scripts\outlook-login.mjs (code=$LASTEXITCODE)"
        exit 1
    }
    if (-not (Test-Path $JobPath)) {
        Write-Log "ERREUR job incrémental absent."
        exit 1
    }
    $job = Get-Content $JobPath -Raw -Encoding utf8 | ConvertFrom-Json
    $listed = [int]($job.listed)
    $withPdf = [int]($job.with_pdf)
    Write-Log "Listés=$listed  avec PDF=$withPdf  depuis=$($job.since)"

    if ($withPdf -le 0) {
        Save-Watermark $listed 0 0 @{ contact = 0; revoir = 0; rejeter = 0 }
        Write-Log "Aucun nouveau CV. Watermark mis à jour."
        exit 0
    }

    & $Python -m src.tri_batch --incremental
    if ($LASTEXITCODE -ne 0) {
        Write-Log "ERREUR scoring. code=$LASTEXITCODE"
        exit 1
    }

    & $Node (Join-Path $Root "scripts\move-incremental.mjs")
    if ($LASTEXITCODE -ne 0) {
        Write-Log "ERREUR déplacement Outlook. code=$LASTEXITCODE"
        exit 1
    }

    $moved = $withPdf
    $resultPath = Join-Path $Reports "tri-incremental-move-result.json"
    $counts = @{ contact = 0; revoir = 0; rejeter = 0 }
    $movesPath = Join-Path $Reports "tri-incremental-moves.json"
    if (Test-Path $movesPath) {
        $moves = Get-Content $movesPath -Raw -Encoding utf8 | ConvertFrom-Json
        if ($moves.counts) {
            $counts = @{
                contact = [int]$moves.counts.contact
                revoir  = [int]$moves.counts.revoir
                rejeter = [int]$moves.counts.rejeter
            }
        }
    }
    if (Test-Path $resultPath) {
        $moveResult = Get-Content $resultPath -Raw -Encoding utf8 | ConvertFrom-Json
        $moved = [int]$moveResult.moved
    }
    Save-Watermark $listed $withPdf $moved $counts
    Write-Log ("OK déplacés={0}  A contacter={1}  A definir={2}  Exclus={3}" -f `
        $moved, $counts.contact, $counts.revoir, $counts.rejeter)
    exit 0
}
catch {
    Write-Log "ERREUR $($_.Exception.Message)"
    exit 1
}
