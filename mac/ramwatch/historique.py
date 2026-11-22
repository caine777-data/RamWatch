"""
Historique pour le bilan (cahier § 5.8), au même format que Historique.cs :
une mesure par minute et chaque gain, gardés 7 jours dans historique.csv.

Format, une ligne par événement, séparateur « ; » (retiré des libellés) :
  M;date;commit %;RAM disponible %;commit octets;limite octets;plus grosse appli;ses octets;processeur %
   ;disque %;vitesse permise au processeur %;carte graphique %;cause;appli en cause
  (les cinq dernières colonnes sont celles du diagnostic, voir diagnostic.py : absentes des lignes
  plus anciennes, -1 : grandeur inconnue, cause vide : rien ne saturait ; la carte vaut toujours -1
  sur Mac, la colonne garde sa place pour que le format reste celui de Windows)
  G;date;1 si durable;type;appli;octets

Sur Mac, il n'y a pas de mémoire engagée : les colonnes gardent leur place et leur sens
le plus proche, pour que le Bilan (0.4) se lise comme sous Windows :
  commit %       -> pression mémoire % (100 - part libre, la jauge du panneau)
  disponible %   -> part libre annoncée par macOS
  commit octets  -> swap utilisé
  limite octets  -> RAM installée

Un gain est « durable » s'il ne revient pas tout seul (appli fermée). Le bilan ne
l'additionne jamais à un gain temporaire : c'est ce qui distingue RamWatch des « nettoyeurs ».
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from . import chemins, horloge
from .diagnostic import SuiviCauses
from .groupes import Groupe
from .niveaux import EtatMemoire

JOURS_CONSERVES = 7
INTERVALLE_MESURE = timedelta(seconds=60)  # assez fin pour voir un pic, 10 000 lignes par semaine
FORMAT_DATE = "%Y-%m-%dT%H:%M:%S"
NOM_FICHIER = "historique.csv"


@dataclass
class PointHistorique:
    quand: datetime
    commit: int
    disponible: int
    commit_octets: int
    limite_octets: int
    plus_grosse: str
    plus_grosse_octets: int
    processeur: int = -1  # -1 : non mesuré (lignes d'avant la 0.9.0 de Windows)
    disque: int = -1      # -1 : inconnu, ou mesure d'avant le diagnostic
    limite: int = -1
    carte: int = -1
    cause: str = ""       # ce qui saturait cette minute (diagnostic.cause)
    appli_cause: str = ""


@dataclass
class GainHistorique:
    quand: datetime
    durable: bool
    type: str
    appli: str
    octets: int


_prochaine_mesure: datetime | None = None


def chemin() -> Path:
    return chemins.fichier(NOM_FICHIER)


def _nettoyer(texte: str | None) -> str:
    return (texte or "").replace(";", ",")


def _ajouter(ligne: str) -> None:
    # Comme le journal : une ligne perdue ne doit jamais empêcher l'action elle-même.
    try:
        with open(chemin(), "a", encoding="utf-8", newline="\n") as f:
            f.write(ligne + "\n")
    except OSError:
        pass


def mesurer(etat: EtatMemoire, groupes: list[Groupe], processeur_pourcent: int, causes: SuiviCauses | None = None) -> None:
    """Note l'état de la mémoire, la plus grosse appli, le processeur et le diagnostic, une fois par minute.

    Sans suivi de causes (outils et anciens tests), la ligne garde l'ancien format, sans les
    colonnes du diagnostic : lire() sait la relire.
    """
    global _prochaine_mesure
    maintenant = horloge.maintenant()
    if _prochaine_mesure is not None and maintenant < _prochaine_mesure:
        return
    d = causes.resumer_minute() if causes is not None else None
    _prochaine_mesure = maintenant + INTERVALLE_MESURE
    plus_grosse = max(groupes, key=lambda g: g.octets, default=None)
    champs = [
        "M", maintenant.strftime(FORMAT_DATE), etat.pourcent_pression, etat.libre_pourcent,
        etat.swap_utilise_octets, etat.ram_installee_octets,
        _nettoyer(plus_grosse.libelle) if plus_grosse else "", plus_grosse.octets if plus_grosse else 0,
        processeur_pourcent,
    ]
    if d is not None:
        champs += [d.disque, d.limite, d.carte, _nettoyer(d.cause), _nettoyer(d.appli)]
    _ajouter(";".join(str(c) for c in champs))


def gain(type_gain: str, appli: str, octets: int, durable: bool) -> None:
    """Note un gain ; un gain nul n'est pas noté."""
    if octets <= 0:
        return
    champs = ["G", horloge.maintenant().strftime(FORMAT_DATE), "1" if durable else "0",
              _nettoyer(type_gain), _nettoyer(appli), str(octets)]
    _ajouter(";".join(champs))


def purger() -> None:
    """Retire ce qui a plus de 7 jours. Appelé au démarrage."""
    fichier = chemin()
    if not fichier.exists():
        return
    limite = (horloge.maintenant() - timedelta(days=JOURS_CONSERVES)).strftime(FORMAT_DATE)
    lignes = fichier.read_text(encoding="utf-8-sig").splitlines()
    # « M;2026-11-13T… » : la date commence au 3e caractère et se compare comme du texte.
    gardees = [ligne for ligne in lignes if len(ligne) > 2 and ligne[2:] >= limite]
    if len(gardees) != len(lignes):
        fichier.write_text("".join(ligne + "\n" for ligne in gardees), encoding="utf-8")


def _entier(texte: str, defaut: int = 0) -> int:
    try:
        return int(texte)
    except ValueError:
        return defaut


def lire(depuis: datetime) -> tuple[list[PointHistorique], list[GainHistorique]]:
    """Mesures et gains depuis une date, dans l'ordre du fichier (chronologique)."""
    points: list[PointHistorique] = []
    gains: list[GainHistorique] = []
    fichier = chemin()
    if not fichier.exists():
        return points, gains
    for ligne in fichier.read_text(encoding="utf-8-sig").splitlines():
        c = ligne.split(";")
        try:
            quand = datetime.strptime(c[1], FORMAT_DATE)
        except (IndexError, ValueError):
            continue  # ligne coupée pendant une écriture : ignorée, pas fatale
        if quand < depuis:
            continue
        if c[0] == "M" and len(c) >= 8:
            # Les cinq colonnes du diagnostic ne sont lues que si la ligne les a toutes.
            diag = len(c) >= 14
            points.append(PointHistorique(
                quand, _entier(c[2]), _entier(c[3]), _entier(c[4]), _entier(c[5]), c[6], _entier(c[7]),
                _entier(c[8]) if len(c) >= 9 else -1,
                _entier(c[9], -1) if diag else -1, _entier(c[10], -1) if diag else -1,
                _entier(c[11], -1) if diag else -1, c[12] if diag else "", c[13] if diag else ""))
        elif c[0] == "G" and len(c) >= 6:
            gains.append(GainHistorique(quand, c[2] == "1", c[3], c[4], _entier(c[5])))
    return points, gains
