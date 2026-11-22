"""Tests des récits de ralentissement (recits.py) et du résumé quotidien (resume.py)."""

from datetime import date, datetime, timedelta

from conftest import MO

from ramwatch import historique, horloge, recits, resume
from ramwatch.historique import GainHistorique, PointHistorique
from ramwatch.seuils import ValeursSeuils

GO = 1024 * MO
RAM = 16 * GO
SEUILS = ValeursSeuils()  # orange sous 15 % libre, rouge sous 10 %
T0 = datetime(2026, 11, 16, 14, 0)


def point(minute, libre=60, appli="Google Chrome", octets=2 * GO, swap=0, quand=None):
    return PointHistorique(quand or T0 + timedelta(minutes=minute), 100 - libre, libre, swap, RAM, appli, octets, 20)


def ligne(minute, action, appli, detail=""):
    return recits.LigneJournal(T0 + timedelta(minutes=minute), action, appli, detail)


def journee(alerte: dict[int, int], fin=60, octets=None):
    """Une mesure par minute ; alerte : {minute: part libre}, le reste à 60 % libre."""
    return [point(m, alerte.get(m, 60), octets=(octets or {}).get(m, 2 * GO)) for m in range(fin)]


def un_episode(points, maintenant=None):
    trouves = recits.episodes(points, SEUILS, maintenant or T0 + timedelta(hours=2))
    assert len(trouves) == 1
    return trouves[0]


# --- Épisodes ---------------------------------------------------------------------------

def test_episode_detecte_avec_pic_et_niveau():
    e = un_episode(journee({10: 12, 11: 8, 12: 6, 13: 12}))
    assert (e.debut, e.fin) == (T0 + timedelta(minutes=10), T0 + timedelta(minutes=13))
    assert e.pic.commit == 94 and e.niveau_max == 2 and not e.en_cours
    assert e.duree == timedelta(minutes=4)


def test_a_coup_d_une_minute_ignore():
    assert recits.episodes(journee({10: 8}), SEUILS, T0 + timedelta(hours=2)) == []


def test_alertes_proches_fusionnees_eloignees_separees():
    proches = journee({10: 12, 11: 12, 19: 12, 20: 12})        # 8 min d'écart
    assert len(recits.episodes(proches, SEUILS, T0 + timedelta(hours=2))) == 1
    loin = journee({10: 12, 11: 12, 30: 12, 31: 12})          # 19 min d'écart
    assert len(recits.episodes(loin, SEUILS, T0 + timedelta(hours=2))) == 2


def test_episode_en_cours():
    pts = journee({57: 12, 58: 12, 59: 12})
    e = un_episode(pts, maintenant=T0 + timedelta(minutes=60))
    assert e.en_cours
    texte = recits.raconter(e, pts, [], [], True, T0 + timedelta(minutes=60))
    assert texte.startswith("Depuis 14 h 57 (3 min), la pression mémoire est montée jusqu'à 88 %.")


# --- Récit ------------------------------------------------------------------------------

def raconter(pts, lignes=(), gains=(), mode_auto=True):
    return recits.raconter(un_episode(pts), pts, list(lignes), list(gains), mode_auto, T0 + timedelta(hours=2))


def test_recit_complet_fermeture_par_ramwatch():
    octets = {m: (2 + m // 10) * GO for m in range(60)}  # Chrome grossit d'1 Go toutes les 10 min
    pts = journee({20: 12, 21: 8, 22: 12}, octets=octets)
    lignes = [ligne(21, "Fermeture", "Microsoft Teams", "1,8 Go, pression mémoire élevée (92 %), après préavis"),
              ligne(21.2, "Fermé", "Microsoft Teams", "1,8 Go libérés")]
    gains = [GainHistorique(T0 + timedelta(minutes=21.2), True, "Fermeture", "Microsoft Teams", int(1.8 * GO))]
    assert raconter(pts, lignes, gains) == (
        "De 14 h 20 à 14 h 23 (3 min), la pression mémoire est montée jusqu'à 92 %. "
        "Google Chrome, l'appli la plus lourde, est passé de 3,0 à 4,0 Go. "
        "RamWatch a fermé Microsoft Teams : 1,8 Go rendus.")


def test_recit_fermeture_a_la_main_et_appli_stable():
    pts = journee({20: 12, 21: 12})
    texte = raconter(pts, [ligne(21, "Fermé", "Mail", "0,6 Go libérés")])
    assert "L'appli la plus lourde était Google Chrome (2,0 Go)." in texte
    assert texte.endswith("Vous avez fermé Mail.")


def test_recit_force_a_la_main_compte_pour_l_utilisateur():
    pts = journee({20: 12, 21: 12})
    texte = raconter(pts, [ligne(21, "Forcé", "Steam", "1,0 Go libérés, fermeture forcée à la main")])
    assert texte.endswith("Vous avez fermé de force Steam.")


def test_recit_plusieurs_verbes():
    pts = journee({20: 12, 21: 12})
    lignes = [ligne(20, "Fermeture", "Teams"), ligne(20.1, "Fermé", "Teams"),
              ligne(21, "Redémarrage", "Safari"), ligne(21.1, "Redémarré", "Safari")]
    assert raconter(pts, lignes).endswith("RamWatch a fermé Teams puis redémarré Safari.")


def test_recit_refus_puis_mode_auto_coupe_puis_partie_puis_rien():
    pts = journee({20: 12, 21: 12})
    assert raconter(pts, [ligne(20, "Annulé", "Teams", "fermeture annulée")]).endswith(
        "Vous avez annulé la fermeture de Teams.")
    coupe = [ligne(-30, "Mode auto", "RamWatch", "désactivé")]
    assert raconter(pts, coupe, mode_auto=True).endswith("le mode automatique était coupé.")
    # Sans bascule notée, l'état actuel fait foi.
    assert raconter(pts, mode_auto=False).endswith("le mode automatique était coupé.")
    partie = [ligne(-5, "Partie", "Baldur's Gate 3", "jeu détecté")]
    assert raconter(pts, partie).endswith("une partie était en cours.")
    finie = partie + [ligne(-2, "Partie", "jeu", "terminée")]
    assert raconter(pts, finie).endswith("Tout est rentré dans l'ordre sans intervention.")


def test_lire_ligne_du_journal():
    li = recits.lire_ligne("2026-11-20 14:12:03  Fermé         Microsoft Teams : 1,8 Go libérés")
    assert li == recits.LigneJournal(datetime(2026, 11, 20, 14, 12, 3), "Fermé", "Microsoft Teams", "1,8 Go libérés")
    assert recits.lire_ligne("ligne écrite à la main") is None


# --- Résumé quotidien et conseil d'achat ------------------------------------------------

def jour(n, rouge=0, besoin=10 * GO, installee=RAM, minutes=600):
    return resume.Jour(date(2026, 11, 1) + timedelta(days=n), minutes, rouge, besoin, installee)


def test_resumer_une_journee():
    pts = [point(m, libre=60 if m >= 5 else 8, swap=1 * GO) for m in range(100)]
    j = resume.resumer(T0.date(), pts, SEUILS)
    assert (j.minutes, j.minutes_rouge, j.installee_octets) == (100, 5, RAM)
    # 95 mesures sur 100 à 40 % de 16 Go occupés + 1 Go de swap : le centile 95 ignore les 5 pics.
    assert j.besoin_octets == RAM * 40 // 100 + 1 * GO


def test_taille_conseillee():
    assert resume.taille_conseillee(13 * GO) == 16       # 15,6 Go avec la marge
    assert resume.taille_conseillee(21 * GO) == 32       # 25,2 Go
    assert resume.taille_conseillee(500 * GO) == 128


def test_avis_absent_avant_sept_jours():
    assert resume.avis_memoire([jour(n) for n in range(6)], "ce Mac", "Au prochain Mac") is None
    # Un jour avec moins d'une heure de mesures ne compte pas.
    assert resume.avis_memoire([jour(n, minutes=30) for n in range(10)], "ce Mac", "Au prochain Mac") is None


def test_avis_tout_va_bien():
    avis = resume.avis_memoire([jour(n) for n in range(7)], "ce Mac", "Au prochain Mac")
    assert avis == resume.Avis("Sur les 7 derniers jours, la mémoire n'a jamais manqué. 16 Go suffisent pour votre usage.", False)
    peu = resume.avis_memoire([jour(n, rouge=3) for n in range(7)], "ce Mac", "Au prochain Mac")
    assert peu.texte.startswith("Sur les 7 derniers jours, la mémoire n'a manqué que 3 min par jour.")


def test_avis_recommande_plus_de_memoire():
    jours = [jour(n, rouge=130, besoin=(21 if n == 3 else 18) * GO) for n in range(10)]
    avis = resume.avis_memoire(jours, "ce Mac", "Au prochain Mac")
    assert avis == resume.Avis(
        "Sur les 10 derniers jours, ce Mac a manqué de mémoire 2 h 10 par jour en moyenne. "
        "Vos applis demandent jusqu'à 21,0 Go pour 16 Go installés. Au prochain Mac, visez 32 Go.", True)


def test_avis_pics_courts_sans_achat():
    avis = resume.avis_memoire([jour(n, rouge=20, besoin=12 * GO) for n in range(7)], "ce Mac", "Au prochain Mac")
    assert not avis.recommande and "Ce sont des pics courts : 16 Go suffisent" in avis.texte


def test_mettre_a_jour_resume_les_jours_finis_une_seule_fois(temps):
    maintenant = horloge.maintenant()          # 16/11 à midi
    lignes = []
    for j in (3, 2, 1, 0):                     # 13, 14, 15 et aujourd'hui (non résumé)
        for m in range(90):
            quand = maintenant.replace(hour=8) - timedelta(days=j) + timedelta(minutes=m)
            lignes.append(f"M;{quand:%Y-%m-%dT%H:%M:%S};50;50;0;{RAM};Safari;{GO};10")
    historique.chemin().write_text("\n".join(lignes) + "\n", encoding="utf-8")
    resume.mettre_a_jour(SEUILS, maintenant)
    resume.mettre_a_jour(SEUILS, maintenant)
    jours = resume.lire()
    assert [j.jour.day for j in jours] == [13, 14, 15]
    assert all(j.minutes == 90 and j.besoin_octets == RAM // 2 for j in jours)


def test_recit_mise_de_cote_a_la_main_et_avant_jeu():
    pts = journee({20: 12, 21: 12})
    a_la_main = [ligne(20, "De côté", "2 applis", "3,0 Go, fermeture demandée : Teams et Mail")]
    assert raconter(pts, a_la_main).endswith("Vous avez mis de côté 2 applis.")
    # Même compte « 2 applis » pour le mode jeu : il ne doit pas faire passer le clic pour une décision de RamWatch.
    les_deux = [ligne(20, "Avant jeu", "2 applis", "2,0 Go"), *a_la_main]
    assert raconter(pts, les_deux).endswith("RamWatch a mis de côté 2 applis et vous avez mis de côté 2 applis.")
