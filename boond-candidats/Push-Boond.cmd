@echo off
cd /d "%~dp0"
node scripts\push-boond.mjs %*
exit /b %ERRORLEVEL%
