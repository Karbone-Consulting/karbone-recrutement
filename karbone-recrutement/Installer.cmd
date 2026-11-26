@echo off
REM Installation unifiee Tri (filtrage / vivier) + Boond (fiches candidats).
REM Double-cliquez ce fichier. Une fenetre graphique guide le parametrage.
title Installation - Karbone Recrutement
cd /d "%~dp0"

REM Zone Internet (ZIP telecharge) : debloquer les scripts avant lancement.
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "Get-ChildItem -LiteralPath '%~dp0' -Recurse -Include *.cmd,*.ps1,*.mjs,*.exe -File -ErrorAction SilentlyContinue | Where-Object { $_.FullName -notmatch '\\vendor\\' } | Unblock-File -ErrorAction SilentlyContinue; if (Test-Path '%~dp0vendor\node\node.exe') { Unblock-File '%~dp0vendor\node\node.exe' -ErrorAction SilentlyContinue }; if (Test-Path '%~dp0vendor\python\python.exe') { Unblock-File '%~dp0vendor\python\python.exe' -ErrorAction SilentlyContinue }"

REM -STA : obligatoire pour l'interface WPF de l'assistant.
powershell -NoProfile -ExecutionPolicy Bypass -STA -File "%~dp0scripts\setup-wizard.ps1"
echo.
if errorlevel 1 (
  echo L'assistant s'est arrete avec une erreur.
)
pause
exit /b %ERRORLEVEL%
