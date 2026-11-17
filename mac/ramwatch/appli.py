"""
RamWatch dans la barre des menus : point d'entrée, relevé toutes les 5 s, icône et menu.

Clic gauche sur l'icône : le panneau (panneau.py). Clic droit ou Ctrl+clic : le menu
(pression, swap, trois plus grosses applis, listes, journal, ouverture à la connexion).
Tout tourne dans la boucle Cocoa, sur le fil principal (décision 1 du cadrage Mac).

Options : --verifier fait un relevé réel, l'affiche et quitte (sert à la CI pour prouver
que l'appli construite démarre) ; --panneau ouvre le panneau dès le lancement.
"""

import logging
import sys
from datetime import timedelta
from pathlib import Path

import objc
from AppKit import (
    NSApplication, NSApplicationActivationPolicyAccessory, NSStatusBar, NSWorkspace,
)
from Foundation import NSObject, NSTimer

from . import VERSION, actions, demarrage, historique, horloge, journal
from . import format as fmt
from .detecteurs import DetecteurEmballes, DetecteurFuites
from .groupes import Groupe, SuiviActivite, plus_grosses
from .icone import anneau_barre
from .menus import Menu
from .niveaux import EtatMemoire
from .panneau import ControleurPanneau
from .reglages import Reglages
from .systeme import LecteurProcessus, ProcesseurTotal, lire_etat

RELEVE_S = 5.0
LONGUEUR_ICONE = -2.0         # NSSquareStatusItemLength
CLIC_DROIT = 4                # NSEventTypeRightMouseUp
MODIFICATEUR_CTRL = 1 << 18   # NSEventModifierFlagControl
ACTIONS_ICONE = (1 << 2) | (1 << 4)  # NSEventMaskLeftMouseUp | NSEventMaskRightMouseUp
RAPPEL_DETECTEUR = timedelta(hours=24)  # une fuite ou un emballement n'est noté qu'une fois par jour
DOSSIER_JOURNAUX = Path.home() / "Library" / "Logs" / "RamWatch"

log = logging.getLogger("ramwatch")


class Controleur(NSObject):
    """Délégué de l'application : relevés, icône, menu et panneau."""

    def init(self):
        self = objc.super(Controleur, self).init()
        if self is None:
            return None
        self.reglages = Reglages.charger()
        self.lecteur = LecteurProcessus()
        self.suivi = SuiviActivite()
        self.processeur = ProcesseurTotal()
        self.premier_plan = None
        self.emballes = DetecteurEmballes(lambda: self.premier_plan)
        self.fuites = DetecteurFuites()
        self.deja_notes: dict[str, object] = {}
        self.etat: EtatMemoire | None = None
        self.groupes: list[Groupe] = []
        self.menu = None
        self.panneau = ControleurPanneau(self.reglages, ouvrir_journal)
        return self

    # --- Démarrage ----------------------------------------------------------------

    def applicationDidFinishLaunching_(self, _notification):
        journal.purger()
        historique.purger()
        journal.ecrire("Démarrage", "RamWatch", f"version Mac {VERSION}")
        self.proposer_lancement_session()

        self.item = NSStatusBar.systemStatusBar().statusItemWithLength_(LONGUEUR_ICONE)
        bouton = self.item.button()
        bouton.setTarget_(self)
        bouton.setAction_("clicIcone:")
        bouton.sendActionOn_(ACTIONS_ICONE)
        self.releve_(None)
        NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(RELEVE_S, self, "releve:", None, True)
        if "--panneau" in sys.argv:
            self.panneau.montrer(bouton)

    @objc.python_method
    def proposer_lancement_session(self) -> None:
        """Au premier lancement depuis Applications, active l'ouverture à la connexion, une seule fois.

        Comme la case cochée par défaut de l'installeur Windows ; décochable ensuite dans le menu.
        Lancée depuis le .dmg, l'appli ne s'inscrit pas : le chemin disparaîtrait à l'éjection.
        """
        executable = demarrage.executable_appli()
        if self.reglages.lancement_session_propose or executable is None or not demarrage.est_installee(executable):
            return
        try:
            demarrage.activer(executable)
            journal.ecrire("Démarrage", "RamWatch", "ouverture à la connexion activée")
        except OSError:
            log.exception("LaunchAgent impossible à écrire")
        self.reglages.noter_lancement_session_propose()

    # --- Relevé -------------------------------------------------------------------

    def releve_(self, _minuteur):
        # Une erreur d'un relevé ne doit pas arrêter la surveillance : on la note et on recommence dans 5 s.
        try:
            self.relever()
        except Exception:
            log.exception("relevé impossible")

    @objc.python_method
    def relever(self) -> None:
        self.etat = lire_etat()
        self.premier_plan = actions.nom_premier_plan()
        self.groupes = self.suivi.relever(self.lecteur.lire(), self.premier_plan)
        self.processeur.relever()
        self.emballes.enregistrer(self.groupes)
        self.fuites.enregistrer(self.groupes)
        self.noter_detecteurs()
        historique.mesurer(self.etat, self.groupes, self.processeur.moyenne_depuis_dernier_appel())

        seuils = self.reglages.seuils
        niveau = self.etat.niveau(seuils)
        bouton = self.item.button()
        bouton.setImage_(anneau_barre(niveau, self.etat.pourcent_pression))
        bouton.setToolTip_(f"Pression mémoire {self.etat.nom_pression}, {self.etat.libre_pourcent} % libre, "
                           f"swap {fmt.go(self.etat.swap_utilise_octets)}")
        self.panneau.mettre_a_jour(self.etat, plus_grosses(self.groupes), niveau)

    @objc.python_method
    def noter_detecteurs(self) -> None:
        """Fuites et emballements vont au journal (l'avis viendra avec le mode automatique, 0.3)."""
        maintenant = horloge.maintenant()
        for fuite in self.fuites.fuites(self.groupes):
            if self.a_noter(("fuite", fuite.groupe.nom), maintenant):
                detail = "+" + fmt.go(fuite.croissance_octets) + " en " + fmt.duree(fuite.duree)
                journal.ecrire("Fuite", fuite.groupe.libelle, detail)
        for g in self.emballes.emballes(self.groupes):
            if not g.est_systeme and self.a_noter(("emballé", g.nom), maintenant):
                detail = "un cœur entier occupé en arrière-plan depuis " + fmt.duree(self.emballes.duree(g.nom))
                journal.ecrire("Emballé", g.libelle, detail)

    @objc.python_method
    def a_noter(self, cle, maintenant) -> bool:
        dernier = self.deja_notes.get(cle)
        if dernier is not None and maintenant - dernier < RAPPEL_DETECTEUR:
            return False
        self.deja_notes[cle] = maintenant
        return True

    # --- Icône et menu ------------------------------------------------------------

    def clicIcone_(self, bouton):
        evenement = NSApplication.sharedApplication().currentEvent()
        clic_droit = evenement is not None and (
            evenement.type() == CLIC_DROIT or evenement.modifierFlags() & MODIFICATEUR_CTRL)
        if not clic_droit:
            self.panneau.basculer(bouton)
            return
        self.panneau.cacher()
        self.menu = self.construire_menu()
        # Le menu n'est attaché que le temps de l'ouvrir : sinon macOS l'ouvrirait aussi au clic gauche.
        self.item.setMenu_(self.menu.ns)
        bouton.performClick_(None)
        self.item.setMenu_(None)

    @objc.python_method
    def construire_menu(self) -> Menu:
        menu = Menu("RamWatch")
        if self.etat is not None:
            seuils = self.reglages.seuils
            menu.element(f"Pression mémoire : {self.etat.nom_pression} · {self.etat.pourcent_pression} %")
            menu.element(f"Mémoire libre : {self.etat.libre_pourcent} %")
            menu.element(f"Swap utilisé : {fmt.go(self.etat.swap_utilise_octets)}")
            if self.etat.est_tendu(seuils):
                menu.element(self.etat.cause(seuils))
            menu.separateur()
            menu.element("Plus gros consommateurs")
            for g in plus_grosses(self.groupes):
                self.ajouter_appli(menu, g)
        menu.separateur()
        menu.element("Ouvrir le panneau", lambda: self.panneau.montrer(self.item.button()))
        self.ajouter_listes(menu)
        menu.element("Ouvrir le journal", ouvrir_journal)
        menu.element("Ouvrir à la connexion", self.basculer_lancement_session, coche=demarrage.est_actif(),
                     actif=demarrage.executable_appli() is not None)
        menu.separateur()
        menu.element("À propos de RamWatch", montrer_a_propos)
        menu.element("Quitter RamWatch", quitter)
        return menu

    @objc.python_method
    def ajouter_appli(self, menu: Menu, g: Groupe) -> None:
        """Une appli : taille et inactivité, sous-menu Fermer, Forcer et listes."""
        sous = menu.sous_menu(f"{g.libelle} · {fmt.go(g.octets)} · {fmt.inactivite(g.inactivite)}")
        sous.element(f"Fermer {g.libelle}", lambda: self.panneau.fermer(g))
        sous.element("Forcer la fermeture", lambda: self.panneau.forcer(g))
        sous.separateur()
        r = self.reglages
        sous.element("Ne jamais fermer", lambda: r.ajouter_jamais(g.nom), coche=r.est_jamais(g.nom))
        sous.element("Fermer sans demander", lambda: r.ajouter_sacrifiable(g.nom), coche=r.est_sacrifiable(g.nom))

    @objc.python_method
    def ajouter_listes(self, menu: Menu) -> None:
        """Listes « jamais » et « sacrifiable » : un clic sur un nom le retire."""
        r = self.reglages
        for titre, noms in (("Jamais fermées", r.jamais), ("Fermées sans demander", r.sacrifiables)):
            sous = menu.sous_menu(titre)
            if not noms:
                sous.element("Liste vide : clic droit sur une appli du panneau pour l'ajouter")
            for nom in noms:
                sous.element(f"Retirer {nom}", lambda n=nom: r.retirer_des_listes(n))

    @objc.python_method
    def basculer_lancement_session(self) -> None:
        executable = demarrage.executable_appli()
        if demarrage.est_actif():
            demarrage.desactiver()
            journal.ecrire("Démarrage", "RamWatch", "ouverture à la connexion désactivée")
        elif executable is not None:
            demarrage.activer(executable)
            journal.ecrire("Démarrage", "RamWatch", "ouverture à la connexion activée")


# --- Fonctions du menu ------------------------------------------------------------


def ouvrir_journal() -> None:
    chemin = journal.chemin()
    if not chemin.exists():
        journal.ecrire("Journal", "RamWatch", "création du journal")
    NSWorkspace.sharedWorkspace().openFile_(str(chemin))


def montrer_a_propos() -> None:
    """« À propos » standard de macOS, aux mentions du modèle PodAdmin (cahier § 6)."""
    from AppKit import NSAttributedString
    app = NSApplication.sharedApplication()
    app.activateIgnoringOtherApps_(True)
    credits = NSAttributedString.alloc().initWithString_(
        "Veille sur la mémoire du Mac, prévient et ferme ce qui compte le moins.\n\n"
        "Studio Icare & Dédale\nicareetdedale.fr · icareetdedale.studio@gmail.com")
    app.orderFrontStandardAboutPanelWithOptions_({
        "ApplicationName": "RamWatch",
        "ApplicationVersion": VERSION,
        "Version": "",
        "Credits": credits,
        "Copyright": "© 2026 Icare & Dédale, tous droits réservés",
    })


def quitter() -> None:
    journal.ecrire("Arrêt", "RamWatch", "quitté depuis le menu")
    NSApplication.sharedApplication().terminate_(None)


# --- Point d'entrée ---------------------------------------------------------------


def configurer_journal_technique() -> None:
    """Erreurs techniques dans ~/Library/Logs/RamWatch : le journal des actions reste lisible."""
    DOSSIER_JOURNAUX.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=DOSSIER_JOURNAUX / "ramwatch.log", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")


def verifier() -> int:
    """Un relevé réel, affiché, puis sortie : prouve que l'appli construite lit le Mac."""
    etat = lire_etat()
    lecteur, suivi = LecteurProcessus(), SuiviActivite()
    groupes = suivi.relever(lecteur.lire(), None)
    print(f"RamWatch {VERSION} : pression {etat.nom_pression} ({etat.pourcent_pression} %), "
          f"libre {etat.libre_pourcent} %, swap {fmt.go(etat.swap_utilise_octets)}, "
          f"RAM {fmt.go(etat.ram_installee_octets)}, {len(groupes)} applis")
    for g in plus_grosses(groupes):
        print(f"  {g.libelle} : {fmt.go(g.octets)}, {len(g.pids)} processus")
    return 0 if etat.ram_installee_octets > 0 and groupes else 1


def main() -> int:
    if "--verifier" in sys.argv:
        return verifier()
    configurer_journal_technique()
    app = NSApplication.sharedApplication()
    # Ni icône dans le Dock ni menu d'appli : RamWatch vit dans la barre des menus.
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    controleur = Controleur.alloc().init()
    app.setDelegate_(controleur)
    app.run()
    return 0
