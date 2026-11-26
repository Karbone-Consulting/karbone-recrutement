# Fonctions partagées d'installation (Node / Python / venv / msoutlook-mcp).
# Dot-source depuis setup-wizard.ps1 :
#   . "$PSScriptRoot\setup-core.ps1"

$script:MinNodeMajor = 18
$script:MinPython = [version]"3.10"

function Update-PathFromRegistry {
    $machine = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $user = [Environment]::GetEnvironmentVariable("Path", "User")
    $env:Path = (@($machine, $user) | Where-Object { $_ }) -join ";"
}

function Get-VendorRoot([string]$InstallRoot) {
    if (-not $InstallRoot) { return $null }
    $v = Join-Path $InstallRoot "vendor"
    if (Test-Path $v) { return $v }
    return $null
}

function Get-SystemNodeCandidates {
    Update-PathFromRegistry
    @(
        (Get-Command node.exe -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source),
        "$env:ProgramFiles\nodejs\node.exe",
        "$env:LOCALAPPDATA\Programs\nodejs\node.exe"
    ) | Where-Object { $_ } | Select-Object -Unique
}

function Get-SystemPythonCandidates {
    Update-PathFromRegistry
    @(
        (Get-Command python.exe -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source),
        "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe"
    ) | Where-Object { $_ } | Select-Object -Unique
}

function Get-NodeExe {
    param([string]$VendorRoot = $null)
    foreach ($candidate in (Get-SystemNodeCandidates)) {
        if ($candidate -and (Test-Path $candidate)) { return $candidate }
    }
    if ($VendorRoot) {
        $v = Join-Path $VendorRoot "node\node.exe"
        if (Test-Path $v) { return $v }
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

function Get-NpmCmd([string]$nodeExe) {
    if (-not $nodeExe) { return $null }
    $npm = Join-Path (Split-Path $nodeExe) "npm.cmd"
    if (Test-Path $npm) { return $npm }
    $hit = Get-Command npm.cmd -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source
    return $hit
}

function Get-PythonExe {
    param([string]$VendorRoot = $null)
    foreach ($candidate in (Get-SystemPythonCandidates)) {
        if (-not $candidate -or -not (Test-Path $candidate)) { continue }
        if ((Get-Item $candidate).Length -eq 0) { continue }
        return $candidate
    }
    if ($VendorRoot) {
        $v = Join-Path $VendorRoot "python\python.exe"
        if ((Test-Path $v) -and ((Get-Item $v).Length -gt 0)) { return $v }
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

function Test-Prerequisites {
    param([string]$InstallRoot = "")

    $vendorRoot = Get-VendorRoot $InstallRoot
    $vendorPresent = [bool](
        $vendorRoot -and
        (Test-Path (Join-Path $vendorRoot "node\node.exe")) -and
        (Test-Path (Join-Path $vendorRoot "python\python.exe"))
    )

    $node = $null
    $nodeSource = $null
    foreach ($candidate in (Get-SystemNodeCandidates)) {
        if (-not $candidate -or -not (Test-Path $candidate)) { continue }
        if ((Get-NodeMajor $candidate) -ge $script:MinNodeMajor) {
            $node = $candidate
            $nodeSource = "system"
            break
        }
    }
    if (-not $node -and $vendorRoot) {
        $v = Join-Path $vendorRoot "node\node.exe"
        if ((Test-Path $v) -and ((Get-NodeMajor $v) -ge $script:MinNodeMajor)) {
            $node = $v
            $nodeSource = "vendor"
        }
    }
    $nodeOk = [bool]$node

    $python = $null
    $pythonSource = $null
    foreach ($candidate in (Get-SystemPythonCandidates)) {
        if (-not $candidate -or -not (Test-Path $candidate)) { continue }
        if ((Get-Item $candidate).Length -eq 0) { continue }
        if ((Get-PythonVersion $candidate) -ge $script:MinPython) {
            $python = $candidate
            $pythonSource = "system"
            break
        }
    }
    if (-not $python -and $vendorRoot) {
        $v = Join-Path $vendorRoot "python\python.exe"
        if ((Test-Path $v) -and ((Get-Item $v).Length -gt 0) -and ((Get-PythonVersion $v) -ge $script:MinPython)) {
            $python = $v
            $pythonSource = "vendor"
        }
    }
    $pyOk = [bool]$python

    $npm = Get-NpmCmd $node

    return [pscustomobject]@{
        NodeExe        = $node
        NodeVersion    = if ($node) { & $node --version 2>$null } else { $null }
        NodeOk         = $nodeOk
        NodeSource     = $nodeSource
        PythonExe      = $python
        PythonVersion  = if ($python) { & $python --version 2>&1 | Out-String } else { $null }
        PythonOk       = $pyOk
        PythonSource   = $pythonSource
        NpmCmd         = $npm
        NpmOk          = [bool]$npm
        VendorPresent  = $vendorPresent
        VendorRoot     = $vendorRoot
        AllOk          = [bool]($nodeOk -and $pyOk -and $npm)
    }
}

function Use-RuntimePath([pscustomobject]$Prereq) {
    if (-not $Prereq) { return }
    $dirs = @()
    if ($Prereq.NodeExe) { $dirs += (Split-Path $Prereq.NodeExe) }
    if ($Prereq.PythonExe) { $dirs += (Split-Path $Prereq.PythonExe) }
    foreach ($d in ($dirs | Select-Object -Unique)) {
        if ($d -and ($env:Path -notlike "*$d*")) {
            $env:Path = "$d;$env:Path"
        }
    }
}

function Resolve-PackageNode([string]$ProjectRoot) {
    # Projet = tri/ ou boond-candidats/ ; vendor vit à la racine du package unifié.
    $candidates = @(
        (Get-Command node.exe -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source),
        "$env:ProgramFiles\nodejs\node.exe",
        "$env:LOCALAPPDATA\Programs\nodejs\node.exe"
    )
    if ($ProjectRoot) {
        $parent = Split-Path $ProjectRoot -Parent
        $candidates += (Join-Path $parent "vendor\node\node.exe")
        $candidates += (Join-Path $ProjectRoot "vendor\node\node.exe")
    }
    foreach ($c in $candidates) {
        if ($c -and (Test-Path $c)) { return $c }
    }
    return $null
}

function Install-ProjectVenv {
    param(
        [Parameter(Mandatory = $true)][string]$ProjectRoot,
        [Parameter(Mandatory = $true)][string]$PythonExe
    )
    $venvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
    if (-not (Test-Path $venvPython)) {
        & $PythonExe -m venv (Join-Path $ProjectRoot ".venv")
        if ($LASTEXITCODE -ne 0) { throw "Création venv impossible dans $ProjectRoot" }
    }
    $req = Join-Path $ProjectRoot "requirements.txt"
    if (Test-Path $req) {
        & $venvPython -m pip install --upgrade pip --quiet --disable-pip-version-check
        & $venvPython -m pip install -r $req --quiet --disable-pip-version-check
        if ($LASTEXITCODE -ne 0) { throw "pip install échoué dans $ProjectRoot" }
    }
    return $venvPython
}

function Install-MsOutlookMcp {
    param(
        [Parameter(Mandatory = $true)][string]$NodeExe,
        [Parameter(Mandatory = $true)][string]$NpmCmd,
        [Parameter(Mandatory = $true)][string]$ProbeRoot
    )
    Push-Location $ProbeRoot
    try {
        $probe = "import('./scripts/lib/owa-auth.mjs').then(m=>{m.resolveAuthModulePath();console.log('ok')}).catch(()=>process.exit(1))"
        $found = & $NodeExe -e $probe 2>$null
        if ($found -match "ok") { return $true }
        & $NpmCmd install -g msoutlook-mcp
        if ($LASTEXITCODE -ne 0) { throw "npm install -g msoutlook-mcp a échoué" }
        return $true
    }
    finally {
        Pop-Location
    }
}

function Get-PackageRoots {
    param([string]$InstallRoot)
    $tri = Join-Path $InstallRoot "tri"
    $boond = Join-Path $InstallRoot "boond-candidats"
    if (-not (Test-Path $tri)) {
        # Dev : package à côté de PDF/ et boond-candidats/
        $parent = Split-Path $InstallRoot -Parent
        if (Test-Path (Join-Path $parent "PDF\scripts\setup-folders.mjs")) {
            $tri = Join-Path $parent "PDF"
        }
    }
    if (-not (Test-Path $boond)) {
        $parent = Split-Path $InstallRoot -Parent
        if (Test-Path (Join-Path $parent "boond-candidats\scripts\push-boond.mjs")) {
            $boond = Join-Path $parent "boond-candidats"
        }
    }
    return [pscustomobject]@{
        InstallRoot = $InstallRoot
        TriRoot     = $tri
        BoondRoot   = $boond
        TriOk       = (Test-Path (Join-Path $tri "scripts\setup-folders.mjs"))
        BoondOk     = (Test-Path (Join-Path $boond "scripts\push-boond.mjs"))
    }
}

function Unblock-InstallTree([string]$Root) {
    # Ne pas parcourir vendor/ (milliers de fichiers Node/Python) : ca fige l'UI WPF.
    $skipDirs = @("vendor", ".venv", "node_modules", "__pycache__", ".git")
    $extOk = @(".ps1", ".cmd", ".bat", ".mjs", ".js", ".exe", ".dll", ".cmd")
    Get-ChildItem -Path $Root -Recurse -File -ErrorAction SilentlyContinue |
        Where-Object {
            $rel = $_.FullName.Substring($Root.Length).TrimStart("\")
            foreach ($d in $skipDirs) {
                if ($rel -like "$d\*" -or $rel -like "*\$d\*") { return $false }
            }
            return $extOk -contains $_.Extension.ToLowerInvariant()
        } |
        Unblock-File -ErrorAction SilentlyContinue

    # Debloquer seulement les exe runtimes du package (pas tout le tree).
    foreach ($exe in @(
        (Join-Path $Root "vendor\node\node.exe"),
        (Join-Path $Root "vendor\node\npm.cmd"),
        (Join-Path $Root "vendor\python\python.exe"),
        (Join-Path $Root "vendor\python\pythonw.exe")
    )) {
        if (Test-Path $exe) { Unblock-File -LiteralPath $exe -ErrorAction SilentlyContinue }
    }
}
