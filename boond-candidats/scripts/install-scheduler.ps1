# Installe la tache Karbone-Boond-Push (lun-ven 8h-19h + au demarrage de session).
# Preferer l installateur du projet Tri : PDF\scripts\install-scheduler.ps1
# (installe Tri + Boond + Vivier d un coup).
param([switch]$Uninstall)

$ErrorActionPreference = "Stop"
$TaskName = "Karbone-Boond-Push"
$Root = Split-Path -Parent $PSScriptRoot
$Runner = Join-Path $Root "scripts\run-scheduled.ps1"

if ($Uninstall) {
    $existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if ($existing) {
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
        Write-Host "Tache supprimee : $TaskName"
    } else {
        Write-Host "Aucune tache a supprimer."
    }
    exit 0
}

if (-not (Test-Path $Runner)) { throw "Script introuvable : $Runner" }

$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -MultipleInstances IgnoreNew

$action = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$Runner`"" `
    -WorkingDirectory $Root

$days = "Monday", "Tuesday", "Wednesday", "Thursday", "Friday"
$template = New-ScheduledTaskTrigger -Once -At 08:00 `
    -RepetitionInterval (New-TimeSpan -Hours 1) `
    -RepetitionDuration (New-TimeSpan -Hours 11)
$triggers = foreach ($day in $days) {
    $t = New-ScheduledTaskTrigger -Weekly -DaysOfWeek $day -At 08:00
    $t.Repetition = $template.Repetition
    $t
}
$logon = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$logon.Delay = "PT3M"
$triggers = @($triggers) + @($logon)

$existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($existing) { Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false }

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $action `
    -Trigger $triggers `
    -Principal $principal `
    -Settings $settings `
    -Description "Sync candidats Outlook + push fiches BoondManager (horaire + logon)." `
    | Out-Null

Write-Host ""
Write-Host "Tache installee : $TaskName  (lun-ven 8h-19h + a la connexion Windows, +3 min)"
Write-Host "Journal : $(Join-Path $Root 'data\reports\scheduled.log')"
Write-Host ""
Write-Host "Astuce : depuis le projet Tri, un seul installateur couvre Tri + Boond + Vivier :"
Write-Host "  powershell -ExecutionPolicy Bypass -File ..\PDF\scripts\install-scheduler.ps1"
Write-Host ""
Write-Host "Desinstaller : powershell -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Uninstall"
