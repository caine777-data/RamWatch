"""
Regroupement des processus par appli, mesure du processeur et de l'inactivité.

Sous Windows, RamWatch regroupe par nom d'exe. Sur Mac, une appli est faite de plusieurs
processus : Chrome et ses assistants (dans Google Chrome.app/Contents), Safari et ses
processus web (rangés dans /System, mais dont macOS désigne Safari comme « responsable »).
On regroupe donc d'après le chemin du processus responsable, au niveau du premier « .app ».

Logique pure : les processus arrivent déjà lus (systeme.py), ce qui permet de la tester
sur Windows comme sur la CI macOS.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import PurePosixPath

from . import horloge

# « Inactif » : pas au premier plan, et processeur sous 1 % d'un cœur (cahier § 5.3).
SEUIL_ACTIVITE_COEURS = 0.01

# Dossiers du système : leurs applis (Finder, WindowServer, démons) ne sont jamais proposées.
_PREFIXES_SYSTEME = ("/System/", "/usr/", "/bin/", "/sbin/", "/Library/Apple/", "/private/")

NOM_RAMWATCH = "RamWatch"


@dataclass
class Processus:
    """Un processus tel que lu par systeme.py."""

    pid: int
    chemin: str                 # exécutable du processus (vide si illisible)
    chemin_responsable: str     # exécutable du processus responsable, ou le sien
    empreinte_octets: int       # phys_footprint, la colonne Mémoire du Moniteur d'activité
    temps_cpu_s: float          # temps processeur cumulé (utilisateur + système)


@dataclass
class Groupe:
    """Une appli, avec tous ses processus."""

    nom: str
    bundle: str | None          # chemin du .app, ou None pour un exécutable nu
    octets: int = 0
    pids: list[int] = field(default_factory=list)
    pid_principal: int = 0      # le processus qui EST l'appli : c'est lui qu'on demande de quitter
    chemin: str = ""            # exécutable de l'appli (relance après un redémarrage, jeux, démons)
    coeurs: float = 0.0         # cœurs occupés entre les deux derniers relevés
    inactivite: timedelta = timedelta(0)
    est_systeme: bool = False
    # Remplis par protections.analyser, juste avant une action du mode automatique :
    protection: str | None = None   # raison de ne pas y toucher, None si candidate
    fermable_poliment: bool = False  # appli de macOS qui sait « Quitter » (fenêtre, Dock ou barre des menus)

    @property
    def libelle(self) -> str:
        return self.nom


def cle_appli(chemin: str) -> tuple[str, str | None]:
    """(nom, bundle) d'un exécutable : le premier « X.app » du chemin, sinon le nom du fichier.

    Le premier et non le dernier : « Google Chrome Helper.app » vit dans
    « Google Chrome.app/Contents/Frameworks/… » et doit compter pour Chrome.
    """
    parties = PurePosixPath(chemin).parts
    for i, partie in enumerate(parties):
        if partie.endswith(".app"):
            return partie[: -len(".app")], str(PurePosixPath(*parties[: i + 1]))
    return (parties[-1] if parties else "?"), None


def est_chemin_systeme(chemin: str) -> bool:
    return not chemin or chemin.startswith(_PREFIXES_SYSTEME)


def chemin_de_reference(p: Processus) -> str:
    """Chemin qui décide de l'appli d'un processus.

    Le processus « responsable » ne sert que pour ceux que macOS range dans le système pour le
    compte d'une appli (processus web de Safari, services XPC). Un programme lancé depuis le
    Terminal a le Terminal pour responsable : ComfyUI (python) ou ollama y seraient comptés,
    et fermer « Terminal » n'a rien à voir avec eux. Il garde donc son propre chemin.
    """
    if p.chemin and not est_chemin_systeme(p.chemin):
        return p.chemin
    return p.chemin_responsable or p.chemin


def regrouper(processus: list[Processus]) -> list[Groupe]:
    """Regroupe les processus par appli, la plus grosse en premier."""
    groupes: dict[str, Groupe] = {}
    for p in processus:
        reference = chemin_de_reference(p)
        nom, bundle = cle_appli(reference)
        g = groupes.get(nom.casefold())
        if g is None:
            g = groupes[nom.casefold()] = Groupe(nom=nom, bundle=bundle, chemin=reference,
                                                 est_systeme=est_chemin_systeme(reference))
        g.octets += p.empreinte_octets
        g.pids.append(p.pid)
        # Le processus dont l'exécutable est la référence est l'appli elle-même ;
        # s'il y en a plusieurs (rare), le plus ancien, donc le pid le plus petit.
        if p.chemin == reference:
            g.pid_principal = p.pid if g.pid_principal == 0 else min(g.pid_principal, p.pid)
    for g in groupes.values():
        if g.pid_principal == 0:
            g.pid_principal = min(g.pids)
    return sorted(groupes.values(), key=lambda g: g.octets, reverse=True)


class SuiviActivite:
    """Processeur par appli entre deux relevés, et depuis quand chacune est inactive."""

    def __init__(self) -> None:
        self._temps_avant: dict[int, float] = {}
        self._instant_avant: datetime | None = None
        # Au démarrage, toutes les applis comptent comme actives : on ne sait rien de leur passé.
        self._dernier_actif: dict[str, datetime] = {}

    def relever(self, processus: list[Processus], nom_premier_plan: str | None) -> list[Groupe]:
        """Regroupe les processus et remplit coeurs et inactivite de chaque appli."""
        maintenant = horloge.maintenant()
        ecoule_s = (maintenant - self._instant_avant).total_seconds() if self._instant_avant else 0.0
        coeurs_par_pid: dict[int, float] = {}
        for p in processus:
            avant = self._temps_avant.get(p.pid)
            if avant is not None and ecoule_s > 0:
                coeurs_par_pid[p.pid] = max(0.0, p.temps_cpu_s - avant) / ecoule_s
        self._temps_avant = {p.pid: p.temps_cpu_s for p in processus}
        self._instant_avant = maintenant

        groupes = regrouper(processus)
        premier_plan = (nom_premier_plan or "").casefold()
        presents = set()
        for g in groupes:
            cle = g.nom.casefold()
            presents.add(cle)
            g.coeurs = sum(coeurs_par_pid.get(pid, 0.0) for pid in g.pids)
            if cle not in self._dernier_actif or cle == premier_plan or g.coeurs >= SEUIL_ACTIVITE_COEURS:
                self._dernier_actif[cle] = maintenant
            g.inactivite = maintenant - self._dernier_actif[cle]
        # Une appli fermée repartira « active » à sa réouverture.
        self._dernier_actif = {c: d for c, d in self._dernier_actif.items() if c in presents}
        return groupes


def plus_grosses(groupes: list[Groupe], nombre: int = 3) -> list[Groupe]:
    """Les applis qu'on peut montrer et fermer : ni le système, ni RamWatch lui-même."""
    return [g for g in groupes if not g.est_systeme and g.nom != NOM_RAMWATCH][:nombre]
