@echo off
rem Compile et lance les tests de RamWatch (dossier tests), avec le meme csc que construire.cmd.
rem Les tests sont compiles avec toutes les sources de l'appli ; /main choisit leur point d'entree
rem a la place de celui de Programme.cs. Code de sortie : 0 si tout passe, 1 sinon.
setlocal
set CSC=%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe
cd /d "%~dp0"
if not exist build mkdir build
"%CSC%" /nologo /target:exe /utf8output /main:RamWatch.Tests.Lanceur /out:build\RamWatch.Tests.exe /reference:System.Windows.Forms.dll /reference:System.Drawing.dll /reference:System.Core.dll /reference:System.Web.Extensions.dll src\*.cs tests\*.cs
if errorlevel 1 exit /b 1
build\RamWatch.Tests.exe
