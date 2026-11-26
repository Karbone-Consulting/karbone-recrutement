# Wrapper Power Automate Desktop — push Boond pour un EventId agenda (Teams)
# et/ou un ConversationId candidat.
param(
    [Parameter(Mandatory = $false)]
    [string]$EventId,

    [Parameter(Mandatory = $false)]
    [string]$ConversationId
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (-not $EventId -and -not $ConversationId) {
    throw "Fournir -EventId et/ou -ConversationId."
}

$Node = $null
foreach ($candidate in @(
    (Get-Command node -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source),
    "$env:ProgramFiles\nodejs\node.exe",
    "$env:LOCALAPPDATA\Programs\nodejs\node.exe"
)) {
    if ($candidate -and (Test-Path $candidate)) { $Node = $candidate; break }
}
if (-not $Node) { throw "Node.js introuvable." }

$argsList = @((Join-Path $Root "scripts\push-boond.mjs"), "--skip-sync")
if ($EventId) { $argsList += "--event-id=$EventId" }
if ($ConversationId) { $argsList += "--conversation-id=$ConversationId" }

& $Node @argsList
exit $LASTEXITCODE
