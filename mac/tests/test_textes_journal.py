"""
Le journal reste en français ; textes_journal le redit dans la langue affichée.

Les lignes essayées sortent du vrai code (arbitre, pilotes, mise de côté, disque...), avec de faux
accès au système. Une langue d'essai entoure chaque phrase de crochets : ce qui reste hors des
crochets n'a pas été traduit.
"""

import ast
import re
from datetime import timedelta
from pathlib import Path

import pytest
from conftest import DEPART, MO, groupe
from test_arbitre import FauxSysteme, appli, creer, monter

from ramwatch import arbitre as a
from ramwatch import (
    entrees_demarrage,
    journal,
    menage_disque,
    suivi_demarrage,
    textes,
    textes_journal,
    veilleur_disque,
)
from ramwatch.anticipation import Anticipation
from ramwatch.decote import FICHIER, MiseDeCote
from ramwatch.detecteurs import Fuite
from ramwatch.efficacite import ModeEfficacite
from ramwatch.fermetures import SuiviFermetures
from ramwatch.langues import fr as francais
from ramwatch.modejeu import ModeJeu
from ramwatch.niveaux import PRESSION_ELEVEE, EtatMemoire
from ramwatch.pilotes import GestionPilotes, PiloteComfyUI, PiloteDemons, PiloteOllama
from ramwatch.reglages import Reglages

GO = 1024 * MO
CODE = "zz"   # la langue d'essai
TENDU = EtatMemoire(PRESSION_ELEVEE, 30)


def langue_essai(monkeypatch):
    """Passe l'appli dans la langue à crochets, pour la durée de l'essai."""
    monkeypatch.setitem(textes.LANGUES, CODE, {cle: f"[{texte}]" for cle, texte in francais.TABLE.items()})
    monkeypatch.setattr(textes, "_langue", CODE)


def hors_crochets(texte: str) -> str:
    """Ce qui n'est entouré d'aucun crochet (les crochets s'emboîtent : on les retire de l'intérieur)."""
    avant = None
    while avant != texte:
        avant, texte = texte, re.sub(r"\[[^\[\]]*\]", "", texte)
    return texte


def assert_redit(dit: str, stocke: str) -> None:
    """Toute la chaîne est passée par la table : seuls restent les séparateurs de valeurs."""
    assert dit != stocke, f"pas reconnu : {stocke!r}"
    assert re.fullmatch(r"(, )*", hors_crochets(dit)), f"à moitié traduit : {stocke!r} -> {dit!r}"


# --- Lignes produites par le code -------------------------------------------------------------

@pytest.fixture
def lignes(monkeypatch):
    """(action, appli, détail) de tout ce que le code écrit au journal pendant l'essai."""
    notees = []
    ecrire = journal.ecrire

    def noter(action, nom, detail=""):
        notees.append((action, nom, detail))
        ecrire(action, nom, detail)

    monkeypatch.setattr(journal, "ecrire", noter)
    return notees


class FauxDetecteur:
    """Détecteur de fuites ou d'emballements qui rend ce qu'on lui donne."""

    def __init__(self, trouves=()):
        self.trouves = list(trouves)

    def fuites(self, _groupes):
        return self.trouves

    def emballes(self, _groupes):
        return self.trouves

    def duree(self, _nom):
        return timedelta(minutes=75)

    def oublier(self, _nom):
        pass


def scene_arbitre(temps):
    arb, s, avis, r = creer()
    mail, _ = appli("Mail", 2)
    for reponse in (a.FERMER, a.TOUJOURS, a.JAMAIS, a.SANS_REPONSE):
        arb._montrer_question(mail, TENDU)
        avis.repondre(reponse)
    for reponse in (a.DELAI, a.ANNULER):
        arb._montrer_preavis(mail, TENDU)
        avis.repondre(reponse)
    arb._fermer(mail, TENDU, textes.fr("JdCtxSansPreavis"))

    # macOS ne transmet pas la demande : une appli reste, un lanceur est forcé.
    s.accepte_quitter = False
    arb._fermer(mail, TENDU, textes.fr("JdCtxAccepte"))
    steam, _ = appli("Steam", 1)
    arb._fermer(steam, TENDU, textes.fr("JdCtxAccepte"))
    s.accepte_quitter = True

    # Vérifications : partie, restée, lanceur resté.
    arb._verifications.clear()
    teams, _ = appli("Teams", 2)
    resistante, _ = appli("Pages", 1)
    lanceur, _ = appli("Battle.net", 1)
    for g in (teams, resistante, lanceur):
        arb._fermer(g, TENDU, textes.fr("JdCtxAccepte"))
    s.vivants.update({"Pages": 1, "Battle.net": 1})
    temps.avancer_secondes(11)
    arb._traiter_verifications()

    arb._signaler_anticipation(TENDU, True)
    arb._preparer(mail, [mail])

    # Les trois profils, avec et sans appli nommée au travail.
    arb._jeu_en_cours = True
    arb._choisir_profil([])
    arb._jeu_en_cours = False
    arb._derniere_creation = temps.instant
    arb._choisir_profil([])
    temps.avancer_minutes(10)
    arb._choisir_profil([])
    arb._anticipation.est_grosse_tache = lambda _nom: True
    travailleuse, _ = appli("Blender", 8, inactif_min=0)
    arb._choisir_profil([travailleuse])
    del arb._anticipation.est_grosse_tache

    arb._fuites = FauxDetecteur([Fuite(mail, 2 * GO, timedelta(hours=2))])
    arb._proposer_redemarrage([mail])
    avis.repondre(a.IGNORER)
    arb._fuites = FauxDetecteur()
    arb._anticipation.inhabituelles = lambda _groupes: [(teams, 1 * GO)]
    arb._proposer_redemarrage([teams])
    avis.repondre(a.IGNORER)
    arb._anticipation.inhabituelles = lambda _groupes: []
    boucle, _ = appli("Boucle", 1)
    arb._emballes = FauxDetecteur([boucle])
    arb._proposer_redemarrage([boucle])
    avis.repondre(a.REDEMARRER)
    temps.avancer_secondes(11)
    arb._traiter_verifications()

    # Redémarrage qui échoue de trois façons.
    arb.redemarrer(resistante)
    temps.avancer_secondes(11)
    arb._traiter_verifications()
    arb._b.relancer = lambda _chemin: False
    arb.redemarrer(teams)
    temps.avancer_secondes(11)
    arb._traiter_verifications()
    s.accepte_quitter = False
    arb.redemarrer(mail)

    fidele, _ = appli("Notes", 1)
    arb.apres_fermeture_manuelle(fidele, 3)
    avis.repondre(a.AUTORISER)


def scene_apprentissage(temps):
    appris = Anticipation()
    lourde, _ = appli("Blender", 7)
    for _ in range(3):
        appris.suivre([])
        appris.suivre([lourde])
        temps.avancer_minutes(11)
        appris.suivre([lourde])


def scene_mise_de_cote(temps):
    r = Reglages()
    s = FauxSysteme()
    applis = [appli(nom, 1) for nom in ("Teams", "Mail", "Chrome", "Slack", "Notion")]
    musique, muette = appli("Musique", 1), appli("Vieux", 1, fermable=False)
    for g, _ in [*applis, musique, muette]:
        r.basculer_avant_de_jouer(g.nom)
    groupes = monter([*applis, musique, muette], s)
    s.contexte.pids_sonores.add(musique[0].pids[0])
    de_cote = MiseDeCote(r, s.fermer, lambda chemin: "Slack" not in chemin, lambda: s.contexte)
    de_cote.mettre_de_cote(groupes, "main")
    de_cote.reprendre([], textes.fr("JdApresPartie"))
    de_cote.mettre_de_cote([applis[0][0]], "jeu")

    # Fichier abîmé : la liste est oubliée, et le journal le dit.
    from ramwatch import chemins
    chemins.fichier(FICHIER).write_text("{", encoding="utf-8")
    MiseDeCote(r, s.fermer, lambda _chemin: True, lambda: s.contexte)


def scene_efficacite(temps):
    eff = ModeEfficacite(lambda _pid: True, lambda _pid: None, lambda: None, lambda _pid: 7)
    applis = []
    for i, nom in enumerate(("Mail", "Teams", "Slack", "Notion", "Discord")):
        g, _ = appli(nom, 0.2, inactif_min=10)
        g.pids = [800000 + i]
        applis.append(g)
    eff.suivre(True, "Jeu", applis[:1], lambda _groupes: None)
    eff.tout_retablir("fin du profil Jeu")
    eff.suivre(True, "Création", applis, lambda _groupes: None)
    eff.tout_retablir("mode automatique coupé ou RamWatch arrêté")


def scene_demarrage(temps):
    class Retour:
        def __init__(self, code):
            self.returncode, self.stdout = code, ""

    entree = entrees_demarrage.EntreeDemarrage("c", "org.x", "Dropbox", "", "",
                                               entrees_demarrage.Source.AGENT_UTILISATEUR)
    for actif, code in ((False, 0), (True, 0), (False, 1)):
        entrees_demarrage.basculer(entree, actif, lambda *_a, **_k: Retour(code), uid=1)

    for processeur, tours in ((5, 40), (90, 130)):
        suivi = suivi_demarrage.SuiviDemarrage(temps.instant, nb_coeurs=8)
        for _ in range(tours):
            temps.avancer_secondes(5)
            suivi.relever(processeur, -1, [], False)


def scene_panneau(temps):
    s = FauxSysteme()
    suivi = SuiviFermetures(s.fermer, s.forcer, s.compter_vivants, Reglages())
    partie, _ = appli("Mail", 2)
    restee, _ = appli("Pages", 1)
    s.vivants["Pages"] = 1
    suivi.demander(partie)
    suivi.demander(restee)
    temps.avancer_secondes(11)
    suivi.avancer()
    suivi.forcer(restee)


def scene_mode_jeu(temps):
    r = Reglages()
    s = FauxSysteme()
    mode = ModeJeu(MiseDeCote(r, s.fermer, lambda _chemin: True, lambda: s.contexte), lambda _texte: None)
    jeu = groupe("Hades")
    jeu.chemin = "/x/steamapps/common/Hades/Hades.app/Contents/MacOS/Hades"
    mode.suivre([jeu])
    mode.suivre([])


def scene_pilotes(temps):
    demons = PiloteDemons(lire_ligne=lambda _pid: "org.gradle.launcher.daemon.bootstrap.GradleDaemon",
                          lire_cpu=lambda _pid: 1.0, lire_octets=lambda _pid: 500 * MO, arreter=lambda _pid: True)
    java = groupe("java")
    for pids in ([11], [11, 12]):
        java.pids = pids
        demons.actualiser([java], True)
        temps.avancer_minutes(20)
        demons.liberer([java])
        gestion = GestionPilotes(demons)
        gestion._etats[0].avant_octets = 2 * GO
        gestion._etats[0].mesure = temps.instant
        gestion.suivre([java], False)
        gestion.suivre([java], True)
    for pilote in (PiloteComfyUI(lanceur=lambda _travail: None), PiloteOllama(lanceur=lambda _travail: None)):
        gestion = GestionPilotes(pilote)
        gestion._etats[0].avant_octets = 2 * GO
        gestion._etats[0].mesure = temps.instant
        gestion.suivre([], True)


def scene_disque(temps, monkeypatch, tmp_path):
    for identifiant in ("corbeille", "pip", "npm"):
        dossier = tmp_path / identifiant
        dossier.mkdir()
        (dossier / "vieux.bin").write_bytes(b"x" * (3 * MO))
        categorie = menage_disque.CategorieMenage(identifiant, "nom affiché", "", "",
                                                  menage_disque.ActionMenage.OUTIL_OFFICIEL, str(dossier),
                                                  outil="/x/outil")
        menage_disque.executer(categorie, lambda *_a, **_k: (dossier / "vieux.bin").unlink())

    class Abandonne:
        abandonne = True

        def avancer(self, _tranche):
            return True

    veilleur = veilleur_disque.VeilleurDisque(tmp_path, lambda: [])
    veilleur._parcours = Abandonne()
    veilleur._avancer_parcours(DEPART)


def jouer_tout(temps, monkeypatch, tmp_path):
    for scene in (scene_arbitre, scene_apprentissage, scene_mise_de_cote, scene_efficacite, scene_demarrage,
                  scene_panneau, scene_mode_jeu, scene_pilotes):
        scene(temps)
    scene_disque(temps, monkeypatch, tmp_path)


# Phrases de la colonne « appli » ; tout le reste y est un nom, qui ne change pas.
PHRASES_APPLI = {"Mémoire", "jeu", "Mise de côté", "Démons Java", "Corbeille", "Cache de pip", "Cache de npm",
                 "Jeu", "Création", "Bureau"}
COMPTE = re.compile(r"\d+ applis?( en arrière-plan)?")


def test_toutes_les_lignes_ecrites_par_le_code_sont_redites(temps, monkeypatch, tmp_path, lignes):
    jouer_tout(temps, monkeypatch, tmp_path)
    actions = {action for action, _, _ in lignes}
    # Chaque action que le code Mac sait écrire est passée au moins une fois.
    assert actions >= {
        "Appris", "Anticipation", "Profil", "Préparation", "Autorisé", "Jamais", "Sans réponse", "Annulé",
        "Fermeture", "Forcé", "Non fermé", "Fermé", "Résiste", "Fuite", "Inhabituel", "Emballé", "Ignoré",
        "Non redémarré", "Redémarrage", "Redémarré", "Non relancé", "Gardé", "Avant jeu", "De côté", "Relancé",
        "Échec", "Efficacité", "Démarrage", "Ménage du disque", "Veilleur du disque", "Partie", "Libéré"}

    langue_essai(monkeypatch)
    for action, nom, detail in lignes:
        assert_redit(textes_journal.nom_action(action), action)
        if nom in PHRASES_APPLI or COMPTE.fullmatch(nom):
            assert_redit(textes_journal.nom_appli(nom), nom)
        else:
            assert textes_journal.nom_appli(nom) == nom
        if detail:
            assert_redit(textes_journal.nom_detail(detail), detail)


def test_les_quatre_prefixes(temps, monkeypatch, lignes):
    scene_arbitre(temps)
    langue_essai(monkeypatch)
    assert textes_journal.nom_action("Fermé") == "[Fermé]"
    assert textes_journal.nom_profil("Création") == "[Création]"
    assert textes_journal.nom_appli("Mémoire") == "[Mémoire]"
    assert textes_journal.nom_detail("2,0 Go libérés") == "[[2[,]0 Go] libérés]"
    # Sur une ligne « Profil », la colonne « appli » porte le profil.
    assert textes_journal.nom_appli("Bureau") == "[Bureau]"


def test_les_noms_passent_tels_quels_et_la_fin_des_listes_est_redite(monkeypatch):
    langue_essai(monkeypatch)
    # Une appli qui porte le nom d'une phrase garde son nom.
    assert textes_journal.nom_detail("Bureau travaille : elle est protégée") == "[Bureau travaille : elle est protégée]"
    dit = textes_journal.nom_detail("410 Mo, fermeture demandée : Mail, Teams, Slack et 2 autres")
    assert dit == "[[410 Mo], fermeture demandée : [Mail, Teams, Slack et 2 autres]]"
    assert textes_journal.nom_detail("version Mac 0.9.0") == "[version Mac 0.9.0]"


@pytest.mark.parametrize("detail", [
    "une phrase inconnue",
    "3,0 Go, message inconnu",
    "1,8 Go libérés, et autre chose",
    "2,0 Go, pression mémoire élevée (70 %), raison nouvelle",
    "hausse rapide : pression inconnue au bataillon",
    "mode efficacité pendant le profil Vacances",
    "1,0 Go rendus, mécanisme inconnu",
    "Mail et 2 autres",
])
def test_une_ligne_inconnue_ou_a_moitie_connue_reste_entiere_en_francais(monkeypatch, detail):
    langue_essai(monkeypatch)
    assert textes_journal.nom_detail(detail) == detail
    assert textes_journal.nom_action("Nouveauté") == "Nouveauté"
    assert textes_journal.nom_appli("Safari") == "Safari"


def test_en_francais_rien_ne_change(temps, monkeypatch, tmp_path, lignes):
    jouer_tout(temps, monkeypatch, tmp_path)
    for action, nom, detail in lignes:
        assert textes_journal.nom_action(action) == action
        assert textes_journal.nom_appli(nom) == nom
        assert textes_journal.nom_detail(detail) == detail


# --- Complétude des tables --------------------------------------------------------------------

@pytest.mark.parametrize("cle", sorted(c for c in francais.TABLE if c.startswith(("Act", "Prof", "Ja", "Jd"))))
def test_chaque_phrase_du_journal_se_reconnait(monkeypatch, cle):
    libres = textes_journal.TROUS_LIBRES.get(cle, set())
    trous = sorted({int(n) for n in re.findall(r"\{(\d+)\}", francais.TABLE[cle])})
    stocke = textes.fr(cle, *["Mail" if n in libres else "3" for n in trous])
    langue_essai(monkeypatch)
    prefixe = next(p for p in ("Act", "Prof", "Ja", "Jd") if cle.startswith(p))
    nom = {"Act": textes_journal.nom_action, "Prof": textes_journal.nom_profil,
           "Ja": textes_journal.nom_appli, "Jd": textes_journal.nom_detail}[prefixe]
    assert_redit(nom(stocke), stocke)


def appels_au_journal():
    """(fichier, action, appli, détail) des appels à journal.ecrire ; None quand ce n'est pas un littéral."""
    for fichier in sorted(Path(textes.__file__).parent.glob("*.py")):
        for noeud in ast.walk(ast.parse(fichier.read_text(encoding="utf-8"))):
            if (isinstance(noeud, ast.Call) and isinstance(noeud.func, ast.Attribute) and noeud.func.attr == "ecrire"
                    and isinstance(noeud.func.value, ast.Name) and noeud.func.value.id == "journal"):
                yield (fichier.name, *[x.value if isinstance(x, ast.Constant) else None for x in noeud.args[:3]])


def test_les_litteraux_ecrits_au_journal_ont_leur_cle(monkeypatch):
    """Les modules qui écrivent encore des littéraux français (pages, appli) sont couverts aussi."""
    appels = list(appels_au_journal())
    assert len(appels) > 30, "le repérage des appels ne trouve plus rien"
    langue_essai(monkeypatch)
    for fichier, action, *reste in appels:
        if action is not None:
            assert textes_journal.nom_action(action) != action, f"{fichier} : action {action!r} sans clé Act"
        if len(reste) == 2 and reste[1]:
            assert textes_journal.nom_detail(reste[1]) != reste[1], f"{fichier} : détail {reste[1]!r} sans clé Jd"
