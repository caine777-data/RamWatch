"""
Petites animations du hibou de l'Accueil (0.8.0), pendant d'AnimationHibou.cs :
- un clignement toutes les 4 à 9 s, parfois double, sauf quand il dort (yeux déjà mi-clos) ;
- un sursaut d'une demi-seconde au passage au rouge, une seule fois par passage ;
- le remplissage des jauges à l'ouverture est dans page_accueil.py (rejouer).

Tout s'arrête si macOS demande de réduire les animations (Accessibilité > Affichage) : un hibou
qui bouge ne doit jamais gêner quelqu'un que le mouvement incommode.
Logique pure, horloge et hasard injectés : testable sans fenêtre.
"""

import math
import random
from datetime import datetime, timedelta

from . import horloge

INTERVALLE_MIN_S, INTERVALLE_MAX_S = 4.0, 9.0   # assez rare pour rester discret
DUREE_CLIGNEMENT_MS = 150.0
ECART_DOUBLE_MS = 250.0                          # début du second clignement
PART_DOUBLES = 0.2
DUREE_SURSAUT_MS = 500.0
FREQUENCE_SURSAUT_HZ = 12.0
AMPLITUDE_SURSAUT = 3.0                          # points à l'échelle 1


def animations_reduites() -> bool:
    """Vrai si l'utilisateur a demandé à macOS de réduire les animations ; faux si on ne peut pas le lire."""
    try:
        from AppKit import NSWorkspace   # import tardif : le module doit se charger hors macOS (tests)
        return bool(NSWorkspace.sharedWorkspace().accessibilityDisplayShouldReduceMotion())
    except (ImportError, AttributeError):
        return False


def _triangle(t: float, duree: float) -> float:
    """Ferme puis rouvre : 0 au début, 1 au milieu, 0 à la fin."""
    if t < 0 or t >= duree:
        return 0.0
    return 1 - abs(2 * t / duree - 1)


class AnimationHibou:
    def __init__(self, hasard: random.Random) -> None:
        self._hasard = hasard
        self._prochain: datetime | None = None
        self._debut_clignement = datetime.min
        self._double = False
        self._debut_sursaut = datetime.min
        self._niveau_precedent = -1   # -1 : premier relevé, pas de sursaut à l'ouverture en plein rouge

    def suivre(self, niveau: int, reduire: bool) -> None:
        """À chaque relevé (une fois par seconde) : repère le passage au rouge."""
        if 0 <= self._niveau_precedent < 2 <= niveau and not reduire:
            self._debut_sursaut = horloge.maintenant()
        self._niveau_precedent = niveau

    def avancer(self, endormi: bool, reduire: bool) -> bool:
        """À chaque image : déclenche le clignement prévu. Vrai tant qu'un mouvement est en cours,
        pour que la minuterie d'animation continue de tourner."""
        maintenant = horloge.maintenant()
        if self._prochain is None:
            self._planifier(maintenant)
        if maintenant >= self._prochain:
            # Endormi ou mouvement réduit : on saute ce clignement sans le rattraper.
            if not endormi and not reduire:
                self._debut_clignement = maintenant
                self._double = self._hasard.random() < PART_DOUBLES
            self._planifier(maintenant)
        return self.clignement > 0 or self.sursaut != 0 or self._en_clignement(maintenant)

    @property
    def clignement(self) -> float:
        """Fermeture des paupières due au clignement : 0 ouvertes, 1 fermées."""
        t = self._ms_depuis(self._debut_clignement)
        second = _triangle(t - ECART_DOUBLE_MS, DUREE_CLIGNEMENT_MS) if self._double else 0.0
        return max(_triangle(t, DUREE_CLIGNEMENT_MS), second)

    @property
    def sursaut(self) -> float:
        """Décalage horizontal du hibou pendant le sursaut (points à l'échelle 1), qui s'amortit."""
        t = self._ms_depuis(self._debut_sursaut)
        if t < 0 or t >= DUREE_SURSAUT_MS:
            return 0.0
        return AMPLITUDE_SURSAUT * math.sin(2 * math.pi * FREQUENCE_SURSAUT_HZ * t / 1000) * (1 - t / DUREE_SURSAUT_MS)

    def _en_clignement(self, maintenant: datetime) -> bool:
        t = (maintenant - self._debut_clignement) / timedelta(milliseconds=1)
        return 0 <= t < (ECART_DOUBLE_MS if self._double else 0) + DUREE_CLIGNEMENT_MS

    def _planifier(self, maintenant: datetime) -> None:
        ecart = INTERVALLE_MIN_S + self._hasard.random() * (INTERVALLE_MAX_S - INTERVALLE_MIN_S)
        self._prochain = maintenant + timedelta(seconds=ecart)

    @staticmethod
    def _ms_depuis(debut: datetime) -> float:
        if debut == datetime.min:
            return -1.0   # jamais déclenché
        return (horloge.maintenant() - debut) / timedelta(milliseconds=1)
