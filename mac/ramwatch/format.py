"""
Mise en forme des valeurs affichées (Go, durées, listes), portée de Format.cs.

Partagée par le menu, le panneau et le journal pour que les mêmes chiffres s'écrivent
partout pareil, à la française (« 1,5 Go »), quelle que soit la langue du Mac.
"""

from datetime import timedelta
from collections.abc import Sequence

GO = 1024.0**3


def go(octets: int) -> str:
    """« 1,5 Go » : une décimale, virgule française."""
    return f"{octets / GO:.1f}".replace(".", ",") + " Go"


def duree(d: timedelta) -> str:
    """« 45 min » sous l'heure, « 2 h 05 » au-delà."""
    minutes = int(d.total_seconds() // 60)
    if minutes < 60:
        return f"{minutes} min"
    return f"{minutes // 60} h {minutes % 60:02d}"


def enumeration(elements: Sequence[str], maximum: int) -> str:
    """« A, B, C et 2 autres » : une liste qui tient sur une ligne du journal."""
    if len(elements) <= maximum:
        return ", ".join(elements)
    reste = len(elements) - maximum
    return ", ".join(elements[:maximum]) + f" et {reste} " + ("autres" if reste > 1 else "autre")


def inactivite(d: timedelta) -> str:
    """« actif » ou « inactif depuis 2 h 05 »."""
    if d.total_seconds() < 60:
        return "actif"
    return "inactif depuis " + duree(d)
