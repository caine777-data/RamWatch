# RamWatch

Surveille la mémoire de Windows depuis une pastille près de l'horloge, et la libère sans toucher à ce qui compte : jeux, son, documents non enregistrés.

Éditeur : Icare & Dédale. Dépôt privé.

## Contenu

| Dossier | Rôle |
|---|---|
| `windows/` | Appli Windows en C# 5 (WinForms), compilée par le `csc.exe` fourni avec Windows |
| `mac/` | Version Mac en Python (à venir, étape 5) |
| `outils/` | `mesure-ram.ps1` : relevé de la mémoire sur une journée, puis rapport |
| `maquettes/` | Planches de conception |

La spécification est dans [CAHIER_DES_CHARGES.md](CAHIER_DES_CHARGES.md), et la fiche de reprise pour les agents dans [AGENTS.md](AGENTS.md).

## Construire sous Windows

Aucun SDK à installer pour l'exe. L'installeur demande Inno Setup 6 (`winget install JRSoftware.InnoSetup`).

```bat
windows\construire.cmd               :: exe seul : windows\build\RamWatch.exe
windows\construire-installeur.cmd    :: exe + installeur : windows\build\RamWatch-Windows-Setup.exe
```

## GitHub Actions

Le workflow `Windows` construit l'exe et l'installeur à chaque envoi sur `main`. Il les dépose dans les artefacts du run.

Pour publier une version, on pousse un tag `vX.Y.Z` égal à la constante `VERSION` de `windows/src/Programme.cs`. Le workflow vérifie la concordance, puis crée la release avec l'installeur.
