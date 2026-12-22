"""
Journal des actions de RamWatch, au même format que Journal.cs :
« 2026-11-07 10:12:03  Fermé         Safari : 3,4 Go libérés ».

Fichier texte lisible (journal.txt, UTF-8 avec BOM comme sous Windows), conservé 30 jours.
"""

from datetime import timedelta
from pathlib import Path

from . import chemins, horloge

JOURS_CONSERVES = 30
FORMAT_DATE = "%Y-%m-%d %H:%M:%S"
LARGEUR_ACTION = 14  # PadRight(14) de Windows : les colonnes s'alignent dans un éditeur
NOM_FICHIER = "journal.txt"


def chemin() -> Path:
    return chemins.fichier(NOM_FICHIER)


# Actions plus larges que la colonne : dans le fichier elles touchent l'appli, sans espace entre les deux.
ACTIONS_LONGUES = ("Ménage du disque", "Veilleur du disque")


def couper(reste: str) -> tuple[str, str]:
    """Sépare l'action de « appli : détail » dans ce qui suit l'horodatage d'une ligne."""
    largeur = next((len(a) for a in ACTIONS_LONGUES if reste.startswith(a)), LARGEUR_ACTION)
    return reste[:largeur].strip(), reste[largeur:]


def ecrire(action: str, appli: str, detail: str = "") -> None:
    """Ajoute une ligne. Une écriture impossible perd la ligne, jamais l'action elle-même."""
    ligne = horloge.maintenant().strftime(FORMAT_DATE) + "  " + action.ljust(LARGEUR_ACTION) + appli
    if detail:
        ligne += " : " + detail
    try:
        # utf-8-sig n'écrit le BOM qu'en tête d'un fichier neuf, même en ajout.
        with open(chemin(), "a", encoding="utf-8-sig", newline="\n") as f:
            f.write(ligne + "\n")
    except OSError:
        pass


def purger() -> None:
    """Retire les lignes de plus de 30 jours. Appelé au démarrage."""
    fichier = chemin()
    if not fichier.exists():
        return
    limite = (horloge.maintenant() - timedelta(days=JOURS_CONSERVES)).strftime(FORMAT_DATE)
    lignes = fichier.read_text(encoding="utf-8-sig").splitlines()
    # Les dates au format ISO se comparent comme du texte.
    gardees = [ligne for ligne in lignes if ligne >= limite]
    if len(gardees) != len(lignes):
        fichier.write_text("".join(ligne + "\n" for ligne in gardees), encoding="utf-8-sig")


def dernieres_lignes(nombre: int) -> list[str]:
    """Les dernières lignes, la plus récente en premier, pour l'aperçu du panneau."""
    fichier = chemin()
    if not fichier.exists():
        return []
    try:
        lignes = fichier.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return []  # fichier en cours d'écriture : aperçu vide ce tour-ci
    return [ligne for ligne in reversed(lignes) if ligne.strip()][:nombre]
