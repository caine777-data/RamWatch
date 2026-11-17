"""
Applis emballées et fuites de mémoire, portés de windows/tests/TestsDetecteurs.cs.
Le temps est simulé : 10 min de relevés passent en un instant.
"""

from datetime import timedelta

from conftest import MO, groupe

from ramwatch.detecteurs import DetecteurEmballes, DetecteurFuites

RELEVE_S = 5  # un relevé toutes les 5 s, comme dans l'appli
PALIERS = 25  # 24 intervalles de 5 min = les 2 h exigées


def relever(d, groupes, minutes, temps):
    """Fait passer des relevés identiques pendant la durée donnée."""
    s = 0.0
    while s < minutes * 60:
        d.enregistrer(groupes)
        temps.avancer_secondes(RELEVE_S)
        s += RELEVE_S
    d.enregistrer(groupes)

# --- Emballés ---------------------------------------------------------------------


def test_signale_apres_10_min_a_un_coeur_en_arriere_plan(temps):
    d = DetecteurEmballes(lambda: "Finder")
    groupes = [groupe("boucle", coeurs=1.0)]
    relever(d, groupes, 9.5, temps)
    assert d.emballes(groupes) == [], "à 9 min 30, pas encore emballée"
    relever(d, groupes, 0.5, temps)
    assert len(d.emballes(groupes)) == 1, "à 10 min, emballée"


def test_un_seul_releve_sous_le_seuil_remet_a_zero(temps):
    d = DetecteurEmballes(lambda: None)
    g = groupe("boucle", coeurs=1.0)
    relever(d, [g], 8, temps)
    g.coeurs = 0.5  # un instant de répit : ce n'était pas une boucle sans fin
    d.enregistrer([g])
    g.coeurs = 1.0
    relever(d, [g], 8, temps)
    assert d.emballes([g]) == [], "16 min au total mais interrompues"
    assert d.duree("boucle") < timedelta(minutes=9), "le compteur est reparti de l'interruption"


def test_l_appli_au_premier_plan_n_est_jamais_emballee(temps):
    d = DetecteurEmballes(lambda: "Blender")
    groupes = [groupe("blender", coeurs=4.0)]
    relever(d, groupes, 30, temps)
    assert d.emballes(groupes) == [], "un rendu qu'on regarde est voulu (nom comparé sans la casse)"


def test_sous_0_9_coeur_rien_n_est_compte(temps):
    d = DetecteurEmballes(lambda: None)
    relever(d, [groupe("sync", coeurs=0.89)], 30, temps)
    assert d.duree("sync") == timedelta(0)


def test_un_trou_de_plus_de_2_min_efface_tout(temps):
    d = DetecteurEmballes(lambda: None)
    groupes = [groupe("boucle", coeurs=1.0)]
    relever(d, groupes, 8, temps)
    temps.avancer_minutes(5)  # Mac en veille : on ne sait pas ce qui s'est passé
    relever(d, groupes, 3, temps)
    assert d.emballes(groupes) == [], "la veille ne compte pas comme du calcul"


def test_oublier_repart_de_zero_et_la_plus_ancienne_passe_en_premier(temps):
    d = DetecteurEmballes(lambda: None)
    ancienne, recente = groupe("ancienne", coeurs=1.0), groupe("recente", coeurs=0)
    groupes = [recente, ancienne]
    relever(d, groupes, 3, temps)
    recente.coeurs = 1.0
    relever(d, groupes, 12, temps)
    emballes = d.emballes(groupes)
    assert [g.nom for g in emballes] == ["ancienne", "recente"]
    d.oublier("ancienne")  # redémarrée par l'utilisateur
    assert d.duree("ancienne") == timedelta(0)

# --- Fuites -----------------------------------------------------------------------


def noter(d, g, tailles, temps):
    """Note une série de tailles (en Mo), une toutes les 5 min."""
    for mo in tailles:
        g.octets = mo * MO
        d.enregistrer([g])
        temps.avancer_minutes(5)


def serie(depart, pas):
    tailles = [depart]
    for i in range(1, PALIERS):
        tailles.append(tailles[-1] + pas(i))
    return tailles


def test_croissance_reguliere_de_480_mo_en_2_h_est_une_fuite(temps):
    d, g = DetecteurFuites(), groupe("fuyarde")
    noter(d, g, serie(500, lambda i: 20), temps)
    fuites = d.fuites([g])
    assert len(fuites) == 1
    assert fuites[0].croissance_octets == 480 * MO


def test_monter_puis_redescendre_n_est_pas_une_fuite(temps):
    # +60 puis -20 en alternance : +480 Mo au total, mais seulement 12 hausses sur 24.
    d, g = DetecteurFuites(), groupe("cache")
    noter(d, g, serie(500, lambda i: 60 if i % 2 == 1 else -20), temps)
    assert d.fuites([g]) == []


def test_moins_de_300_mo_en_2_h_n_est_pas_une_fuite(temps):
    d, g = DetecteurFuites(), groupe("lente")
    noter(d, g, serie(500, lambda i: 12), temps)  # 288 Mo
    assert d.fuites([g]) == []


def test_il_faut_2_h_completes_d_observation(temps):
    d, g = DetecteurFuites(), groupe("fuyarde")
    noter(d, g, serie(500, lambda i: 40)[:-1], temps)  # 1 h 55 seulement
    assert d.fuites([g]) == []


def test_les_releves_plus_rapproches_que_5_min_sont_ignores(temps):
    # Un relevé toutes les minutes pendant 2 h ne remplit que 24 paliers de 5 min : pas 120.
    d, g = DetecteurFuites(), groupe("fuyarde")
    for minute in range(119):
        g.octets = (500 + 5 * minute) * MO
        d.enregistrer([g])
        temps.avancer_minutes(1)
    assert d.fuites([g]) == []


def test_une_appli_fermee_repart_de_zero(temps):
    d, g = DetecteurFuites(), groupe("fuyarde")
    tailles = serie(500, lambda i: 20)
    noter(d, g, tailles[:20], temps)
    d.enregistrer([])  # fermée à ce palier
    temps.avancer_minutes(5)
    noter(d, g, tailles[20:], temps)
    assert d.fuites([g]) == []
