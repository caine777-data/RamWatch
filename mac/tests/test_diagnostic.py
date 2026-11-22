"""
Tests du diagnostic « ce n'est pas la mémoire » (diagnostic.py, cahier § 5.12), pendant de
TestsDiagnostic.cs : choix de la cause, résumé d'une minute, annonce de l'Accueil, épisodes et
récits hors mémoire, relecture des colonnes de l'historique, calculs purs des sondes Mac.
Les lectures du vrai système (disque, état thermique) sont dans test_macos.py.
"""

from dataclasses import replace
from datetime import datetime, timedelta

from conftest import MO, groupe

from ramwatch import diagnostic, historique, recits, sondes_systeme
from ramwatch.diagnostic import MesureInstant, SuiviCauses
from ramwatch.historique import PointHistorique
from ramwatch.seuils import ValeursSeuils

GO = 1024 * MO
SEUILS = ValeursSeuils()  # orange sous 15 % libre, rouge sous 10 %
T0 = datetime(2026, 11, 16, 14, 0)


def calme() -> MesureInstant:
    return MesureInstant(disque=5, limite=100, processeur=10)


def disque_sature(appli: str = "Spotlight") -> MesureInstant:
    return replace(calme(), disque=97, appli_disque=appli)


# --- Choix de la cause -------------------------------------------------------------------

def test_la_carte_pleine_qui_deborde_passe_avant_le_disque():
    m = replace(disque_sature(), carte=98, debordement_octets=2 * GO, appli_carte="Jeu")
    assert diagnostic.cause(m) == diagnostic.CARTE, "carte d'abord"
    m.debordement_octets = 300 * MO
    assert diagnostic.cause(m) == diagnostic.DISQUE, "pleine sans déborder : pas un ralentissement"


def test_le_bridage_dit_chaleur_ou_batterie():
    m = replace(calme(), limite=60)
    assert diagnostic.cause(m) == diagnostic.BRIDE_SECTEUR
    m.sur_batterie = True
    assert diagnostic.phrase(diagnostic.cause(m), "", False) == (
        "le processeur était bridé, sans doute par l'économie d'énergie sur batterie")
    m.limite = -1
    assert diagnostic.cause(m) == "", "compteur absent : rien"


def test_les_seuils_et_les_phrases_sont_ceux_de_windows():
    assert diagnostic.cause(replace(calme(), disque=89)) == ""
    assert diagnostic.cause(replace(calme(), processeur=90)) == diagnostic.PROCESSEUR
    assert diagnostic.cause(replace(calme(), limite=80)) == "", "80 % : pas encore bridé"
    assert diagnostic.bref(diagnostic.DISQUE, "Spotlight") == "disque saturé (Spotlight)"
    assert diagnostic.bref(diagnostic.BRIDE_SECTEUR, "") == "processeur bridé, sans doute la chaleur"
    assert diagnostic.phrase(diagnostic.DISQUE, "Spotlight", True) == "le disque est saturé, surtout par Spotlight"
    assert diagnostic.phrase(diagnostic.CARTE, "Jeu", False) == (
        "la carte graphique était pleine et débordait sur la mémoire ordinaire, surtout à cause de Jeu")


# --- Résumé d'une minute et annonce ------------------------------------------------------

def test_une_minute_retient_la_cause_majoritaire_seulement():
    suivi = SuiviCauses()
    for i in range(7):
        suivi.enregistrer(disque_sature("avp" if i == 0 else "Spotlight"), 0)
    for _ in range(5):
        suivi.enregistrer(calme(), 0)
    d = suivi.resumer_minute()
    assert d.cause == diagnostic.DISQUE, "7 relevés sur 12"
    assert d.appli == "Spotlight", "l'appli la plus fréquente"
    assert d.carte == -1
    for _ in range(5):
        suivi.enregistrer(disque_sature(), 0)
    for _ in range(7):
        suivi.enregistrer(calme(), 0)
    assert suivi.resumer_minute().cause == "", "un pic minoritaire n'est pas une cause"


def test_la_moyenne_ignore_les_releves_inconnus():
    suivi = SuiviCauses()
    suivi.enregistrer(replace(calme(), disque=-1), 0)
    suivi.enregistrer(replace(calme(), disque=40), 0)
    suivi.enregistrer(replace(calme(), disque=60), 0)
    assert suivi.resumer_minute().disque == 50
    suivi.enregistrer(replace(calme(), disque=-1), 0)
    assert suivi.resumer_minute().disque == -1, "rien de connu : inconnu"


def test_l_accueil_n_annonce_qu_apres_deux_minutes_et_memoire_au_vert(temps):
    suivi = SuiviCauses()
    suivi.enregistrer(disque_sature(), 0)
    assert suivi.annonce_en_cours is None, "trop tôt"
    temps.avancer_minutes(2)
    suivi.enregistrer(disque_sature(), 0)
    assert suivi.annonce_en_cours == "Ce n'est pas la mémoire : disque saturé (Spotlight)."
    suivi.enregistrer(disque_sature(), 1)
    assert suivi.annonce_en_cours is None, "mémoire en alerte : le disque en est la conséquence"


# --- Épisodes et récits ------------------------------------------------------------------

def avec_cause(debut: int, fin: int, cause: str, appli: str, libre: int = 60) -> list[PointHistorique]:
    """Une mesure par minute pendant une heure ; de debut à fin (minutes), la cause et la part libre donnés."""
    points = []
    for m in range(60):
        dedans = debut <= m < fin
        part_libre = libre if dedans else 60
        points.append(PointHistorique(
            T0 + timedelta(minutes=m), 100 - part_libre, part_libre, 0, 16 * GO,
            "Google Chrome", 2 * GO, 20, cause=cause if dedans else "", appli_cause=appli if dedans else ""))
    return points


def test_un_disque_sature_memoire_au_vert_se_raconte():
    points = avec_cause(20, 40, diagnostic.DISQUE, "svchost")
    maintenant = T0 + timedelta(hours=2)
    autres = recits.episodes_autres(points, SEUILS, maintenant)
    assert len(autres) == 1
    assert recits.raconter(autres[0], points, [], [], True, maintenant) == (
        "De 14 h 20 à 14 h 40 (20 min), la mémoire allait bien : le disque était saturé, surtout par svchost.")


def test_une_cause_memoire_en_alerte_n_est_pas_un_episode_autre():
    points = avec_cause(20, 40, diagnostic.DISQUE, "svchost", libre=8)
    maintenant = T0 + timedelta(hours=2)
    assert recits.episodes_autres(points, SEUILS, maintenant) == [], "c'est la mémoire"
    assert len(recits.episodes(points, SEUILS, maintenant)) == 1, "raconté comme mémoire"
    une_minute = avec_cause(20, 21, diagnostic.DISQUE, "")
    assert recits.episodes_autres(une_minute, SEUILS, maintenant) == [], "une minute : un à-coup"


# --- Relecture de l'historique -----------------------------------------------------------

def test_les_colonnes_du_diagnostic_se_relisent_et_les_anciennes_lignes_aussi(temps):
    historique.chemin().parent.mkdir(parents=True, exist_ok=True)
    historique.chemin().write_text("\n".join([
        "M;2026-11-16T11:50:00;50;60;1;2;Chrome;3;20",
        "M;2026-11-16T11:51:00;50;60;1;2;Chrome;3;20;97;100;-1;disque;Spotlight"]) + "\n", encoding="utf-8")
    points, _ = historique.lire(temps.instant - timedelta(hours=1))
    assert len(points) == 2
    assert (points[0].disque, points[0].cause) == (-1, ""), "ligne d'avant le diagnostic : inconnu"
    assert (points[1].disque, points[1].carte, points[1].appli_cause) == (97, -1, "Spotlight")


def test_la_mesure_de_la_minute_ecrit_les_cinq_colonnes(temps):
    from ramwatch.niveaux import EtatMemoire
    suivi = SuiviCauses()
    for _ in range(3):
        suivi.enregistrer(disque_sature(), 0)
    etat = EtatMemoire(pression_noyau=1, libre_pourcent=60, swap_utilise_octets=0, swap_total_octets=0,
                       ram_installee_octets=16 * GO)
    historique.mesurer(etat, [groupe("Chrome")], 20, suivi)
    points, _ = historique.lire(temps.instant - timedelta(hours=1))
    assert (points[0].disque, points[0].limite, points[0].carte) == (97, 100, -1)
    assert (points[0].cause, points[0].appli_cause) == (diagnostic.DISQUE, "Spotlight")


# --- Calculs purs des sondes Mac ----------------------------------------------------------

def test_l_occupation_du_disque_garde_le_plus_occupe_et_se_borne():
    avant = {"disk0": 1000, "disk4": 5000}
    assert sondes_systeme.occupation_disque(avant, {"disk0": 1500, "disk4": 5010}, 1000) == 50
    assert sondes_systeme.occupation_disque(avant, {"disk0": 4000, "disk4": 5010}, 1000) == 100, "borné à 100"
    assert sondes_systeme.occupation_disque(avant, {"disk0": 900, "disk4": 5000}, 1000) == 0, "compteur remis à zéro"
    assert sondes_systeme.occupation_disque(avant, {"disk9": 10}, 1000) == -1, "aucun disque en commun"
    assert sondes_systeme.occupation_disque(avant, avant, 0) == -1, "pas de temps écoulé"


def test_l_etat_thermique_devient_une_limite_dans_l_echelle_de_windows():
    limites = [sondes_systeme.limite_depuis_etat_thermique(e) for e in (0, 1, 2, 3)]
    assert limites == [100, 100, 70, 40]
    assert diagnostic.cause(MesureInstant(limite=70)) == diagnostic.BRIDE_SECTEUR
    assert diagnostic.cause(MesureInstant(limite=100)) == ""


def test_le_plus_gros_ecrivain_ignore_les_processus_nouveaux():
    avant = {(10, 1): 100, (11, 1): 100}
    apres = {(10, 1): 150, (11, 1): 900, (12, 1): 10_000, (10, 2): 5_000}
    assert sondes_systeme.plus_gros_ecrivain(avant, apres) == 11
    assert sondes_systeme.plus_gros_ecrivain(avant, avant) is None


def test_la_sonde_amorce_puis_nomme_l_appli_du_disque():
    horloge_s = [0.0]
    temps = [{"disk0": 0}, {"disk0": 950}, {"disk0": 1900}]
    octets = [{(900000, 1): 0}, {(900000, 1): 10 * MO}]
    sonde = sondes_systeme.SondesSysteme(lambda: temps.pop(0), lambda: octets.pop(0), lambda: 100,
                                         lambda: horloge_s[0])
    chrome = groupe("Google Chrome", coeurs=0.2)
    premier = sonde.relever(10, [chrome])
    assert premier.disque == -1 and premier.limite == 100 and premier.carte == -1 and not premier.sur_batterie
    horloge_s[0] = 1.0
    deuxieme = sonde.relever(10, [chrome])
    assert deuxieme.disque == 95 and deuxieme.appli_disque == "", "premier relevé saturé : amorce"
    horloge_s[0] = 2.0
    troisieme = sonde.relever(10, [chrome])
    assert troisieme.disque == 95 and troisieme.appli_disque == "Google Chrome"


def test_l_appli_du_processeur_demande_un_demi_coeur():
    assert sondes_systeme.appli_du_processeur([groupe("Mail", coeurs=0.4)]) == ""
    assert sondes_systeme.appli_du_processeur([groupe("Mail", coeurs=0.4), groupe("Xcode", coeurs=2.0)]) == "Xcode"
    assert sondes_systeme.appli_du_processeur([]) == ""
