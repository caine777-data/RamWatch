"""
Tests qui demandent un vrai macOS : lecture du système et rendu de l'interface.

Ils tournent sur la CI (runner macos-latest, puce Apple) et sont sautés ailleurs. Le rendu
du panneau et de l'icône est enregistré en PNG dans RAMWATCH_CAPTURES (artefact de la CI) :
c'est ce qui permet de vérifier le dessin sans Mac sous la main.
"""

import os
import struct
import sys
from datetime import timedelta
from pathlib import Path

import pytest
from conftest import MO, groupe

macos = pytest.mark.skipif(sys.platform != "darwin", reason="lecture du système et AppKit : macOS seulement")


def test_le_swap_se_decode_depuis_la_structure_du_noyau():
    from ramwatch.systeme import FORMAT_XSW_USAGE, decoder_swap
    brut = struct.pack(FORMAT_XSW_USAGE, 2048 * MO, 1536 * MO, 512 * MO, 16384, 1)
    assert decoder_swap(brut) == (2048 * MO, 512 * MO)


def test_les_unites_mach_d_une_puce_apple_deviennent_des_secondes():
    from ramwatch.systeme import unites_mach_en_secondes
    assert unites_mach_en_secondes(24_000_000, 125, 3) == pytest.approx(1.0)

# --- Vrai système --------------------------------------------------------------------


@macos
def test_le_releve_de_la_memoire_est_plausible():
    from ramwatch.systeme import lire_etat
    etat = lire_etat()
    assert etat.pression_noyau in (1, 2, 4)
    assert 0 <= etat.libre_pourcent <= 100
    assert etat.ram_installee_octets >= 4 * 1024 * MO
    assert 0 <= etat.swap_utilise_octets <= max(etat.swap_total_octets, etat.swap_utilise_octets)


@macos
def test_le_processus_des_tests_est_lu_avec_son_empreinte():
    from ramwatch.groupes import SuiviActivite
    from ramwatch.systeme import LecteurProcessus
    lecteur = LecteurProcessus()
    processus = lecteur.lire()
    moi = next(p for p in processus if p.pid == os.getpid())
    assert moi.empreinte_octets > 5 * MO, "pytest occupe forcément quelques Mo"
    assert "python" in moi.chemin.lower()
    assert moi.temps_cpu_s > 0
    assert SuiviActivite().relever(lecteur.lire(), None), "au moins une appli regroupée"

# --- Rendu de l'interface ------------------------------------------------------------


def dossier_captures(tmp_path) -> Path:
    dossier = Path(os.environ.get("RAMWATCH_CAPTURES") or tmp_path)
    dossier.mkdir(parents=True, exist_ok=True)
    return dossier


@pytest.fixture
def appkit():
    AppKit = pytest.importorskip("AppKit")
    AppKit.NSApplication.sharedApplication()
    return AppKit


def panneau_fictif(theme: str):
    from ramwatch import journal
    from ramwatch.niveaux import PRESSION_ELEVEE, EtatMemoire
    from ramwatch.panneau import ControleurPanneau
    from ramwatch.reglages import Reglages
    reglages = Reglages({"Theme": theme})
    reglages.ajouter_jamais("Mail")
    journal.ecrire("Fermé", "Google Chrome", "2,1 Go libérés")
    c = ControleurPanneau(reglages, lambda: None)
    applis = [groupe("Safari", 3400), groupe("Google Chrome", 2100), groupe("Mail", 640)]
    applis[0].inactivite = timedelta(minutes=125)
    c.mettre_a_jour(EtatMemoire(PRESSION_ELEVEE, 31, 1536 * MO, 2048 * MO, 16 * 1024 * MO), applis, 1)
    c.clair = theme == "Clair"
    return c, applis


@macos
@pytest.mark.parametrize("theme", ["Sombre", "Clair"])
def test_le_panneau_se_dessine(appkit, tmp_path, theme):
    c, _ = panneau_fictif(theme)
    sortie = dossier_captures(tmp_path) / f"panneau-{theme.lower()}.png"
    c.capturer(str(sortie))
    assert sortie.stat().st_size > 5000


@macos
def test_le_panneau_montre_le_compte_a_rebours_puis_forcer(appkit, tmp_path, temps):
    from ramwatch.fermetures import SuiviFermetures
    c, applis = panneau_fictif("Sombre")
    c.suivi = SuiviFermetures(lambda g: True, lambda g: None, lambda g: 1, c.reglages)
    c.suivi.demander(applis[0])
    c.suivi.demander(applis[1])
    temps.avancer_secondes(11)
    c.suivi.avancer()  # Safari et Chrome n'ont pas quitté : Forcer apparaît
    c.suivi.demander(applis[2])
    temps.avancer_secondes(3)
    c.suivi.avancer()
    sortie = dossier_captures(tmp_path) / "panneau-fermetures.png"
    c.capturer(str(sortie))
    assert sortie.stat().st_size > 5000


@macos
@pytest.mark.parametrize("niveau,pourcent", [(0, 35), (1, 72), (2, 96)])
def test_l_icone_de_la_barre_se_dessine(appkit, tmp_path, niveau, pourcent):
    from ramwatch.icone import anneau_barre
    image = anneau_barre(niveau, pourcent)
    rep = appkit.NSBitmapImageRep.imageRepWithData_(image.TIFFRepresentation())
    sortie = dossier_captures(tmp_path) / f"icone-{niveau}.png"
    rep.representationUsingType_properties_(4, {}).writeToFile_atomically_(str(sortie), True)
    assert sortie.stat().st_size > 100
