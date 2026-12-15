"""
Tests du veilleur du disque et du ménage (cahier § 5.15) : seuil d'alerte, prédiction « plein dans
N jours », dossiers qui ont grossi, parcours du dossier personnel (dossiers protégés, iCloud, liens,
refus, pause, abandon), relevé périodique, ménage et ses commandes. Portent TestsDisque.cs, plus ce
qui est propre à macOS. Données seulement dans tmp_path ; aucun appel réel à osascript, pip ni npm.
"""

import os
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import DEPART

from ramwatch import chemins, journal, menage_disque, veilleur_disque
from ramwatch.menage_disque import ActionMenage
from ramwatch.veilleur_disque import SF_DATALESS, Croissance, ParcoursProfil, Volume, VeilleurDisque

GO, MO = 1 << 30, 1 << 20


# --- Seuil, alerte, prédiction --------------------------------------------------------------------

def test_l_alerte_tombe_sous_dix_pour_cent_ou_vingt_go_le_plus_bas_des_deux():
    seuil = veilleur_disque.sous_le_seuil
    assert seuil(18 * GO, 953 * GO)         # 18 Go sur 953 : sous 20 Go
    assert not seuil(60 * GO, 953 * GO)     # pas d'alerte, même sous 10 %
    assert seuil(6 * GO, 64 * GO)           # 6 Go sur 64 : sous 10 %
    assert not seuil(15 * GO, 64 * GO)      # au-dessus de 10 %
    assert not seuil(0, 0)                  # disque inconnu


def test_l_alerte_de_l_accueil_nomme_le_disque_et_la_place_libre():
    sous = Volume("/", "Macintosh HD", 18 * GO, 953 * GO)
    assert veilleur_disque.alerte_accueil([sous]) == "Macintosh HD presque plein · 18,0 Go libres"
    assert veilleur_disque.alerte_accueil([Volume("/", "Macintosh HD", 400 * GO, 953 * GO)]) is None
    assert veilleur_disque.alerte_accueil([]) is None
    assert veilleur_disque.alerte_accueil([Volume("/", "Petit", 400 * MO, 64 * GO)]) == "Petit presque plein · 400 Mo libres"


def test_les_tailles_se_disent_en_mo_sous_le_gigaoctet():
    assert veilleur_disque.taille(410 * MO) == "410 Mo"
    assert veilleur_disque.taille(int(1.8 * GO)) == "1,8 Go"
    assert veilleur_disque.taille(10) == "1 Mo"


def serie(fin: datetime, jours: int, libre) -> list[tuple[datetime, int]]:
    """Un point toutes les 6 h, de il y a `jours` jours jusqu'à maintenant ; libre reçoit les heures écoulées."""
    return [(fin - timedelta(hours=h), libre(h)) for h in range(jours * 24, -1, -6)]


def test_une_baisse_reguliere_predit_le_jour_ou_le_disque_sera_plein():
    # 2 Go perdus par jour, 18 Go libres aujourd'hui : plein dans 9 jours.
    points = serie(DEPART, 14, lambda h: 18 * GO + int(h / 24 * 2 * GO))
    assert veilleur_disque.jours_avant_plein(points, DEPART) == 9


def test_pas_de_prediction_si_la_place_est_stable_bruitee_ou_trop_recente():
    plein = veilleur_disque.jours_avant_plein
    assert plein(serie(DEPART, 14, lambda h: 870 * GO + (GO if h % 12 == 0 else 0)), DEPART) == -1   # stable
    assert plein(serie(DEPART, 14, lambda h: 100 * GO + ((h * 7919) % 41) * GO), DEPART) == -1       # bruit
    assert plein(serie(DEPART, 3, lambda h: 18 * GO + h * GO), DEPART) == -1                         # 3 jours seulement
    assert plein(serie(DEPART, 14, lambda h: 18 * GO - h * MO), DEPART) == -1                        # la place augmente


def test_une_baisse_trop_irreguliere_ne_predit_rien_meme_si_la_pente_est_negative():
    # 2 Go perdus par jour, mais ±20 Go de bruit : R² sous 0,7, la prédiction (43 jours) serait un hasard.
    bruitee = serie(DEPART, 14, lambda h: 100 * GO + int(h / 24 * 2 * GO) + ((h * 7919) % 41 - 20) * GO)
    assert veilleur_disque.jours_avant_plein(bruitee, DEPART) == -1


def test_la_prediction_exige_24_releves_et_sept_jours():
    baisse = lambda h: 17 * GO + int(h / 24 * 2 * GO)  # noqa: E731  (8,5 jours : loin d'un entier, donc stable)
    clairseme = [(DEPART - timedelta(days=j), baisse(j * 24)) for j in range(14, -1, -1)]  # 15 relevés seulement
    assert veilleur_disque.jours_avant_plein(clairseme, DEPART) == -1
    sept_jours = serie(DEPART, 6, baisse)  # 25 relevés mais 6 jours couverts
    assert veilleur_disque.jours_avant_plein(sept_jours, DEPART) == -1
    assert veilleur_disque.jours_avant_plein(serie(DEPART, 7, baisse), DEPART) == 9


def test_pas_de_prediction_au_dela_de_quatre_vingt_dix_jours():
    # 1 Go perdu par jour sur 500 Go libres : plein dans 500 jours, trop loin pour être dit.
    lent = serie(DEPART, 14, lambda h: 500 * GO + int(h / 24 * GO))
    assert veilleur_disque.jours_avant_plein(lent, DEPART) == -1
    assert veilleur_disque.jours_avant_plein(serie(DEPART, 14, lambda h: 80 * GO + GO // 2 + int(h / 24 * GO)), DEPART) == 81


# --- Dossiers qui ont grossi --------------------------------------------------------------------------

def test_le_sous_dossier_qui_explique_la_hausse_est_prefere_a_son_parent():
    avant = {"Movies": 50 * GO, "Movies/Montages": 43 * GO, "Downloads": 100 * GO}
    apres = {"Movies": 71 * GO, "Movies/Montages": 64 * GO, "Downloads": 109 * GO}
    g = veilleur_disque.grossis(avant, apres, 5)
    assert [x.dossier for x in g] == ["Movies/Montages", "Downloads"]
    assert g[0] == Croissance("Movies/Montages", 64 * GO, 21 * GO)


def test_un_parent_dont_la_hausse_est_eparpillee_reste_affiche():
    avant = {"Library": 10 * GO, "Library/Caches": 8 * GO, "Library/Caches/A": GO}
    apres = {"Library": 14 * GO, "Library/Caches": 12 * GO, "Library/Caches/A": 2 * GO}
    g = veilleur_disque.grossis(avant, apres, 5)
    assert [x.dossier for x in g] == ["Library/Caches"]  # Caches explique toute la hausse, A seulement le quart


def test_un_nouveau_dossier_compte_et_les_petites_hausses_non():
    g = veilleur_disque.grossis({"Documents": 5 * GO}, {"Documents": 5 * GO + 100 * MO, "ComfyUI": 12 * GO}, 5)
    assert [x.dossier for x in g] == ["ComfyUI"]


def test_pas_plus_de_cinq_dossiers_et_au_moins_500_mo():
    apres = {f"d{i}": (i + 1) * GO for i in range(8)}
    assert len(veilleur_disque.grossis({}, apres, 5)) == 5
    assert veilleur_disque.grossis({}, {"petit": 499 * MO}, 5) == []
    assert len(veilleur_disque.grossis({}, {"juste": 500 * MO}, 5)) == 1


def test_les_cles_vont_jusqu_a_trois_niveaux():
    assert veilleur_disque.ancetres("a/b/c/d/e") == ["a", "a/b", "a/b/c"]
    assert veilleur_disque.ancetres("") == []


# --- Parcours du dossier personnel --------------------------------------------------------------------

def fichier(chemin: Path, octets: int) -> Path:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_bytes(b"x" * octets)
    return chemin


class Chrono:
    """Chronomètre que les tests font avancer ; le parcours ne lit jamais la vraie horloge."""

    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


def stat_lent(chrono: Chrono, cout_s: float = 0.0, flags: dict[str, int] | None = None):
    """lire_stat de remplacement : vrai lstat, plus des drapeaux imposés par nom et un coût en temps simulé."""
    def lire(chemin: str):
        chrono.t += cout_s
        reel = os.lstat(chemin)
        return SimpleNamespace(st_size=reel.st_size, st_flags=(flags or {}).get(os.path.basename(chemin), 0))
    return lire


def espionner_scandir(monkeypatch, refus: tuple[str, ...] = (), liens: tuple[str, ...] = ()) -> list[str]:
    """Note chaque dossier ouvert ; en refuse certains (PermissionError) et fait passer certaines entrées pour des liens."""
    reel = os.scandir
    ouverts: list[str] = []

    class Lien:
        def __init__(self, entree) -> None:
            self._e, self.path, self.name = entree, entree.path, entree.name

        def is_symlink(self) -> bool:
            return True

        def is_dir(self, follow_symlinks: bool = True) -> bool:
            return self._e.is_dir(follow_symlinks=False)

        def is_file(self, follow_symlinks: bool = True) -> bool:
            return self._e.is_file(follow_symlinks=False)

    class Faux:
        def __init__(self, it) -> None:
            self._it = it

        def __enter__(self):
            return (Lien(e) if e.name in liens else e for e in self._it)

        def __exit__(self, *_) -> None:
            self._it.close()

    def faux(chemin="."):
        ouverts.append(str(chemin))
        if str(chemin) in refus:
            raise PermissionError(chemin)
        return Faux(reel(chemin))

    monkeypatch.setattr(os, "scandir", faux)
    return ouverts


def test_le_parcours_additionne_chaque_dossier_dans_ses_ancetres(tmp_path):
    fichier(tmp_path / "a" / "un.bin", 100)
    fichier(tmp_path / "a" / "b" / "deux.bin", 50)
    fichier(tmp_path / "a" / "b" / "c" / "d" / "trois.bin", 7)
    fichier(tmp_path / "racine.bin", 1000)
    tailles = veilleur_disque.mesurer(tmp_path)
    assert tailles["a"] == 157                 # a contient tout
    assert tailles["a/b"] == 57
    assert tailles["a/b/c"] == 7               # a/b/c reçoit ce qui est plus profond
    assert "a/b/c/d" not in tailles            # pas de quatrième niveau


def test_les_dossiers_proteges_par_macos_ne_sont_jamais_ouverts(tmp_path, monkeypatch):
    for protege in veilleur_disque.DOSSIERS_PROTEGES:
        fichier(tmp_path.joinpath(*protege.split("/")) / "secret" / "gros.bin", 5000)
    fichier(tmp_path / "Library" / "Caches" / "ok.bin", 40)
    fichier(tmp_path / "Documents" / "doc.bin", 10)
    ouverts = espionner_scandir(monkeypatch)

    tailles = veilleur_disque.mesurer(tmp_path)

    interdits = [str(tmp_path.joinpath(*p.split("/"))) for p in veilleur_disque.DOSSIERS_PROTEGES]
    assert not [o for o in ouverts if any(o == i or o.startswith(i + os.sep) for i in interdits)]
    assert tailles["Library"] == 40 and tailles["Documents"] == 10
    assert not any(cle.startswith(("Library/Mail", "Library/Containers", ".Trash")) for cle in tailles)


def test_un_dossier_refuse_est_saute_sans_erreur(tmp_path, monkeypatch):
    fichier(tmp_path / "ferme" / "x.bin", 500)
    fichier(tmp_path / "ouvert" / "y.bin", 30)
    espionner_scandir(monkeypatch, refus=(str(tmp_path / "ferme"),))
    assert veilleur_disque.mesurer(tmp_path) == {"ouvert": 30}


def test_les_liens_symboliques_ne_sont_pas_suivis(tmp_path, monkeypatch):
    fichier(tmp_path / "vrai" / "x.bin", 30)
    fichier(tmp_path / "lien" / "enorme.bin", 9000)  # fait passer pour un lien dans l'espion
    espionner_scandir(monkeypatch, liens=("lien",))
    assert veilleur_disque.mesurer(tmp_path) == {"vrai": 30}


def test_un_fichier_reste_dans_icloud_n_est_pas_compte(tmp_path):
    fichier(tmp_path / "Documents" / "local.bin", 100)
    fichier(tmp_path / "Documents" / "nuage.bin", 9000)
    stat = stat_lent(Chrono(), flags={"nuage.bin": SF_DATALESS})
    assert veilleur_disque.mesurer(tmp_path, lire_stat=stat) == {"Documents": 100}
    # Un autre drapeau (fichier caché par exemple) ne l'exclut pas.
    assert veilleur_disque.mesurer(tmp_path, lire_stat=stat_lent(Chrono(), flags={"nuage.bin": 0x8000})) == {"Documents": 9100}


def test_un_parcours_trop_long_est_abandonne_et_ne_rend_rien(tmp_path):
    for i in range(6):
        fichier(tmp_path / f"d{i}" / "x.bin", 10)
    chrono = Chrono()
    assert veilleur_disque.mesurer(tmp_path, chronometre=chrono, lire_stat=stat_lent(chrono, 400)) is None  # 400 s par fichier


def test_la_pause_n_entame_pas_le_budget_de_vingt_minutes(tmp_path):
    for i in range(3):
        fichier(tmp_path / f"d{i}" / "x.bin", 10)
    chrono, occupe = Chrono(), [True]
    parcours = ParcoursProfil(tmp_path, lambda: occupe[0], chrono, stat_lent(chrono, 100))
    for _ in range(5):
        chrono.t += 3600  # une heure de pause : le Mac travaille
        assert not parcours.avancer(1.0)
    assert parcours.actif_s == 0 and not parcours.abandonne
    occupe[0] = False
    while not parcours.avancer(1.0):
        pass
    assert not parcours.abandonne and parcours.tailles == {"d0": 10, "d1": 10, "d2": 10}
    assert parcours.actif_s == pytest.approx(300)  # seulement le travail effectif


def test_le_parcours_avance_par_tranches(tmp_path):
    for i in range(4):
        fichier(tmp_path / f"d{i}" / "x.bin", 10)
    chrono = Chrono()
    parcours = ParcoursProfil(tmp_path, chronometre=chrono, lire_stat=stat_lent(chrono, 2))
    appels = 0
    while not parcours.avancer(1.0):
        appels += 1
    assert appels >= 3 and sum(parcours.tailles.values()) == 40


# --- Relevé périodique ------------------------------------------------------------------------------------

def volumes(libre: int = 300 * GO):
    return lambda: [Volume("/", "Macintosh HD", libre, 500 * GO)]


def releves(temps, veilleur: VeilleurDisque, nombre: int, processeur: int = 5, jeu: bool = False) -> None:
    for _ in range(nombre):
        temps.avancer_secondes(5)
        veilleur.relever(processeur, jeu)


def lignes_csv(type_: str) -> list[list[str]]:
    texte = chemins.fichier("disque.csv").read_text(encoding="utf-8") if chemins.fichier("disque.csv").exists() else ""
    return [ligne.split(";") for ligne in texte.splitlines() if ligne.startswith(type_ + ";")]


def maison(tmp_path) -> Path:
    fichier(tmp_path / "maison" / "Documents" / "gros.bin", 200)
    return tmp_path / "maison"


def test_l_espace_est_releve_chaque_heure_au_format_de_windows(temps, tmp_path):
    v = VeilleurDisque(maison(tmp_path), volumes(), Chrono())
    v.relever(5, False)
    assert lignes_csv("E") == [["E", "2026-11-16T12:00:00", "/", str(300 * GO), str(500 * GO)]]
    releves(temps, v, 600)  # 50 min : pas encore l'heure suivante
    assert len(lignes_csv("E")) == 1
    releves(temps, v, 120)
    assert len(lignes_csv("E")) == 2


def test_le_parcours_attend_dix_minutes_puis_s_enregistre_une_fois_par_jour(temps, tmp_path, monkeypatch):
    monkeypatch.setattr(veilleur_disque, "MINI_LIGNE", 100)
    v = VeilleurDisque(maison(tmp_path), volumes(), Chrono())
    v.relever(5, False)
    releves(temps, v, 100)   # 8 min : le Mac vient de démarrer, on le laisse tranquille
    assert not v.parcours_en_cours and lignes_csv("F") == []
    releves(temps, v, 30)    # au-delà de 10 min
    assert [ligne[2:] for ligne in lignes_csv("D")] == [["Documents", "200"]]
    assert len(lignes_csv("F")) == 1
    releves(temps, v, 1000)  # 4 h de plus, le même jour : rien de nouveau
    assert len(lignes_csv("F")) == 1


def test_le_parcours_attend_que_la_page_disque_ait_ete_ouverte(temps, tmp_path, monkeypatch):
    # Le parcours fait demander à macOS l'accès à Bureau, Documents, Téléchargements : il attend la page.
    monkeypatch.setattr(veilleur_disque, "MINI_LIGNE", 100)
    vue = {"page": False}
    v = VeilleurDisque(maison(tmp_path), volumes(), Chrono(), autorise=lambda: vue["page"])
    releves(temps, v, 400)   # plus de 30 min sans visite de la page : aucun parcours
    assert not v.parcours_en_cours and lignes_csv("F") == []
    vue["page"] = True
    releves(temps, v, 1500)  # l'essai suivant (2 h plus tard au plus) lance le parcours
    assert len(lignes_csv("F")) == 1


def test_le_parcours_se_met_en_pause_si_le_mac_travaille_ou_si_un_jeu_tourne(temps, tmp_path):
    v = VeilleurDisque(maison(tmp_path), volumes(), Chrono())
    v.relever(5, False)
    releves(temps, v, 130, jeu=True)
    assert v.parcours_en_cours and lignes_csv("F") == []
    releves(temps, v, 10, processeur=51)
    assert v.parcours_en_cours and lignes_csv("F") == []
    releves(temps, v, 2, processeur=50)  # 50 % pile n'est pas « plus de 50 % »
    assert not v.parcours_en_cours and len(lignes_csv("F")) == 1


def test_un_parcours_abandonne_n_est_jamais_enregistre_et_reprend_le_lendemain(temps, tmp_path):
    racine = tmp_path / "maison"
    for i in range(8):
        fichier(racine / f"d{i}" / "x.bin", 10)
    chrono = Chrono()
    v = VeilleurDisque(racine, volumes(), chrono, stat_lent(chrono, 400))
    v.relever(5, False)
    releves(temps, v, 400)  # 33 min : largement de quoi aller au bout ou abandonner
    assert lignes_csv("D") == [] and lignes_csv("F") == []
    assert "abandonné" in journal.chemin().read_text(encoding="utf-8-sig")
    assert not v.parcours_en_cours
    releves(temps, v, 400)  # toujours le même jour : pas de nouvel essai
    assert not v.parcours_en_cours
    temps.avancer_minutes(12 * 60)  # le lendemain
    v.relever(5, False)
    assert v.parcours_en_cours


def test_le_veilleur_purge_les_vieilles_lignes_au_premier_releve(temps, tmp_path):
    fichier_csv = chemins.fichier("disque.csv")
    jour = lambda n: (DEPART - timedelta(days=n)).strftime("%Y-%m-%dT%H:%M:%S")  # noqa: E731
    fichier_csv.write_text(
        f"E;{jour(40)};/;1;2\nE;{jour(10)};/;3;4\nR;{jour(100)};pip;5\nR;{jour(500)};npm;6\nD;{jour(36)};a;7\nF;{jour(34)}\n",
        encoding="utf-8")
    VeilleurDisque(tmp_path, lambda: [], Chrono()).relever(5, False)
    gardees = fichier_csv.read_text(encoding="utf-8").splitlines()
    assert gardees == [f"E;{jour(10)};/;3;4", f"R;{jour(100)};pip;5", f"F;{jour(34)}"]


# --- Lecture pour la page ------------------------------------------------------------------------------------

def test_la_page_compare_le_dernier_parcours_a_celui_d_il_y_a_sept_jours(tmp_path):
    def jour(n: int, heure: str = "03:00:00") -> str:
        return (DEPART - timedelta(days=n)).strftime("%Y-%m-%dT") + heure

    chemins.fichier("disque.csv").write_text("\n".join([
        f"E;{jour(40)};/;1;2",                      # trop vieux pour la courbe de 30 jours
        f"E;{jour(2, '10:00:00')};/;{200 * GO};{500 * GO}",
        f"D;{jour(7)};Movies;{10 * GO}", f"D;{jour(7)};Documents;{5 * GO}", f"F;{jour(7)};300",
        f"D;{jour(4)};Movies;{12 * GO}", f"F;{jour(4)};300",                    # 3 jours d'écart : trop proche
        f"D;{jour(1)};Movies;{99 * GO}",                                       # sans ligne F : inachevé, ignoré
        f"D;{jour(0)};Movies;{25 * GO}", f"D;{jour(0)};Documents;{5 * GO}", f"F;{jour(0)};280",
        f"R;{jour(3)};pip;{3 * GO}", f"R;{jour(30)};npm;{GO}",
    ]) + "\n", encoding="utf-8")

    d = veilleur_disque.lire(volumes(18 * GO), DEPART)

    assert [(e.identifiant, e.nom, e.libre, e.total, e.alerte) for e in d.disques] == \
        [("/", "Macintosh HD", 18 * GO, 500 * GO, True)]
    assert len(d.disques[0].courbe) == 1  # la ligne de 40 jours est hors courbe
    assert d.dernier_parcours.date() == DEPART.date() and d.parcours_compare.date() == (DEPART - timedelta(days=7)).date()
    assert [(g.dossier, g.gain) for g in d.grossis] == [("Movies", 15 * GO)]
    assert d.recupere_ce_mois == 3 * GO  # le npm d'il y a 30 jours est du mois dernier


def test_avant_la_premiere_comparaison_la_page_n_a_rien_a_comparer(tmp_path):
    chemins.fichier("disque.csv").write_text(
        f"D;{DEPART:%Y-%m-%dT}03:00:00;Movies;{GO}\nF;{DEPART:%Y-%m-%dT}03:00:00;60\n", encoding="utf-8")
    d = veilleur_disque.lire(volumes(), DEPART)
    assert d.grossis == [] and d.parcours_compare == datetime.min and d.tailles == {"Movies": GO}


def test_la_courbe_donne_les_jours_avant_plein(tmp_path):
    lignes = [f"E;{(DEPART - timedelta(hours=h)):%Y-%m-%dT%H:%M:%S};/;{18 * GO + int(h / 24 * 2 * GO)};{500 * GO}"
              for h in range(14 * 24, -1, -6)]
    chemins.fichier("disque.csv").write_text("\n".join(lignes) + "\n", encoding="utf-8")
    d = veilleur_disque.lire(volumes(18 * GO), DEPART)
    assert d.disques[0].jours_avant_plein == 9


def test_un_disque_absent_n_est_pas_affiche_et_une_ligne_abimee_est_sautee(tmp_path):
    quand = f"{DEPART:%Y-%m-%dT%H:%M:%S}"
    lignes = [f"E;{quand};/Volumes/Cle;1;2", "E;pas une date;/;1;2", f"E;{quand};/;x;y"]
    chemins.fichier("disque.csv").write_text("\n".join(lignes) + "\n", encoding="utf-8")
    assert veilleur_disque.lire(lambda: [], DEPART).disques == []


def test_lire_volume_a_un_repli_sans_foundation(tmp_path):
    v = veilleur_disque.lire_volume(str(tmp_path))
    assert v is not None and v.total > 0 and 0 <= v.libre <= v.total and v.identifiant == str(tmp_path)


def test_le_volume_de_demarrage_prend_le_nom_du_lien_de_volumes(tmp_path, monkeypatch):
    (tmp_path / "Volumes" / "Mon Disque").mkdir(parents=True)
    (tmp_path / "Volumes" / "Autre").mkdir()
    espionner_scandir(monkeypatch, liens=("Mon Disque", "Autre"))
    monkeypatch.setattr(os.path, "realpath", lambda p: "/" if str(p).endswith("Mon Disque") else str(p))
    assert veilleur_disque._nom_du_volume_de_demarrage(str(tmp_path / "Volumes")) == "Mon Disque"
    assert veilleur_disque._nom_du_volume_de_demarrage(str(tmp_path / "absent")) == veilleur_disque.NOM_PAR_DEFAUT


# --- Ménage ---------------------------------------------------------------------------------------------------------

class ExecuteurMenage:
    """Faux exécuteur : note les commandes, rend un code, et peut produire un effet (vider un dossier)."""

    def __init__(self, code: int = 0, effet=None) -> None:
        self.appels: list[list[str]] = []
        self.options: list[dict] = []
        self._code, self._effet = code, effet

    def __call__(self, commande, **options):
        self.appels.append(list(commande))
        self.options.append(options)
        if self._effet and commande[0] != "xcode-select":  # la recherche de python3 ne vide rien
            self._effet(commande)
        return SimpleNamespace(returncode=self._code, stdout="", stderr="")


def outil(dossier: Path, nom: str) -> Path:
    f = fichier(dossier / nom, 10)
    f.chmod(0o755)
    return f


def accueil_avec_caches(tmp_path) -> Path:
    accueil = tmp_path / "accueil"
    fichier(accueil / ".Trash" / "vieux.pdf", 1000)
    fichier(accueil / "Library" / "Caches" / "pip" / "http" / "a", 400)
    fichier(accueil / ".npm" / "_cacache" / "b", 300)
    return accueil


def test_les_categories_presentes_sont_mesurees_et_les_vides_ecartees(tmp_path):
    accueil = accueil_avec_caches(tmp_path)
    brew = tmp_path / "brew"
    python3, npm = outil(brew, "python3"), outil(brew, "npm")
    cats = {c.id: c for c in menage_disque.mesurer(accueil, ExecuteurMenage(1), DEPART, (brew,))}
    assert list(cats) == ["corbeille", "pip", "npm", "macos"]  # pas de téléchargements anciens, pas de « temporaires »
    assert (cats["corbeille"].octets, cats["pip"].octets, cats["npm"].octets) == (1000, 400, 300)
    assert cats["macos"].octets is None and cats["macos"].action is ActionMenage.REGLAGES
    assert cats["pip"].outil == str(python3) and cats["npm"].outil == str(npm)
    assert cats["corbeille"].action is ActionMenage.RAMWATCH_VIDE


def test_une_corbeille_vide_ou_absente_n_est_pas_proposee(tmp_path):
    cats = menage_disque.mesurer(tmp_path / "accueil-vide", ExecuteurMenage(1), DEPART, ())
    assert [c.id for c in cats] == ["macos"]


def test_une_corbeille_illisible_a_une_taille_inconnue_mais_reste_proposee(tmp_path, monkeypatch):
    accueil = accueil_avec_caches(tmp_path)
    espionner_scandir(monkeypatch, refus=(str(accueil / ".Trash"),))
    corbeille = next(c for c in menage_disque.mesurer(accueil, ExecuteurMenage(1), DEPART, ()) if c.id == "corbeille")
    assert corbeille.octets is None


def test_les_telechargements_comptent_si_modification_et_arrivee_ont_plus_de_90_jours(tmp_path):
    accueil = tmp_path / "accueil"
    for nom, taille in (("vieux.dmg", 300), ("recent.zip", 50), ("retelecharge.iso", 700), ("nuage.bin", 900)):
        fichier(accueil / "Downloads" / nom, taille)
    jours = {"vieux.dmg": (200, 200), "recent.zip": (5, 5), "retelecharge.iso": (300, 10), "nuage.bin": (200, 200)}

    def stat(chemin: str):
        modifie, arrive = jours[os.path.basename(chemin)]
        return SimpleNamespace(st_size=os.lstat(chemin).st_size, st_mtime=(DEPART - timedelta(days=modifie)).timestamp(),
                               st_birthtime=(DEPART - timedelta(days=arrive)).timestamp(),
                               st_flags=SF_DATALESS if chemin.endswith("nuage.bin") else 0)

    cats = menage_disque.mesurer(accueil, ExecuteurMenage(1), DEPART, (), stat)
    telechargements = next(c for c in cats if c.id == "telechargements")
    assert telechargements.octets == 300  # le fichier récent, le re-téléchargé et celui d'iCloud sont écartés
    assert telechargements.action is ActionMenage.MONTRER_DANS_FINDER


def test_l_outil_introuvable_est_dit_par_la_categorie_sans_action(tmp_path):
    accueil = accueil_avec_caches(tmp_path)
    executeur = ExecuteurMenage(1)  # xcode-select échoue : pas de python3 système
    cats = {c.id: c for c in menage_disque.mesurer(accueil, executeur, DEPART, ())}
    assert cats["pip"].outil_introuvable == "pip" and cats["pip"].action is ActionMenage.AUCUNE and cats["pip"].bouton == ""
    assert cats["npm"].outil_introuvable == "npm" and cats["npm"].action is ActionMenage.AUCUNE
    executeur.appels.clear()
    assert menage_disque.executer(cats["pip"], executeur) == menage_disque.OUTIL_MANQUANT
    assert executeur.appels == []  # aucune commande lancée
    assert (accueil / "Library" / "Caches" / "pip" / "http" / "a").exists()


def test_python3_de_usr_bin_est_ecarte_si_xcode_select_echoue(tmp_path):
    trouver = menage_disque.trouver_outil
    assert trouver("python3", tmp_path, (), ExecuteurMenage(code=2)) is None
    sans_outil = ExecuteurMenage(code=0)
    assert trouver("python3", tmp_path, (), sans_outil) == "/usr/bin/python3"
    assert sans_outil.appels == [["xcode-select", "-p"]]

    def absent(commande, **options):
        raise FileNotFoundError(commande[0])

    assert trouver("python3", tmp_path, (), absent) is None


def test_xcode_select_n_est_pas_appele_quand_un_python3_est_deja_trouve(tmp_path):
    brew = tmp_path / "brew"
    python3 = outil(brew, "python3")
    executeur = ExecuteurMenage(code=0)
    assert menage_disque.trouver_outil("python3", tmp_path, (brew,), executeur) == str(python3)
    assert executeur.appels == []


def test_npm_ne_se_cherche_pas_dans_usr_bin(tmp_path):
    executeur = ExecuteurMenage(code=0)
    assert menage_disque.trouver_outil("npm", tmp_path, (), executeur) is None
    assert executeur.appels == []


def test_l_ordre_de_recherche_est_homebrew_puis_pyenv_puis_la_plus_recente_version_de_node(tmp_path):
    accueil, brew, local = tmp_path / "accueil", tmp_path / "brew", tmp_path / "local"
    for version in ("v9.11.2", "v20.11.0", "v18.19.1"):
        outil(accueil / ".nvm" / "versions" / "node" / version / "bin", "npm")
    outil(accueil / ".pyenv" / "shims", "python3")
    recent = accueil / ".nvm" / "versions" / "node" / "v20.11.0" / "bin" / "npm"
    shim = accueil / ".pyenv" / "shims" / "python3"
    assert menage_disque.trouver_outil("npm", accueil, (brew, local)) == str(recent)
    assert menage_disque.trouver_outil("python3", accueil, (brew, local), ExecuteurMenage(1)) == str(shim)
    outil(local, "python3")
    assert menage_disque.trouver_outil("python3", accueil, (brew, local), ExecuteurMenage(1)) == str(local / "python3")
    outil(brew, "python3")
    assert menage_disque.trouver_outil("python3", accueil, (brew, local), ExecuteurMenage(1)) == str(brew / "python3")


def test_vider_la_corbeille_passe_par_le_finder_et_mesure_le_gain(tmp_path, temps):
    accueil = accueil_avec_caches(tmp_path)

    def vide(commande):
        (accueil / ".Trash" / "vieux.pdf").unlink()

    executeur = ExecuteurMenage(effet=vide)
    corbeille = next(c for c in menage_disque.mesurer(accueil, executeur, DEPART, ()) if c.id == "corbeille")
    executeur.appels.clear()  # la recherche de python3 (xcode-select) n'est pas ce qu'on vérifie ici
    assert menage_disque.executer(corbeille, executeur) == 1000
    assert executeur.appels == [["osascript", "-e", 'tell application "Finder" to empty trash']]
    assert "1 Mo récupérés" in journal.chemin().read_text(encoding="utf-8-sig")
    assert [ligne[2:] for ligne in lignes_csv("R")] == [["corbeille", "1000"]]
    assert menage_disque.recupere_ce_mois(DEPART) == 1000


def test_une_corbeille_illisible_se_mesure_par_la_place_libre_du_disque(tmp_path, temps, monkeypatch):
    # Sans « Accès complet au disque », ~/.Trash est illisible : le gain vient du disque avant et après.
    accueil = accueil_avec_caches(tmp_path)
    corbeille = next(c for c in menage_disque.mesurer(accueil, ExecuteurMenage(), DEPART, ()) if c.id == "corbeille")
    monkeypatch.setattr(menage_disque, "taille_dossier", lambda *a, **k: None)
    libre = iter([5_000, 3_005_000])
    assert menage_disque.executer(corbeille, ExecuteurMenage(), lambda: next(libre)) == 3_000_000
    assert [ligne[2:] for ligne in lignes_csv("R")] == [["corbeille", "3000000"]]


def test_le_cache_de_pip_est_vide_par_pip_avec_le_python_trouve(tmp_path):
    accueil, brew = accueil_avec_caches(tmp_path), tmp_path / "brew"
    python3 = outil(brew, "python3")
    executeur = ExecuteurMenage(effet=lambda c: (accueil / "Library" / "Caches" / "pip" / "http" / "a").unlink())
    pip = next(c for c in menage_disque.mesurer(accueil, executeur, DEPART, (brew,)) if c.id == "pip")
    executeur.appels.clear()
    assert menage_disque.executer(pip, executeur) == 400
    assert executeur.appels == [[str(python3), "-m", "pip", "cache", "purge"]]


def test_le_cache_de_npm_est_vide_par_npm_avec_son_dossier_dans_le_path(tmp_path):
    accueil, brew = accueil_avec_caches(tmp_path), tmp_path / "brew"
    npm = outil(brew, "npm")
    executeur = ExecuteurMenage(effet=lambda c: (accueil / ".npm" / "_cacache" / "b").unlink())
    cache = next(c for c in menage_disque.mesurer(accueil, executeur, DEPART, (brew,)) if c.id == "npm")
    executeur.appels.clear()
    executeur.options.clear()
    assert menage_disque.executer(cache, executeur) == 300
    assert executeur.appels == [[str(npm), "cache", "clean", "--force"]]
    assert executeur.options[0]["env"]["PATH"].startswith(str(brew) + ":")  # npm trouve node même lancé par le Finder
    assert executeur.options[0]["timeout"] == menage_disque.DELAI_OUTIL_S


def test_un_outil_qui_ne_vide_rien_ne_note_aucun_gain(tmp_path):
    accueil, brew = accueil_avec_caches(tmp_path), tmp_path / "brew"
    outil(brew, "npm")
    executeur = ExecuteurMenage(code=1)
    cache = next(c for c in menage_disque.mesurer(accueil, executeur, DEPART, (brew,)) if c.id == "npm")
    assert menage_disque.executer(cache, executeur) == 0
    assert lignes_csv("R") == []
    assert "récupérés" not in (journal.chemin().read_text(encoding="utf-8-sig") if journal.chemin().exists() else "")


def test_reglages_et_telechargements_ouvrent_sans_rien_toucher(tmp_path):
    accueil = tmp_path / "accueil"
    vieux = fichier(accueil / "Downloads" / "vieux.dmg", 300)
    os.utime(vieux, (0, 0))
    executeur = ExecuteurMenage()
    cats = {c.id: c for c in menage_disque.mesurer(accueil, executeur, DEPART, (), lambda p: SimpleNamespace(
        st_size=300, st_mtime=0.0, st_birthtime=0.0, st_flags=0))}
    executeur.appels.clear()  # la recherche de python3 (xcode-select) n'est pas ce qu'on vérifie ici
    assert menage_disque.executer(cats["macos"], executeur) == 0
    assert menage_disque.executer(cats["telechargements"], executeur) == 0
    assert executeur.appels == [["open", "x-apple.systempreferences:com.apple.settings.Storage"],
                                ["open", str(accueil / "Downloads")]]
    assert vieux.exists() and lignes_csv("R") == []
