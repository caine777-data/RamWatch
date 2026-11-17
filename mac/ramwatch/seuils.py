"""
Seuils de RamWatch (cahier § 3 et § 5.1), portés de Seuils.cs.

Les noms des champs restent ceux de Windows : ils sont enregistrés dans reglages.json,
dont le format est commun aux deux applis. Sur Mac, les seuils « RAM » s'appliquent à la
part de mémoire libre que donne macOS (kern.memorystatus_level) ; les seuils « Commit »
n'ont pas d'équivalent direct et ne servent qu'à garder un fichier valable pour Windows.
"""

from dataclasses import asdict, dataclass

# Relevés consécutifs (toutes les 5 s) avant d'agir : on ignore les pics d'une seconde.
RELEVES_CONFIRMATION = 2
RELEVE_S = 5

# Taille minimale pour qu'une fermeture vaille la peine (retour de Cédric du 2026-11-07).
TAILLE_MIN_FERMETURE_OCTETS = 500 * 1024 * 1024


def _borner(valeur: int, minimum: int, maximum: int) -> int:
    return max(minimum, min(maximum, valeur))


@dataclass
class ValeursSeuils:
    """Valeurs réglables ; les valeurs par défaut sont celles validées le 2026-11-07."""

    CommitOrange: int = 70
    CommitRouge: int = 85
    CommitCritique: int = 95
    RamOrange: int = 15
    RamRouge: int = 10
    InactiviteMin: int = 15

    def corriger(self) -> None:
        """Remet les seuils dans l'ordre orange, rouge, critique, quel que soit le champ modifié."""
        self.CommitOrange = _borner(self.CommitOrange, 30, 97)
        self.CommitRouge = _borner(self.CommitRouge, self.CommitOrange + 1, 98)
        self.CommitCritique = _borner(self.CommitCritique, self.CommitRouge + 1, 99)
        self.RamOrange = _borner(self.RamOrange, 3, 50)
        self.RamRouge = _borner(self.RamRouge, 1, self.RamOrange - 1)
        self.InactiviteMin = _borner(self.InactiviteMin, 1, 240)

    def en_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def depuis_dict(cls, donnees: dict | None) -> "ValeursSeuils":
        """Lit un bloc « Seuils » de reglages.json ; un champ absent ou invalide garde sa valeur conseillée."""
        v = cls()
        for nom, valeur in (donnees or {}).items():
            if hasattr(v, nom) and isinstance(valeur, int) and not isinstance(valeur, bool):
                setattr(v, nom, valeur)
        v.corriger()  # un fichier modifié à la main ne doit pas casser l'ordre des seuils
        return v
