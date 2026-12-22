"""
Panneau compact au clic sur l'icône (cahier § 3, charte « Veilleur de nuit »), pendant de Panneau.cs.

En-tête : anneau de pression mémoire, cause courte, pastilles « libre » et « swap ».
Liste : les trois plus grosses applis, avec Fermer, puis Forcer si l'appli refuse.
Clic droit sur une ligne : listes « jamais » et « sacrifiable ». Pied : dernière action.

Dessiné à la main dans une NSView retournée (y vers le bas, comme GDI) : mêmes mesures
que sous Windows, en points. Le panneau se ferme au premier clic ailleurs ou sur Échap.
"""

from collections.abc import Callable
from datetime import datetime

import objc
from AppKit import (
    NSApp, NSAppearanceNameAqua, NSAppearanceNameDarkAqua, NSBackingStoreBuffered, NSColor, NSEvent,
    NSMakeRect, NSMenu, NSPanel, NSRectFill, NSScreen, NSTrackingActiveAlways, NSTrackingArea, NSTrackingInVisibleRect,
    NSTrackingMouseEnteredAndExited, NSTrackingMouseMoved, NSView, NSWorkspace, NSZeroRect,
)
from Foundation import NSTimer

from . import actions, charte, journal, textes, textes_journal
from . import format as fmt
from .dessin import anneau, couleur, ecrire, rectangle_arrondi
from .fermetures import FERME, RESISTE, SuiviFermetures
from .groupes import Groupe
from .menus import Menu
from .niveaux import EtatMemoire
from .reglages import Reglages

LARGEUR = 340
MARGE = 16
TAILLE_JAUGE = 92
EPAISSEUR_JAUGE = 9
HAUT_LISTE = 128
HAUTEUR_LIGNE = 54
NB_APPLIS = 3
HAUTEUR_PIED = 76  # dernière action, puis l'interrupteur du mode automatique (0.3)
HAUTEUR = HAUT_LISTE + 22 + NB_APPLIS * HAUTEUR_LIGNE + 6 + HAUTEUR_PIED
RAYON_FENETRE = 12
INTERVALLE_ANIMATION_S = 0.5  # compte à rebours affiché à la seconde : 2 images/s suffisent

STYLE_SANS_BORD = 0
STYLE_PANNEAU_NON_ACTIVANT = 1 << 7
NIVEAU_FENETRE_STATUT = 25       # NSStatusWindowLevel : au-dessus des fenêtres ordinaires
MASQUE_CLICS = (1 << 1) | (1 << 3)  # NSEventMaskLeftMouseDown | NSEventMaskRightMouseDown
TOUCHE_ECHAP = 53
MASQUE_TOUCHE = 1 << 10          # NSEventMaskKeyDown
# Actions plus larges que la colonne du journal : elles touchent l'appli, sans espace entre les deux.
ACTIONS_LONGUES = ("Ménage du disque", "Veilleur du disque")


def theme_clair(reglages: Reglages) -> bool:
    """Thème du panneau : choix de Réglages, ou apparence de macOS en « Automatique »."""
    choix = reglages.theme
    if choix == charte.THEME_CLAIR:
        return True
    if choix == charte.THEME_SOMBRE:
        return False
    apparence = NSApp.effectiveAppearance().bestMatchFromAppearancesWithNames_(
        [NSAppearanceNameAqua, NSAppearanceNameDarkAqua])
    return apparence == NSAppearanceNameAqua


def _apercu(ligne: str) -> str:
    """La dernière ligne du journal pour le pied du panneau : l'heure, puis le reste aux espaces resserrés."""
    # En français, la ligne stockée est reprise telle quelle : rien n'est découpé ni recomposé.
    if textes.langue() != textes.REFERENCE:
        try:
            quand = datetime.strptime(ligne[:19], journal.FORMAT_DATE)
        except ValueError:
            pass  # ligne ajoutée à la main ou tronquée : montrée telle quelle
        else:
            reste = ligne[21:]
            coupe = next((len(a) for a in ACTIONS_LONGUES if reste.startswith(a)), journal.LARGEUR_ACTION)
            appli, _, detail = reste[coupe:].partition(" : ")
            appli = textes_journal.nom_appli(appli.strip())
            if detail:
                appli = textes.t("FaitAppliDetail", appli,textes_journal.nom_detail(detail.strip()))
            action = textes_journal.nom_action(reste[:coupe].strip())
            return " ".join(f"{textes.heure(quand)} {action} {appli}".split())
    return " ".join((ligne[11:16] + "  " + ligne[21:]).split())


class VuePanneau(NSView):
    """Contenu du panneau. Les zones cliquables sont enregistrées pendant le dessin."""

    def initAvecDonnees_(self, donnees):
        self = objc.super(VuePanneau, self).initWithFrame_(NSMakeRect(0, 0, LARGEUR, HAUTEUR))
        if self is None:
            return None
        self.donnees = donnees          # ControleurPanneau : état, lignes, réglages, actions
        self.zones = []                 # (x, y, l, h, action, infobulle)
        self.survol = None              # (x, y) de la souris, ou None
        self.addTrackingArea_(NSTrackingArea.alloc().initWithRect_options_owner_userInfo_(
            NSZeroRect, NSTrackingMouseMoved | NSTrackingMouseEnteredAndExited | NSTrackingActiveAlways
            | NSTrackingInVisibleRect, self, None))
        return self

    def isFlipped(self):
        return True

    def acceptsFirstMouse_(self, _evenement):
        return True  # le panneau ne prend pas le focus : le premier clic doit déjà agir

    # --- Dessin -------------------------------------------------------------------

    def drawRect_(self, _rect):
        d = self.donnees
        p = charte.palette(d.clair)
        self.zones = []
        rectangle_arrondi(0.5, 0.5, LARGEUR - 1, HAUTEUR - 1, RAYON_FENETRE, p["nuit700"])
        rectangle_arrondi(1.5, 1.5, LARGEUR - 3, HAUTEUR - 3, RAYON_FENETRE - 1, p["nuit900"])
        if d.etat is None:
            ecrire(textes.t("MacPanPremierReleve"), MARGE, MARGE, LARGEUR - 2 * MARGE, 13, p["texte_second"])
            return
        self._jauge(p)
        self._entete(p)
        ecrire(textes.t("PanneauConsommateurs"), MARGE + 8, HAUT_LISTE, 200, 11, p["texte_second"])
        lignes = d.lignes()
        if not lignes:
            ecrire(textes.t("MacPanAucuneAppli"), MARGE + 8, HAUT_LISTE + 30, 260, 12, p["texte_second"])
        for i, g in enumerate(lignes):
            self._ligne(p, g, i, max(1, lignes[0].octets))
        self._pied(p)

    @objc.python_method
    def _jauge(self, p):
        d = self.donnees
        rayon = (TAILLE_JAUGE - EPAISSEUR_JAUGE) / 2
        centre = MARGE + TAILLE_JAUGE / 2
        anneau(centre, centre, rayon, EPAISSEUR_JAUGE, p["nuit700"], charte.aplat_niveau(d.niveau),
               d.etat.pourcent_pression)
        ecrire(str(d.etat.pourcent_pression), MARGE, MARGE + 22, TAILLE_JAUGE, 24, p["texte"],
               gras=True, chiffres=True, centre=True)
        ecrire(textes.t("MacPanPourcentPression"), MARGE, MARGE + 54, TAILLE_JAUGE, 10.5, p["texte_second"], centre=True)

    @objc.python_method
    def _entete(self, p):
        d = self.donnees
        x, droite = MARGE + TAILLE_JAUGE + 14, LARGEUR - MARGE
        ecrire(d.etat.cause_courte(d.reglages.seuils), x, 20, droite - x, 15,
               charte.texte_niveau(d.niveau, d.clair), gras=True)
        largeur = (droite - x - 6) / 2
        self._pastille(p, x, 48, largeur, textes.t("FmtPourcent", d.etat.libre_pourcent), textes.t("MacPanMemoireLibre"))
        self._pastille(p, x + largeur + 6, 48, largeur, fmt.go(d.etat.swap_utilise_octets), textes.t("MacPanSwapUtilise"))

    @objc.python_method
    def _pastille(self, p, x, y, largeur, valeur, libelle):
        rectangle_arrondi(x, y, largeur, 46, 8, p["nuit700"])
        ecrire(valeur, x + 10, y + 6, largeur - 14, 13, p["texte"], gras=True, chiffres=True)
        ecrire(libelle, x + 10, y + 26, largeur - 14, 10.5, p["texte_second"])

    @objc.python_method
    def _ligne(self, p, g: Groupe, i: int, plus_gros: int):
        d = self.donnees
        y = HAUT_LISTE + 22 + i * HAUTEUR_LIGNE
        x_texte, fin_texte = MARGE + 40, LARGEUR - MARGE - 74
        etat = d.suivi.etat(g)
        if self._est_survole((8, y, LARGEUR - 16, HAUTEUR_LIGNE - 4)):
            rectangle_arrondi(8, y, LARGEUR - 16, HAUTEUR_LIGNE - 4, 10, p["nuit700"])
        self.zones.append((8, y, LARGEUR - 16, HAUTEUR_LIGNE - 4, None, None, g))  # pour le clic droit

        self._icone(g, MARGE, y + 10)
        ecrire(g.libelle, x_texte, y + 6, fin_texte - x_texte, 13, p["texte"])
        # Barre de taille, relative à la plus grosse appli de la liste.
        rectangle_arrondi(x_texte, y + 27, fin_texte - x_texte, 4, 2, p["nuit700"])
        rectangle_arrondi(x_texte, y + 27, max(4, (fin_texte - x_texte) * g.octets / plus_gros), 4, 2, charte.VERT_VEILLEUR)

        if etat is None:
            ecrire(fmt.go(g.octets) + " · " + fmt.inactivite(g.inactivite) + self._marque_liste(g),
                   x_texte, y + 34, LARGEUR - MARGE - x_texte, 11, p["texte_second"], chiffres=True)
            self._bouton_fermer(p, g, y)
            return
        code = p["vert_texte"] if etat.mode == FERME else p["ambre_texte"]
        ecrire(etat.texte, x_texte, y + 34, LARGEUR - MARGE - x_texte, 11, code, chiffres=True)
        if etat.mode == RESISTE:
            self._bouton_forcer(p, g, y)

    @objc.python_method
    def _marque_liste(self, g: Groupe) -> str:
        r = self.donnees.reglages
        if r.est_jamais(g.nom):
            return " · " + textes.t("ApplJamaisFermee")
        return " · " + textes.t("ApplSacrifiable") if r.est_sacrifiable(g.nom) else ""

    @objc.python_method
    def _icone(self, g: Groupe, x, y):
        image = self.donnees.icone(g)
        if image is not None:
            image.drawInRect_fromRect_operation_fraction_respectFlipped_hints_(
                NSMakeRect(x, y, 30, 30), NSZeroRect, 2, 1.0, True, None)  # 2 : NSCompositingOperationSourceOver
            return
        # Sans icône (exécutable nu) : l'initiale sur une pastille, comme sous Windows.
        rectangle_arrondi(x, y, 30, 30, 8, charte.palette(self.donnees.clair)["nuit600"])
        ecrire(g.libelle[:1].upper(), x, y + 6, 30, 14, charte.palette(self.donnees.clair)["texte"], gras=True, centre=True)

    @objc.python_method
    def _bouton_fermer(self, p, g: Groupe, y):
        x, yb = LARGEUR - MARGE - 30, y + 10
        if self._est_survole((x, yb, 30, 30)):
            rectangle_arrondi(x, yb, 30, 30, 8, p["nuit600"])
        ecrire("✕", x, yb + 6, 30, 14, p["texte_second"], centre=True)
        self.zones.append((x, yb, 30, 30, lambda: self.donnees.fermer(g), textes.t("PanFermerAppli", g.libelle), None))

    @objc.python_method
    def _bouton_forcer(self, p, g: Groupe, y):
        x, yb, largeur = LARGEUR - MARGE - 64, y + 6, 64  # au-dessus de la ligne d'état, écrite à y + 34
        fond = p["nuit600"] if self._est_survole((x, yb, largeur, 24)) else p["nuit900"]
        rectangle_arrondi(x, yb, largeur, 24, 8, p["nuit700"])  # bouton secondaire : contour Nuit 700
        rectangle_arrondi(x + 1, yb + 1, largeur - 2, 22, 7, fond)
        ecrire(textes.t("PanForcer"), x, yb + 4, largeur, 12, p["texte"], centre=True)
        self.zones.append((x, yb, largeur, 24, lambda: self.donnees.forcer(g),
                           textes.t("MacPanForcerBulle", g.libelle), None))

    @objc.python_method
    def _pied(self, p):
        y = HAUTEUR - HAUTEUR_PIED
        couleur(p["nuit700"]).setFill()
        NSRectFill(NSMakeRect(MARGE, y, LARGEUR - 2 * MARGE, 1))
        derniere = journal.dernieres_lignes(1)
        # « 2026-11-07 10:12:03  Fermé   Safari : … », redite dans la langue affichée.
        texte = _apercu(derniere[0]) if derniere else textes.t("MacPanAucuneAction")
        ecrire(texte, MARGE + 8, y + 12, LARGEUR - 2 * MARGE - 80, 11, p["texte_second"])
        x = LARGEUR - MARGE - 60
        ecrire(textes.t("MenuJournal"), x, y + 12, 60, 11, p["vert_texte"])
        self.zones.append((x, y + 6, 60, 26, self.donnees.ouvrir_journal, textes.t("MacPanJournalBulle"), None))
        self._interrupteur(p, y + 40)

    @objc.python_method
    def _interrupteur(self, p, y):
        """Interrupteur du mode automatique (charte § 7) : piste verte quand actif, Nuit 700 sinon."""
        actif = self.donnees.reglages.mode_auto
        rectangle_arrondi(MARGE + 8, y, 36, 20, 10, charte.VERT_VEILLEUR if actif else p["nuit700"])
        rectangle_arrondi(MARGE + 8 + (18 if actif else 2), y + 2, 16, 16, 8, 0xFFFFFF)
        ecrire(textes.t("RglAuto"), MARGE + 54, y + 2, 200, 12, p["texte"])
        infobulle = textes.t("MacPanAutoDesactiver" if actif else "MacPanAutoActiver")
        self.zones.append((MARGE, y - 4, 190, 28, self.donnees.basculer_mode_auto, infobulle, None))

    # --- Souris -------------------------------------------------------------------

    @objc.python_method
    def _est_survole(self, zone) -> bool:
        if self.survol is None:
            return False
        x, y, larg, h = zone
        return x <= self.survol[0] <= x + larg and y <= self.survol[1] <= y + h

    @objc.python_method
    def _zone_sous(self, point, avec_action=True):
        for x, y, larg, h, action, infobulle, groupe in reversed(self.zones):
            if (action is not None) == avec_action and x <= point.x <= x + larg and y <= point.y <= y + h:
                return action, infobulle, groupe
        return None

    def mouseMoved_(self, evenement):
        point = self.convertPoint_fromView_(evenement.locationInWindow(), None)
        self.survol = (point.x, point.y)
        zone = self._zone_sous(point)
        self.setToolTip_(zone[1] if zone else None)
        self.setNeedsDisplay_(True)

    def mouseExited_(self, _evenement):
        self.survol = None
        self.setNeedsDisplay_(True)

    def mouseDown_(self, evenement):
        zone = self._zone_sous(self.convertPoint_fromView_(evenement.locationInWindow(), None))
        if zone:
            zone[0]()
            self.setNeedsDisplay_(True)

    def rightMouseDown_(self, evenement):
        zone = self._zone_sous(self.convertPoint_fromView_(evenement.locationInWindow(), None), avec_action=False)
        if zone:
            menu = self.donnees.menu_listes(zone[2])
            self.menu_ouvert = menu  # gardé en vie le temps du menu
            NSMenu.popUpContextMenu_withEvent_forView_(menu.ns, evenement, self)
            self.setNeedsDisplay_(True)


class ControleurPanneau:
    """Fenêtre du panneau, son état affiché et ses actions."""

    def __init__(self, reglages: Reglages, ouvrir_journal: Callable[[], None],
                 apres_fermeture: Callable[[Groupe, int], None] | None = None,
                 basculer_mode_auto: Callable[[], None] | None = None) -> None:
        self.reglages = reglages
        self.ouvrir_journal = ouvrir_journal
        self._basculer_mode_auto = basculer_mode_auto
        self.etat: EtatMemoire | None = None
        self.plus_grosses: list[Groupe] = []
        self.niveau = 0
        self.clair = False
        self.suivi = SuiviFermetures(actions.fermer, actions.forcer, actions.compter_vivants, reglages, apres_fermeture)
        self._icones: dict[str, object] = {}
        self._minuteur = None
        self._moniteurs = []
        self.fenetre = NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, LARGEUR, HAUTEUR), STYLE_SANS_BORD | STYLE_PANNEAU_NON_ACTIVANT, NSBackingStoreBuffered, False)
        self.fenetre.setOpaque_(False)
        self.fenetre.setBackgroundColor_(NSColor.clearColor())
        self.fenetre.setHasShadow_(True)
        self.fenetre.setLevel_(NIVEAU_FENETRE_STATUT)
        self.fenetre.setHidesOnDeactivate_(False)
        self.vue = VuePanneau.alloc().initAvecDonnees_(self)
        self.fenetre.setContentView_(self.vue)

    # --- Données ------------------------------------------------------------------

    def mettre_a_jour(self, etat: EtatMemoire, plus_grosses: list[Groupe], niveau: int) -> None:
        """Appelé à chaque relevé ; ne redessine que si le panneau est visible."""
        self.etat, self.plus_grosses, self.niveau = etat, plus_grosses, niveau
        if self.est_visible:
            self.clair = theme_clair(self.reglages)
            self.vue.setNeedsDisplay_(True)

    def lignes(self) -> list[Groupe]:
        return self.suivi.lignes(self.plus_grosses, NB_APPLIS)

    def icone(self, g: Groupe):
        # Une icône par appli, gardée : la redemander à chaque dessin coûterait des lectures disque.
        cle = g.nom.casefold()
        if cle not in self._icones:
            self._icones[cle] = actions.icone(g)
        return self._icones[cle]

    # --- Actions ------------------------------------------------------------------

    def fermer(self, g: Groupe) -> None:
        self.suivi.demander(g)
        self._animer()

    def forcer(self, g: Groupe) -> None:
        self.suivi.forcer(g)
        self._animer()

    def basculer_mode_auto(self) -> None:
        if self._basculer_mode_auto is not None:
            self._basculer_mode_auto()
        self.vue.setNeedsDisplay_(True)

    def menu_listes(self, g: Groupe) -> Menu:
        """Menu du clic droit sur une ligne : listes « jamais » et « sacrifiable »."""
        r = self.reglages
        menu = Menu()
        menu.element(textes.t("MacPanJamais", g.libelle), lambda: r.ajouter_jamais(g.nom), coche=r.est_jamais(g.nom))
        menu.element(textes.t("MacPanSansDemander", g.libelle), lambda: r.ajouter_sacrifiable(g.nom),
                     coche=r.est_sacrifiable(g.nom))
        if r.est_jamais(g.nom) or r.est_sacrifiable(g.nom):
            menu.separateur()
            menu.element(textes.t("MacPanRetirer"), lambda: r.retirer_des_listes(g.nom))
        return menu

    def _animer(self) -> None:
        if self._minuteur is None:
            self._minuteur = NSTimer.scheduledTimerWithTimeInterval_repeats_block_(
                INTERVALLE_ANIMATION_S, True, lambda _m: self._image())

    def _image(self) -> None:
        if self.suivi.avancer() and self.est_visible:
            self.vue.setNeedsDisplay_(True)
        # Plus rien en cours : on arrête le minuteur pour ne rien consommer.
        if not self.suivi.a_du_travail and self._minuteur is not None:
            self._minuteur.invalidate()
            self._minuteur = None

    # --- Fenêtre ------------------------------------------------------------------

    @property
    def est_visible(self) -> bool:
        return bool(self.fenetre.isVisible())

    def basculer(self, bouton_statut) -> None:
        if self.est_visible:
            self.cacher()
        else:
            self.montrer(bouton_statut)

    def montrer(self, bouton_statut) -> None:
        """Ouvre le panneau sous l'icône, sans sortir de l'écran."""
        self.clair = theme_clair(self.reglages)
        self.vue.survol = None
        cadre = bouton_statut.window().frame() if bouton_statut is not None else None
        ecran = (bouton_statut.window().screen() if bouton_statut is not None else None) or NSScreen.mainScreen()
        zone = ecran.visibleFrame()
        if cadre is not None:
            x = cadre.origin.x + cadre.size.width / 2 - LARGEUR / 2
            y = cadre.origin.y - HAUTEUR - 4
        else:
            x = zone.origin.x + zone.size.width - LARGEUR - 8
            y = zone.origin.y + zone.size.height - HAUTEUR - 4
        x = max(zone.origin.x + 8, min(x, zone.origin.x + zone.size.width - LARGEUR - 8))
        self.fenetre.setFrameOrigin_((x, y))
        self.vue.setNeedsDisplay_(True)
        self.fenetre.orderFrontRegardless()
        # Un clic ailleurs (autre appli) ou Échap referme le panneau, comme un menu.
        self._moniteurs = [
            NSEvent.addGlobalMonitorForEventsMatchingMask_handler_(MASQUE_CLICS, lambda _e: self.cacher()),
            NSEvent.addLocalMonitorForEventsMatchingMask_handler_(MASQUE_TOUCHE, self._touche),
        ]

    def _touche(self, evenement):
        if evenement.keyCode() == TOUCHE_ECHAP:
            self.cacher()
            return None
        return evenement

    def cacher(self) -> None:
        for moniteur in self._moniteurs:
            NSEvent.removeMonitor_(moniteur)
        self._moniteurs = []
        self.fenetre.orderOut_(None)
        self._icones.clear()  # une appli mise à jour peut changer d'icône

    def capturer(self, chemin: str) -> None:
        """Enregistre le rendu du panneau en PNG, sans l'afficher (vérification et CI)."""
        rep = self.vue.bitmapImageRepForCachingDisplayInRect_(self.vue.bounds())
        self.vue.cacheDisplayInRect_toBitmapImageRep_(self.vue.bounds(), rep)
        rep.representationUsingType_properties_(4, {}).writeToFile_atomically_(chemin, True)  # 4 : PNG


def ouvrir_fichier(chemin: str) -> None:
    NSWorkspace.sharedWorkspace().openFile_(chemin)
