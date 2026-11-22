"""
Mode automatique (0.3) : protections, score, question, préavis, fermeture, vérification,
fuites et emballements, mode efficacité, mode jeu. Le système et les avis sont simulés.
"""

from datetime import timedelta

from conftest import MO, groupe

from ramwatch import arbitre as a
from ramwatch import journal
from ramwatch.anticipation import Anticipation
from ramwatch.detecteurs import DetecteurEmballes, DetecteurFuites
from ramwatch.efficacite import ModeEfficacite
from ramwatch.decote import MiseDeCote
from ramwatch.modejeu import ModeJeu
from ramwatch.niveaux import PRESSION_CRITIQUE, PRESSION_ELEVEE, PRESSION_NORMALE, EtatMemoire
from ramwatch.pilotes import GestionPilotes
from ramwatch.protections import ContexteProtections, analyser, est_categorie_jeu, est_lanceur
from ramwatch.reglages import Reglages

GO = 1024 * MO


class FauxAvis:
    """Retient les avis montrés ; le test répond à la place de l'utilisateur."""

    def __init__(self) -> None:
        self.montres, self.infos = [], []
        self.rappel = None

    def question(self, g, etat_texte, rappel):
        self.montres.append(("question", g.nom))
        self.rappel = rappel

    def preavis(self, g, etat_texte, rappel):
        self.montres.append(("préavis", g.nom))
        self.rappel = rappel

    def redemarrage(self, titre, texte, rappel):
        self.montres.append(("redémarrage", titre))
        self.rappel = rappel

    def proposition(self, g, total, rappel):
        self.montres.append(("proposition", g.nom))
        self.rappel = rappel

    def information(self, texte):
        self.infos.append(texte)

    def abandonner(self):
        self.montres.append(("abandon", ""))

    def repondre(self, reponse):
        rappel, self.rappel = self.rappel, None
        rappel(reponse)


class FauxSysteme:
    def __init__(self) -> None:
        self.contexte = ContexteProtections(premier_plan="Finder")
        self.plein = False
        self.vivants: dict[str, int] = {}
        self.fermes, self.forces, self.relances = [], [], []
        self.accepte_quitter = True

    def fermer(self, g):
        self.fermes.append(g.nom)
        return self.accepte_quitter

    def forcer(self, g):
        self.forces.append(g.nom)
        self.vivants[g.nom] = 0

    def compter_vivants(self, g):
        return self.vivants.get(g.nom, 0)


def appli(nom, go, inactif_min=60, fermable=True):
    g = groupe(nom, int(go * 1024))
    g.inactivite = timedelta(minutes=inactif_min)
    g.pid_principal = g.pids[0] = 900000 + len(nom)
    return g, fermable


def monter(applis, systeme):
    """Liste de groupes ; les applis fermables le sont pour le faux contexte."""
    groupes = []
    for g, fermable in applis:
        if fermable:
            systeme.contexte.pids_fermables.add(g.pid_principal)
        groupes.append(g)
    return groupes


def creer(reglages=None, mode_auto=True):
    r = reglages or Reglages()
    r.definir_mode_auto(mode_auto)
    s, avis = FauxSysteme(), FauxAvis()
    b = a.Branchements(s.fermer, s.forcer, s.compter_vivants, lambda chemin: s.relances.append(chemin) or True,
                       lambda: s.contexte, lambda: s.plein, avis)
    eff = ModeEfficacite(lambda pid: True, lambda pid: None, lambda: s.contexte.premier_plan, lambda pid: 1)
    arb = a.Arbitre(r, b, GestionPilotes(), Anticipation(), eff, DetecteurEmballes(lambda: None), DetecteurFuites())
    return arb, s, avis, r


TENDU = EtatMemoire(PRESSION_ELEVEE, 30)
CRITIQUE = EtatMemoire(PRESSION_CRITIQUE, 5)
CALME = EtatMemoire(PRESSION_NORMALE, 60)


def releves(arb, etat, groupes, n=2):
    for _ in range(n):
        arb.surveiller(etat, groupes)

# --- Protections -----------------------------------------------------------------------


def test_les_protections_de_macos():
    r = Reglages()
    r.ajouter_jamais("Notes")
    jeu = groupe("Baldur's Gate 3")
    jeu.chemin = "/Users/c/Library/Application Support/Steam/steamapps/common/BG3/BG3.app/Contents/MacOS/BG3"
    devant, musique, notes, steam, libre = groupe("Safari"), groupe("Music"), groupe("Notes"), groupe("Steam"), groupe("Mail")
    musique.pids = [42]
    contexte = ContexteProtections(premier_plan="safari", pids_sonores={42})
    groupes = [jeu, devant, musique, notes, steam, libre]
    analyser(groupes, r, contexte)
    assert [g.protection for g in groupes] == [
        "jeu", "au premier plan", "joue du son", "liste « jamais »", "lanceur d'un jeu en cours", None]


def test_jeux_du_mac_app_store_reconnus_par_leur_categorie():
    assert est_categorie_jeu("public.app-category.games")
    assert est_categorie_jeu("public.app-category.puzzle-games")
    assert not est_categorie_jeu("public.app-category.productivity")
    assert est_lanceur(groupe("Steam")) and est_lanceur(groupe("Microsoft AutoUpdate"))

# --- Seuils et choix ----------------------------------------------------------------------


def test_rien_tant_que_la_pression_n_est_pas_tenue_deux_releves(temps):
    arb, s, avis, r = creer()
    groupes = monter([appli("Mail", 2)], s)
    arb.surveiller(TENDU, groupes)
    assert avis.montres == [], "un seul relevé : un pic"
    arb.surveiller(CALME, groupes)
    arb.surveiller(TENDU, groupes)
    assert avis.montres == []
    arb.surveiller(TENDU, groupes)
    assert avis.montres == [("question", "Mail")]


def test_mode_automatique_coupe_ne_ferme_rien(temps):
    arb, s, avis, r = creer(mode_auto=False)
    releves(arb, CRITIQUE, monter([appli("Mail", 2)], s), 5)
    assert avis.montres == [] and s.fermes == []


def test_la_plus_sacrifiable_d_abord_et_jamais_ce_qui_est_protege(temps):
    arb, s, avis, r = creer()
    s.contexte.premier_plan = "Photoshop"
    groupes = monter([appli("Photoshop", 8), appli("Mail", 2, inactif_min=120), appli("Notes", 3, inactif_min=30),
                      appli("Petite", 0.4, inactif_min=500), appli("Récente", 6, inactif_min=5)], s)
    releves(arb, TENDU, groupes)
    # Mail : 2 Go × 120 min = 240 ; Notes : 3 × 30 = 90. Photoshop au premier plan, Petite sous 500 Mo,
    # Récente inactive depuis moins de 15 min.
    assert avis.montres == [("question", "Mail")]


def test_un_lanceur_compte_triple(temps):
    arb, s, avis, r = creer()
    releves(arb, TENDU, monter([appli("Mail", 2, 60), appli("Steam", 1, 60)], s))
    assert avis.montres == [("question", "Steam")], "1 Go × 60 × 3 = 180 contre 120"


def test_question_fermer_puis_verification(temps):
    arb, s, avis, r = creer()
    groupes = monter([appli("Mail", 2)], s)
    releves(arb, TENDU, groupes)
    avis.repondre(a.FERMER)
    assert s.fermes == ["Mail"]
    assert "Fermeture     Mail : 2,0 Go, pression mémoire élevée (70 %), accepté" in journal.dernieres_lignes(1)[0]
    temps.avancer_secondes(11)
    arb.surveiller(CALME, groupes)
    assert journal.dernieres_lignes(1)[0].endswith("Fermé         Mail : 2,0 Go libérés")
    assert avis.infos == ["Mail a été fermé : 2,0 Go libérés."]


def test_toujours_autoriser_puis_preavis_la_fois_suivante(temps):
    arb, s, avis, r = creer()
    groupes = monter([appli("Mail", 2)], s)
    releves(arb, TENDU, groupes)
    avis.repondre(a.TOUJOURS)
    assert r.est_sacrifiable("Mail")
    s.vivants["Mail"] = 0
    temps.avancer_secondes(20)
    releves(arb, TENDU, groupes)
    assert avis.montres[-1] == ("préavis", "Mail")
    avis.repondre(a.ANNULER)
    assert journal.dernieres_lignes(1)[0].endswith("Annulé        Mail : fermeture annulée")


def test_jamais_puis_pause_de_5_min_avant_une_autre_question(temps):
    arb, s, avis, r = creer()
    groupes = monter([appli("Mail", 2), appli("Notes", 1.5)], s)
    releves(arb, TENDU, groupes)
    avis.repondre(a.JAMAIS)
    assert r.est_jamais("Mail")
    temps.avancer_minutes(4)
    releves(arb, TENDU, groupes)
    assert len(avis.montres) == 1, "pas de question en rafale"
    temps.avancer_minutes(2)
    releves(arb, TENDU, groupes)
    assert avis.montres[-1] == ("question", "Notes")


def test_une_appli_qui_refuse_n_est_plus_proposee(temps):
    arb, s, avis, r = creer()
    groupes = monter([appli("Pages", 2)], s)
    r.ajouter_sacrifiable("Pages")
    releves(arb, TENDU, groupes)
    avis.repondre(a.DELAI)
    s.vivants["Pages"] = 1  # elle montre sa feuille « Enregistrer ? »
    temps.avancer_secondes(11)
    arb.surveiller(TENDU, groupes)
    assert "Résiste" in journal.dernieres_lignes(1)[0] and s.forces == [], "jamais forcée"
    temps.avancer_minutes(60)
    releves(arb, TENDU, groupes)
    assert avis.montres == [("préavis", "Pages")], "plus proposée jusqu'au redémarrage de RamWatch"


def test_pression_critique_ferme_le_lanceur_avec_un_preavis(temps):
    arb, s, avis, r = creer()
    releves(arb, CRITIQUE, monter([appli("Mail", 4), appli("Steam", 0.6, 20)], s))
    # Sans critique, Mail (240) passerait avant Steam (36) ; en critique, le lanceur sans question.
    assert avis.montres == [("préavis", "Steam")]


def test_pendant_un_jeu_seulement_l_autorise_sans_avis(temps):
    arb, s, avis, r = creer()
    s.plein = True
    r.ajouter_sacrifiable("Discord")
    groupes = monter([appli("Mail", 4), appli("Discord", 1)], s)
    releves(arb, TENDU, groupes)
    assert avis.montres == [] and s.fermes == ["Discord"]
    s.plein = False
    temps.avancer_secondes(11)
    arb.surveiller(CALME, groupes)
    assert avis.infos == ["Pendant votre partie, RamWatch a fermé : Discord."]

# --- Proposer un redémarrage -----------------------------------------------------------------


def test_une_fuite_propose_redemarrer_meme_mode_auto_coupe(temps):
    arb, s, avis, r = creer(mode_auto=False)
    g, _ = appli("Fuyarde", 0.5)
    g.bundle = "/Applications/Fuyarde.app"
    for i in range(25):
        g.octets = (500 + 20 * i) * MO
        arb.surveiller(CALME, [g])
        temps.avancer_minutes(5)
    assert avis.montres == [("redémarrage", "Fuyarde grossit sans arrêt")]
    avis.repondre(a.REDEMARRER)
    temps.avancer_secondes(11)
    arb.surveiller(CALME, [])
    assert s.relances == ["/Applications/Fuyarde.app"]
    assert journal.dernieres_lignes(1)[0].endswith("Redémarré     Fuyarde : 1,0 Go rendus")


def test_ignorer_vaut_24_h(temps):
    arb, s, avis, r = creer(mode_auto=False)
    g, _ = appli("Boucle", 1)
    g.coeurs = 1.0
    for _ in range(130):
        arb.surveiller(CALME, [g])
        temps.avancer_secondes(5)
    assert avis.montres == [("redémarrage", "Boucle fait tourner le processeur")]
    avis.repondre(a.IGNORER)
    for _ in range(10):
        arb.surveiller(CALME, [g])
        temps.avancer_secondes(5)
    assert len(avis.montres) == 1

# --- Apprentissage --------------------------------------------------------------------------


def test_trois_fermetures_a_la_main_proposent_sacrifiable_et_un_refus_est_definitif(temps):
    arb, s, avis, r = creer()
    g, _ = appli("Teams", 1)
    arb.apres_fermeture_manuelle(g, 2)
    assert avis.montres == []
    arb.apres_fermeture_manuelle(g, 3)
    avis.repondre(a.NON_MERCI)
    arb.apres_fermeture_manuelle(g, 4)
    assert avis.montres == [("proposition", "Teams")] and r.proposition_refusee("Teams")

# --- Mode efficacité ------------------------------------------------------------------------


def test_efficacite_pendant_un_jeu_puis_tout_est_rendu(temps):
    ralentis, rendus = [], []
    eff = ModeEfficacite(lambda pid: ralentis.append(pid) or True, rendus.append, lambda: "Jeu", lambda pid: 7)
    mail, _ = appli("Mail", 0.2, inactif_min=10)
    devant, _ = appli("Jeu", 4, inactif_min=0)
    eff.suivre(True, "Jeu", [mail, devant], lambda gs: None)
    assert ralentis == mail.pids, "seule l'appli inactive en arrière-plan"
    assert "Mail : mode efficacité pendant le profil Jeu" in journal.dernieres_lignes(1)[0]
    eff.suivre(False, "Bureau", [mail, devant], lambda gs: None)
    assert rendus == mail.pids
    assert "vitesse normale rendue, fin du profil Jeu" in journal.dernieres_lignes(1)[0]


def test_efficacite_rend_la_vitesse_a_une_appli_qui_se_reveille(temps):
    rendus = []
    eff = ModeEfficacite(lambda pid: True, rendus.append, lambda: None, lambda pid: 7)
    mail, _ = appli("Mail", 0.2, inactif_min=10)
    eff.suivre(True, "Création", [mail], lambda gs: None)
    mail.inactivite = timedelta(0)
    eff.suivre(True, "Création", [mail], lambda gs: None)
    assert rendus == mail.pids and not eff.concerne("Mail")

# --- Mode jeu ---------------------------------------------------------------------------------


def test_le_mode_jeu_ferme_avant_de_jouer_puis_relance(temps):
    r = Reglages()
    r.basculer_avant_de_jouer("Chrome")
    r.basculer_avant_de_jouer("Steam")
    s = FauxSysteme()
    infos = []
    de_cote = MiseDeCote(r, s.fermer, lambda chemin: s.relances.append(chemin) or True, lambda: s.contexte)
    mj = ModeJeu(de_cote, infos.append)
    chrome, _ = appli("Chrome", 3)
    steam, _ = appli("Steam", 1)
    monter([(chrome, True), (steam, True)], s)
    jeu = groupe("Hades")
    jeu.chemin = "/x/steamapps/common/Hades/Hades.app/Contents/MacOS/Hades"
    mj.suivre([chrome, steam])
    mj.suivre([chrome, steam, jeu])
    assert s.fermes == ["Chrome"], "jamais le lanceur"
    mj.suivre([steam])
    assert s.relances == ["/Applications/Chrome.app"] and infos == ["Partie terminée. Relancé : Chrome."]


# --- Mettre de côté et Reprendre (cahier § 5.11) ------------------------------------------------


def _de_cote(r, s):
    return MiseDeCote(r, s.fermer, lambda chemin: s.relances.append(chemin) or True, lambda: s.contexte)


def test_mettre_de_cote_puis_reprendre_survit_a_un_redemarrage_de_ramwatch(temps):
    r = Reglages()
    r.basculer_avant_de_jouer("Teams")
    r.basculer_avant_de_jouer("Musique")
    s = FauxSysteme()
    teams, _ = appli("Teams", 2)
    musique, _ = appli("Musique", 1)
    groupes = monter([(teams, True), (musique, True)], s)
    s.contexte.pids_sonores.add(musique.pids[0])
    dc = _de_cote(r, s)
    assert [g.nom for g in dc.candidates(groupes)] == ["Teams"], "le compte du menu exclut les protégées"
    assert dc.mettre_de_cote(groupes, "main") == ["Teams"], "jamais une appli qui joue du son"
    assert "De côté" in journal.dernieres_lignes(1)[0]
    # RamWatch quitté puis relancé : la liste est relue dans de-cote.json.
    relu = _de_cote(r, s)
    assert [a.Nom for a in relu.applis] == ["Teams"]
    assert relu.reprendre([musique], "reprise") == ["Teams"] and s.relances == ["/Applications/Teams.app"]
    assert _de_cote(r, s).applis == [], "la reprise vide le fichier"


def test_reprendre_ne_double_pas_une_appli_deja_rouverte(temps):
    r = Reglages()
    r.basculer_avant_de_jouer("Teams")
    s = FauxSysteme()
    teams, _ = appli("Teams", 2)
    dc = _de_cote(r, s)
    dc.mettre_de_cote(monter([(teams, True)], s), "main")
    assert dc.reprendre([teams], "reprise") == [] and s.relances == []


def test_une_mise_de_cote_a_la_main_n_est_pas_reprise_a_la_fin_de_la_partie(temps):
    r = Reglages()
    r.basculer_avant_de_jouer("Teams")
    r.basculer_avant_de_jouer("Chrome")
    s = FauxSysteme()
    teams, _ = appli("Teams", 2)
    chrome, _ = appli("Chrome", 3)
    dc = _de_cote(r, s)
    infos = []
    mj = ModeJeu(dc, infos.append)
    dc.mettre_de_cote(monter([(teams, True)], s), "main")
    jeu = groupe("Hades")
    jeu.chemin = "/x/steamapps/common/Hades/Hades.app/Contents/MacOS/Hades"
    mj.suivre(monter([(chrome, True)], s))
    mj.suivre([chrome, jeu])
    mj.suivre([])
    assert s.relances == [] and infos == [], "l'utilisateur garde la main sur la reprise"
    assert sorted(a.Nom for a in dc.applis) == ["Chrome", "Teams"]


def test_un_fichier_de_cote_abime_est_oublie_et_signale(temps):
    from ramwatch import chemins
    chemins.fichier("de-cote.json").write_text("{pas du json", encoding="utf-8")
    dc = _de_cote(Reglages(), FauxSysteme())
    assert dc.applis == [] and "illisible" in journal.dernieres_lignes(1)[0]
