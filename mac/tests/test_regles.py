"""
Règles partagées avec Windows : seuils, mise en forme, état tendu, historique, journal.
Portés de windows/tests/TestsDivers.cs ; mêmes valeurs attendues.
"""

from datetime import timedelta

from conftest import DEPART, MO

from ramwatch import format as fmt
from ramwatch import historique, journal
from ramwatch.niveaux import (
    ORANGE, PRESSION_CRITIQUE, PRESSION_ELEVEE, PRESSION_NORMALE, ROUGE, VERT, Confirmation, EtatMemoire,
)
from ramwatch.seuils import ValeursSeuils

# --- Seuils (SeuilsTests) ---------------------------------------------------------


def test_les_valeurs_conseillees_sont_deja_coherentes():
    v = ValeursSeuils()
    v.corriger()
    assert (v.CommitOrange, v.CommitRouge, v.CommitCritique, v.RamOrange, v.RamRouge) == (70, 85, 95, 15, 10)


def test_un_orange_monte_au_dessus_du_rouge_pousse_rouge_et_critique():
    v = ValeursSeuils(CommitOrange=96)
    v.corriger()
    assert (v.CommitOrange, v.CommitRouge, v.CommitCritique) == (96, 97, 98)


def test_les_bornes_sont_respectees():
    v = ValeursSeuils(CommitOrange=5, RamOrange=2, RamRouge=40, InactiviteMin=0)
    v.corriger()
    assert (v.CommitOrange, v.RamOrange, v.RamRouge, v.InactiviteMin) == (30, 3, 2, 1)


def test_un_bloc_seuils_abime_garde_les_valeurs_conseillees():
    v = ValeursSeuils.depuis_dict({"RamOrange": "vingt", "RamRouge": 12, "Inconnu": 3})
    assert v.RamOrange == 15, "texte ignoré"
    assert v.RamRouge == 12, "valeur valable gardée"

# --- Format (FormatTests) ---------------------------------------------------------


def test_go_avec_une_decimale_a_la_francaise():
    assert fmt.go(1536 * MO) == "1,5 Go"
    assert fmt.go(0) == "0,0 Go"


def test_durees_en_minutes_puis_en_heures():
    assert fmt.duree(timedelta(minutes=45.9)) == "45 min"
    assert fmt.duree(timedelta(minutes=125)) == "2 h 05"


def test_enumeration_coupee_avec_le_reste():
    noms = ["A", "B", "C", "D", "E"]
    assert fmt.enumeration(noms, 3) == "A, B, C et 2 autres"
    assert fmt.enumeration(noms, 4) == "A, B, C, D et 1 autre"
    assert fmt.enumeration(noms, 5) == "A, B, C, D, E"

# --- Niveaux (TensionTests, version Mac) -----------------------------------------


def etat(pression: int = PRESSION_NORMALE, libre: int = 50) -> EtatMemoire:
    return EtatMemoire(pression_noyau=pression, libre_pourcent=libre)


def test_tendu_des_l_orange_d_un_des_deux_signaux():
    s = ValeursSeuils()
    assert not etat(libre=16).est_tendu(s), "tout va bien"
    assert etat(pression=PRESSION_ELEVEE).est_tendu(s), "pression élevée"
    assert etat(libre=14).est_tendu(s), "part libre sous l'orange"


def test_la_couleur_prend_le_pire_des_deux_signaux():
    s = ValeursSeuils()
    assert etat(PRESSION_NORMALE, 50).niveau(s) == VERT
    assert etat(PRESSION_ELEVEE, 50).niveau(s) == ORANGE
    assert etat(PRESSION_NORMALE, 9).niveau(s) == ROUGE, "macOS dit normal mais presque plus rien de libre"
    assert etat(PRESSION_CRITIQUE, 40).niveau(s) == ROUGE


def test_la_jauge_montre_la_pression_en_pourcentage():
    assert etat(libre=38).pourcent_pression == 62
    assert etat(libre=120).pourcent_pression == 0, "borné"


def test_un_pic_d_un_seul_releve_n_est_pas_confirme():
    c = Confirmation()
    assert c.enregistrer(ROUGE) == VERT, "un seul relevé"
    assert c.enregistrer(VERT) == VERT, "retombé aussitôt : un pic"
    assert c.enregistrer(ORANGE) == VERT
    assert c.enregistrer(ROUGE) == ORANGE, "orange tenu deux relevés, rouge pas encore"
    assert c.enregistrer(ROUGE) == ROUGE

# --- Historique (HistoriqueTests) -------------------------------------------------


def test_les_gains_et_mesures_se_relisent(temps):
    historique.gain("Fermeture", "Chrome; profil 2", 800 * MO, True)
    historique.gain("Dégonflage", "Teams", 0, False)  # gain nul : pas noté
    temps.avancer_minutes(1)
    historique.gain("Dégonflage", "Teams", 300 * MO, False)

    points, gains = historique.lire(DEPART)
    assert len(gains) == 2
    assert gains[0].appli == "Chrome, profil 2", "le « ; » est retiré du libellé"
    assert gains[0].durable and not gains[1].durable
    assert gains[1].quand == DEPART + timedelta(minutes=1), "date relue à la seconde"


def test_une_ligne_abimee_ou_ancienne_est_ignoree(temps):
    historique.chemin().write_text("\n".join([
        "M;2026-11-16T11:00:00;50;40;1;2;Edge;3",        # avant 0.9.0 : sans processeur
        "M;2026-11-16T11:01:00;50;40;1;2;Edge;3;27",
        "M;2026-11-16T11:02",                             # coupée pendant l'écriture
        "G;2026-11-09T11:00:00;1;Fermeture;Vieux;100",    # trop ancienne pour la demande
    ]) + "\n", encoding="utf-8")
    points, gains = historique.lire(DEPART - timedelta(days=1))
    assert len(points) == 2, "la ligne coupée est sautée"
    assert points[0].processeur == -1 and points[1].processeur == 27
    assert gains == [], "le gain d'il y a 7 jours est hors période"


def test_la_purge_garde_7_jours(temps):
    historique.chemin().write_text(
        "G;2026-11-09T11:59:00;1;Fermeture;Trop vieux;100\nG;2026-11-09T12:01:00;1;Fermeture;Gardé;100\n",
        encoding="utf-8")
    historique.purger()
    restantes = historique.chemin().read_text(encoding="utf-8").splitlines()
    assert len(restantes) == 1 and "Gardé" in restantes[0]


def test_une_mesure_par_minute_au_format_windows(temps):
    from conftest import groupe
    e = EtatMemoire(PRESSION_ELEVEE, 38, swap_utilise_octets=2 * MO, ram_installee_octets=16 * 1024 * MO)
    historique.mesurer(e, [groupe("Safari", 900), groupe("Mail", 200)], 12)
    temps.avancer_secondes(30)
    historique.mesurer(e, [], 50)  # trop tôt : ignorée
    lignes = historique.chemin().read_text(encoding="utf-8").splitlines()
    assert lignes == [f"M;2026-11-16T12:00:00;62;38;{2 * MO};{16 * 1024 * MO};Safari;{900 * MO};12"]

# --- Journal ----------------------------------------------------------------------


def test_le_journal_garde_le_format_de_windows(temps):
    journal.ecrire("Fermé", "Safari", "3,4 Go libérés")
    temps.avancer_minutes(1)
    journal.ecrire("Démarrage", "RamWatch")
    brut = journal.chemin().read_bytes()
    assert brut.startswith(b"\xef\xbb\xbf"), "BOM UTF-8 en tête, comme sous Windows"
    assert brut.count(b"\xef\xbb\xbf") == 1, "un seul BOM malgré deux ajouts"
    assert journal.dernieres_lignes(5) == [
        "2026-11-16 12:01:00  Démarrage     RamWatch",
        "2026-11-16 12:00:00  Fermé         Safari : 3,4 Go libérés",
    ]


def test_le_journal_garde_30_jours(temps):
    journal.chemin().write_text("2026-10-17 11:59:59  Fermé         Vieux\n2026-10-17 12:00:01  Fermé         Gardé\n",
                                encoding="utf-8-sig")
    journal.purger()
    assert journal.dernieres_lignes(5) == ["2026-10-17 12:00:01  Fermé         Gardé"]
