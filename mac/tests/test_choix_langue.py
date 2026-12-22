"""Le choix de la langue : ce qui se lit, ce qui s'enregistre, ce qui s'applique."""

from datetime import datetime

import pytest

from ramwatch import chemins, choix_langue, journal, textes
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


def test_comme_macos_suit_une_langue_traduite(monkeypatch):
    _mac_en(monkeypatch, "it-CH")
    choix_langue.appliquer("")
    assert textes.langue() == "it" and not choix_langue.sans_table("")


@pytest.mark.parametrize("code", ["pt-BR", "ja-JP"])
def test_une_langue_sans_traduction_donne_l_anglais(monkeypatch, code):
    _mac_en(monkeypatch, code)
    choix_langue.appliquer("")
    assert textes.langue() == "en" and choix_langue.sans_table("")
    assert textes.t("MenuAccueil") == textes.LANGUES["en"]["MenuAccueil"]


@pytest.mark.parametrize("douze, attendue", [(True, "9:40 PM"), (False, "21:40")])
def test_le_repli_suit_l_horloge_du_mac(monkeypatch, douze, attendue):
    _mac_en(monkeypatch, "pt-PT")
    monkeypatch.setattr(textes, "douze_heures_du_mac", lambda: douze)
    choix_langue.appliquer("")
    assert textes.heure(datetime(2026, 1, 5, 21, 40)) == attendue


def test_le_journal_reste_en_francais_sur_un_mac_sans_traduction(monkeypatch):
    _mac_en(monkeypatch, "ja-JP")
    choix_langue.appliquer("")
    journal.ecrire("Fermé", "Notes", textes.fr("JdActive"))
    assert textes.fr("JdActive") == textes.LANGUES["fr"]["JdActive"]
    ligne = journal.chemin().read_text(encoding="utf-8-sig").splitlines()[-1]
    assert ligne.endswith("Fermé         Notes : " + textes.LANGUES["fr"]["JdActive"])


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
