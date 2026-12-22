"""
Scènes du mode automatique (avis et lignes de journal.txt), de la mise de côté, du mode jeu,
des pilotes, du démarrage et du veilleur du disque ; puis la page Journal, le panneau et
l'Accueil relisant un journal qui contient une ligne de chaque forme.
"""

import json
from datetime import timedelta

from releve_outils import DEPART, GO, MO, scene

PRESSION_HAUTE = (2, 24, 3000)


def _arbitre(m, **reglages):
    """L'arbitre tel que l'appli l'assemble, avec ses vraies fenêtres d'avis."""
    from ramwatch.avis import Avis
    reglages.setdefault("ModeAuto", True)
    r = m.reglages(**reglages)
    avis = Avis(r)
    return m.appli.creer_arbitre(r, avis, lambda: m.premier_plan), r, avis


def _tourner(m, arbitre, etat, groupes, fois: int = 1, secondes: int = 5) -> list:
    montrees = []
    for _ in range(fois):
        arbitre.surveiller(etat, groupes)
        montrees += m.avis_montres()
        m.avancer(seconds=secondes)
    m.journal()
    return montrees


def _repondre(m, fenetres: list, bouton: str) -> None:
    if not fenetres:
        m.note(f"INTROUVABLE : aucun avis où répondre « {bouton} »")
        return
    fenetre = fenetres[-1]
    m.redessiner(fenetre)
    m.cliquer(fenetre.contentView(), bouton, fils=False)
    m.avis_montres()
    m.journal()


def _verifier(m, arbitre, groupes) -> None:
    """L'échéance de vérification d'une fermeture (10 s), mémoire détendue."""
    m.avancer(seconds=11)
    _tourner(m, arbitre, m.etat(), groupes)


@scene("auto/question-chaque-reponse")
def auto_question(m):
    for reponse, vivants in (("Fermer", 0), ("Toujours autoriser", 1), ("Jamais", 0), (None, 0)):
        arbitre, _r, _avis = _arbitre(m, Sacrifiables=[], Jamais=[])
        m.vivants = vivants
        groupes = [m.groupe("Pages", 2500, minutes=90)]
        fenetres = _tourner(m, arbitre, m.etat(*PRESSION_HAUTE), groupes, 2)
        if reponse is None:
            m.declencher_minuteurs(61)
            m.journal()
            continue
        _repondre(m, fenetres, reponse)
        _verifier(m, arbitre, groupes)


@scene("auto/preavis")
def auto_preavis(m):
    for annuler in (True, False):
        arbitre, _r, _avis = _arbitre(m, Sacrifiables=["Pages"])
        groupes = [m.groupe("Pages", 2500, minutes=90)]
        fenetres = _tourner(m, arbitre, m.etat(4, 5, 9000), groupes, 2)
        m.declencher_minuteurs(3)
        for f in fenetres:
            m.redessiner(f)
        if annuler:
            _repondre(m, fenetres, "Annuler")
        else:
            m.declencher_minuteurs(8)
            m.journal()
            _verifier(m, arbitre, groupes)


@scene("auto/lanceurs-et-refus")
def auto_lanceurs(m):
    for fermer_ok, vivants, nom in ((False, 0, "Steam"), (True, 1, "Steam"), (False, 0, "Pages")):
        arbitre, _r, _avis = _arbitre(m, Sacrifiables=[nom])
        m.fermer_ok, m.vivants = fermer_ok, vivants
        groupes = [m.groupe(nom, 800, minutes=90)]
        _tourner(m, arbitre, m.etat(4, 5, 9000), groupes, 2)
        m.declencher_minuteurs(11)
        m.journal()
        _verifier(m, arbitre, groupes)
    # Mémoire critique sans appli autorisée : préavis pour le lanceur le plus inactif.
    arbitre, _r, _avis = _arbitre(m, Sacrifiables=[])
    m.fermer_ok, m.vivants = True, 0
    _tourner(m, arbitre, m.etat(4, 5, 9000), [m.groupe("Battle.net", 900, minutes=200)], 2)


@scene("auto/pendant-une-partie")
def auto_partie(m):
    arbitre, _r, _avis = _arbitre(m, Sacrifiables=["Pages", "Notes"])
    jeu = m.jeu()
    pages, notes = m.groupe("Pages", 2500, minutes=90), m.groupe("Notes", 900, minutes=40)
    _tourner(m, arbitre, m.etat(*PRESSION_HAUTE), [jeu, pages, notes], 2)
    _tourner(m, arbitre, m.etat(*PRESSION_HAUTE), [jeu, notes], 2, 16)
    m.avancer(seconds=11)
    _tourner(m, arbitre, m.etat(), [jeu])
    _tourner(m, arbitre, m.etat(), [])


@scene("auto/anticipation-montee")
def auto_montee(m):
    arbitre, _r, _avis = _arbitre(m)
    for libre in (40, 38, 34, 30, 27, 25, 23, 22, 21, 20):
        _tourner(m, arbitre, m.etat(2, libre), [])


@scene("auto/profils-et-preparation")
def auto_profils(m):
    from ramwatch.pilotes import PiloteComfyUI
    octets = 9 * GO
    m.ecrire("apprentissage.json", json.dumps({"GrossesTaches": {"blender": 3}, "GrossesTachesOctets": {"blender": octets}}))
    file = {"occupe": True}
    m.pilotes = [PiloteComfyUI(15, lambda *_a: json.dumps({"queue_running": [1] if file["occupe"] else []}),
                               lambda travail: travail())]
    arbitre, _r, _avis = _arbitre(m)
    python = m.groupe("Python", 3000)
    _tourner(m, arbitre, m.etat(), [python], 2)
    file["occupe"] = False
    m.avancer(minutes=6)
    _tourner(m, arbitre, m.etat(), [python])
    blender = m.groupe("Blender", 2000)
    _tourner(m, arbitre, m.etat(), [python, blender], 2)   # lancement d'une grosse tâche connue
    jeu = m.jeu()
    _tourner(m, arbitre, m.etat(), [python, blender, jeu])
    blender.inactivite = timedelta(minutes=2)
    _tourner(m, arbitre, m.etat(), [python, blender])
    m.avancer(minutes=6)
    _tourner(m, arbitre, m.etat(), [python, blender])


@scene("auto/efficacite")
def auto_efficacite(m):
    endormies = [m.groupe(n, 300, minutes=20) for n in ("Mail", "Notes", "Pages", "Slack")]
    for nombre in (4, 1):
        arbitre, _r, _avis = _arbitre(m)
        groupes = [m.jeu()] + endormies[:nombre]
        _tourner(m, arbitre, m.etat(), groupes)
        _tourner(m, arbitre, m.etat(), endormies[:nombre])
        m.avancer(minutes=6)
        _tourner(m, arbitre, m.etat(), endormies[:nombre])
        arbitre, _r, _avis = _arbitre(m)
        _tourner(m, arbitre, m.etat(), groupes)
        arbitre.desactiver()
        m.journal()


@scene("auto/fuite-et-redemarrage")
def auto_fuite(m):
    cas = (("Redémarrer", True, True, 0), ("Redémarrer", True, False, 0), ("Redémarrer", True, True, 1),
           ("Redémarrer", False, True, 0), ("Ignorer", True, True, 0))
    for reponse, fermer_ok, relance_ok, vivants in cas:
        arbitre, _r, _avis = _arbitre(m, ModeAuto=False)
        m.fermer_ok, m.relance_ok, m.vivants = fermer_ok, relance_ok, vivants
        g = m.groupe("Slack", 800, minutes=30)
        fenetres = []
        for _ in range(25):
            g.octets += 40 * MO
            fenetres = _tourner(m, arbitre, m.etat(), [g], 1, 300)
            if fenetres:
                break
        _repondre(m, fenetres, reponse)
        m.avancer(seconds=11)
        _tourner(m, arbitre, m.etat(), [g])


@scene("auto/taille-inhabituelle-et-emballee")
def auto_inhabituel(m):
    m.ecrire("apprentissage.json", json.dumps({"TailleHabituelle": {"notes": 200 * MO}, "NbMesures": {"notes": 300}}))
    arbitre, _r, _avis = _arbitre(m, ModeAuto=False)
    _repondre(m, _tourner(m, arbitre, m.etat(), [m.groupe("Notes", 3000)]), "Ignorer")
    chaud = m.groupe("Discord", 600, coeurs=1.2)
    for _ in range(13):
        fenetres = _tourner(m, arbitre, m.etat(), [chaud], 1, 60)
        if fenetres:
            _repondre(m, fenetres, "Ignorer")
            break


@scene("auto/proposition-apres-trois-fermetures")
def auto_proposition(m):
    from ramwatch.avis import Avis
    for reponse in ("Autoriser", "Non merci"):
        r = m.reglages(Sacrifiables=[])
        arbitre = m.appli.creer_arbitre(r, Avis(r), lambda: None)
        arbitre.apres_fermeture_manuelle(m.groupe("Pages", 500), 3)
        _repondre(m, m.avis_montres(), reponse)


@scene("auto/appris")
def auto_appris(m):
    from ramwatch.anticipation import Anticipation
    anticipation = Anticipation()
    anticipation.suivre([])
    for _ in range(3):
        g = m.groupe("Final Cut Pro", 7000)
        anticipation.suivre([g])
        m.avancer(minutes=11)
        anticipation.suivre([g])
        anticipation.suivre([])
    m.journal()


# --- Pilotes --------------------------------------------------------------------------------

def _liberer(m, pilotes: list, groupes: list) -> None:
    """Mémoire tendue après le délai d'inactivité : libération puis mesure du gain 20 s après."""
    m.pilotes = pilotes
    arbitre, _r, _avis = _arbitre(m)
    for minutes in (0, 16):
        m.avancer(minutes=minutes)
        _tourner(m, arbitre, m.etat(*PRESSION_HAUTE), groupes, 1, 16)
    for g in groupes:
        g.octets //= 4
    _tourner(m, arbitre, m.etat(*PRESSION_HAUTE), groupes, 3, 25)


@scene("auto/pilotes")
def auto_pilotes(m):
    from ramwatch.pilotes import PiloteComfyUI, PiloteDemons, PiloteOllama

    def directement(travail):
        travail()

    calme = json.dumps({"queue_running": [], "queue_pending": []})
    _liberer(m, [PiloteComfyUI(15, lambda *_a: calme, directement)], [m.groupe("Python", 9000, minutes=60)])
    modeles = json.dumps({"models": [{"name": "llama3.2:latest"}]})
    _liberer(m, [PiloteOllama(15, lambda *_a: modeles, directement)], [m.groupe("ollama", 6000, minutes=60)])
    classes = ("org.gradle.launcher.daemon.bootstrap.GradleDaemon", "org.jetbrains.kotlin.daemon.KotlinCompileDaemon")
    for nombre in (2, 1):
        java = m.groupe("java", 1800, minutes=60)
        java.pids = [m.pid() for _ in range(nombre)]
        lignes = {pid: "java " + classes[i] for i, pid in enumerate(java.pids)}
        _liberer(m, [PiloteDemons(15, lignes.get, lambda _p: 1.0, lambda _p: 700 * MO, lambda _p: True)], [java])


# --- Mise de côté, mode jeu -----------------------------------------------------------------

def _de_cote(m, **reglages):
    from ramwatch import actions, sondes
    from ramwatch.avis import Avis
    from ramwatch.decote import MiseDeCote
    from ramwatch.modejeu import ModeJeu
    r = m.reglages(**reglages)
    de_cote = MiseDeCote(r, actions.fermer, actions.relancer, sondes.lire_contexte)
    return de_cote, ModeJeu(de_cote, Avis(r).information)


@scene("auto/mise-de-cote-protections")
def cote_protections(m):
    from ramwatch.decote import A_LA_MAIN
    devant, son, liste = m.groupe("Safari"), m.groupe("Music"), m.groupe("Mail")
    systeme = m.groupe("Finder", chemin="/System/Library/CoreServices/Finder.app/Contents/MacOS/Finder")
    systeme.est_systeme = True
    jeu, libre = m.jeu(), m.groupe("Notes", 500)
    groupes = [devant, son, liste, systeme, jeu, libre]
    de_cote, _mode = _de_cote(m, AvantDeJouer=[g.nom for g in groupes], Jamais=["Mail"])
    m.premier_plan, m.sonores = "Safari", set(son.pids)
    for plein_ecran, fermer_ok in ((False, True), (True, False)):
        m.plein_ecran, m.fermer_ok = plein_ecran, fermer_ok
        de_cote.mettre_de_cote(groupes, A_LA_MAIN)
        m.journal()


@scene("auto/mode-jeu")
def mode_jeu(m):
    applis = [m.groupe(n, 400) for n in ("Google Chrome", "Mail", "Notes", "Pages", "Slack")]
    for relance_ok, nombre in ((True, 5), (False, 1)):
        _de, mode = _de_cote(m, AvantDeJouer=[g.nom for g in applis[:nombre]])
        m.relance_ok = relance_ok
        mode.suivre([m.jeu()] + applis[:nombre])
        m.journal()
        mode.suivre([])
        m.avis_montres()
        m.journal()


@scene("auto/mise-de-cote-fichier-illisible")
def cote_illisible(m):
    m.ecrire("de-cote.json", "{")
    _de_cote(m)


# --- Démarrage et veilleur ------------------------------------------------------------------

@scene("demarrage/journal-de-mesure")
def journal_demarrage(m):
    from ramwatch.suivi_demarrage import SuiviDemarrage
    for processeur in (3, 95):
        suivi = SuiviDemarrage(m.instant - timedelta(seconds=30))
        for _ in range(150):
            m.avancer(seconds=5)
            suivi.relever(processeur, 0, [m.groupe("Mail")], True)
        m.journal()


@scene("disque/veilleur-abandonne")
def veilleur(m):
    from ramwatch.veilleur_disque import VeilleurDisque
    profil = m.donnees_scene / "profil"
    (profil / "Documents").mkdir(parents=True)
    temps = iter(range(0, 10**9, 2000))
    veilleur = VeilleurDisque(profil, lambda: [m.volume], lambda: next(temps))
    veilleur.relever(5, False)
    for _ in range(3):
        m.avancer(minutes=11)
        veilleur.relever(5, False)
    m.journal()


# --- Relecture du journal --------------------------------------------------------------------

# Une ligne de chaque forme que la version d'origine écrit : (action, appli, détail). Ces lignes sont
# des données françaises enregistrées ; à l'écran, la traduction devra les redire à l'identique.
_HAUSSE = "pression mémoire élevée (76 %)"
CATALOGUE = (
    ("Démarrage", "RamWatch", "version Mac <version>"), ("Démarrage", "RamWatch", "ouverture à la connexion activée"),
    ("Démarrage", "RamWatch", "ouverture à la connexion désactivée"), ("Démarrage", "macOS", "Mac utilisable en 45 s"),
    ("Démarrage", "macOS", "Mac pas encore calme après 10 min"), ("Démarrage", "Discord", "ne démarre plus avec la session"),
    ("Démarrage", "Discord", "remis au démarrage"), ("Démarrage", "Discord", "modification refusée par macOS"),
    ("Journal", "RamWatch", "création du journal"), ("Arrêt", "RamWatch", "quitté depuis le menu"),
    ("Mode auto", "RamWatch", "activé"), ("Mode auto", "RamWatch", "désactivé"),
    ("Anticipation", "Mémoire", "hausse rapide : " + _HAUSSE), ("Profil", "Jeu", "un jeu est en cours"),
    ("Profil", "Création", "ComfyUI travaille : elle est protégée"),
    ("Profil", "Création", "tâche lourde en cours : elle est protégée"),
    ("Profil", "Bureau", "retour au fonctionnement habituel"),
    ("Préparation", "Blender", "grosse tâche qui prend d'habitude 9,0 Go : modèles au repos libérés"),
    ("Fermeture", "Pages", f"2,4 Go, {_HAUSSE}, accepté"), ("Fermeture", "Pages", f"2,4 Go, {_HAUSSE}, après préavis"),
    ("Fermeture", "Pages", "0,8 Go, pression mémoire critique (95 %), pendant une partie, sans préavis"),
    ("Forcé", "Steam", f"0,8 Go, lanceur sans interface, {_HAUSSE}, après préavis"),
    ("Forcé", "Steam", "0,8 Go libérés, lanceur qui refusait de se fermer"),
    ("Forcé", "Zoom", "1,2 Go libérés, fermeture forcée à la main"), ("Fermé", "Pages", "2,4 Go libérés"),
    ("Non fermé", "Pages", "macOS n'a pas transmis la demande de quitter"),
    ("Non fermé", "Pages", "mise de côté : pas une appli qu'on peut quitter"),
    ("Résiste", "Pages", "ne s'est pas fermé, plus proposé jusqu'au prochain démarrage de RamWatch"),
    ("Résiste", "Pages", "ne s'est pas fermé, pas de relance"),
    ("Résiste", "Pages", "ne s'est pas fermé, Forcer reste possible dans le panneau"),
    ("Autorisé", "Pages", "ajouté à la liste « sacrifiable »"),
    ("Autorisé", "Pages", "ajouté à la liste « sacrifiable » après 3 fermetures à la main"),
    ("Jamais", "Mail", "ajouté à la liste « jamais »"), ("Réglage", "Mail", "retiré de la liste « jamais »"),
    ("Réglage", "Pages", "retiré de la liste « sacrifiable »"),
    ("Sans réponse", "Pages", "rien n'est fermé, nouvelle demande dans 30 min au plus tôt"),
    ("Annulé", "Pages", "fermeture annulée"), ("Fuite", "Slack", "+1,1 Go en 2 h 00"), ("Fuite", "Slack", "+0,6 Go en 2 h 05"),
    ("Inhabituel", "Notes", "2,9 Go, d'habitude 0,2 Go"),
    ("Emballé", "Discord", "un cœur entier occupé en arrière-plan depuis 11 min"),
    ("Ignoré", "Discord", "pas redémarré, rappel dans 24 h au plus tôt"),
    ("Non redémarré", "Slack", "pas une appli qu'on peut quitter"), ("Redémarrage", "Slack", "1,8 Go, fermeture demandée"),
    ("Redémarré", "Slack", "1,8 Go rendus"), ("Non relancé", "Slack", "macOS n'a pas pu l'ouvrir"),
    ("Appris", "Final Cut Pro", "lancement lourd (6,8 Go en 10 min), 1 sur 3"),
    ("Appris", "Final Cut Pro", "lancement lourd (6,8 Go en 10 min), 3 sur 3 : la place sera préparée à son prochain lancement"),
    ("Libéré", "ComfyUI", "6,6 Go rendus, modèles déchargés après 15 min sans génération"),
    ("Libéré", "Ollama", "4,4 Go rendus, modèles déchargés après 15 min sans requête"),
    ("Libéré", "Démons Java", "1,4 Go rendus, 2 démons arrêtés (Gradle, Kotlin), au repos depuis 15 min"),
    ("Libéré", "Démons Java", "0,7 Go rendus, 1 démon arrêté (Gradle), au repos depuis 15 min"),
    ("Efficacité", "Mail", "mode efficacité pendant le profil Jeu"),
    ("Efficacité", "4 applis en arrière-plan", "mode efficacité pendant le profil Création (Mail, Notes, Pages et 1 autre)"),
    ("Efficacité", "3 applis en arrière-plan", "mode efficacité pendant le profil Jeu (Mail, Notes et Pages)"),
    ("Efficacité", "2 applis", "vitesse normale rendue, fin du profil Jeu"),
    ("Efficacité", "1 appli", "vitesse normale rendue, fin du profil Création"),
    ("Efficacité", "4 applis", "vitesse normale rendue, mode automatique coupé ou RamWatch arrêté"),
    ("Gardé", "Hades", "mise de côté : protégé (jeu)"), ("Gardé", "Safari", "mise de côté : protégé (au premier plan)"),
    ("Gardé", "Safari", "mise de côté : protégé (plein écran)"), ("Gardé", "Music", "mise de côté : protégé (joue du son)"),
    ("Gardé", "Mail", "mise de côté : protégé (liste « jamais »)"), ("Gardé", "Finder", "mise de côté : protégé (système)"),
    ("De côté", "1 appli", "0,4 Go, fermeture demandée : Notes"),
    ("De côté", "4 applis", "1,6 Go, fermeture demandée : Mail, Notes, Pages et 1 autre"),
    ("Avant jeu", "5 applis", "2,0 Go, fermeture demandée : Mail, Notes, Pages et 2 autres"),
    ("Relancé", "Notes", "reprise"), ("Relancé", "Notes", "après la partie"),
    ("Partie", "Hades", "jeu détecté"), ("Partie", "jeu", "terminée"),
    ("Échec", "Mise de côté", "de-cote.json illisible (JSONDecodeError), liste oubliée"),
    ("Ménage du disque", "Corbeille", "3 Mo récupérés"), ("Ménage du disque", "Caches des applications", "1,2 Go récupérés"),
    ("Veilleur du disque", "", "parcours du dossier personnel trop long, abandonné pour aujourd'hui"),
    ("Action inconnue", "Une appli", "détail écrit à la main, laissé tel quel"),
)


@scene("journal/vide")
def journal_vide(m):
    m.photo(m.fenetre(), "Journal")


@scene("journal/toutes-les-formes")
def journal_complet(m):
    # Aujourd'hui, hier, chaque jour de la semaine et chaque mois : les titres de la page en dépendent.
    ages = [0, 0, 1, 2, 3, 4, 5, 6, 7, 8] + [30 * i for i in range(1, 12)]
    pas = max(1, len(CATALOGUE) // len(ages) + 1)
    lignes = []
    for i, entree in enumerate(CATALOGUE):
        lignes.append((DEPART - timedelta(days=ages[min(i // pas, len(ages) - 1)], minutes=i), entree))
    for quand, entree in reversed(lignes):
        m.ligne_journal(quand, *entree)
    for age in ages:
        m.ligne_journal(DEPART - timedelta(days=age, hours=5), "Arrêt", "RamWatch", "quitté depuis le menu")
    f = m.fenetre()
    m.photo(f, "Journal")
    m.cliquer(f.vue, "Ouvrir le fichier")
    m._journal_lu = 10**6   # ces lignes sont des données d'entrée, pas des écritures de l'appli


@scene("journal/panneau-et-accueil")
def journal_apercus(m):
    """La dernière ligne au pied du panneau, les trois dernières sur l'Accueil."""
    from ramwatch import journal
    from ramwatch.panneau import ControleurPanneau
    panneau = ControleurPanneau(m.reglages(), lambda: None)
    panneau.mettre_a_jour(m.etat(), [], 0)
    for debut in range(0, len(CATALOGUE), 3):
        journal.chemin().unlink(missing_ok=True)
        for i, entree in enumerate(CATALOGUE[debut:debut + 3]):
            m.ligne_journal(DEPART - timedelta(minutes=10 - i), *entree)
            m.note("--- panneau")
            panneau.capturer(str(m.donnees_scene / "p.png"))
            m.prendre()
        m.photo(m.fenetre(), "Accueil")
    journal.chemin().unlink()
