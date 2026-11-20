"""
Conseils du bilan (cahier § 5.8), portés de Conseils.cs : ce qui ferait gagner de la mémoire
durablement, tiré des mesures de ce Mac, jamais d'une liste générique.

Logique pure : aucun import d'AppKit, donc testable sous Windows. Chaque conseil n'apparaît
que si sa condition est vraie ici et maintenant. RamWatch ne modifie rien : il explique quoi
faire et pourquoi, l'utilisateur décide.

Conseils de Windows écartés, parce qu'ils n'ont pas de sens sur Mac :
  - fichier d'échange : macOS gère seul son swap, sans réglage utilisateur ;
  - WSL : n'existe pas ;
  - applis lourdes au démarrage : RamWatch Mac ne lit pas les éléments d'ouverture de session,
    et en afficher sans mesure serait une liste générique.
Deux conseils propres à macOS les remplacent : le swap très utilisé et le vidage de mémoire.

Sur Mac, l'historique range la pression mémoire % dans « commit », le swap utilisé dans
« commit octets » et la RAM installée dans « limite octets » (voir historique.py).
"""

from dataclasses import dataclass

from . import format as fmt
from .groupes import Groupe
from .historique import PointHistorique

SEUIL_SATURATION = 90   # % de pression mémoire
JOURS_SATURES_MIN = 3   # sur les 7 jours de l'historique
PART_SWAP_MAX = 0.5     # swap utilisé au-delà de la moitié de la RAM installée

# Outils qui vident la mémoire des applis à intervalles fixes. Comparés sans la casse, par
# inclusion : « CleanMyMac » couvre aussi « CleanMyMac X ».
VIDEURS_CONNUS = ("CleanMyMac", "Memory Clean", "Memory Cleaner", "Memory Diag", "RAM Booster")


@dataclass(frozen=True)
class Conseil:
    """Un conseil affiché : un titre court et une explication."""

    titre: str
    texte: str


def conseils(points: list[PointHistorique], groupes: list[Groupe]) -> list[Conseil]:
    """Conseils valables sur ce Mac, du plus utile au moins utile.

    points : mesures des 7 derniers jours (historique.lire) ; groupes : applis en cours.
    """
    trouves = (_ajouter_de_la_ram(points), _swap_tres_utilise(points), _videur_de_memoire(groupes))
    return [c for c in trouves if c is not None]


def _ajouter_de_la_ram(points: list[PointHistorique]) -> Conseil | None:
    # Saturation plusieurs jours de la semaine : aucun réglage ne remplacera de la mémoire en plus.
    jours = len({p.quand.date() for p in points if p.commit >= SEUIL_SATURATION})
    if jours < JOURS_SATURES_MIN:
        return None
    return Conseil(
        "Prévoir plus de mémoire",
        f"La pression mémoire a dépassé {SEUIL_SATURATION} % {jours} jours sur les 7 derniers. RamWatch limite les dégâts, "
        "mais seule une machine mieux dotée en mémoire règle le problème. Sur un Mac récent, la mémoire ne s'ajoute pas : "
        "elle se choisit à l'achat. En attendant, fermer les applis qui ne servent plus soulage ce Mac.")


def _swap_tres_utilise(points: list[PointHistorique]) -> Conseil | None:
    # Une seule mesure suffit : un swap au-delà de la moitié de la RAM est déjà anormal.
    # Une RAM installée à 0 signifie « inconnue » : on ne conclut pas.
    pires = [p for p in points if p.limite_octets > 0 and p.commit_octets > p.limite_octets * PART_SWAP_MAX]
    if not pires:
        return None
    pire = max(pires, key=lambda p: p.commit_octets)
    return Conseil(
        "Le disque sert de mémoire",
        f"Cette semaine, macOS a déplacé jusqu'à {fmt.go(pire.commit_octets)} de mémoire vers le disque, "
        f"pour {fmt.go(pire.limite_octets)} de RAM installée. Le Mac ralentit dès qu'il doit les relire, "
        "et ces écritures répétées usent le disque. Ouvrir moins d'applis gourmandes en même temps, ou "
        "fermer celles que RamWatch signale, ramène le swap à un niveau normal.")


def _videur_de_memoire(groupes: list[Groupe]) -> Conseil | None:
    for g in groupes:
        cible = f"{g.nom} {g.bundle or ''} {g.chemin}".lower()
        if any(v.lower() in cible for v in VIDEURS_CONNUS):
            return Conseil(
                "Un outil qui vide la mémoire tourne",
                f"{g.libelle} vide la mémoire des applis à intervalles fixes. macOS compresse et réutilise déjà la mémoire "
                "inactive : la libérer de force fait remonter le chiffre « libre » une minute, puis les applis relisent le "
                "disque et le Mac ralentit. Vous pouvez couper sa fonction de libération de la mémoire.")
    return None
