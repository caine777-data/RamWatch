"""
Scènes de la barre des menus : icône, menu, panneau, mise de côté depuis le menu, « À propos »
et l'option --verifier. Tout passe par les événements Cocoa, comme un utilisateur.
"""

import contextlib
import io

import faux_mac
from releve_outils import MO, scene

CLIC_DROIT, CLIC_GAUCHE = 4, 2


def processus(m, nom: str, mo: int, chemin: str = ""):
    """Un processus tel que systeme.py le lirait : RamWatch le regroupe et le nomme lui-même."""
    from ramwatch.groupes import Processus
    chemin = chemin or f"/Applications/{nom}.app/Contents/MacOS/{nom}"
    return Processus(m.pid(), chemin, chemin, mo * MO, 5.0)


def _applis(m):
    return [processus(m, "Google Chrome", 4200), processus(m, "ComfyUI", 3900), processus(m, "Microsoft Teams", 1800),
            processus(m, "Mail", 640), processus(m, "Finder", 200, "/System/Library/CoreServices/Finder.app/Contents/MacOS/Finder")]


def _lancer(m, **reglages):
    """L'appli démarrée pour de bon : (contrôleur, bouton de la barre des menus)."""
    if reglages:
        m.reglages(**reglages)
    controleur = m.appli.Controleur.alloc().init()
    controleur.applicationDidFinishLaunching_(None)
    m.prendre()
    m.journal()
    return controleur, m.carnet.boutons_barre[-1]


def _cliquer_icone(m, bouton, genre: int) -> None:
    m.carnet.evenement = faux_mac.Evenement(genre=genre)
    getattr(bouton.cible, bouton.action.replace(":", "_"))(bouton)
    m.prendre()
    m.avis_montres()


def _menu(m, bouton, etiquette: str) -> None:
    m.note(f"--- menu {etiquette}")
    _cliquer_icone(m, bouton, CLIC_DROIT)


@scene("barre/menu-avant-le-premier-releve")
def menu_vide(m):
    controleur = m.appli.Controleur.alloc().init()
    m.carnet.noter_menu(controleur.construire_menu().ns)


@scene("barre/lancement-installee")
def lancement(m):
    m.executable = "/Applications/RamWatch.app/Contents/MacOS/RamWatch"
    m.processus = _applis(m)
    _controleur, bouton = _lancer(m)
    _menu(m, bouton, "au premier lancement")
    m.choisir("Ouvrir à la connexion")
    m.journal()
    _menu(m, bouton, "décoché")
    m.choisir("Ouvrir à la connexion")
    m.journal()


@scene("barre/infobulles-de-l-icone")
def infobulles(m):
    m.processus = _applis(m)
    controleur, _bouton = _lancer(m)
    for pression, libre, swap in ((2, 24, 2048), (4, 5, 9000), (8, 60, 0), (1, 12, 100)):
        m.memoire = m.etat(pression, libre, swap)
        m.avancer(seconds=5)
        controleur.releve_(None)
        m.prendre()


@scene("barre/menu-et-ses-actions")
def menu_actions(m):
    m.processus = _applis(m)
    _controleur, bouton = _lancer(m)
    _menu(m, bouton, "calme, listes vides, mode coupé")
    for element in ("Ne jamais fermer", "Fermer sans demander"):
        m.choisir(element)
        _menu(m, bouton, f"après {element}")
    m.choisir("Retirer Google Chrome")
    _menu(m, bouton, "liste vidée")
    for element in ("Redémarrer Google Chrome", "Fermer Google Chrome", "Forcer la fermeture"):
        m.choisir(element)
        m.avis_montres()
        m.journal()
        _menu(m, bouton, f"après {element}")
    for element in ("Mode automatique", "Mode automatique"):
        m.choisir(element)
        m.journal()
        _menu(m, bouton, "mode basculé")
    for element in ("Ouvrir RamWatch", "Bilan de la journée", "Réglages", "Ouvrir le journal",
                    "À propos de RamWatch", "Ouvrir le panneau", "Quitter RamWatch"):
        m.choisir(element, fils=True)
        m.avis_montres()
        m.journal()


@scene("barre/menu-tendu-arriere-plan")
def menu_tendu(m):
    jeu = "/Users/essai/Library/Application Support/Steam/steamapps/common/Hades/Hades"
    m.processus = _applis(m) + [processus(m, "Hades", 3000, jeu), processus(m, "Notes", 300)]
    m.memoire = m.etat(2, 24, 3000)
    controleur, bouton = _lancer(m, ModeAuto=True)
    _menu(m, bouton, "mode automatique, premier relevé")
    m.avancer(minutes=6)
    controleur.releve_(None)
    m.prendre()
    m.avis_montres()
    m.journal()
    _menu(m, bouton, "applis en arrière-plan")
    m.memoire = m.etat(4, 5, 9000)
    m.avancer(seconds=5)
    controleur.releve_(None)
    _menu(m, bouton, "critique")


@scene("barre/mise-de-cote")
def mise_de_cote(m):
    applis = _applis(m)
    m.processus = list(applis)
    _controleur, bouton = _lancer(m, AvantDeJouer=["Google Chrome", "Mail", "Une appli fermée"])
    _menu(m, bouton, "deux applis à mettre de côté")
    m.choisir("Mettre de côté (2 applis)")
    m.avis_montres()
    m.journal()
    m.processus = [p for p in applis if "Chrome" not in p.chemin and "Mail" not in p.chemin]
    _controleur.releve_(None)
    _menu(m, bouton, "à reprendre")
    m.choisir("Reprendre (2 applis)")
    m.avis_montres()
    m.journal()
    m.processus = [applis[0]]
    _controleur.releve_(None)
    _menu(m, bouton, "une seule")
    m.choisir("Mettre de côté (1 appli)")
    m.avis_montres()
    _menu(m, bouton, "une à reprendre")
    m.processus = []
    _controleur.releve_(None)
    m.choisir("Reprendre (1 appli)")
    m.avis_montres()
    m.journal()
    _menu(m, bouton, "rien à mettre de côté")
    m.choisir("Google Chrome")
    _menu(m, bouton, "Chrome décoché")


@scene("barre/verifier")
def verifier(m):
    m.processus = _applis(m)
    sortie = io.StringIO()
    with contextlib.redirect_stdout(sortie):
        m.note(f"code {m.appli.verifier()}")
    m.lignes.extend("stdout | " + ligne for ligne in sortie.getvalue().splitlines())


@scene("barre/journal-absent")
def journal_absent(m):
    m.appli.ouvrir_journal()


# --- Panneau --------------------------------------------------------------------------------

def _panneau(m, reglages=None, basculer=None):
    from ramwatch.panneau import ControleurPanneau
    return ControleurPanneau(reglages or m.reglages(), lambda: m.note("(le journal s'ouvre)"),
                             basculer_mode_auto=basculer)


def _trois(m):
    return [m.groupe("Google Chrome", 4200), m.groupe("Mail", 640, minutes=130),
            m.groupe("Microsoft Teams", 1800, minutes=47)]


@scene("panneau/premier-releve-et-vide")
def panneau_vide(m):
    p = _panneau(m)
    m.photo_panneau(p, "premier relevé")
    p.mettre_a_jour(m.etat(), [], 0)
    m.photo_panneau(p, "vide")


@scene("panneau/niveaux-et-listes")
def panneau_niveaux(m):
    reglages = m.reglages(ModeAuto=False)
    reglages.ajouter_jamais("Mail")
    reglages.ajouter_sacrifiable("Microsoft Teams")
    p = _panneau(m, reglages, lambda: reglages.definir_mode_auto(not reglages.mode_auto))
    groupes = _trois(m)
    for niveau, etat in ((0, m.etat(1, 60)), (1, m.etat(2, 24, 3000)), (2, m.etat(4, 5, 9000, 8))):
        p.mettre_a_jour(etat, groupes, niveau)
        m.photo_panneau(p, f"niveau {niveau}")
    p.vue.mouseDown_(faux_mac.Evenement(*m.ou("Mode automatique")))
    m.prendre()
    m.photo_panneau(p, "mode automatique actif")
    reglages.definir_theme("Clair")
    m.photo_panneau(p, "clair")
    m.cliquer(p.vue, "Journal")
    for nom in ("Google Chrome", "Mail", "Microsoft Teams"):
        m.photo_panneau(p, "avant le clic droit")
        point = m.ou(nom)
        if point is not None:
            p.vue.rightMouseDown_(faux_mac.Evenement(*point))
            m.prendre()
    m.choisir("Retirer des listes")


@scene("panneau/fermetures")
def panneau_fermetures(m):
    from ramwatch.niveaux import ORANGE
    p = _panneau(m)
    groupes = _trois(m)
    p.mettre_a_jour(m.etat(2, 24), groupes, ORANGE)
    infobulles = m.photo_panneau(p, "avant")
    m.vivants = 1
    point = infobulles.get("Fermer Google Chrome")
    if point is None:
        m.note("INTROUVABLE infobulle : Fermer Google Chrome")
        return
    p.vue.mouseDown_(faux_mac.Evenement(*point))
    m.photo_panneau(p, "compte à rebours")
    m.declencher_minuteurs(5)
    m.photo_panneau(p, "à 5 s")
    m.declencher_minuteurs(6)
    m.photo_panneau(p, "résiste")
    m.cliquer(p.vue, "Forcer")
    m.photo_panneau(p, "forcé")
    m.journal()
    m.vivants = 0
    p.fermer(groupes[1])
    m.declencher_minuteurs(1)
    m.photo_panneau(p, "fermé")
    m.declencher_minuteurs(3)
    m.photo_panneau(p, "ligne retirée")
