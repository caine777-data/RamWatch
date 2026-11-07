; Installeur Windows de RamWatch (Inno Setup 6), sur le modèle de PodAdmin.
;
; Installation dans le profil, sans droits administrateur. La version n'est pas
; écrite ici : construire-installeur.cmd la lit dans Programme.cs (source unique)
; et la passe avec /DVersionApp=..., pour que l'installeur et l'appli ne divergent jamais.

#ifndef VersionApp
  #error Lancer construire-installeur.cmd, qui fournit la version.
#endif

[Setup]
AppId={{6F3B2A8E-4C1D-4E7A-9B52-3D8E1F0A7C64}
AppName=RamWatch
AppVersion={#VersionApp}
AppVerName=RamWatch {#VersionApp}
AppPublisher=Icare & Dédale
AppPublisherURL=https://icareetdedale.fr
AppCopyright=© 2026 Icare & Dédale, tous droits réservés
DefaultDirName={localappdata}\Programs\RamWatch
DefaultGroupName=RamWatch
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\build
OutputBaseFilename=RamWatch-Windows-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\RamWatch.exe
; RamWatch tient ce mutex tant qu'il tourne : l'installeur demande de le fermer
; avant de remplacer l'exe, au lieu d'échouer sur un fichier verrouillé.
AppMutex=RamWatch-instance-unique
#ifexist "..\assets\ramwatch.ico"
SetupIconFile=..\assets\ramwatch.ico
#endif

[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"

[Tasks]
Name: "demarrage"; Description: "Lancer RamWatch à l'ouverture de session Windows"; GroupDescription: "Démarrage :"

[Files]
Source: "..\build\RamWatch.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\RamWatch"; Filename: "{app}\RamWatch.exe"
Name: "{group}\Désinstaller RamWatch"; Filename: "{uninstallexe}"

[Registry]
; Même valeur que celle écrite par la case des réglages (Demarrage.cs) :
; l'appli et l'installeur se reconnaissent l'un l'autre.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "RamWatch"; ValueData: """{app}\RamWatch.exe"""; Tasks: demarrage; Flags: uninsdeletevalue
; Sans rien créer, retire à la désinstallation la valeur que la case des réglages
; a pu écrire alors que la tâche n'était pas cochée.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "RamWatch"; Flags: uninsdeletevalue

[Run]
Filename: "{app}\RamWatch.exe"; Description: "Lancer RamWatch maintenant"; Flags: nowait postinstall skipifsilent

[UninstallRun]
; Arrête RamWatch avant de supprimer son exe. Les réglages et le journal
; (%APPDATA%\RamWatch) sont conservés, comme pour toute appli Windows.
Filename: "{sys}\taskkill.exe"; Parameters: "/IM RamWatch.exe /F"; Flags: runhidden; RunOnceId: "ArretRamWatch"
