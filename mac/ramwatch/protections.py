"""
Protections absolues du mode automatique (cahier § 5.2), pendant de Protections.cs.

Ce qui n'est jamais fermé : un jeu, l'appli au premier plan, une appli qui joue du son,
la liste « jamais », le système et RamWatch, et les lanceurs pendant une partie.

Différence avec Windows : pas de protection « document non enregistré ». macOS ne laisse pas
lire le titre des fenêtres des autres applis sans autorisation spéciale, et ce n'est pas
nécessaire : « Quitter » laisse l'appli demander d'enregistrer, RamWatch n'insiste pas.

Logique pure : ce qu'on observe de l'écran et du son arrive dans un ContexteProtections,
rempli par sondes.py sur un vrai Mac, ou par les tests.
"""

import plistlib
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from . import textes
from .groupes import NOM_RAMWATCH, Groupe
from .reglages import Reglages

# Lanceurs et assistants : premiers sacrifiés (bonus de score), mais intouchables pendant une
# partie, car certains jeux s'arrêtent si leur lanceur disparaît. Noms d'applis Mac, sans la casse.
LANCEURS = {nom.casefold() for nom in (
    "Steam", "steam_osx", "Steam Helper", "Epic Games Launcher", "EpicWebHelper", "GOG Galaxy", "GalaxyClient",
    "Battle.net", "Blizzard Battle.net", "EA app", "Ubisoft Connect", "Riot Client", "Razer Synapse",
)}
# Sur Mac, Steam installe ses jeux dans « Library/Application Support/Steam/steamapps/common ».
DOSSIERS_DE_JEUX = ("/steamapps/common/", "/Epic Games/", "/GOG Games/", "/GOG Galaxy/Games/")
# Info.plist des jeux du Mac App Store (et de beaucoup d'autres) : la catégorie le dit.
CATEGORIES_JEUX = "public.app-category."
SUFFIXE_CATEGORIE_JEUX = "-games"


@dataclass
class ContexteProtections:
    """Ce qu'on sait de l'écran et du son au moment d'agir."""

    premier_plan: str | None = None                # nom (au sens de groupes.cle_appli) de l'appli devant
    plein_ecran: bool = False                      # l'appli devant occupe tout l'écran (jeu, vidéo)
    pids_sonores: set[int] = field(default_factory=set)
    pids_fermables: set[int] = field(default_factory=set)  # applis de macOS qui savent « Quitter »


def est_lanceur(g: Groupe) -> bool:
    nom = g.nom.casefold()
    return nom in LANCEURS or "update" in nom


_categorie_par_bundle: dict[str, str] = {}


def lire_categorie(bundle: str) -> str:
    """LSApplicationCategoryType du .app (vide si absent), gardée en cache : elle ne change pas."""
    if bundle not in _categorie_par_bundle:
        try:
            with open(PurePosixPath(bundle) / "Contents" / "Info.plist", "rb") as f:
                _categorie_par_bundle[bundle] = str(plistlib.load(f).get("LSApplicationCategoryType", ""))
        except (OSError, plistlib.InvalidFileException, ValueError):
            _categorie_par_bundle[bundle] = ""
    return _categorie_par_bundle[bundle]


def est_categorie_jeu(categorie: str) -> bool:
    # « public.app-category.games » et ses sous-catégories (« …action-games », « …puzzle-games »).
    return categorie.startswith(CATEGORIES_JEUX) and (categorie.endswith("games") or SUFFIXE_CATEGORIE_JEUX in categorie)


def est_un_jeu(g: Groupe) -> bool:
    """Jeu reconnu par son dossier d'installation ou par la catégorie de son .app."""
    if any(d.casefold() in g.chemin.casefold() for d in DOSSIERS_DE_JEUX):
        return True
    return bool(g.bundle) and est_categorie_jeu(lire_categorie(g.bundle))


def jeu_en_cours(groupes: list[Groupe], plein_ecran: bool) -> bool:
    """Un jeu ou une appli en plein écran : pas d'avis à l'écran. Peu coûteux (catégories en cache)."""
    return plein_ecran or any(est_un_jeu(g) for g in groupes)


def analyser(groupes: list[Groupe], reglages: Reglages, contexte: ContexteProtections) -> None:
    """Remplit protection (None = candidate possible) et fermable_poliment de chaque appli."""
    # Deux notions : un plein écran quelconque suspend les avis, mais seul un vrai jeu protège les lanceurs.
    jeu_reconnu = any(est_un_jeu(g) for g in groupes)
    premier_plan = (contexte.premier_plan or "").casefold()
    for g in groupes:
        g.fermable_poliment = g.pid_principal in contexte.pids_fermables
        g.protection = _raison(g, reglages, contexte, premier_plan, jeu_reconnu)


def _raison(g: Groupe, reglages: Reglages, contexte: ContexteProtections, premier_plan: str, jeu_reconnu: bool) -> str | None:
    # Toujours en français : la raison est écrite au journal (mise de côté), traduite à son affichage.
    if g.est_systeme or g.nom == NOM_RAMWATCH:
        return textes.fr("JdMacProtSysteme")
    if est_un_jeu(g):
        return textes.fr("JdProtJeu")
    if g.nom.casefold() == premier_plan:
        return textes.fr("JdProtPleinEcran" if contexte.plein_ecran else "JdProtPremierPlan")
    if any(pid in contexte.pids_sonores for pid in g.pids):
        return textes.fr("JdProtSon")
    if reglages.est_jamais(g.nom):
        return textes.fr("JdProtJamais")
    if jeu_reconnu and est_lanceur(g):
        return textes.fr("JdProtLanceurJeu")
    return None
