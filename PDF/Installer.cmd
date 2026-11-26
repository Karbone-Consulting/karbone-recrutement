@echo off
REM Installation du tri automatique des candidatures.
REM Double-cliquez ce fichier : il lance setup.ps1 en contournant la politique
REM d'execution PowerShell, qui bloque les scripts telecharges par defaut.
title Installation - Tri des candidatures
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\setup.ps1"
echo.
pause
