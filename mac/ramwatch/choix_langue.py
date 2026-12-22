"""
La langue affichée, telle que choisie dans les Réglages : ce qui s'enregistre, ce qui se lit au lancement.

Pendant de ChoixLangue.cs sous Windows. reglages.json « Langue » vaut "" (comme macOS) ou le code d'une
table ; toute autre valeur revient à « comme macOS », pour ne jamais rester sans phrases. Les noms des
langues s'écrivent chacun dans sa langue et ne se traduisent pas.
"""

import json

from . import chemins, textes
from .reglages import NOM_FICHIER

COMME_MACOS = ""
# L'ordre de la liste, le même dans toutes les langues pour retrouver la sienne à sa place.
NOMS = {"fr": "Français", "en": "English", "de": "Deutsch", "es": "Español", "it": "Italiano"}


def normaliser(valeur: object) -> str:
    """Le code d'une table qui existe, sinon « comme macOS »."""
    code = valeur.strip().lower() if isinstance(valeur, str) else ""
    return code if code in textes.LANGUES else COMME_MACOS


def sans_table(valeur: object) -> bool:
    """Vrai si « comme macOS » est choisi et que la langue du Mac n'est pas traduite."""
    return normaliser(valeur) == COMME_MACOS and textes.code_court(textes.langue_du_mac()) not in textes.LANGUES


def lire_au_lancement() -> str:
    """Le choix enregistré, lu avant tout le reste, sans rien réparer ni écrire.

    Les premières phrases (--verifier, journal technique) partent avant le chargement des réglages ;
    un fichier absent ou illisible donne « comme macOS », et Reglages.charger s'en occupera.
    """
    try:
        donnees = json.loads(chemins.fichier(NOM_FICHIER).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return COMME_MACOS
    return normaliser(donnees.get("Langue")) if isinstance(donnees, dict) else COMME_MACOS


def appliquer(valeur: object) -> None:
    textes.detecter(normaliser(valeur))
