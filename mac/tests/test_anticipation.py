"""
Tests de l'anticipation (portée de AnticipationTest.cs) : grosses tâches, taille habituelle,
enregistrement. Le temps est simulé par la fixture `temps`.
"""

import json

from conftest import MO, groupe
from ramwatch import chemins, journal
from ramwatch.anticipation import MESURES_AVANT_JUGEMENT, NOM_FICHIER, Anticipation

GO_MO = 1024


def lancement_lourd(a: Anticipation, temps, nom: str = "Xcode", mo: int = 7 * GO_MO) -> None:
    """Appli absente, puis lancée à `mo`, suivie 10 min : un lancement lourd complet."""
    a.suivre([groupe("Finder")])
    a.suivre([groupe("Finder"), groupe(nom, mo)])
    temps.avancer_minutes(10)
    a.suivre([groupe("Finder"), groupe(nom, mo)])
    a.suivre([groupe("Finder")])  # fermée : elle repart « nouvelle » au lancement suivant


def test_grosse_tache_apprise_au_troisieme_lancement_et_annoncee_au_suivant(temps):
    a = Anticipation()
    for _ in range(2):
        lancement_lourd(a, temps)
        assert not a.est_grosse_tache("Xcode")
    lancement_lourd(a, temps)
    assert a.est_grosse_tache("XCODE")  # sans la casse
    assert a.taille_attendue("xcode") == 7 * GO_MO * MO
    assert "Xcode" in journal.chemin().read_text(encoding="utf-8-sig")

    a.suivre([groupe("Finder"), groupe("Xcode", 500)])
    assert [g.nom for g in a.lancements] == ["Xcode"]
    a.suivre([groupe("Finder"), groupe("Xcode", 500)])
    assert a.lancements == []  # annoncée une seule fois


def test_un_lancement_leger_retire_un_point(temps):
    a = Anticipation()
    for _ in range(3):
        lancement_lourd(a, temps)
    assert a.est_grosse_tache("Xcode")
    lancement_lourd(a, temps, mo=500)  # léger : 3 → 2
    assert not a.est_grosse_tache("Xcode")


def test_appli_fermee_avant_dix_minutes_ne_compte_pas(temps):
    a = Anticipation()
    a.suivre([groupe("Finder")])
    a.suivre([groupe("Finder"), groupe("Xcode", 7 * GO_MO)])
    temps.avancer_minutes(5)
    a.suivre([groupe("Finder")])
    assert not a.est_grosse_tache("Xcode")
    assert a.taille_attendue("Xcode") == 0


def test_premier_releve_ne_compte_pas_comme_lancement(temps):
    a = Anticipation()
    for _ in range(3):
        lancement_lourd(a, temps)
    a.enregistrer()
    b = Anticipation()  # nouvelle instance : relit l'apprentissage
    b.suivre([groupe("Xcode", 500)])
    assert b.lancements == []


def habituer(a: Anticipation, temps, mesures: int, mo: int = GO_MO, nom: str = "Safari") -> None:
    """`mesures` relevés espacés de 5 min, appli stable à `mo`."""
    for _ in range(mesures):
        a.suivre([groupe(nom, mo)])
        temps.avancer_minutes(5)


def test_taille_inhabituelle_signalee_a_3_5_go_pas_a_2_5_go(temps):
    a = Anticipation()
    habituer(a, temps, MESURES_AVANT_JUGEMENT)
    assert a.inhabituelles([groupe("Safari", int(2.5 * GO_MO))]) == []
    resultat = a.inhabituelles([groupe("Safari", int(3.5 * GO_MO))])
    assert [(g.nom, octets) for g, octets in resultat] == [("Safari", GO_MO * MO)]


def test_rien_avant_un_jour_d_observation(temps):
    a = Anticipation()
    habituer(a, temps, MESURES_AVANT_JUGEMENT - 1)
    assert a.inhabituelles([groupe("Safari", 10 * GO_MO)]) == []


def test_la_plus_anormale_en_premier(temps):
    a = Anticipation()
    for _ in range(MESURES_AVANT_JUGEMENT):
        a.suivre([groupe("Safari", GO_MO), groupe("Mail", GO_MO)])
        temps.avancer_minutes(5)
    resultat = a.inhabituelles([groupe("Safari", 4 * GO_MO), groupe("Mail", 8 * GO_MO)])
    assert [g.nom for g, _ in resultat] == ["Mail", "Safari"]


def test_petite_appli_non_suivie(temps):
    a = Anticipation()
    habituer(a, temps, MESURES_AVANT_JUGEMENT, mo=200)
    assert a.inhabituelles([groupe("Safari", 10 * GO_MO)]) == []


def test_enregistrement_puis_relecture(temps):
    a = Anticipation()
    for _ in range(3):
        lancement_lourd(a, temps)
    # +1 : le premier relevé tombe encore dans le palier ouvert par le dernier lancement lourd.
    habituer(a, temps, MESURES_AVANT_JUGEMENT + 1)
    a.enregistrer()

    lu = json.loads(chemins.fichier(NOM_FICHIER).read_text(encoding="utf-8"))
    assert set(lu) == {"GrossesTaches", "GrossesTachesOctets", "TailleHabituelle", "NbMesures"}
    assert lu["GrossesTaches"] == {"xcode": 3}

    b = Anticipation()
    assert b.est_grosse_tache("Xcode")
    assert b.taille_attendue("Xcode") == 7 * GO_MO * MO
    assert len(b.inhabituelles([groupe("Safari", 4 * GO_MO)])) == 1


def test_enregistrement_automatique_toutes_les_30_minutes(temps):
    a = Anticipation()
    a.suivre([groupe("Finder")])
    assert not chemins.fichier(NOM_FICHIER).exists()
    temps.avancer_minutes(30)
    a.suivre([groupe("Finder")])
    assert chemins.fichier(NOM_FICHIER).exists()


def test_lit_un_fichier_ecrit_par_windows(temps):
    chemins.fichier(NOM_FICHIER).write_text(
        '{"GrossesTaches":{"Xcode":3},"GrossesTachesOctets":{"Xcode":7516192768},'
        '"TailleHabituelle":{"Safari":1073741824.0},"NbMesures":{"Safari":300}}', encoding="utf-8")
    a = Anticipation()
    assert a.est_grosse_tache("xcode")
    assert len(a.inhabituelles([groupe("safari", 4 * GO_MO)])) == 1


def test_fichier_abime_ignore_sans_planter(temps):
    for contenu in ("{pas du json", "[1, 2]", '{"GrossesTaches":"oups","NbMesures":{"A":"x"}}', ""):
        chemins.fichier(NOM_FICHIER).write_text(contenu, encoding="utf-8")
        a = Anticipation()
        assert not a.est_grosse_tache("Xcode")
        a.suivre([groupe("Finder")])
    chemins.fichier(NOM_FICHIER).write_bytes(b"\xff\xfe\x00garbage")
    assert not Anticipation().est_grosse_tache("Xcode")
