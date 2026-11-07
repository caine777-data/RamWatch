@echo off
rem Raccourci pour double-cliquer : tout le travail est dans construire-installeur.ps1.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0construire-installeur.ps1"
exit /b %errorlevel%
