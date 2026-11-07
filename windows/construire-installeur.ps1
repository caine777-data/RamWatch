<#
  Compile RamWatch.exe puis l'installeur build\RamWatch-Windows-Setup.exe.
  Demande Inno Setup 6 (winget install JRSoftware.InnoSetup).
  La version est lue dans src\Programme.cs : source unique, voir installeur\RamWatch.iss.
  Compatible Windows PowerShell 5.1 (GitHub Actions et poste de Cédric).
#>
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

# Chemin complet : certains environnements interdisent de lancer un script du dossier courant par son seul nom.
& cmd /c "`"$PSScriptRoot\construire.cmd`""
if ($LASTEXITCODE -ne 0) { throw 'La compilation de RamWatch.exe a échoué.' }

$correspondance = Select-String -Path 'src\Programme.cs' -Pattern 'VERSION = "([^"]+)"'
if (-not $correspondance) { throw 'Version introuvable dans src\Programme.cs.' }
$version = $correspondance.Matches[0].Groups[1].Value

# Inno Setup s'installe dans Program Files (installation pour tous) ou dans le profil (winget --scope user).
$iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw 'Inno Setup 6 introuvable. Installer : winget install JRSoftware.InnoSetup' }

& $iscc /Q "/DVersionApp=$version" 'installeur\RamWatch.iss'
if ($LASTEXITCODE -ne 0) { throw "Inno Setup a échoué (code $LASTEXITCODE)." }
Write-Host "OK : build\RamWatch-Windows-Setup.exe (version $version)"
