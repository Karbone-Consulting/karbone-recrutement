# Fabrique le ZIP unifié à envoyer aux collègues (Tri + Boond + assistant graphique).
# Inclut Node.js LTS et Python 3.12 portables sous vendor/ (cache local réutilisé).
#   powershell -File scripts\make-unified-package.ps1
param(
    [string]$Destination = ""
)

$ErrorActionPreference = "Stop"
$PackageRoot = Split-Path -Parent $PSScriptRoot
$Workspace = Split-Path -Parent $PackageRoot
$TriSrc = Join-Path $Workspace "PDF"
$BoondSrc = Join-Path $Workspace "boond-candidats"
$VendorCache = Join-Path $PackageRoot "vendor"

# Versions figées (surchargeables via variables d'environnement pour rebuild).
$NodeVersion = if ($env:KARBONE_NODE_VERSION) { $env:KARBONE_NODE_VERSION.TrimStart("v") } else { "24.21.0" }
$PythonNugetVersion = if ($env:KARBONE_PYTHON_VERSION) { $env:KARBONE_PYTHON_VERSION } else { "3.12.10" }

if (-not (Test-Path (Join-Path $TriSrc "scripts\setup-folders.mjs"))) {
    throw "Projet Tri introuvable : $TriSrc"
}
if (-not (Test-Path (Join-Path $BoondSrc "scripts\push-boond.mjs"))) {
    throw "Projet Boond introuvable : $BoondSrc"
}

$VersionFile = Join-Path $PackageRoot "VERSION"
$Version = if (Test-Path $VersionFile) {
    (Get-Content $VersionFile -Raw).Trim().Split("`n")[0].Trim()
} else { "1.0.0" }
$Date = Get-Date -Format "yyyy-MM-dd"
$name = "karbone-recrutement-$Version-$Date"
if (-not $Destination) {
    $Destination = Join-Path $PackageRoot "releases"
}
New-Item -ItemType Directory -Force -Path $Destination | Out-Null
$staging = Join-Path $env:TEMP $name
$zip = Join-Path $Destination "$name.zip"

$excludeDirs = @(
    ".venv", "__pycache__", ".git", ".pytest_cache", "releases", "_releases", "node_modules",
    "inbox-cvs", "reference-cvs", "reports", "move-batches", "cvs", "tmp",
    "agent-transcripts", "vendor"
)
$excludeFiles = @(
    "boond-credentials.json", "cr-credentials.json",
    "reference-index.json", "reference-index.share.json",
    "outlook-folders.json", "vivier-tracking.json",
    "interview-invited-manifest.json", "tracking.json",
    "boond-dictionary-cache.json", "mcp.json",
    "vassily-berard.json", "meriem-haddaoui.json", "test-one.json"
)

function Copy-FilteredTree {
    param([string]$Src, [string]$Dst)
    New-Item -ItemType Directory -Force -Path $Dst | Out-Null
    Get-ChildItem -LiteralPath $Src -Force | ForEach-Object {
        if ($_.PSIsContainer) {
            if ($excludeDirs -contains $_.Name) { return }
            Copy-FilteredTree -Src $_.FullName -Dst (Join-Path $Dst $_.Name)
        }
        else {
            if ($excludeFiles -contains $_.Name) { return }
            if ($_.Extension -in ".pdf", ".log", ".bak", ".pyc") { return }
            Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $Dst $_.Name) -Force
        }
    }
}

function Get-DownloadFile([string]$Url, [string]$OutFile) {
    if (Test-Path $OutFile) { return }
    New-Item -ItemType Directory -Force -Path (Split-Path $OutFile) | Out-Null
    Write-Host "  Telechargement : $Url" -ForegroundColor DarkCyan
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $tmp = "$OutFile.partial"
    try {
        Invoke-WebRequest -Uri $Url -OutFile $tmp -UseBasicParsing
        Move-Item -LiteralPath $tmp -Destination $OutFile -Force
    }
    catch {
        if (Test-Path $tmp) { Remove-Item $tmp -Force -ErrorAction SilentlyContinue }
        throw
    }
}

function Ensure-VendorRuntimes {
    param([string]$CacheRoot)

    $nodeDir = Join-Path $CacheRoot "node"
    $pyDir = Join-Path $CacheRoot "python"
    $nodeExe = Join-Path $nodeDir "node.exe"
    $pyExe = Join-Path $pyDir "python.exe"
    $downloads = Join-Path $CacheRoot "_downloads"
    New-Item -ItemType Directory -Force -Path $downloads | Out-Null

    if (-not (Test-Path $nodeExe)) {
        Write-Host "Preparation vendor Node.js v$NodeVersion ..." -ForegroundColor Cyan
        $zipName = "node-v$NodeVersion-win-x64.zip"
        $zipPath = Join-Path $downloads $zipName
        $url = "https://nodejs.org/dist/v$NodeVersion/$zipName"
        Get-DownloadFile -Url $url -OutFile $zipPath
        $extract = Join-Path $downloads "node-extract"
        if (Test-Path $extract) { Remove-Item $extract -Recurse -Force }
        Expand-Archive -LiteralPath $zipPath -DestinationPath $extract -Force
        $inner = Get-ChildItem $extract -Directory | Select-Object -First 1
        if (-not $inner) { throw "Archive Node invalide : $zipPath" }
        if (Test-Path $nodeDir) { Remove-Item $nodeDir -Recurse -Force }
        Move-Item -LiteralPath $inner.FullName -Destination $nodeDir
        Remove-Item $extract -Recurse -Force -ErrorAction SilentlyContinue
        if (-not (Test-Path $nodeExe)) { throw "node.exe introuvable apres extraction ($nodeDir)" }
    }
    else {
        Write-Host "Cache Node OK : $nodeExe" -ForegroundColor DarkGray
    }

    if (-not (Test-Path $pyExe)) {
        Write-Host "Preparation vendor Python $PythonNugetVersion (NuGet) ..." -ForegroundColor Cyan
        $nupkg = Join-Path $downloads "python.$PythonNugetVersion.nupkg"
        $url = "https://api.nuget.org/v3-flatcontainer/python/$PythonNugetVersion/python.$PythonNugetVersion.nupkg"
        Get-DownloadFile -Url $url -OutFile $nupkg
        $extract = Join-Path $downloads "python-extract"
        if (Test-Path $extract) { Remove-Item $extract -Recurse -Force }
        # .nupkg = zip
        $zipCopy = Join-Path $downloads "python.$PythonNugetVersion.zip"
        Copy-Item $nupkg $zipCopy -Force
        Expand-Archive -LiteralPath $zipCopy -DestinationPath $extract -Force
        $tools = Join-Path $extract "tools"
        if (-not (Test-Path (Join-Path $tools "python.exe"))) {
            throw "python.exe introuvable dans le nupkg (dossier tools/)"
        }
        if (Test-Path $pyDir) { Remove-Item $pyDir -Recurse -Force }
        New-Item -ItemType Directory -Force -Path $pyDir | Out-Null
        Copy-Item -Path (Join-Path $tools "*") -Destination $pyDir -Recurse -Force
        Remove-Item $extract -Recurse -Force -ErrorAction SilentlyContinue
        Remove-Item $zipCopy -Force -ErrorAction SilentlyContinue
        if (-not (Test-Path $pyExe)) { throw "python.exe introuvable apres extraction ($pyDir)" }
    }
    else {
        Write-Host "Cache Python OK : $pyExe" -ForegroundColor DarkGray
    }

    # Smoke tests
    $nv = & $nodeExe --version 2>$null
    $pv = & $pyExe --version 2>&1 | Out-String
    if (-not ($nv -match "^v\d+")) { throw "Node vendor invalide : $nv" }
    if (-not ($pv -match "Python 3\.(1[0-9]|[2-9]\d)")) { throw "Python vendor invalide : $pv" }
    $venvOk = & $pyExe -c "import venv; print('ok')" 2>$null
    if ($venvOk -notmatch "ok") { throw "Le Python vendor ne fournit pas le module venv (requis)." }

    $manifest = @{
        node_version   = $NodeVersion
        node_path      = "vendor/node/node.exe"
        python_version = $PythonNugetVersion
        python_path    = "vendor/python/python.exe"
        built_at       = (Get-Date).ToString("o")
    } | ConvertTo-Json
    [System.IO.File]::WriteAllText(
        (Join-Path $CacheRoot "versions.json"),
        $manifest + "`n",
        [System.Text.UTF8Encoding]::new($false)
    )

    Write-Host "Vendor pret : Node $nv | $($pv.Trim())" -ForegroundColor Green
}

Write-Host "Preparation du package unifie $name ..." -ForegroundColor Cyan
Ensure-VendorRuntimes -CacheRoot $VendorCache

if (Test-Path $staging) { Remove-Item $staging -Recurse -Force }
New-Item -ItemType Directory -Force -Path $staging | Out-Null

# Racine package (installer + docs)
Copy-Item (Join-Path $PackageRoot "Installer.cmd") $staging -Force
Copy-Item (Join-Path $PackageRoot "VERSION") $staging -Force -ErrorAction SilentlyContinue
Copy-Item (Join-Path $PackageRoot "README.md") $staging -Force -ErrorAction SilentlyContinue
Copy-FilteredTree -Src (Join-Path $PackageRoot "scripts") -Dst (Join-Path $staging "scripts")
Copy-FilteredTree -Src (Join-Path $PackageRoot "docs") -Dst (Join-Path $staging "docs")

# Runtimes portables (Node + Python)
$stagingVendor = Join-Path $staging "vendor"
New-Item -ItemType Directory -Force -Path $stagingVendor | Out-Null
Copy-Item (Join-Path $VendorCache "node") (Join-Path $stagingVendor "node") -Recurse -Force
Copy-Item (Join-Path $VendorCache "python") (Join-Path $stagingVendor "python") -Recurse -Force
Copy-Item (Join-Path $VendorCache "versions.json") (Join-Path $stagingVendor "versions.json") -Force -ErrorAction SilentlyContinue

$nodeCheck = Join-Path $stagingVendor "node\node.exe"
$pyCheck = Join-Path $stagingVendor "python\python.exe"
if (-not (Test-Path $nodeCheck)) { throw "Staging incomplet : $nodeCheck manquant" }
if (-not (Test-Path $pyCheck)) { throw "Staging incomplet : $pyCheck manquant" }

# Projets
Copy-FilteredTree -Src $TriSrc -Dst (Join-Path $staging "tri")
Copy-FilteredTree -Src $BoondSrc -Dst (Join-Path $staging "boond-candidats")

# Arborescences data vides
foreach ($dir in @(
    "tri\data\inbox-cvs",
    "tri\data\reference-cvs\vivier",
    "tri\data\reports",
    "boond-candidats\data\cvs",
    "boond-candidats\data\reports",
    "boond-candidats\data\tmp"
)) {
    $path = Join-Path $staging $dir
    New-Item -ItemType Directory -Force -Path $path | Out-Null
    New-Item -ItemType File -Force -Path (Join-Path $path ".gitkeep") | Out-Null
}

# Seed vivier anonymise
Write-Host "Generation du vivier anonymise..." -ForegroundColor Cyan
$venvPython = Join-Path $TriSrc ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) { throw "Venv Tri manquant ($venvPython). Lancez d'abord l'install Tri." }
$seedTarget = Join-Path $staging "tri\data\reference-index.seed.json"
Push-Location $TriSrc
& $venvPython -m src.agent export-index --output $seedTarget
if ($LASTEXITCODE -ne 0) { Pop-Location; throw "export-index a echoue" }
Pop-Location

# Credentials exemples Boond
$exBoond = Join-Path $BoondSrc "config\boond-credentials.example.json"
$exCr = Join-Path $BoondSrc "config\cr-credentials.example.json"
if (Test-Path $exBoond) {
    Copy-Item $exBoond (Join-Path $staging "boond-candidats\config\boond-credentials.example.json") -Force
}
if (Test-Path $exCr) {
    Copy-Item $exCr (Join-Path $staging "boond-candidats\config\cr-credentials.example.json") -Force
}

# Controles
$problems = @()
$pdfs = Get-ChildItem $staging -Recurse -File -Filter *.pdf -ErrorAction SilentlyContinue
if ($pdfs) { $problems += "$($pdfs.Count) PDF present(s)" }
$userPattern = [regex]::Escape($env:USERNAME)
$leaks = Get-ChildItem $staging -Recurse -File | Where-Object {
    $_.Extension -in ".md", ".json", ".yaml", ".yml", ".ps1", ".mjs", ".py", ".cmd", ".txt"
} | ForEach-Object {
    # Ignorer vendor (binaires / libs avec chemins longs)
    $rel = $_.FullName.Substring($staging.Length).TrimStart("\")
    if ($rel -like "vendor\*") { return }
    $content = Get-Content $_.FullName -Raw -ErrorAction SilentlyContinue
    if ($content -and $content -match $userPattern) { $rel }
} | Select-Object -First 15
if ($leaks) { $problems += "fuites nom utilisateur : $($leaks -join ', ')" }

if ($problems.Count) {
    Write-Host "Controle : avertissements :" -ForegroundColor Yellow
    $problems | ForEach-Object { Write-Host "  - $_" }
} else {
    Write-Host "Controle OK (pas de PDF, seed present, vendor inclus)." -ForegroundColor Green
}

if (Test-Path $zip) { Remove-Item $zip -Force }
Write-Host "Compression ZIP (peut prendre 1-2 min)..." -ForegroundColor Cyan
Compress-Archive -Path (Join-Path $staging "*") -DestinationPath $zip -CompressionLevel Optimal
Remove-Item $staging -Recurse -Force

$zipSizeMb = [math]::Round((Get-Item $zip).Length / 1MB, 1)
Write-Host ""
Write-Host "Package cree : $zip ($zipSizeMb Mo)" -ForegroundColor Green
Write-Host "Test sandbox : dezipper sur le Bureau puis lancer Installer.cmd"
Write-Host $zip
