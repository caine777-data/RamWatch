"""
État de la mémoire du Mac et niveau d'alerte (vert, orange, rouge).

Pendant Mac de Memoire.cs. Sur Mac, l'indicateur principal est la pression mémoire de
macOS (celle du Moniteur d'activité), plus la part libre qu'il annonce. Comme sous Windows,
la couleur prend le pire des deux signaux : un Mac qui rame ne doit pas afficher du vert.

Aucun appel système ici : l'état est rempli par systeme.py (ou par les tests).
"""

from dataclasses import dataclass

from . import textes
from .seuils import RELEVES_CONFIRMATION, ValeursSeuils

# Valeurs de kern.memorystatus_vm_pressure_level (sys/kern_memorystatus.h).
PRESSION_NORMALE = 1
PRESSION_ELEVEE = 2
PRESSION_CRITIQUE = 4

VERT, ORANGE, ROUGE = 0, 1, 2

# Des clés et non des phrases : la langue se choisit après l'import.
_NOMS_PRESSION = {PRESSION_NORMALE: "MacNivPressionNormale", PRESSION_ELEVEE: "MacNivPressionElevee",
                  PRESSION_CRITIQUE: "MacNivPressionCritique"}
_CAUSES_COURTES = {VERT: "MacNivToutVaBien", ORANGE: "MacNivCourtOrange", ROUGE: "MacNivCourtRouge"}
_CAUSES = {VERT: "MacNivToutVaBien", ORANGE: "MacNivCauseOrange", ROUGE: "MacNivCauseRouge"}


@dataclass
class EtatMemoire:
    """Un relevé de la mémoire du Mac."""

    pression_noyau: int = PRESSION_NORMALE  # 1, 2 ou 4
    libre_pourcent: int = 100               # kern.memorystatus_level
    swap_utilise_octets: int = 0
    swap_total_octets: int = 0
    ram_installee_octets: int = 0

    @property
    def pourcent_pression(self) -> int:
        """Part de mémoire sous pression, pour la jauge : le complément de la part libre."""
        return max(0, min(100, 100 - self.libre_pourcent))

    @property
    def nom_pression(self) -> str:
        return textes.t(_NOMS_PRESSION.get(self.pression_noyau, "MacNivPressionInconnue"))

    def niveau_pression(self) -> int:
        if self.pression_noyau >= PRESSION_CRITIQUE:
            return ROUGE
        return ORANGE if self.pression_noyau >= PRESSION_ELEVEE else VERT

    def niveau_libre(self, seuils: ValeursSeuils) -> int:
        if self.libre_pourcent < seuils.RamRouge:
            return ROUGE
        return ORANGE if self.libre_pourcent < seuils.RamOrange else VERT

    def niveau(self, seuils: ValeursSeuils) -> int:
        """Le pire des deux signaux."""
        return max(self.niveau_pression(), self.niveau_libre(seuils))

    def est_tendu(self, seuils: ValeursSeuils) -> bool:
        """Vrai dès l'orange d'un des deux signaux (même règle qu'Arbitre.EstTendu)."""
        return self.niveau(seuils) >= ORANGE

    def cause_courte(self, seuils: ValeursSeuils) -> str:
        return textes.t(_CAUSES_COURTES[self.niveau(seuils)])

    def cause(self, seuils: ValeursSeuils) -> str:
        return textes.t(_CAUSES[self.niveau(seuils)])


class Confirmation:
    """Niveau tenu pendant plusieurs relevés de suite (cahier § 5.1).

    Le mode automatique (0.3) n'agira que sur un niveau confirmé : un pic d'une seconde,
    fréquent quand une appli se lance, ne doit ni prévenir ni fermer quoi que ce soit.
    """

    def __init__(self, releves: int = RELEVES_CONFIRMATION) -> None:
        self._releves = releves
        self._derniers: list[int] = []

    def enregistrer(self, niveau: int) -> int:
        """Ajoute un relevé et renvoie le niveau confirmé : le plus bas des derniers relevés."""
        self._derniers.append(niveau)
        del self._derniers[: -self._releves]
        if len(self._derniers) < self._releves:
            return VERT
        return min(self._derniers)
