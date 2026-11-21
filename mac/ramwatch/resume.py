"""
Résumé quotidien de la mémoire (resume.csv) et conseil d'achat « Assez de mémoire ? »,
pendant de Resume.cs.

L'historique ne garde que 7 jours ; le conseil d'achat a besoin de plus de recul. Chaque jour
terminé se résume donc en une ligne, gardée 90 jours :
  J;date;minutes mesurées;minutes au rouge;besoin octets;mémoire installée octets

Le besoin d'une journée est la mémoire demandée que l'on dépasse seulement 5 % du temps : un
pic d'une minute ne doit pas faire conseiller une machine plus grosse. Sur Mac, la mémoire
demandée est la part occupée de la RAM plus le swap utilisé (voir historique.py pour les
colonnes) ; sous Windows, c'est la mémoire engagée.

Le conseil ne compte que le rouge (choix de Cédric, 2026-11-21) : l'orange prévient, le rouge
gêne vraiment. Logique pure, sauf la lecture et l'écriture du fichier.
"""

import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from . import chemins, historique
from . import format as fmt
from .historique import PointHistorique
from .recits import niveau_point
from .seuils import ValeursSeuils

NOM_FICHIER = "resume.csv"
JOURS_CONSERVES = 90
JOURS_MIN_CONSEIL = 7          # en dessous, une seule semaine chargée ferait tout le conseil
JOURS_CONSEIL = 30             # recul du conseil : un mois d'usage
CENTILE_BESOIN = 0.95
MARGE_BESOIN = 1.2             # 20 % de marge : l'usage grossit avec les mises à jour des applis
MANQUE_NEGLIGEABLE_MIN = 5     # minutes au rouge par jour en dessous desquelles on ne conseille rien
MESURES_MIN_JOUR = 60          # un jour avec moins d'une heure de mesures ne dit rien de l'usage
GO = 1024 ** 3
TAILLES_GO = (8, 16, 24, 32, 48, 64, 96, 128)  # tailles vendues couramment


@dataclass(frozen=True)
class Jour:
    jour: date
    minutes: int
    minutes_rouge: int
    besoin_octets: int
    installee_octets: int


@dataclass(frozen=True)
class Avis:
    """Réponse à « Assez de mémoire ? » : un texte, et s'il recommande d'en acheter plus."""

    texte: str
    recommande: bool


def chemin() -> Path:
    return chemins.fichier(NOM_FICHIER)


# --- Calcul -----------------------------------------------------------------------------

def demande_octets(p: PointHistorique) -> int:
    """Mémoire demandée à cette mesure (Mac : RAM occupée plus swap)."""
    return p.limite_octets * (100 - p.disponible) // 100 + p.commit_octets


def resumer(jour: date, points: list[PointHistorique], seuils: ValeursSeuils) -> Jour:
    """Résumé d'une journée à partir de ses mesures (au moins une)."""
    demandes = sorted(demande_octets(p) for p in points)
    rang = min(len(demandes) - 1, math.ceil(CENTILE_BESOIN * len(demandes)) - 1)
    return Jour(jour, len(points), sum(1 for p in points if niveau_point(p, seuils) == 2),
                demandes[rang], max(p.limite_octets for p in points))


def taille_conseillee(besoin_octets: int) -> int:
    """Plus petite taille du commerce, en Go, qui couvre le besoin avec la marge."""
    voulu = besoin_octets * MARGE_BESOIN / GO
    return next((t for t in TAILLES_GO if t >= voulu), TAILLES_GO[-1])


def avis_memoire(jours: list[Jour], appareil: str, achat: str) -> Avis | None:
    """« Assez de mémoire ? » sur les 30 derniers jours résumés ; None avant 7 jours de recul.

    appareil : « ce Mac » ou « ce PC » ; achat : « Au prochain Mac » ou « Au prochain achat ou ajout de mémoire ».
    """
    utiles = [j for j in jours if j.minutes >= MESURES_MIN_JOUR][-JOURS_CONSEIL:]
    if len(utiles) < JOURS_MIN_CONSEIL:
        return None
    n = len(utiles)
    rouge_par_jour = sum(j.minutes_rouge for j in utiles) / n
    installee = utiles[-1].installee_octets
    besoin = max(j.besoin_octets for j in utiles)
    installee_txt = f"{round(installee / GO)} Go"
    debut = f"Sur les {n} derniers jours"

    if rouge_par_jour < MANQUE_NEGLIGEABLE_MIN:
        manque = ("la mémoire n'a jamais manqué" if rouge_par_jour == 0
                  else f"la mémoire n'a manqué que {fmt.duree(timedelta(minutes=round(rouge_par_jour)))} par jour")
        return Avis(f"{debut}, {manque}. {installee_txt} suffisent pour votre usage.", False)

    manque = f"{debut}, {appareil} a manqué de mémoire {fmt.duree(timedelta(minutes=round(rouge_par_jour)))} par jour en moyenne."
    conseillee = taille_conseillee(besoin)
    if conseillee * GO <= installee:
        # Le besoin tient dans la mémoire installée : ce sont des pics, pas un manque de fond.
        return Avis(f"{manque} Ce sont des pics courts : {installee_txt} suffisent, "
                    "fermer l'appli la plus lourde au bon moment règle le problème.", False)
    return Avis(f"{manque} Vos applis demandent jusqu'à {fmt.go(besoin)} pour {installee_txt} installés. "
                f"{achat}, visez {conseillee} Go.", True)


# --- Fichier ----------------------------------------------------------------------------

def lire() -> list[Jour]:
    """Jours résumés, du plus ancien au plus récent."""
    fichier = chemin()
    if not fichier.exists():
        return []
    jours: list[Jour] = []
    for ligne in fichier.read_text(encoding="utf-8-sig").splitlines():
        c = ligne.split(";")
        if len(c) < 6 or c[0] != "J":
            continue
        try:
            jours.append(Jour(date.fromisoformat(c[1]), int(c[2]), int(c[3]), int(c[4]), int(c[5])))
        except ValueError:
            continue  # ligne abîmée : ignorée, comme dans l'historique
    return sorted(jours, key=lambda j: j.jour)


def mettre_a_jour(seuils: ValeursSeuils, maintenant: datetime) -> None:
    """Résume chaque jour terminé de l'historique qui ne l'est pas encore, puis purge au-delà de 90 jours.

    Appelé au démarrage et à chaque changement de jour : l'historique couvre 7 jours, un arrêt de
    RamWatch de moins d'une semaine ne perd donc aucun jour.
    """
    deja = {j.jour for j in lire()}
    aujourdhui = maintenant.date()
    points, _ = historique.lire(maintenant - timedelta(days=historique.JOURS_CONSERVES))
    # Le plus vieux jour de l'historique est entamé par la purge : il serait résumé à moitié.
    plus_vieux = (maintenant - timedelta(days=historique.JOURS_CONSERVES)).date()
    par_jour: dict[date, list[PointHistorique]] = {}
    for p in points:
        if plus_vieux < p.quand.date() < aujourdhui and p.quand.date() not in deja:
            par_jour.setdefault(p.quand.date(), []).append(p)
    nouveaux = [resumer(j, pts, seuils) for j, pts in sorted(par_jour.items())]
    limite = aujourdhui - timedelta(days=JOURS_CONSERVES)
    gardes = [j for j in lire() + nouveaux if j.jour >= limite]
    if not nouveaux and len(gardes) == len(deja):
        return
    lignes = [f"J;{j.jour.isoformat()};{j.minutes};{j.minutes_rouge};{j.besoin_octets};{j.installee_octets}"
              for j in sorted(gardes, key=lambda j: j.jour)]
    temporaire = chemin().with_name(NOM_FICHIER + ".tmp")
    temporaire.write_text("".join(li + "\n" for li in lignes), encoding="utf-8")
    temporaire.replace(chemin())
