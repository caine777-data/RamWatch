"""Tests des conseils du bilan (conseils.py) : chaque conseil déclenché et non déclenché."""

from datetime import timedelta

from conftest import MO, groupe

from ramwatch import conseils as c
from ramwatch import horloge
from ramwatch.historique import PointHistorique

GO = 1024 * MO
RAM = 16 * GO


def point(quand, pression=50, swap=0, ram=RAM):
    return PointHistorique(quand, pression, 100 - pression, swap, ram, "Safari", 1 * GO)


def titres(points, groupes=()):
    return [x.titre for x in c.conseils(points, list(groupes))]


def test_aucune_donnee_aucun_conseil(temps):
    assert c.conseils([], []) == []


def test_ram_declenche_trois_jours_satures(temps):
    debut = horloge.maintenant()
    pts = [point(debut - timedelta(days=j), pression=92) for j in (1, 3, 5)]
    resultat = c.conseils(pts, [])
    assert [x.titre for x in resultat] == ["Prévoir plus de mémoire"]
    assert "3 jours" in resultat[0].texte


def test_ram_non_declenche_deux_jours(temps):
    debut = horloge.maintenant()
    pts = [point(debut - timedelta(days=j), pression=95) for j in (1, 2)]
    assert titres(pts) == []


def test_ram_compte_des_jours_distincts(temps):
    # Beaucoup de mesures le même jour ne font qu'un jour saturé.
    debut = horloge.maintenant()
    pts = [point(debut - timedelta(minutes=m), pression=99) for m in range(30)]
    assert titres(pts) == []


def test_ram_seuil_exact_et_en_dessous(temps):
    debut = horloge.maintenant()
    sur = [point(debut - timedelta(days=j), pression=90) for j in (1, 2, 3)]
    sous = [point(debut - timedelta(days=j), pression=89) for j in (1, 2, 3)]
    assert titres(sur) == ["Prévoir plus de mémoire"]
    assert titres(sous) == []


def test_swap_declenche_au_dessus_de_la_moitie(temps):
    pts = [point(horloge.maintenant(), swap=RAM // 2 + 1)]
    resultat = c.conseils(pts, [])
    assert [x.titre for x in resultat] == ["Le disque sert de mémoire"]
    assert "16,0 Go de RAM" in resultat[0].texte


def test_swap_non_declenche_a_la_moitie_ou_ram_inconnue(temps):
    maintenant = horloge.maintenant()
    assert titres([point(maintenant, swap=RAM // 2)]) == []
    assert titres([point(maintenant, swap=10 * GO, ram=0)]) == []


def test_swap_retient_le_pire_de_la_semaine(temps):
    maintenant = horloge.maintenant()
    pts = [point(maintenant - timedelta(days=2), swap=12 * GO), point(maintenant, swap=1 * GO)]
    assert "12,0 Go" in c.conseils(pts, [])[0].texte


def test_videur_declenche_sans_la_casse(temps):
    for nom in ("CleanMyMac X", "memory clean", "RAM BOOSTER", "Memory Diag"):
        resultat = c.conseils([], [groupe("Safari"), groupe(nom)])
        assert [x.titre for x in resultat] == ["Un outil qui vide la mémoire tourne"]
        assert nom in resultat[0].texte


def test_videur_non_declenche_pour_des_applis_ordinaires(temps):
    assert titres([], [groupe("Safari"), groupe("Mail"), groupe("Cleaner Pro Notes")]) == []


def test_ordre_des_conseils(temps):
    maintenant = horloge.maintenant()
    pts = [point(maintenant - timedelta(days=j), pression=95, swap=RAM) for j in (1, 2, 3)]
    assert titres(pts, [groupe("CleanMyMac")]) == [
        "Prévoir plus de mémoire", "Le disque sert de mémoire", "Un outil qui vide la mémoire tourne"]
