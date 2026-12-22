"""
RamWatch dans la barre des menus : point d'entrée, relevé toutes les 5 s, icône et menu.

Clic gauche sur l'icône : le panneau (panneau.py). Clic droit ou Ctrl+clic : le menu
(pression, swap, trois plus grosses applis, listes, journal, ouverture à la connexion).
Tout tourne dans la boucle Cocoa, sur le fil principal (décision 1 du cadrage Mac).

Options : --verifier fait un relevé réel, l'affiche et quitte (sert à la CI pour prouver
que l'appli construite démarre) ; --panneau ouvre le panneau dès le lancement.
"""

import logging
import os
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

import objc
from AppKit import (
    NSApplication, NSApplicationActivationPolicyAccessory, NSStatusBar, NSWorkspace,
)
from Foundation import NSObject, NSTimer

from . import VERSION, actions, demarrage, historique, horloge, journal, resume, sondes, suivi_demarrage, systeme, veilleur_disque
from . import choix_langue, textes, textes_journal
from . import format as fmt
from .anticipation import Anticipation
from .arbitre import Arbitre, Branchements
from .avis import Avis
from .diagnostic import SuiviCauses
from .detecteurs import DetecteurEmballes, DetecteurFuites
from .efficacite import ModeEfficacite
from .fenetre import FenetrePrincipale
from .groupes import Groupe, SuiviActivite, plus_grosses
from .icone import anneau_barre
from .menus import Menu
from .decote import A_LA_MAIN, MiseDeCote
from .modejeu import ModeJeu
from .page_accueil import PageAccueil
from .page_applis import PageApplis
from .page_bilan import PageBilan
from .page_conseils import PageConseils
from .page_demarrage import PageDemarrage
from .page_disque import PageDisque
from .page_journal import PageJournal
from .page_processeur import PageProcesseur
from .page_reglages import PageReglages
from .pages import Donnees
from .niveaux import EtatMemoire
from .panneau import ControleurPanneau
from .pilotes import GestionPilotes
from .reglages import Reglages
from .sondes_systeme import SondesSysteme
from .suivi_demarrage import SuiviDemarrage
from .systeme import LecteurProcessus, ProcesseurTotal, lire_etat
from .veilleur_disque import VeilleurDisque

RELEVE_S = 5.0
LONGUEUR_ICONE = -2.0         # NSSquareStatusItemLength
CLIC_DROIT = 4                # NSEventTypeRightMouseUp
MODIFICATEUR_CTRL = 1 << 18   # NSEventModifierFlagControl
ACTIONS_ICONE = (1 << 2) | (1 << 4)  # NSEventMaskLeftMouseUp | NSEventMaskRightMouseUp
DOSSIER_JOURNAUX = Path.home() / "Library" / "Logs" / "RamWatch"

log = logging.getLogger("ramwatch")


class Controleur(NSObject):
    """Délégué de l'application : relevés, icône, menu et panneau."""

    def init(self):
        self = objc.super(Controleur, self).init()
        if self is None:
            return None
        self.reglages = Reglages.charger()
        self._jour_resume = horloge.maintenant().date()  # dernier jour où resume.csv a été tenu à jour
        self.lecteur = LecteurProcessus()
        self.suivi = SuiviActivite()
        self.processeur = ProcesseurTotal()
        self.sondes_systeme = SondesSysteme()   # disque, chaleur : le diagnostic « ce n'est pas la mémoire »
        self.causes = SuiviCauses()
        self.premier_plan = None
        self.etat: EtatMemoire | None = None
        self.groupes: list[Groupe] = []
        self.menu = None
        self.avis = Avis(self.reglages)
        self.arbitre = creer_arbitre(self.reglages, self.avis, lambda: self.premier_plan)
        self.de_cote = MiseDeCote(self.reglages, actions.fermer, actions.relancer, sondes.lire_contexte)
        self.mode_jeu = ModeJeu(self.de_cote, self.avis.information)
        self.panneau = ControleurPanneau(self.reglages, lambda: self.montrer_page("Journal"),
                                         self.arbitre.apres_fermeture_manuelle, self.basculer_mode_auto)
        self.donnees = Donnees(
            reglages=self.reglages, processeur=self.processeur, arbitre=self.arbitre, suivi=self.panneau.suivi,
            fermer=self.panneau.fermer, forcer=self.panneau.forcer, redemarrer=self.arbitre.redemarrer,
            basculer_mode_auto=self.basculer_mode_auto, ouvrir_journal=ouvrir_journal, icone=self.panneau.icone)
        self.donnees.definir_langue = self.changer_de_langue
        self.suivi_demarrage = creer_suivi_demarrage()
        self.donnees.suivi_demarrage = self.suivi_demarrage
        self.veilleur_disque = VeilleurDisque(autorise=lambda: self.reglages.page_disque_vue)
        self.fenetre = None   # grande fenêtre, créée à la première ouverture : rien ne la dessine avant
        return self

    @objc.python_method
    def montrer_page(self, nom: str) -> None:
        """Ouvre la grande fenêtre sur une page (menu de l'icône, panneau)."""
        self.panneau.cacher()
        if self.fenetre is None:
            self.fenetre = creer_fenetre(self.donnees, lambda: self.causes.annonce_en_cours)
            self.donnees.montrer_page = self.fenetre.montrer
        self.fenetre.montrer(nom)

    # --- Démarrage ----------------------------------------------------------------

    def applicationDidFinishLaunching_(self, _notification):
        journal.purger()
        # Résumer avant de purger : les jours qui vont quitter l'historique passent dans resume.csv.
        resume.mettre_a_jour(self.reglages.seuils, horloge.maintenant())
        historique.purger()
        journal.ecrire("Démarrage", "RamWatch", textes.fr("JdMacVersion", VERSION))
        self.proposer_lancement_session()

        self.item = NSStatusBar.systemStatusBar().statusItemWithLength_(LONGUEUR_ICONE)
        bouton = self.item.button()
        bouton.setTarget_(self)
        bouton.setAction_("clicIcone:")
        bouton.sendActionOn_(ACTIONS_ICONE)
        self.releve_(None)
        # Le veilleur du disque a son propre fil : parcourir le dossier personnel prend des minutes,
        # et ne doit ni figer l'icône ni retarder le relevé de la mémoire.
        threading.Thread(target=self.boucle_disque, name="veilleur-disque", daemon=True).start()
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
            journal.ecrire("Démarrage", "RamWatch", textes.fr("JdMacConnexionActivee"))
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
        self.arbitre.surveiller(self.etat, self.groupes)
        self.mode_jeu.suivre(self.groupes)
        # Le diagnostic est enregistré avant l'historique : mesurer résume la minute écoulée.
        mesure = self.sondes_systeme.relever(self.processeur.total, self.groupes)
        self.causes.enregistrer(mesure, self.etat.niveau(self.reglages.seuils))
        if self.suivi_demarrage is not None:
            self.suivi_demarrage.relever(self.processeur.total, mesure.disque, self.groupes, True)
        historique.mesurer(self.etat, self.groupes, self.processeur.moyenne_depuis_dernier_appel(), self.causes)
        if horloge.maintenant().date() != self._jour_resume:  # minuit passé : la veille est complète
            self._jour_resume = horloge.maintenant().date()
            resume.mettre_a_jour(self.reglages.seuils, horloge.maintenant())

        seuils = self.reglages.seuils
        niveau = self.etat.niveau(seuils)
        bouton = self.item.button()
        bouton.setImage_(anneau_barre(niveau, self.etat.pourcent_pression))
        self.ecrire_bulle()
        self.panneau.mettre_a_jour(self.etat, plus_grosses(self.groupes), niveau)
        self.donnees.etat, self.donnees.niveau, self.donnees.groupes = self.etat, niveau, self.groupes

    @objc.python_method
    def ecrire_bulle(self) -> None:
        """L'info-bulle de l'icône, d'après le dernier relevé."""
        self.item.button().setToolTip_(textes.t("MacBulleIcone", self.etat.nom_pression, self.etat.libre_pourcent,
                                                fmt.go(self.etat.swap_utilise_octets)))

    @objc.python_method
    def changer_de_langue(self, code: str) -> None:
        """Applique le choix des Réglages tout de suite, sans relance. Le menu et le panneau se
        redessinent à leur prochaine ouverture ; ce qui est déjà composé est refait ici."""
        self.reglages.definir_langue(code)
        choix_langue.appliquer(code)
        if self.etat is not None:
            self.ecrire_bulle()
        self.donnees.alerte_disque = veilleur_disque.alerte_accueil(veilleur_disque.disques_internes())
        if self.fenetre is not None:
            # Des pages neuves : plusieurs gardent des phrases en mémoire (conseils, récits).
            self.fenetre.pages.update(creer_pages(self.donnees, lambda: self.causes.annonce_en_cours))

    @objc.python_method
    def boucle_disque(self) -> None:
        """Fil du veilleur du disque, en arrière-plan de macOS (le pendant du mode arrière-plan de Windows)."""
        passer_fil_en_arriere_plan()
        while True:
            try:
                jeu = self.arbitre.profil == "Jeu"
                self.veilleur_disque.relever(self.processeur.total, jeu)
                self.donnees.alerte_disque = veilleur_disque.alerte_accueil(veilleur_disque.disques_internes())
            except Exception:
                log.exception("veilleur du disque")
            time.sleep(RELEVE_S)

    @objc.python_method
    def basculer_mode_auto(self) -> None:
        actif = not self.reglages.mode_auto
        self.reglages.definir_mode_auto(actif)
        if not actif:
            self.arbitre.desactiver()  # rend la vitesse aux applis, retire un avis en cours
        journal.ecrire("Mode auto", "RamWatch", textes.fr("JdActive" if actif else "JdDesactive"))

    def applicationWillTerminate_(self, _notification):
        self.arbitre.desactiver()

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
        menu.element(textes.t("MacMenuOuvrir"), lambda: self.montrer_page("Accueil"))
        menu.separateur()
        if self.etat is not None:
            seuils = self.reglages.seuils
            menu.element(textes.t("MacMenuPression", self.etat.nom_pression, self.etat.pourcent_pression))
            menu.element(textes.t("MacMenuLibre", self.etat.libre_pourcent))
            menu.element(textes.t("MacMenuSwap", fmt.go(self.etat.swap_utilise_octets)))
            if self.etat.est_tendu(seuils):
                menu.element(self.etat.cause(seuils))
            menu.separateur()
            menu.element(textes.t("PanneauConsommateurs"))
            for g in plus_grosses(self.groupes):
                self.ajouter_appli(menu, g)
        menu.separateur()
        menu.element(textes.t("MenuPanneau"), lambda: self.panneau.montrer(self.item.button()))
        menu.element(textes.t("RglAuto"), self.basculer_mode_auto, coche=self.reglages.mode_auto)
        if self.reglages.mode_auto:
            menu.element(textes.t("MacMenuProfil", textes_journal.nom_profil(self.arbitre.profil)))
            ralenties = self.arbitre.libelles_en_efficacite
            if ralenties:
                menu.element(textes.t("MacMenuArrierePlan", fmt.enumeration(ralenties, 3)))
        self.ajouter_de_cote(menu)
        self.ajouter_listes(menu)
        menu.element(textes.t("MenuBilanJour"), lambda: self.montrer_page("Bilan"))
        menu.element(textes.t("MenuReglages"), lambda: self.montrer_page("Réglages"))
        menu.element(textes.t("MacMenuJournal"), lambda: self.montrer_page("Journal"))
        menu.element(textes.t("MacMenuConnexion"), self.basculer_lancement_session, coche=demarrage.est_actif(),
                     actif=demarrage.executable_appli() is not None)
        menu.separateur()
        menu.element(textes.t("MacMenuAPropos"), montrer_a_propos)
        menu.element(textes.t("MacMenuQuitter"), quitter)
        return menu

    @objc.python_method
    def ajouter_appli(self, menu: Menu, g: Groupe) -> None:
        """Une appli : taille et inactivité, sous-menu Fermer, Forcer et listes."""
        sous = menu.sous_menu(f"{g.libelle} · {fmt.go(g.octets)} · {fmt.inactivite(g.inactivite)}")
        sous.element(textes.t("PanFermerAppli", g.libelle), lambda: self.panneau.fermer(g))
        sous.element(textes.t("ApplForcer"), lambda: self.panneau.forcer(g))
        sous.element(textes.t("MacMenuRedemarrer", g.libelle), lambda: self.arbitre.redemarrer(g))
        sous.separateur()
        r = self.reglages
        sous.element(textes.t("MacMenuJamais"), lambda: r.ajouter_jamais(g.nom), coche=r.est_jamais(g.nom))
        sous.element(textes.t("RglSansDemander"), lambda: r.ajouter_sacrifiable(g.nom), coche=r.est_sacrifiable(g.nom))

    @objc.python_method
    def ajouter_de_cote(self, menu: Menu) -> None:
        """« Mettre de côté » ou « Reprendre » (cahier § 5.11), puis la liste des applis concernées.

        La liste sert aussi au mode jeu (§ 5.5). Cocher vaut consentement.
        """
        de_cote = self.de_cote.applis
        if de_cote:
            menu.element(textes.t("PrgReprendre", _compte(len(de_cote))), self.reprendre)
        else:
            nombre = len(self.de_cote.candidates(self.groupes))
            menu.element(textes.t("PrgMettreDeCoteN", _compte(nombre)) if nombre else textes.t("PrgMettreDeCote"),
                         self.mettre_de_cote, actif=nombre > 0)
        r = self.reglages
        sous = menu.sous_menu(textes.t("MenuDeCote"))
        noms = {g.nom.casefold(): g.nom for g in plus_grosses(self.groupes, 8)}
        noms.update({n.casefold(): n for n in r.avant_de_jouer})
        for nom in sorted(noms.values(), key=str.casefold):
            sous.element(nom, lambda n=nom: r.basculer_avant_de_jouer(n), coche=r.est_avant_de_jouer(nom))

    @objc.python_method
    def mettre_de_cote(self) -> None:
        fermees = self.de_cote.mettre_de_cote(self.groupes, A_LA_MAIN)
        if fermees:
            self.avis.information(textes.t("PrgMisDeCote", ", ".join(fermees)))

    @objc.python_method
    def reprendre(self) -> None:
        relancees = self.de_cote.reprendre(self.groupes, textes.fr("JdMacReprise"))
        if relancees:
            self.avis.information(textes.t("PrgRepris", ", ".join(relancees)))

    @objc.python_method
    def ajouter_listes(self, menu: Menu) -> None:
        """Listes « jamais » et « sacrifiable » : un clic sur un nom le retire."""
        r = self.reglages
        for cle_titre, noms in (("MacMenuListeJamais", r.jamais), ("MacMenuListeSansDemander", r.sacrifiables)):
            sous = menu.sous_menu(textes.t(cle_titre))
            if not noms:
                sous.element(textes.t("MacMenuListeVide"))
            for nom in noms:
                sous.element(textes.t("MacMenuRetirer", nom), lambda n=nom: r.retirer_des_listes(n))

    @objc.python_method
    def basculer_lancement_session(self) -> None:
        executable = demarrage.executable_appli()
        if demarrage.est_actif():
            demarrage.desactiver()
            journal.ecrire("Démarrage", "RamWatch", textes.fr("JdMacConnexionDesactivee"))
        elif executable is not None:
            demarrage.activer(executable)
            journal.ecrire("Démarrage", "RamWatch", textes.fr("JdMacConnexionActivee"))


def _compte(n: int) -> str:
    return textes.t("CotComptePlusieurs" if n > 1 else "CotCompteUne", n)


# --- Assemblage du mode automatique -----------------------------------------------


def creer_arbitre(reglages: Reglages, avis: Avis, premier_plan) -> Arbitre:
    """L'arbitre et ses détecteurs, branchés sur le vrai Mac."""
    branchements = Branchements(actions.fermer, actions.forcer, actions.compter_vivants, actions.relancer,
                                sondes.lire_contexte, sondes.plein_ecran, avis)
    efficacite = ModeEfficacite(systeme.mettre_en_arriere_plan, systeme.rendre_vitesse, premier_plan,
                                systeme.date_creation)
    return Arbitre(reglages, branchements, GestionPilotes.par_defaut(reglages.seuils.InactiviteMin), Anticipation(),
                   efficacite, DetecteurEmballes(premier_plan), DetecteurFuites())


def creer_suivi_demarrage() -> SuiviDemarrage | None:
    """Le suivi du démarrage, l'ouverture de session lue sur la date de naissance du Finder.
    Une lecture impossible ne doit pas empêcher RamWatch de démarrer : la page le dira."""
    try:
        return SuiviDemarrage(suivi_demarrage.ouverture_de_session(suivi_demarrage.lire_processus_utilisateur()))
    except Exception:
        log.exception("suivi du démarrage impossible")
        return None


def passer_fil_en_arriere_plan() -> None:
    """Range le fil courant en arrière-plan de macOS (PRIO_DARWIN_THREAD, PRIO_DARWIN_BG) : processeur
    et disque au plus bas, comme taskpolicy -b. Refusé ou hors macOS : on continue à priorité normale."""
    try:
        os.setpriority(3, 0, 0x1000)
    except (OSError, AttributeError):
        pass


def creer_pages(donnees: Donnees, annonce_diagnostic: Callable[[], str | None]) -> dict:
    """Les neuf pages de la grande fenêtre. annonce_diagnostic alimente l'Accueil (§ 5.12)."""
    return {
        "Accueil": PageAccueil(donnees, annonce_diagnostic), "Applis": PageApplis(donnees), "Processeur": PageProcesseur(donnees),
        "Démarrage": PageDemarrage(donnees), "Disque": PageDisque(donnees),
        "Bilan": PageBilan(donnees), "Conseils": PageConseils(donnees), "Journal": PageJournal(donnees),
        "Réglages": PageReglages(donnees),
    }


def creer_fenetre(donnees: Donnees, annonce_diagnostic: Callable[[], str | None] = lambda: None) -> FenetrePrincipale:
    """La grande fenêtre et ses pages (0.4, Démarrage et Disque en 0.9)."""
    pages = creer_pages(donnees, annonce_diagnostic)
    # La page est relue dans le dictionnaire : changer de langue la remplace.
    return FenetrePrincipale(donnees, pages, lambda: pages["Conseils"].nombre, montrer_a_propos)


def ouvrir_journal() -> None:
    chemin = journal.chemin()
    if not chemin.exists():
        journal.ecrire("Journal", "RamWatch", textes.fr("JdCreationJournal"))
    NSWorkspace.sharedWorkspace().openFile_(str(chemin))


def montrer_a_propos() -> None:
    """« À propos » standard de macOS, aux mentions du modèle PodAdmin (cahier § 6)."""
    from AppKit import NSAttributedString
    app = NSApplication.sharedApplication()
    app.activateIgnoringOtherApps_(True)
    credits = NSAttributedString.alloc().initWithString_(
        textes.t("MacAProposDescription") + "\n\n"
        "Studio Icare & Dédale\nicareetdedale.fr · icareetdedale.studio@gmail.com")
    app.orderFrontStandardAboutPanelWithOptions_({
        "ApplicationName": "RamWatch",
        "ApplicationVersion": VERSION,
        "Version": "",
        "Credits": credits,
        "Copyright": textes.t("MacAProposDroits"),
    })


def quitter() -> None:
    journal.ecrire("Arrêt", "RamWatch", textes.fr("JdMacQuitteMenu"))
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
    print(textes.t("MacVerifReleveN" if len(groupes) > 1 else "MacVerifReleveUn", VERSION, etat.nom_pression,
                   etat.pourcent_pression, etat.libre_pourcent, fmt.go(etat.swap_utilise_octets),
                   fmt.go(etat.ram_installee_octets), len(groupes)))
    for g in plus_grosses(groupes):
        cle = "MacVerifAppliN" if len(g.pids) > 1 else "MacVerifAppliUn"
        print("  " + textes.t(cle, g.libelle, fmt.go(g.octets), len(g.pids)))
    return 0 if etat.ram_installee_octets > 0 and groupes else 1


def main() -> int:
    choix_langue.appliquer(choix_langue.lire_au_lancement())  # avant toute phrase, celles de --verifier comprises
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
