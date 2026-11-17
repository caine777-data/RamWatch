"""
Lancement de RamWatch à l'ouverture de session, par un LaunchAgent de l'utilisateur
(~/Library/LaunchAgents), pendant Mac de la clé Run de Windows (Demarrage.cs).

Pas de droits administrateur, rien hors du dossier de l'utilisateur. launchd lit le fichier
à la prochaine ouverture de session : on ne le charge pas tout de suite, RamWatch tourne déjà.
"""

import os
import plistlib
import sys
from pathlib import Path

LABEL = "fr.icareetdedale.ramwatch"


def dossier_agents() -> Path:
    # RAMWATCH_AGENTS sert aux tests : jamais d'écriture dans le vrai ~/Library pendant pytest.
    impose = os.environ.get("RAMWATCH_AGENTS")
    return Path(impose) if impose else Path.home() / "Library" / "LaunchAgents"


def chemin_agent() -> Path:
    return dossier_agents() / f"{LABEL}.plist"


def contenu_agent(executable: str) -> dict:
    """Description du LaunchAgent : lancer l'exécutable une fois, à l'ouverture de session graphique."""
    return {
        "Label": LABEL,
        "ProgramArguments": [executable],
        "RunAtLoad": True,
        # Pas de KeepAlive : si l'utilisateur quitte RamWatch, launchd ne doit pas le relancer.
        "KeepAlive": False,
        "LimitLoadToSessionType": "Aqua",  # session graphique seulement : pas de barre des menus sinon
        "ProcessType": "Interactive",
    }


def executable_appli() -> str | None:
    """Exécutable de RamWatch.app, ou None hors appli construite (lancé par python -m ramwatch)."""
    if not getattr(sys, "frozen", False):
        return None
    return sys.executable


def est_installee(executable: str) -> bool:
    """Vrai si l'appli est rangée à demeure (Applications), pas lancée depuis le .dmg monté.

    macOS lance une appli téléchargée et non déplacée depuis un dossier temporaire
    (« AppTranslocation ») : un LaunchAgent qui y pointerait ne trouverait plus rien.
    """
    if "/AppTranslocation/" in executable or executable.startswith("/Volumes/"):
        return False
    return executable.startswith(("/Applications/", str(Path.home() / "Applications") + "/"))


def est_actif() -> bool:
    return chemin_agent().exists()


def activer(executable: str) -> None:
    """Écrit le LaunchAgent. Lève OSError si le dossier n'est pas accessible."""
    dossier_agents().mkdir(parents=True, exist_ok=True)
    with open(chemin_agent(), "wb") as f:
        plistlib.dump(contenu_agent(executable), f)


def desactiver() -> None:
    chemin_agent().unlink(missing_ok=True)
