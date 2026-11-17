"""
Cadre commun des tests (équivalent de windows/tests/Cadre.cs).

- Avant chaque test, l'horloge est remise à une date fixe : les tests ne dépendent ni de
  l'heure réelle ni de leur ordre.
- Les tests n'écrivent jamais dans le dossier réel de RamWatch ni dans ~/Library/LaunchAgents :
  RAMWATCH_DOSSIER et RAMWATCH_AGENTS pointent vers un dossier temporaire, vérifié à chaque test.
"""

import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ramwatch import chemins, demarrage, horloge  # noqa: E402
from ramwatch.groupes import Groupe  # noqa: E402

MO = 1024 * 1024
DEPART = datetime(2026, 11, 16, 12, 0, 0)  # même date fixe que HorlogeTest.Depart


class HorlogeTest:
    """Horloge que les tests avancent eux-mêmes."""

    def __init__(self) -> None:
        self.instant = DEPART

    def __call__(self) -> datetime:
        return self.instant

    def avancer_secondes(self, s: float) -> None:
        self.instant += timedelta(seconds=s)

    def avancer_minutes(self, m: float) -> None:
        self.instant += timedelta(minutes=m)


@pytest.fixture(autouse=True)
def environnement_isole(tmp_path, monkeypatch):
    """Dossier de données temporaire et horloge simulée pour chaque test."""
    monkeypatch.setenv("RAMWATCH_DOSSIER", str(tmp_path / "donnees"))
    monkeypatch.setenv("RAMWATCH_AGENTS", str(tmp_path / "agents"))
    # Garde-fou : on s'arrête net plutôt que d'écrire dans le vrai journal de l'utilisateur.
    assert chemins.dossier() == tmp_path / "donnees"
    assert demarrage.dossier_agents() == tmp_path / "agents"
    import ramwatch.historique as historique
    monkeypatch.setattr(historique, "_prochaine_mesure", None)
    yield
    horloge.retablir()


@pytest.fixture
def temps() -> HorlogeTest:
    h = HorlogeTest()
    horloge.remplacer(h)
    return h


def groupe(nom: str, mo: int = 100, coeurs: float = 0.0) -> Groupe:
    """Appli fictive (équivalent de Fictif.Groupe) ; pids à partir de 900000."""
    return Groupe(nom=nom, bundle=f"/Applications/{nom}.app", octets=mo * MO, pids=[900000], pid_principal=900000, coeurs=coeurs)
