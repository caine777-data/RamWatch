"""
Mise en forme des valeurs affichées (Go, durées, listes), portée de Format.cs.

Partagée par le menu, le panneau et le journal pour que les mêmes chiffres s'écrivent
partout pareil. Sans précision, la langue affichée ; `code="fr"` pour ce qui est écrit
dans un fichier, qui reste en français dans toutes les langues.
"""

from datetime import timedelta
from collections.abc import Sequence

from . import textes

GO = 1024.0**3


def go(octets: int, code: str | None = None) -> str:
    """« 1,5 Go » : une décimale, avec la virgule ou le point de la langue."""
    nombre = f"{octets / GO:.1f}".replace(".", textes.dire(code, "MacFmtVirgule"))
    return textes.dire(code, "FmtGo", nombre)


def duree(d: timedelta, code: str | None = None) -> str:
    """« 45 min » sous l'heure, « 2 h 05 » au-delà."""
    minutes = int(d.total_seconds() // 60)
    if minutes < 60:
        return textes.dire(code, "FmtMinutes", minutes)
    return textes.dire(code, "FmtHeures", minutes // 60, f"{minutes % 60:02d}")


def enumeration(elements: Sequence[str], maximum: int, code: str | None = None) -> str:
    """« A, B, C et 2 autres » : une liste qui tient sur une ligne du journal."""
    if len(elements) <= maximum:
        return ", ".join(elements)
    reste = len(elements) - maximum
    return textes.dire(code, "FmtEtAutres" if reste > 1 else "FmtEtAutre", ", ".join(elements[:maximum]), reste)


def inactivite(d: timedelta, code: str | None = None) -> str:
    """« actif » ou « inactif depuis 2 h 05 »."""
    if d.total_seconds() < 60:
        return textes.dire(code, "FmtActif")
    return textes.dire(code, "FmtInactifDepuis", duree(d, code))
