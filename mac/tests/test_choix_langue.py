"""Le choix de la langue : ce qui se lit, ce qui s'enregistre, ce qui s'applique."""

import pytest

from ramwatch import chemins, choix_langue, textes
from ramwatch.reglages import NOM_FICHIER, Reglages


@pytest.fixture(autouse=True)
def langue_remise(monkeypatch):
    """Chaque essai repart du français, sans la langue imposée par l'environnement."""
    monkeypatch.delenv(textes.VARIABLE_ESSAI, raising=False)
    yield
    textes.choisir(textes.REFERENCE)


def _mac_en(monkeypatch, code):
    monkeypatch.setattr(textes, "langue_du_mac", lambda: code)


def test_valeur_inconnue_vaut_comme_macos():
    assert choix_langue.normaliser("de") == "de"
    assert choix_langue.normaliser(" DE ") == "de"
    for valeur in ("", "pt", "de-CH", None, 3):
        assert choix_langue.normaliser(valeur) == choix_langue.COMME_MACOS


def test_chaque_table_a_un_nom_dans_la_liste():
    assert list(choix_langue.NOMS) == list(textes.LANGUES)


def test_comme_macos_suit_le_mac_et_replie_sinon(monkeypatch):
    _mac_en(monkeypatch, "it-CH")
    choix_langue.appliquer("")
    assert textes.langue() == "it" and not choix_langue.sans_table("")
    _mac_en(monkeypatch, "pt-BR")
    choix_langue.appliquer("")
    assert textes.langue() == textes.REPLI and choix_langue.sans_table("")


def test_le_choix_l_emporte_sur_le_mac(monkeypatch):
    _mac_en(monkeypatch, "pt-BR")
    choix_langue.appliquer("es")
    assert textes.langue() == "es" and not choix_langue.sans_table("es")


def test_le_choix_enregistre_se_relit_au_lancement():
    assert choix_langue.lire_au_lancement() == ""
    reglages = Reglages.charger()
    reglages.definir_langue("de")
    assert choix_langue.lire_au_lancement() == "de"
    assert Reglages.charger().langue == "de"


def test_un_fichier_illisible_n_est_ni_repare_ni_reecrit():
    fichier = chemins.fichier(NOM_FICHIER)
    fichier.write_text("{ abîmé", encoding="utf-8")
    assert choix_langue.lire_au_lancement() == ""
    assert fichier.read_text(encoding="utf-8") == "{ abîmé"
