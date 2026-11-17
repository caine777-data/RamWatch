"""
Heure courante de RamWatch, remplaçable par les tests (même rôle que Horloge.cs).

Les détecteurs raisonnent en durées (10 min d'emballement, 2 h de croissance) : avec la
vraie horloge, un test devrait attendre aussi longtemps. Les tests branchent une horloge
qu'ils avancent eux-mêmes ; l'appli ne la touche jamais.
"""

from datetime import datetime
from collections.abc import Callable

_source: Callable[[], datetime] = datetime.now


def maintenant() -> datetime:
    """Heure locale, comme datetime.now(). Seuls les tests la remplacent."""
    return _source()


def remplacer(source: Callable[[], datetime]) -> None:
    """Branche une autre source d'heure (tests)."""
    global _source
    _source = source


def retablir() -> None:
    """Revient à la vraie horloge."""
    remplacer(datetime.now)
