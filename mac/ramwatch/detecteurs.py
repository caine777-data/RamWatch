"""
Détecteurs qui raisonnent sur la durée, portés de Processeur.cs et DetecteurFuites.cs.

- Applis emballées : au moins 0,9 cœur, sans interruption, pendant 10 min, en arrière-plan
  (cahier § 5.10). Presque toujours une boucle bloquée ; RamWatch le signale sans y toucher.
- Fuites : au moins 300 Mo de croissance sur 2 h, en montant à au moins 70 % des relevés
  (cahier § 5.6, même règle que outils/mesure-ram.ps1).

Les noms d'applis se comparent sans la casse, comme sous Windows.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from . import horloge
from .groupes import Groupe


class DetecteurEmballes:
    """Repère les applis qui occupent au moins un cœur entier, en arrière-plan, sans interruption."""

    # 0,9 et non 1 : un cœur entier plafonne rarement à 100 % pile (interruptions, autres processus).
    SEUIL_COEURS = 0.9
    DUREE_MIN = timedelta(minutes=10)
    # Au-delà de 2 min sans relevé (veille du Mac, RamWatch arrêté), on ne sait plus ce qui s'est
    # passé : on repart de zéro plutôt que de compter un trou comme du calcul.
    TROU_MAX = timedelta(minutes=2)

    def __init__(self, premier_plan: Callable[[], str | None]) -> None:
        """premier_plan : nom de l'appli au premier plan (les tests en fournissent un fictif)."""
        self._premier_plan = premier_plan
        self._depuis: dict[str, datetime] = {}
        self._dernier: datetime | None = None

    def enregistrer(self, groupes: list[Groupe]) -> None:
        """Appelé à chaque relevé frais des processus."""
        maintenant = horloge.maintenant()
        if self._dernier is None or maintenant - self._dernier > self.TROU_MAX:
            self._depuis.clear()
        self._dernier = maintenant

        # L'appli au premier plan est celle qu'on regarde : son calcul est voulu.
        premier_plan = (self._premier_plan() or "").casefold()
        chauds = {g.nom.casefold() for g in groupes if g.coeurs >= self.SEUIL_COEURS and g.nom.casefold() != premier_plan}
        # Un seul relevé sous le seuil remet le compteur à zéro : « sans interruption ».
        self._depuis = {nom: d for nom, d in self._depuis.items() if nom in chauds}
        for nom in chauds:
            self._depuis.setdefault(nom, maintenant)

    def duree(self, nom: str) -> timedelta:
        """Depuis combien de temps l'appli occupe un cœur entier en arrière-plan (zéro sinon)."""
        depuis = self._depuis.get(nom.casefold())
        return horloge.maintenant() - depuis if depuis else timedelta(0)

    def emballes(self, groupes: list[Groupe]) -> list[Groupe]:
        """Les applis emballées depuis au moins 10 min, la plus ancienne d'abord."""
        trouves = [g for g in groupes if self.duree(g.nom) >= self.DUREE_MIN]
        return sorted(trouves, key=lambda g: self.duree(g.nom), reverse=True)

    def oublier(self, nom: str) -> None:
        """Repart de zéro pour une appli que l'utilisateur vient de redémarrer."""
        self._depuis.pop(nom.casefold(), None)


@dataclass
class Fuite:
    groupe: Groupe
    croissance_octets: int
    duree: timedelta


class DetecteurFuites:
    """Repère les applis qui grossissent sans arrêt."""

    PALIER = timedelta(minutes=5)
    NB_PALIERS = 24                      # 24 × 5 min = 2 h
    SEUIL_OCTETS = 300 * 1024 * 1024
    PART_HAUSSES = 0.7

    def __init__(self) -> None:
        self._historique: dict[str, list[int]] = {}
        self._dernier_palier: datetime | None = None

    def enregistrer(self, groupes: list[Groupe]) -> None:
        """Note la mémoire de chaque appli si un palier de 5 min est passé."""
        maintenant = horloge.maintenant()
        if self._dernier_palier is not None and maintenant - self._dernier_palier < self.PALIER:
            return
        self._dernier_palier = maintenant

        presents = {g.nom.casefold() for g in groupes}
        # Une appli fermée entre deux paliers repart de zéro à son retour.
        self._historique = {nom: v for nom, v in self._historique.items() if nom in presents}
        for g in groupes:
            valeurs = self._historique.setdefault(g.nom.casefold(), [])
            valeurs.append(g.octets)
            del valeurs[: -(self.NB_PALIERS + 1)]

    def fuites(self, groupes: list[Groupe]) -> list[Fuite]:
        """Applis dont la croissance sur 2 h ressemble à une fuite, la plus forte en premier."""
        trouvees = []
        for g in groupes:
            valeurs = self._historique.get(g.nom.casefold(), [])
            if len(valeurs) < self.NB_PALIERS + 1:
                continue
            croissance = valeurs[-1] - valeurs[0]
            if croissance < self.SEUIL_OCTETS:
                continue
            # Une appli qui monte puis redescend (cache, chargement d'un fichier) n'est pas une fuite.
            hausses = sum(1 for a, b in zip(valeurs, valeurs[1:], strict=False) if b > a)
            if hausses < self.PART_HAUSSES * (len(valeurs) - 1):
                continue
            trouvees.append(Fuite(g, croissance, self.PALIER * self.NB_PALIERS))
        return sorted(trouvees, key=lambda f: f.croissance_octets, reverse=True)

    def oublier(self, nom: str) -> None:
        """Efface l'historique d'une appli qu'on vient de redémarrer."""
        self._historique.pop(nom.casefold(), None)
