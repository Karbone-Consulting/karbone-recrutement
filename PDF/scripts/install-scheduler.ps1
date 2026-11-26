# Installe (ou desinstalle) les taches Windows du recrutement :
#   - Karbone-Tri-Recrutement : tri horaire, lun-ven 8h-19h + au demarrage de session ;
#   - Karbone-Boond-Push      : fiches Boond + 1er entretien (meme creneau + logon) ;
#   - Karbone-Vivier          : collecte du vivier + apprentissage, 19h30.
# Compte utilisateur actuel (jeton Outlook propre a la session).
# -Modules limite l'installation aux briques choisies dans l'installeur ;
# une tache non demandee est desinstallee pour rester aligne sur la selection.
param(
    [switch]$Uninstall,
    [switch]$WakeComputer,
    [ValidateSet("Tri", "Vivier", "Boond")]
    [string[]]$Modules = @("Tri", "Vivier", "Boond")
)

$ErrorActionPreference = "Stop"
$TriTask = "Karbone-Tri-Recrutement"
$BoondTask = "Karbone-Boond-Push"
$VivierTask = "Karbone-Vivier"
$Root = Split-Path -Parent $PSScriptRoot
$TriRunner = Join-Path $Root "scripts\run-tri-scheduled.ps1"
$VivierRunner = Join-Path $Root "scripts\run-vivier-scheduled.ps1"
$BoondRoot = Join-Path (Split-Path -Parent $Root) "boond-candidats"
$BoondRunner = Join-Path $BoondRoot "scripts\run-scheduled.ps1"

function Remove-Task([string]$Name) {
    $existing = Get-ScheduledTask -TaskName $Name -ErrorAction SilentlyContinue
    if ($existing) {
        Unregister-ScheduledTask -TaskName $Name -Confirm:$false
        Write-Host "Tache supprimee : $Name"
        return $true
    }
    return $false
}

if ($Uninstall) {
    $a = Remove-Task $TriTask
    $b = Remove-Task $BoondTask
    $c = Remove-Task $VivierTask
    if (-not $a -and -not $b -and -not $c) {
        Write-Host "Aucune tache a supprimer."
    }
    exit 0
}

$wantTri = $Modules -contains "Tri"
$wantVivier = $Modules -contains "Vivier"
$wantBoond = $Modules -contains "Boond"

$required = @()
if ($wantTri) { $required += $TriRunner }
if ($wantVivier) { $required += $VivierRunner }
foreach ($runner in $required) {
    if (-not (Test-Path $runner)) {
        throw "Script introuvable : $runner"
    }
}

$boondAvailable = $wantBoond -and (Test-Path $BoondRunner)
if ($wantBoond -and -not $boondAvailable) {
    Write-Host "Avertissement : projet Boond introuvable ($BoondRoot) - tache $BoondTask non installee."
}

$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -MultipleInstances IgnoreNew
if ($WakeComputer) {
    $settings.WakeToRun = $true
}

$days = "Monday", "Tuesday", "Wednesday", "Thursday", "Friday"

function New-HourlyWeekdayTriggers {
    # Repetition horaire : Weekly n expose pas Interval tout seul.
    $template = New-ScheduledTaskTrigger -Once -At 08:00 `
        -RepetitionInterval (New-TimeSpan -Hours 1) `
        -RepetitionDuration (New-TimeSpan -Hours 11)
    foreach ($day in $days) {
        $t = New-ScheduledTaskTrigger -Weekly -DaysOfWeek $day -At 08:00
        $t.Repetition = $template.Repetition
        $t
    }
}

function New-LogonTrigger {
    # AtLogOn (pas AtStartup) : besoin de la session utilisateur pour le jeton Outlook.
    # Delai 3 min pour laisser reseau / Edge SSO demarrer.
    $t = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
    $t.Delay = "PT3M"
    return $t
}

# --- Tri horaire ------------------------------------------------------------
Remove-Task $TriTask | Out-Null

if ($wantTri) {
    $triAction = New-ScheduledTaskAction -Execute "powershell.exe" `
        -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$TriRunner`"" `
        -WorkingDirectory $Root

    Register-ScheduledTask `
        -TaskName $TriTask `
        -Action $triAction `
        -Trigger (@(New-HourlyWeekdayTriggers) + @(New-LogonTrigger)) `
        -Principal $principal `
        -Settings $settings `
        -Description "Tri horaire des candidatures (PDF -> A contacter / A definir / Exclus) + au logon." `
        | Out-Null
}

# --- Push Boond (meme creneau que le tri) -----------------------------------
Remove-Task $BoondTask | Out-Null
if ($boondAvailable) {
    $boondAction = New-ScheduledTaskAction -Execute "powershell.exe" `
        -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$BoondRunner`"" `
        -WorkingDirectory $BoondRoot

    Register-ScheduledTask `
        -TaskName $BoondTask `
        -Action $boondAction `
        -Trigger (@(New-HourlyWeekdayTriggers) + @(New-LogonTrigger)) `
        -Principal $principal `
        -Settings $settings `
        -Description "Sync candidats Outlook + push fiches BoondManager (1er entretien Teams) + au logon." `
        | Out-Null
}

# --- Vivier quotidien -------------------------------------------------------
Remove-Task $VivierTask | Out-Null

if ($wantVivier) {
    $vivierAction = New-ScheduledTaskAction -Execute "powershell.exe" `
        -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$VivierRunner`"" `
        -WorkingDirectory $Root

    # Apres la derniere passe de tri (reponses jamais immediates ; reindexation couteuse).
    $vivierTriggers = foreach ($day in $days) {
        New-ScheduledTaskTrigger -Weekly -DaysOfWeek $day -At 19:30
    }

    Register-ScheduledTask `
        -TaskName $VivierTask `
        -Action $vivierAction `
        -Trigger $vivierTriggers `
        -Principal $principal `
        -Settings $settings `
        -Description "Collecte des candidats contactes dans le vivier, puis mise a jour des criteres." `
        | Out-Null
}

Write-Host ""
if (-not ($wantTri -or $wantVivier -or $boondAvailable)) {
    Write-Host "Aucune tache installee (modules demandes : $($Modules -join ', '))."
}
else {
    Write-Host "Taches installees :"
    if ($wantTri) {
        Write-Host "  $TriTask     lundi-vendredi, 8h-19h, toutes les heures + a la connexion Windows (+3 min)"
    }
    if ($boondAvailable) {
        Write-Host "  $BoondTask      lundi-vendredi, 8h-19h, toutes les heures + a la connexion Windows (+3 min)"
    }
    if ($wantVivier) {
        Write-Host "  $VivierTask  lundi-vendredi, 19h30"
    }
    Write-Host ""
    Write-Host "Journaux :"
    if ($wantTri) {
        Write-Host "  $(Join-Path $Root 'data\reports\tri-scheduled.log')"
    }
    if ($boondAvailable) {
        Write-Host "  $(Join-Path $BoondRoot 'data\reports\scheduled.log')"
    }
    if ($wantVivier) {
        Write-Host "  $(Join-Path $Root 'data\reports\vivier-scheduled.log')"
    }
}
Write-Host ""
Write-Host "Desinstaller : powershell -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Uninstall"
if ($WakeComputer) {
    Write-Host "Reveil PC : active."
}
else {
    Write-Host "Reveil PC : desactive (ajoutez -WakeComputer pour reveiller le PC en veille)."
}
