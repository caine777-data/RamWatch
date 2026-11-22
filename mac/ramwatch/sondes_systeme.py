"""
Relevés du diagnostic « ce n'est pas la mémoire » (cahier § 5.12) sur Mac, pendant de SondesSysteme.cs :
occupation du disque, bridage du processeur par la chaleur, appli en cause. La décision (quelle cause,
quelle phrase) est dans diagnostic.py ; ici on ne fait que lire.

Windows lit des compteurs PDH, le Mac lit autrement :
- disque : psutil.disk_io_counters donne, par disque, le temps passé à lire et à écrire (en ms) ;
- appli du disque : les octets lus et écrits par chaque processus (proc_pid_rusage) ;
- bridage : NSProcessInfo.thermalState, un état de macOS et non un pourcentage.

Toute lecture qui échoue donne -1 (ou "" pour une appli) : un relevé manquant ne doit jamais
arrêter la surveillance. Les fonctions de calcul (occupation, limite, plus gros écrivain) sont
pures et testées partout ; seules les lectures demandent un vrai Mac.
"""

import time
from collections.abc import Callable

import psutil

from . import diagnostic
from .diagnostic import MesureInstant
from .groupes import Groupe

COEURS_MIN_APPLI = 0.5   # en dessous, aucune appli ne « sature » le processeur

# Un état thermique de macOS n'a pas de pourcentage : on le traduit dans l'échelle de Windows
# (part de la vitesse permise au processeur) pour garder une seule règle, SEUIL_LIMITE de diagnostic.py.
# 0 nominal et 1 « fair » : macOS ne bride pas encore ; 2 « serious » : 70 % (bridé) ; 3 « critical » : 40 %.
LIMITE_NORMALE = 100
LIMITE_SERIEUSE = 70
LIMITE_CRITIQUE = 40
ETAT_THERMIQUE_SERIEUX = 2
ETAT_THERMIQUE_CRITIQUE = 3

# Identifie un processus d'une façon qui survit à la réutilisation d'un numéro : (pid, date de départ).
ClefProcessus = tuple[int, int]


# --- Calculs (purs) -----------------------------------------------------------------


def occupation_disque(avant: dict[str, int], apres: dict[str, int], ecoule_ms: float) -> int:
    """% d'occupation du disque le plus occupé, ou -1 si rien ne se compare.

    avant et apres : temps cumulé de lecture et d'écriture (ms) de chaque disque. On garde le plus
    occupé et non la moyenne : un disque saturé et un autre au repos feraient une moyenne trompeuse.
    Borné à 100 : un disque qui traite plusieurs requêtes à la fois cumule plus de temps que n'en passe.
    """
    if ecoule_ms <= 0:
        return -1
    taux = [100 * max(0, total - avant[disque]) / ecoule_ms for disque, total in apres.items() if disque in avant]
    return min(100, round(max(taux))) if taux else -1


def limite_depuis_etat_thermique(etat: int) -> int:
    """Traduit thermalState (0 à 3) en part de vitesse permise, voir l'en-tête des constantes."""
    if etat >= ETAT_THERMIQUE_CRITIQUE:
        return LIMITE_CRITIQUE
    if etat == ETAT_THERMIQUE_SERIEUX:
        return LIMITE_SERIEUSE
    return LIMITE_NORMALE


def plus_gros_ecrivain(avant: dict[ClefProcessus, int], apres: dict[ClefProcessus, int]) -> int | None:
    """Le pid qui a le plus lu et écrit entre deux relevés, ou None si personne n'a rien fait.

    Un processus absent de « avant » vient de naître : on ne sait pas ce qu'il avait déjà fait, on l'ignore.
    """
    meilleur, pid_meilleur = 0, None
    for clef, total in apres.items():
        if clef in avant and total - avant[clef] > meilleur:
            meilleur, pid_meilleur = total - avant[clef], clef[0]
    return pid_meilleur


def libelle_du_pid(pid: int, groupes: list[Groupe]) -> str:
    """Le libellé du groupe RamWatch qui contient ce pid, sinon le nom du processus, sinon ""."""
    for g in groupes:
        if pid in g.pids:
            return g.libelle
    try:
        return psutil.Process(pid).name()
    except psutil.Error:
        return ""   # processus terminé entre-temps, ou refusé


def appli_du_processeur(groupes: list[Groupe]) -> str:
    """Le groupe qui occupe le plus de cœurs, s'il en occupe au moins un demi."""
    chaud = max(groupes, key=lambda g: g.coeurs, default=None)
    return chaud.libelle if chaud is not None and chaud.coeurs >= COEURS_MIN_APPLI else ""


# --- Lectures (macOS) ---------------------------------------------------------------


def lire_temps_disques() -> dict[str, int] | None:
    """Temps cumulé de lecture et d'écriture (ms) de chaque disque, None si macOS ne le donne pas."""
    try:
        compteurs = psutil.disk_io_counters(perdisk=True)
        return {nom: c.read_time + c.write_time for nom, c in compteurs.items()} if compteurs else None
    except (OSError, RuntimeError, AttributeError, psutil.Error):
        return None


def lire_limite_thermique() -> int:
    """Part de vitesse permise au processeur d'après l'état thermique de macOS, -1 si illisible."""
    try:
        from Foundation import NSProcessInfo   # import tardif : le module doit se charger hors macOS
        return limite_depuis_etat_thermique(int(NSProcessInfo.processInfo().thermalState()))
    except (ImportError, AttributeError):
        return -1


def lire_octets_disque_par_processus() -> dict[ClefProcessus, int]:
    """Octets lus et écrits au total par chaque processus lisible de l'utilisateur."""
    from .systeme import _libsystem   # réutilise la déclaration de proc_pid_rusage de systeme.py
    try:
        lib = _libsystem()
        pids = psutil.pids()
    except (OSError, psutil.Error):
        return {}
    octets: dict[ClefProcessus, int] = {}
    for pid in pids:
        info = lib.rusage(pid) if pid > 0 else None
        if info is not None:   # None : processus disparu ou d'un autre utilisateur (root, WindowServer)
            octets[(pid, info.ri_proc_start_abstime)] = info.ri_diskio_bytesread + info.ri_diskio_byteswritten
    return octets


class SondesSysteme:
    """Un relevé du diagnostic à chaque tour de l'appli. Les débits se calculent entre deux relevés :
    le premier ne fait qu'amorcer et rend -1 pour le disque."""

    def __init__(self, lire_temps: Callable[[], dict[str, int] | None] = lire_temps_disques,
                 lire_octets: Callable[[], dict[ClefProcessus, int]] = lire_octets_disque_par_processus,
                 lire_limite: Callable[[], int] = lire_limite_thermique,
                 montre: Callable[[], float] = time.monotonic) -> None:
        self._lire_temps, self._lire_octets, self._lire_limite, self._montre = lire_temps, lire_octets, lire_limite, montre
        self._temps_avant: dict[str, int] | None = None
        self._instant_avant = 0.0
        # Instantané des octets par processus, pris seulement tant que le disque est saturé :
        # balayer tous les processus toutes les 5 s pour rien coûterait cher.
        self._octets_avant: dict[ClefProcessus, int] | None = None

    def relever(self, processeur: int, groupes: list[Groupe]) -> MesureInstant:
        """processeur : occupation totale en % déjà mesurée par l'appli ; groupes : les applis du relevé."""
        # sur_batterie reste faux : l'état thermique de macOS ne parle que de chaleur, la phrase dit « chaleur ».
        mesure = MesureInstant(processeur=processeur, appli_processeur=appli_du_processeur(groupes),
                               limite=self._lire_limite())
        mesure.disque = self._relever_disque()
        if mesure.disque >= diagnostic.SEUIL_DISQUE:
            mesure.appli_disque = self._appli_du_disque(groupes)
        else:
            self._octets_avant = None
        return mesure

    def _relever_disque(self) -> int:
        temps, instant = self._lire_temps(), self._montre()
        avant, instant_avant = self._temps_avant, self._instant_avant
        self._temps_avant, self._instant_avant = temps, instant
        if temps is None or avant is None:
            return -1
        return occupation_disque(avant, temps, (instant - instant_avant) * 1000)

    def _appli_du_disque(self, groupes: list[Groupe]) -> str:
        apres = self._lire_octets()
        avant, self._octets_avant = self._octets_avant, apres
        if avant is None:
            return ""   # premier relevé saturé : amorce
        pid = plus_gros_ecrivain(avant, apres)
        return libelle_du_pid(pid, groupes) if pid is not None else ""
