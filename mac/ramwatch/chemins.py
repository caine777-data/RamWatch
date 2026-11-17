"""
Emplacement des fichiers de RamWatch : ~/Library/Application Support/RamWatch.

Mêmes noms et mêmes formats que sous Windows (dossier APPDATA) : reglages.json,
journal.txt, historique.csv. RAMWATCH_DOSSIER sert aux tests, qui écrivent dans un
dossier temporaire et jamais dans les fichiers réels de l'utilisateur.
"""

import os
from pathlib import Path


def dossier() -> Path:
    """Dossier des données, relu à chaque appel pour que les tests puissent le rediriger."""
    impose = os.environ.get("RAMWATCH_DOSSIER")
    if impose:
        return Path(impose)
    return Path.home() / "Library" / "Application Support" / "RamWatch"


def fichier(nom: str) -> Path:
    """Chemin d'un fichier de données ; le dossier est créé au besoin."""
    d = dossier()
    d.mkdir(parents=True, exist_ok=True)
    return d / nom
