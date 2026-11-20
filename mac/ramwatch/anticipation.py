"""
Anticipation : apprendre les habitudes de ce Mac pour agir avant le pic (cahier § 5.9).

Portée de Anticipation.cs. Deux apprentissages :
- Grosses tâches : une appli qui atteint 6 Go dans les 10 min suivant son lancement, trois
  fois, est retenue. À son lancement suivant, l'arbitre prépare la place tout de suite au
  lieu d'attendre la saturation. Un lancement léger lui retire un point : une habitude qui
  change s'oublie.
- Taille habituelle : moyenne lissée de la mémoire de chaque appli d'au moins 300 Mo,
  relevée toutes les 5 min (demi-vie d'un jour). Au-delà du double plus 1 Go, et après un
  jour d'observation, l'appli est signalée sans attendre les 2 h du détecteur de fuites.

Ce qui est appris est gardé dans apprentissage.json, avec les mêmes noms de champs que la
version Windows (GrossesTaches, GrossesTachesOctets, TailleHabituelle, NbMesures).
Les noms d'applis se comparent sans la casse.
"""

import json
import os
from dataclasses import dataclass
from datetime import datetime, timedelta

from . import chemins, horloge, journal
from . import format as fmt
from .groupes import Groupe

NOM_FICHIER = "apprentissage.json"

LANCEMENTS_POUR_APPRENDRE = 3
LANCEMENTS_MAX = 10                       # plafond : une habitude s'oublie en quelques lancements
GROSSE_TACHE_OCTETS = 6 * 1024**3
OBSERVATION_MIN = 10                      # minutes d'observation après un lancement
PALIER_TAILLE_MIN = 5                     # minutes entre deux mesures de taille
TAILLE_SUIVIE_MIN_OCTETS = 300 * 1024**2
LISSAGE = 0.0024                          # 1 - 0,5^(1/288) : demi-vie d'un jour de relevés à 5 min
MESURES_AVANT_JUGEMENT = 288              # un jour d'observation
FACTEUR_INHABITUEL = 2
MARGE_INHABITUEL_OCTETS = 1024**3
ENREGISTREMENT_MIN = 30                   # minutes entre deux enregistrements sur disque


def _cle(nom: str) -> str:
    """Les noms d'applis se comparent sans la casse : toutes les tables sont indexées par cette clé."""
    return nom.casefold()


@dataclass
class _Observation:
    """Une appli qui vient de démarrer, suivie pendant ses 10 premières minutes."""

    debut: datetime
    maximum: int
    libelle: str


class Apprentissage:
    """Ce que RamWatch a appris de ce Mac ; écrit tel quel en JSON (noms de champs de Windows)."""

    def __init__(self) -> None:
        self.grosses_taches: dict[str, int] = {}          # nom → lancements lourds comptés
        self.grosses_taches_octets: dict[str, int] = {}   # nom → taille atteinte la dernière fois
        self.taille_habituelle: dict[str, float] = {}     # nom → moyenne lissée, en octets
        self.nb_mesures: dict[str, int] = {}

    def vers_json(self) -> dict[str, dict]:
        return {
            "GrossesTaches": self.grosses_taches,
            "GrossesTachesOctets": self.grosses_taches_octets,
            "TailleHabituelle": self.taille_habituelle,
            "NbMesures": self.nb_mesures,
        }


def _copier_table(brut: object, cible: dict, type_valeur: type) -> None:
    """Recopie les entrées valides d'une table lue du JSON, dans la clé sans casse.

    Une entrée de mauvais type est ignorée seule : un fichier à moitié exploitable vaut mieux
    qu'un apprentissage perdu. Les booléens sont refusés (True est un int en Python).
    """
    if not isinstance(brut, dict):
        return
    for nom, valeur in brut.items():
        if isinstance(valeur, bool) or not isinstance(valeur, (int, float)):
            continue
        cible[_cle(str(nom))] = type_valeur(valeur)


def _charger() -> Apprentissage:
    """Fichier absent ou illisible : on repart de zéro, l'apprentissage se refait seul."""
    appris = Apprentissage()
    try:
        fichier = chemins.fichier(NOM_FICHIER)
        if not fichier.exists():
            return appris
        lu = json.loads(fichier.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):  # JSONDecodeError et UnicodeDecodeError héritent de ValueError
        return appris
    if not isinstance(lu, dict):
        return appris
    _copier_table(lu.get("GrossesTaches"), appris.grosses_taches, int)
    _copier_table(lu.get("GrossesTachesOctets"), appris.grosses_taches_octets, int)
    _copier_table(lu.get("TailleHabituelle"), appris.taille_habituelle, float)
    _copier_table(lu.get("NbMesures"), appris.nb_mesures, int)
    return appris


class Anticipation:
    """Repère les lancements lourds, apprend les tailles habituelles, signale les écarts."""

    def __init__(self) -> None:
        self._appris = _charger()
        self._observations: dict[str, _Observation] = {}
        self._vus: set[str] | None = None   # None avant le premier relevé
        self._prochain_palier: datetime | None = None
        self._prochain_enregistrement = horloge.maintenant() + timedelta(minutes=ENREGISTREMENT_MIN)
        # Applis reconnues comme grosses tâches qui viennent de démarrer à ce relevé.
        self.lancements: list[Groupe] = []

    def est_grosse_tache(self, nom: str) -> bool:
        return self._appris.grosses_taches.get(_cle(nom), 0) >= LANCEMENTS_POUR_APPRENDRE

    def taille_attendue(self, nom: str) -> int:
        """Taille atteinte au dernier lancement lourd, pour dimensionner la préparation (0 si inconnue)."""
        return self._appris.grosses_taches_octets.get(_cle(nom), 0)

    def suivre(self, groupes: list[Groupe]) -> None:
        """À chaque relevé frais : repérer les lancements, suivre les observations, mesurer les tailles."""
        self.lancements = []
        presents = {_cle(g.nom) for g in groupes}
        # Au premier relevé tout est « nouveau » : ce ne sont pas des lancements.
        if self._vus is not None:
            for g in groupes:
                cle = _cle(g.nom)
                if cle in self._vus:
                    continue
                self._observations[cle] = _Observation(horloge.maintenant(), g.octets, g.libelle)
                if self.est_grosse_tache(g.nom):
                    self.lancements.append(g)
        self._vus = presents

        self._suivre_observations(groupes)
        self._mesurer_tailles(groupes)
        if horloge.maintenant() >= self._prochain_enregistrement:
            self.enregistrer()

    def _suivre_observations(self, groupes: list[Groupe]) -> None:
        """Après 10 min, une appli qui a atteint 6 Go gagne un point, sinon elle en perd un."""
        par_cle = {_cle(g.nom): g for g in groupes}
        maintenant = horloge.maintenant()
        for cle, obs in list(self._observations.items()):
            g = par_cle.get(cle)
            if g is None:  # fermée avant la fin : on ne conclut rien
                del self._observations[cle]
                continue
            obs.maximum = max(obs.maximum, g.octets)
            if maintenant - obs.debut < timedelta(minutes=OBSERVATION_MIN):
                continue

            del self._observations[cle]
            n = self._appris.grosses_taches.get(cle, 0)
            if obs.maximum >= GROSSE_TACHE_OCTETS:
                self._appris.grosses_taches[cle] = min(LANCEMENTS_MAX, n + 1)
                self._appris.grosses_taches_octets[cle] = obs.maximum
                detail = (f"lancement lourd ({fmt.go(obs.maximum)} en {OBSERVATION_MIN} min), "
                          f"{min(n + 1, LANCEMENTS_POUR_APPRENDRE)} sur {LANCEMENTS_POUR_APPRENDRE}")
                if n + 1 >= LANCEMENTS_POUR_APPRENDRE:
                    detail += " : la place sera préparée à son prochain lancement"
                journal.ecrire("Appris", g.libelle, detail)
            elif n > 0:
                self._appris.grosses_taches[cle] = n - 1

    def _mesurer_tailles(self, groupes: list[Groupe]) -> None:
        """Met à jour la moyenne lissée de chaque appli suivie, une fois toutes les 5 min."""
        maintenant = horloge.maintenant()
        if self._prochain_palier is not None and maintenant < self._prochain_palier:
            return
        self._prochain_palier = maintenant + timedelta(minutes=PALIER_TAILLE_MIN)
        for g in groupes:
            if g.octets < TAILLE_SUIVIE_MIN_OCTETS:
                continue
            # Une grosse tâche est grosse par nature : sa taille ne dit rien d'une anomalie.
            if self.est_grosse_tache(g.nom):
                continue
            cle = _cle(g.nom)
            moyenne = self._appris.taille_habituelle.get(cle)
            self._appris.taille_habituelle[cle] = (
                g.octets if moyenne is None else moyenne + LISSAGE * (g.octets - moyenne))
            self._appris.nb_mesures[cle] = self._appris.nb_mesures.get(cle, 0) + 1

    def inhabituelles(self, groupes: list[Groupe]) -> list[tuple[Groupe, int]]:
        """Applis bien plus grosses que d'habitude, la plus anormale en premier.

        Renvoie des couples (groupe, taille habituelle en octets).
        """
        trouvees: list[tuple[Groupe, int]] = []
        for g in groupes:
            cle = _cle(g.nom)
            moyenne = self._appris.taille_habituelle.get(cle)
            if self.est_grosse_tache(g.nom) or moyenne is None:
                continue
            if self._appris.nb_mesures.get(cle, 0) < MESURES_AVANT_JUGEMENT:
                continue
            if g.octets > FACTEUR_INHABITUEL * moyenne + MARGE_INHABITUEL_OCTETS:
                trouvees.append((g, int(moyenne)))
        trouvees.sort(key=lambda paire: paire[0].octets - paire[1], reverse=True)
        return trouvees

    def enregistrer(self) -> None:
        """Écrit ce qui est appris. Appelé toutes les 30 min et quand RamWatch quitte."""
        self._prochain_enregistrement = horloge.maintenant() + timedelta(minutes=ENREGISTREMENT_MIN)
        try:
            fichier = chemins.fichier(NOM_FICHIER)
            # Fichier temporaire puis remplacement : une coupure en cours d'écriture ne laisse
            # jamais un apprentissage tronqué.
            temporaire = fichier.with_name(NOM_FICHIER + ".tmp")
            temporaire.write_text(json.dumps(self._appris.vers_json(), ensure_ascii=False,
                                             separators=(",", ":")), encoding="utf-8")
            os.replace(temporaire, fichier)
        except OSError:
            pass  # on réessaiera dans 30 min
