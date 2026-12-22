"""
Applis installées que vous n'ouvrez plus (cahier § 5.14, pendant de AppliDormantes.cs).

Une appli est « dormante » si personne ne l'a ouverte depuis 90 jours, d'après deux témoins :
- Spotlight (kMDItemLastUsedDate, lu par `mdls`, lecture seule) ;
- les relevés de RamWatch lui-même (SuiviDemarrage.derniere_vue) : une appli vue en train de
  tourner dans les 90 derniers jours n'est jamais dormante, même lancée sans passer par Spotlight.
Rien n'est proposé avant 90 jours d'observation par RamWatch.

En cas de doute, on se tait : pas de /System, pas de com.apple.*, pas de jeux (dossier Steam,
Epic... ou catégorie « jeux » de l'Info.plist), pas d'utilitaires d'éditeurs de sécurité.
RamWatch ne désinstalle rien : le bouton montrera l'appli dans le Finder.

Aucun import d'AppKit : le module s'importe aussi sous Windows. Spotlight passe par l'exécuteur
injectable, les tests n'appellent jamais mdls.
"""

import os
import plistlib
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import NamedTuple
from xml.parsers.expat import ExpatError

from . import horloge, textes
from .entrees_demarrage import (
    PREFIXE_APPLE,
    PREFIXES_SECURITE,
    DOSSIERS_APPLIS,
    Executeur,
    editeur_depuis_identifiant,
    lancer_commande,
)
from .protections import est_categorie_jeu

JOURS = 90
INCONNUE = datetime.min  # date inconnue, comme DateTime.MinValue sous Windows

# Jeux : lancés par Steam, EA, Epic..., ils n'apparaissent pas toujours dans l'usage Spotlight.
# Les dire « pas ouverts » serait faux ; ils ne sont jamais proposés.
DOSSIERS_DE_JEUX = (
    "/steamapps/", "/epic games/", "/gog games/", "/gog galaxy/games/", "/battle.net/", "/ea games/",
    "/riot games/", "/games/",
)


@dataclass
class AppliInstallee:
    nom: str = ""
    editeur: str = ""
    dossier: str = ""                    # le paquet .app
    octets: int = 0                      # taille du paquet sur le disque, 0 si inconnue
    installation: datetime = INCONNUE    # date d'ajout Spotlight
    derniere_ouverture: datetime = INCONNUE
    identifiant: str = ""


class DatesSpotlight(NamedTuple):
    derniere_ouverture: datetime
    ajout: datetime


# --- Règles pures (testées) -----------------------------------------------------------------

def est_dormante(a: AppliInstallee, maintenant: datetime, temoin_depuis: datetime) -> bool:
    """Dormante : installée depuis plus de 90 jours, pas ouverte depuis 90 jours, et RamWatch
    lui-même observe le Mac depuis 90 jours sans l'avoir vue tourner. Spotlight seul ne suffit pas :
    il ignore les ouvertures faites par un lanceur ou par un autre programme."""
    limite = maintenant - timedelta(days=JOURS)
    if not observation_suffisante(maintenant, temoin_depuis):
        return False
    if a.installation != INCONNUE and a.installation >= limite:
        return False
    return a.derniere_ouverture < limite  # INCONNUE (aucune ouverture relevée) compris


def observation_suffisante(maintenant: datetime, temoin_depuis: datetime) -> bool:
    """Vrai quand RamWatch observe le Mac depuis assez longtemps pour juger."""
    return temoin_depuis != INCONNUE and temoin_depuis <= maintenant - timedelta(days=JOURS)


def est_un_jeu(chemin: str, categorie: str = "") -> bool:
    """Vrai si le paquet est un jeu : bibliothèque Steam, Epic... ou catégorie « jeux » de son Info.plist."""
    c = (chemin or "").casefold().rstrip("/") + "/"
    return any(j in c for j in DOSSIERS_DE_JEUX) or est_categorie_jeu(categorie or "")


def est_candidate(chemin: str, identifiant: str) -> bool:
    """Vrai si le paquet peut être une appli qu'on ouvre et qu'on peut proposer de retirer."""
    c = (chemin or "").casefold()
    if not c.endswith(".app") or c.startswith("/system/"):
        return False
    i = (identifiant or "").casefold()
    return not i.startswith(PREFIXE_APPLE) and not i.startswith(PREFIXES_SECURITE)


def analyser_mdls(texte: str) -> DatesSpotlight:
    """Lit la sortie de `mdls -name kMDItemLastUsedDate -name kMDItemDateAdded <chemin>`.

    Les dates sont en UTC (`2026-05-03 14:02:11 +0000`) et rendues à l'heure locale, comme le
    reste de RamWatch. « (null) » (jamais ouverte, ou Spotlight n'a pas indexé) donne INCONNUE.
    """
    valeurs: dict[str, datetime] = {}
    for ligne in texte.splitlines():
        trouve = re.match(r"^\s*(kMDItem\w+)\s*=\s*(.*?)\s*$", ligne)
        if trouve and trouve.group(1) in ("kMDItemLastUsedDate", "kMDItemDateAdded"):
            valeurs[trouve.group(1)] = _date_spotlight(trouve.group(2))
    return DatesSpotlight(valeurs.get("kMDItemLastUsedDate", INCONNUE), valeurs.get("kMDItemDateAdded", INCONNUE))


def _date_spotlight(texte: str) -> datetime:
    try:
        return datetime.strptime(texte, "%Y-%m-%d %H:%M:%S %z").astimezone().replace(tzinfo=None)
    except (ValueError, OverflowError, OSError):
        return INCONNUE  # « (null) » ou format inattendu : on ne sait pas, on ne devine pas


def depuis_quand(a: AppliInstallee, maintenant: datetime) -> str:
    """Texte de la colonne « Dernière ouverture »."""
    if a.derniere_ouverture == INCONNUE:
        return textes.t("DorAucuneOuverture")
    jours = (maintenant - a.derniere_ouverture).days
    if jours >= 365:
        return textes.t("DorPlusUnAn") if jours // 365 == 1 else textes.t("DorIlYaAns", jours // 365)
    return textes.t("DorIlYaMois", max(3, jours // 30))


# --- Lectures -------------------------------------------------------------------------------

def lister_paquets(dossiers: tuple[Path, ...] | None = None) -> list[Path]:
    """Les .app de chaque dossier d'applis, avec un niveau de sous-dossier (« Utilitaires », « Adobe »...)."""
    paquets: list[Path] = []
    for dossier in dossiers or DOSSIERS_APPLIS:
        try:
            contenu = sorted(dossier.iterdir())
        except OSError:
            continue
        for element in contenu:
            if element.is_symlink():
                continue
            if element.suffix == ".app":
                paquets.append(element)
            elif element.is_dir():
                try:
                    paquets += [p for p in sorted(element.iterdir()) if p.suffix == ".app" and not p.is_symlink()]
                except OSError:
                    continue
    return paquets


def lire_infos_paquet(paquet: Path) -> tuple[str, str]:
    """(identifiant, catégorie) lus dans Contents/Info.plist ; vides si illisible."""
    try:
        with open(paquet / "Contents" / "Info.plist", "rb") as f:
            infos = plistlib.load(f)
    except (OSError, plistlib.InvalidFileException, ExpatError, ValueError):
        return "", ""
    return str(infos.get("CFBundleIdentifier", "")), str(infos.get("LSApplicationCategoryType", ""))


def dates_spotlight(paquet: Path, executeur: Executeur | None = None) -> DatesSpotlight:
    """Dates d'usage et d'ajout d'un paquet, par mdls. INCONNUE partout si Spotlight ne répond pas."""
    resultat = lancer_commande(executeur, ["mdls", "-name", "kMDItemLastUsedDate", "-name", "kMDItemDateAdded", str(paquet)])
    if resultat is None or resultat.returncode != 0:
        return DatesSpotlight(INCONNUE, INCONNUE)
    return analyser_mdls(resultat.stdout or "")


def taille_paquet(paquet: Path) -> int:
    """Octets des fichiers du paquet, sans suivre les liens (un lien mènerait hors du paquet, ou en boucle)."""
    total = 0
    for racine, _dossiers, fichiers in os.walk(paquet, followlinks=False):
        for nom in fichiers:
            try:
                st = os.lstat(os.path.join(racine, nom))
            except OSError:
                continue
            if (st.st_mode & 0o170000) == 0o100000:  # fichier ordinaire : ni lien ni périphérique
                total += st.st_size
    return total


def trouver(derniere_vue_ramwatch: Callable[[str], datetime], temoin_depuis: datetime,
            dossiers: tuple[Path, ...] | None = None, executeur: Executeur | None = None,
            maintenant: datetime | None = None,
            lire_infos: Callable[[Path], tuple[str, str]] = lire_infos_paquet) -> list[AppliInstallee]:
    """Les applis dormantes, de la plus lourde à la plus légère.

    temoin_depuis : date depuis laquelle RamWatch note lui-même les applis qui tournent. Lent
    (un mdls par appli, puis la taille des seules dormantes) : à lancer en arrière-plan.
    """
    maintenant = maintenant or horloge.maintenant()
    if not observation_suffisante(maintenant, temoin_depuis):
        return []  # inutile d'interroger Spotlight : rien ne sera proposé
    dormantes = []
    for paquet in lister_paquets(dossiers):
        identifiant, categorie = lire_infos(paquet)
        if not est_candidate(str(paquet), identifiant) or est_un_jeu(str(paquet), categorie):
            continue
        dates = dates_spotlight(paquet, executeur)
        appli = AppliInstallee(nom=paquet.stem, editeur=editeur_depuis_identifiant(identifiant), dossier=str(paquet),
                               installation=dates.ajout, derniere_ouverture=dates.derniere_ouverture, identifiant=identifiant)
        vue = derniere_vue_ramwatch(appli.dossier)
        if vue > appli.derniere_ouverture:
            appli.derniere_ouverture = vue
        if est_dormante(appli, maintenant, temoin_depuis):
            appli.octets = taille_paquet(paquet)
            dormantes.append(appli)
    return sorted(dormantes, key=lambda a: a.octets, reverse=True)
