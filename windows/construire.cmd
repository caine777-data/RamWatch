@echo off
rem Compile build\RamWatch.exe avec le compilateur C# fourni avec Windows (.NET Framework 4).
rem Aucun SDK a installer. Les sources sont en C# 5 : voir AGENTS.md.
setlocal
set CSC=%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe
cd /d "%~dp0"
if not exist build mkdir build
"%CSC%" /nologo /target:winexe /optimize+ /utf8output /out:build\RamWatch.exe /win32icon:assets\ramwatch.ico /reference:System.Windows.Forms.dll /reference:System.Drawing.dll /reference:System.Core.dll /reference:System.Web.Extensions.dll /resource:assets\logo-studio-clair.png,logo-studio-clair.png /resource:assets\logo-studio-sombre.png,logo-studio-sombre.png /resource:assets\ramwatch-menu.png,ramwatch-menu.png src\*.cs
if errorlevel 1 exit /b 1
echo OK : build\RamWatch.exe
