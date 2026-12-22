"""
Tests qui demandent un vrai macOS : lecture du système et rendu de l'interface.

Ils tournent sur la CI (runner macos-latest, puce Apple) et sont sautés ailleurs. Le rendu
du panneau et de l'icône est enregistré en PNG dans RAMWATCH_CAPTURES (artefact de la CI) :
c'est ce qui permet de vérifier le dessin sans Mac sous la main. La CI rejoue ce fichier dans
chaque langue (RAMWATCH_LANGUE), avec un dossier de captures par langue.
"""

import json
import os
import struct
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

import pytest
from conftest import MO, groupe

from ramwatch import textes

macos = pytest.mark.skipif(sys.platform != "darwin", reason="lecture du système et AppKit : macOS seulement")


@pytest.fixture(autouse=True)
def langue_du_passage():
    """La langue des captures : celle que la CI demande, le français sinon (jamais celle du runner)."""
    textes.choisir(os.environ.get(textes.VARIABLE_ESSAI) or textes.REFERENCE)
    yield
    textes.choisir(textes.REFERENCE)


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


@macos
def test_les_sondes_du_diagnostic_rendent_des_valeurs_plausibles():
    import time

    from ramwatch.sondes_systeme import SondesSysteme
    sonde = SondesSysteme()
    sonde.relever(0, [])     # amorce : le disque se mesure entre deux relevés
    time.sleep(1)
    mesure = sonde.relever(0, [])
    assert mesure.disque == -1 or 0 <= mesure.disque <= 100
    assert mesure.limite in (40, 70, 100)
    assert mesure.carte == -1, "pas de carte graphique séparée sur Mac"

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

# --- Mode automatique (0.3) sur le vrai Mac ---------------------------------------------


@macos
def test_les_sondes_lisent_l_ecran_et_le_son(appkit):
    from ramwatch import sondes
    contexte = sondes.lire_contexte()
    assert isinstance(contexte.pids_sonores, set)
    assert isinstance(contexte.plein_ecran, bool)
    assert contexte.pids_fermables, "au moins le Finder ou le Dock savent « Quitter »"


@macos
def test_l_arriere_plan_de_macos_se_pose_comme_taskpolicy(capsys):
    """RamWatch doit faire exactement ce que fait « taskpolicy -b -p » de macOS.

    getpriority ne relit pas toujours l'arrière-plan d'un autre processus (0 lu sur la CI,
    alors que setpriority réussit) : on compare donc à l'outil de référence, et on affiche les
    valeurs lues pour le suivi.
    """
    import subprocess

    from ramwatch import systeme
    nous, eux = subprocess.Popen(["/bin/sleep", "30"]), subprocess.Popen(["/bin/sleep", "30"])
    try:
        assert systeme.mettre_en_arriere_plan(nous.pid), "macOS refuse l'arrière-plan"
        subprocess.run(["/usr/sbin/taskpolicy", "-b", "-p", str(eux.pid)], check=True)
        lu_nous, lu_eux = systeme.priorite_darwin(nous.pid), systeme.priorite_darwin(eux.pid)
        with capsys.disabled():
            print(f"\n  getpriority après RamWatch : {lu_nous}, après taskpolicy : {lu_eux}")
        assert lu_nous == lu_eux
        systeme.rendre_vitesse(nous.pid)
        assert systeme.priorite_darwin(nous.pid) == 0
        assert systeme.date_creation(nous.pid) > 0
    finally:
        nous.kill()
        eux.kill()


@macos
def test_un_releve_complet_passe_par_l_arbitre(appkit):
    from ramwatch.appli import creer_arbitre
    from ramwatch.avis import Avis
    from ramwatch.groupes import SuiviActivite
    from ramwatch.reglages import Reglages
    from ramwatch.systeme import LecteurProcessus, lire_etat
    reglages = Reglages()
    reglages.definir_mode_auto(True)
    arbitre = creer_arbitre(reglages, Avis(reglages), lambda: None)
    groupes = SuiviActivite().relever(LecteurProcessus().lire(), None)
    for _ in range(3):
        arbitre.surveiller(lire_etat(), groupes)
    arbitre.desactiver()


@macos
@pytest.mark.parametrize("forme", ["question", "preavis", "redemarrage", "information"])
def test_les_avis_se_dessinent(appkit, tmp_path, forme):
    from ramwatch import arbitre
    from ramwatch import format as fmt
    from ramwatch.avis import Avis
    from ramwatch.niveaux import PRESSION_ELEVEE, EtatMemoire
    from ramwatch.reglages import Reglages
    avis = Avis(Reglages({"Theme": "Sombre"}))
    g = groupe("Microsoft Teams", 1800)
    g.inactivite = timedelta(minutes=47)
    rappel = lambda r: None  # noqa: E731
    # Les phrases passent par les tables, comme dans l'appli : écrites ici en français, elles cacheraient
    # sur les images un texte resté sans traduction.
    etat = arbitre.texte_etat(EtatMemoire(PRESSION_ELEVEE, 28, 3 * 1024 * MO, 4 * 1024 * MO, 16 * 1024 * MO))
    fenetre = {
        "question": lambda: avis.question(g, etat, rappel),
        "preavis": lambda: avis.preavis(g, etat, rappel),
        "redemarrage": lambda: avis.redemarrage(
            textes.t("AviFuiteTitre", g.libelle),
            textes.t("AviFuiteTexte", g.libelle, fmt.go(800 * MO), fmt.duree(timedelta(hours=2))), rappel),
        "information": lambda: avis.information(textes.t("ArbNotifFerme", g.libelle, fmt.go(g.octets))),
    }[forme]()
    sortie = dossier_captures(tmp_path) / f"avis-{forme}.png"
    fenetre.capturer(str(sortie))
    fenetre.abandonner()
    assert sortie.stat().st_size > 3000

# --- Grande fenêtre (0.4) ---------------------------------------------------------------


class _ProcesseurFictif:
    total = 23
    recents = [10 + (i * 7) % 60 for i in range(120)]


class _ArbitreFictif:
    profil = "Création"
    libelles_en_efficacite = ["Mail"]

    def en_efficacite(self, nom):
        return nom == "Mail"

    def duree_emballe(self, nom):
        return timedelta(minutes=14) if nom == "Spotlight Helper" else timedelta(0)

    def est_grosse_tache(self, nom):
        return False

    def redemarrer(self, g):
        pass


def _fenetre_fictive(theme):
    from datetime import datetime

    from ramwatch import historique, journal, resume
    from ramwatch.appli import creer_fenetre
    from ramwatch.fermetures import SuiviFermetures
    from ramwatch.niveaux import PRESSION_ELEVEE, EtatMemoire
    from ramwatch.pages import Donnees
    from ramwatch.reglages import Reglages
    reglages = Reglages({"Theme": theme, "ModeAuto": True})
    reglages.ajouter_jamais("Mail")
    reglages.ajouter_sacrifiable("Microsoft Teams")
    reglages.basculer_avant_de_jouer("Google Chrome")
    # 23 h d'historique, une mesure par minute comme RamWatch (au-delà de 3 min, la page voit un trou
    # et coupe la courbe) : deux pics francs au-dessus de 90 %, un gain durable.
    lignes, debut = [], datetime.now() - timedelta(hours=23)
    for i in range(23 * 60):
        quand = debut + timedelta(minutes=i)
        pic = 500 <= i < 560 or 1000 <= i < 1030
        pression = 93 + i % 5 if pic else 45 + (i // 9 * 13) % 15
        lignes.append(f"M;{quand:%Y-%m-%dT%H:%M:%S};{pression};{100 - pression};"
                      f"{(2 + i // 60 % 5) * 1024 * MO};{16 * 1024 * MO};{'Google Chrome' if i < 750 else 'ComfyUI'};"
                      f"{(3 + i // 60 % 4) * 1024 * MO};{20 + (i // 7 * 11) % 30}")
    second_pic = debut + timedelta(minutes=1003)
    lignes.append(f"G;{second_pic:%Y-%m-%dT%H:%M:%S};1;Fermeture;Microsoft Teams;{1800 * MO}")
    historique.chemin().write_text("\n".join(lignes) + "\n", encoding="utf-8")
    journal.ecrire("Démarrage", "RamWatch", "version Mac 0.4.0")
    journal.ecrire("Fermé", "Microsoft Teams", "1,8 Go libérés")
    journal.ecrire("Sans réponse", "Pages", "rien n'est fermé, nouvelle demande dans 30 min au plus tôt")
    # Récits du Bilan : un refus pendant le premier pic, une fermeture par RamWatch pendant le second.
    with open(journal.chemin(), "a", encoding="utf-8") as f:
        for quand, action, appli, detail in (
                (debut + timedelta(minutes=505), "Annulé", "Pages", "fermeture annulée"),
                (second_pic - timedelta(seconds=12), "Fermeture", "Microsoft Teams", "1,8 Go, après préavis"),
                (second_pic, "Fermé", "Microsoft Teams", "1,8 Go libérés")):
            f.write(f"{quand:%Y-%m-%d %H:%M:%S}  {action:<14}{appli} : {detail}\n")
    # « Assez de mémoire ? » : dix jours résumés, au rouge 2 h 10 par jour, jusqu'à 21 Go demandés.
    resume.chemin().write_text("".join(
        f"J;{(datetime.now() - timedelta(days=j)).date().isoformat()};900;130;{(21 if j == 4 else 18) * 1024 * MO};"
        f"{16 * 1024 * MO}\n" for j in range(10, 0, -1)), encoding="utf-8")
    applis = []
    for nom, mo, coeurs, minutes in (("Google Chrome", 4200, 0.3, 0), ("ComfyUI", 3900, 1.2, 2),
                                     ("Microsoft Teams", 1800, 0.0, 47),
                                     ("Mail", 640, 0.0, 130), ("Spotlight Helper", 300, 1.0, 20), ("Notes", 210, 0.0, 300)):
        g = groupe(nom, mo, coeurs)
        g.inactivite = timedelta(minutes=minutes)
        applis.append(g)
    suivi = SuiviFermetures(lambda g: True, lambda g: None, lambda g: 1, reglages)
    donnees = Donnees(reglages=reglages, etat=EtatMemoire(PRESSION_ELEVEE, 24, 3 * 1024 * MO, 4 * 1024 * MO, 16 * 1024 * MO),
                      niveau=1, groupes=applis, processeur=_ProcesseurFictif(), arbitre=_ArbitreFictif(), suivi=suivi,
                      clair=theme == "Clair")
    return creer_fenetre(donnees)


@macos
@pytest.mark.parametrize("theme", ["Sombre", "Clair"])
def test_les_pages_de_la_grande_fenetre_se_dessinent(appkit, tmp_path, theme):
    fenetre = _fenetre_fictive(theme)
    fenetre.appliquer_theme()
    for nom in ("Accueil", "Applis", "Processeur", "Bilan", "Conseils", "Journal", "Réglages"):
        sortie = dossier_captures(tmp_path) / f"fenetre-{nom.lower().replace('é', 'e')}-{theme.lower()}.png"
        fenetre.capturer(str(sortie), nom)
        assert sortie.stat().st_size > 20000, nom
    # Le Bilan défile : une seconde capture montre les récits en entier, tout en bas.
    while fenetre.pages["Bilan"].molette(-1):
        pass
    fenetre.capturer(str(dossier_captures(tmp_path) / f"fenetre-bilan-bas-{theme.lower()}.png"), "Bilan")


@macos
def test_les_pages_vides_ne_plantent_pas(appkit, tmp_path):
    from ramwatch.appli import creer_fenetre
    from ramwatch.pages import Donnees
    from ramwatch.reglages import Reglages
    fenetre = creer_fenetre(Donnees(reglages=Reglages()))
    for nom in ("Accueil", "Applis", "Processeur", "Démarrage", "Disque", "Bilan", "Conseils", "Journal", "Réglages"):
        fenetre.capturer(str(tmp_path / f"vide-{len(nom)}.png"), nom)


def _fige(valeur):
    """Un EnFond déjà calculé, qui ne relance jamais de lecture : les captures montrent des données fixes."""
    from ramwatch.pages import EnFond
    fond = EnFond(lambda: valeur, float("inf"), valeur)
    fond.pret, fond._dernier = True, 0.0
    return fond


@macos
@pytest.mark.parametrize("theme", ["Sombre", "Clair"])
def test_les_pages_demarrage_et_disque_se_dessinent(appkit, tmp_path, theme):
    """Captures des deux pages de la 0.9 sur des données d'exemple, à comparer aux maquettes validées."""
    from datetime import datetime

    from ramwatch.applis_dormantes import AppliInstallee
    from ramwatch.entrees_demarrage import EntreeDemarrage, Source
    from ramwatch.menage_disque import ActionMenage, CategorieMenage
    from ramwatch.suivi_demarrage import CoutDemarrage, Desactivation, MesureDemarrage, SuiviDemarrage
    from ramwatch.veilleur_disque import Croissance, DonneesDisque, EspaceDisque, taille
    go = 1024 * MO
    maintenant = datetime.now()
    fenetre = _fenetre_fictive(theme)
    fenetre.appliquer_theme()

    suivi = SuiviDemarrage(None)
    d = suivi.donnees
    d.demarrages = [MesureDemarrage(maintenant - timedelta(days=10 - i), s)
                    for i, s in enumerate((50, 58, 52, 64, 55, 57, 42, 44, 39, 31))]
    d.couts = {"OneDrive": CoutDemarrage(280 * MO, 9.0), "Discord": CoutDemarrage(230 * MO, 4.0)}
    d.date_couts = maintenant
    d.desactivations = [Desactivation("AGENT_UTILISATEUR|com.logi.optionsplus", "Logi Options+",
                                      maintenant - timedelta(days=3), 420 * MO)]
    fenetre.donnees.suivi_demarrage = suivi
    fenetre.donnees.groupes += [groupe("OneDrive", 280, 0.0), groupe("Discord", 230, 0.0)]
    fenetre.donnees.groupes[-2].bundle = "/Applications/OneDrive.app"
    fenetre.donnees.groupes[-1].bundle = "/Applications/Discord.app"
    entrees = [
        EntreeDemarrage("ELEMENT_OUVERTURE|OneDrive", "OneDrive.app", "OneDrive", "Microsoft", "/Applications/OneDrive.app",
                        Source.ELEMENT_OUVERTURE),
        EntreeDemarrage("ELEMENT_OUVERTURE|Discord", "Discord.app", "Discord", "", "/Applications/Discord.app",
                        Source.ELEMENT_OUVERTURE),
        EntreeDemarrage("AGENT_MACHINE|com.adobe.ccxprocess", "com.adobe.ccxprocess", "Adobe Creative Cloud", "Adobe", "",
                        Source.AGENT_MACHINE),
        EntreeDemarrage("AGENT_UTILISATEUR|com.google.keystone.agent", "com.google.keystone.agent", "Google Updater",
                        "Google", "", Source.AGENT_UTILISATEUR),
        EntreeDemarrage("AGENT_UTILISATEUR|com.logi.optionsplus", "com.logi.optionsplus", "Logi Options+", "Logitech", "",
                        Source.AGENT_UTILISATEUR, actif=False),
        EntreeDemarrage("AGENT_MACHINE|com.kaspersky.kav", "com.kaspersky.kav", "Kaspersky", "Kaspersky", "",
                        Source.AGENT_MACHINE, protection="pilote ou sécurité"),
    ]
    dormantes = [AppliInstallee("zoom.us", "", "/Applications/zoom.us.app", 412 * MO, maintenant - timedelta(days=400),
                                maintenant - timedelta(days=210), "us.zoom.xos"),
                 AppliInstallee("Blender", "", "/Applications/Blender.app", 1200 * MO, maintenant - timedelta(days=300),
                                maintenant - timedelta(days=150), "org.blenderfoundation.blender")]
    page = fenetre.pages["Démarrage"]
    page._entrees, page._dormantes = _fige(entrees), _fige(dormantes)

    courbe = [(maintenant - timedelta(hours=h), (18 + h // 24) * go) for h in range(30 * 24, -1, -6)]
    disque = DonneesDisque(
        disques=[EspaceDisque("/", "Macintosh HD", 18 * go, 494 * go, courbe, 9)],
        dernier_parcours=maintenant, parcours_compare=maintenant - timedelta(days=7),
        grossis=[Croissance("Movies/Montages", 64 * go, 21 * go), Croissance("Downloads", 112 * go, 9 * go),
                 Croissance("Library/Caches", 9 * go, 1200 * MO)],
        recupere_ce_mois=6 * go)
    categories = [
        CategorieMenage("corbeille", textes.t("MenCorbeille"), textes.t("MenCorbeilleExpl"), textes.t("MenCorbeilleBouton"),
                        ActionMenage.RAMWATCH_VIDE, "~/.Trash", None),
        CategorieMenage("pip", textes.t("MenPip"), textes.t("MenPipExpl"), textes.t("MenPipBouton"),
                        ActionMenage.OUTIL_OFFICIEL, "", 2400 * MO, "/opt/homebrew/bin/python3"),
        CategorieMenage("npm", textes.t("MenNpm"), textes.t("MenNpmExpl"), "",
                        ActionMenage.AUCUNE, "", 1700 * MO, outil_introuvable="npm"),
        CategorieMenage("macos", textes.t("MacMenMacos"), textes.t("MacMenMacosExpl"), textes.t("MacMenMacosBouton"),
                        ActionMenage.REGLAGES, octets=None),
    ]
    page_disque = fenetre.pages["Disque"]
    page_disque._donnees_disque, page_disque._categories = _fige(disque), _fige(categories)
    page_disque._a_confirmer = "corbeille"   # la ligne dans son état de confirmation, comme la maquette
    fenetre.donnees.alerte_disque = textes.t("MacVeiPresquePlein", "Macintosh HD", taille(18 * go))

    for nom in ("Démarrage", "Disque", "Accueil"):
        sortie = dossier_captures(tmp_path) / f"fenetre-09-{nom.lower().replace('é', 'e')}-{theme.lower()}.png"
        fenetre.capturer(str(sortie), nom)
        assert sortie.stat().st_size > 20000, nom
    assert fenetre.donnees.reglages.page_disque_vue   # dessiner la page Disque autorise le parcours
    for nom in ("Démarrage", "Disque"):   # en bas de page : la troisième carte en entier
        while fenetre.pages[nom].molette(-1):
            pass
        sortie = dossier_captures(tmp_path) / f"fenetre-09-{nom.lower().replace('é', 'e')}-bas-{theme.lower()}.png"
        fenetre.capturer(str(sortie), nom)

# --- Langue et horloge lues dans macOS --------------------------------------------------

# Joué dans un processus à part : macOS lit ses préférences une fois, et accepte qu'on les
# impose en arguments (« -AppleLanguages (de-DE) »), sans toucher aux réglages de la machine.
_LECTURE = """
import json
from datetime import datetime
from Foundation import NSLocale
from ramwatch import textes
textes.detecter()
print(json.dumps({"preferees": [str(c) for c in NSLocale.preferredLanguages()][:3], "du_mac": textes.langue_du_mac(),
                  "affichee": textes.langue(), "douze_heures": textes.douze_heures_du_mac(),
                  "heure": textes.heure(datetime(2026, 1, 5, 21, 40))}, ensure_ascii=False))
"""


def _lire_macos(*arguments: str) -> dict:
    environnement = {c: v for c, v in os.environ.items() if c != textes.VARIABLE_ESSAI}
    fait = subprocess.run([sys.executable, "-c", _LECTURE, *arguments], cwd=Path(__file__).resolve().parent.parent,
                          env=environnement, capture_output=True, text=True, encoding="utf-8", timeout=60, check=False)
    assert fait.returncode == 0, fait.stderr[-4000:]
    return json.loads(fait.stdout.strip().splitlines()[-1])


@macos
def test_ce_que_detecter_lit_sur_ce_mac(capsys):
    lu = _lire_macos()
    with capsys.disabled():
        print(f"\n  detecter sur ce Mac, sans rien imposer : {lu}")
    assert lu["affichee"] in textes.LANGUES


@macos
@pytest.mark.parametrize("langue,region,affichee,heure", [
    ("fr-FR", "fr_FR", "fr", "21:40"),
    ("en-US", "en_US", "en", "9:40 PM"),
    ("en-GB", "en_GB", "en", "21:40"),
    ("de-DE", "de_DE", "de", "21:40"),
    ("es-ES", "es_ES", "es", "21:40"),
    ("it-IT", "it_IT", "it", "21:40"),
    ("pt-BR", "pt_BR", "en", "21:40"),
    ("ja-JP", "ja_JP", "en", "21:40"),
    ("pt-BR", "en_US", "en", "9:40 PM"),   # langue non traduite sur un Mac réglé à l'américaine
])
def test_detecter_suit_la_langue_et_l_horloge_de_macos(capsys, langue, region, affichee, heure):
    lu = _lire_macos("-AppleLanguages", f"({langue})", "-AppleLocale", region)
    with capsys.disabled():
        print(f"\n  macOS en {langue}, région {region} : {lu}")
    assert (lu["affichee"], lu["heure"]) == (affichee, heure)

