"""
Grande fenêtre de RamWatch (0.4, charte « Veilleur de nuit »), pendant de FenetrePrincipale.cs.

Un menu latéral (logo du hibou, rubriques) et une zone de page. Tout est dessiné à la main dans
une seule vue retournée, comme sous Windows. Adaptations au Mac : barre de titre transparente
(les trois boutons de fenêtre se posent sur le menu latéral, comme dans les réglages de macOS),
icônes SF Symbols à la place de Segoe Fluent Icons, À propos par le panneau standard de macOS.

Rafraîchissement chaque seconde tant que la fenêtre est à l'écran, animation à 30 images par
seconde seulement quand une page en a besoin ; rien ne tourne fenêtre fermée ou réduite.
"""

from collections.abc import Callable
from dataclasses import dataclass

import objc
from AppKit import (
    NSAppearance, NSAppearanceNameAqua, NSAppearanceNameDarkAqua, NSApplication, NSBackingStoreBuffered, NSBezierPath,
    NSImage, NSImageSymbolConfiguration, NSMakeRect,
    NSTrackingActiveInKeyWindow, NSTrackingArea, NSTrackingInVisibleRect, NSTrackingMouseMoved, NSView, NSWindow,
    NSZeroRect,
)
from Foundation import NSObject, NSTimer

from . import charte, textes
from .dessin import couleur, ecrire, texte
from .pages import Donnees, Page
from .panneau import theme_clair

LARGEUR, HAUTEUR = 1000, 660
LARGEUR_MENU = 190
HAUTEUR_RUBRIQUE = 36
HAUT_RUBRIQUES = 92        # sous les trois boutons de fenêtre, le logo et le nom
TAILLE_LOGO = 32
RAFRAICHISSEMENT_S = 1.0
IMAGE_S = 1 / 30

# Style : titrée, fermable, réductible, contenu sous la barre de titre (rendue transparente).
STYLE_FENETRE = (1 << 0) | (1 << 1) | (1 << 2) | (1 << 15)
TOUCHE_TAB, TOUCHE_ENTREE, TOUCHE_ESPACE = 48, 36, 49
MAJ = 1 << 17
COMMANDE = 1 << 20


@dataclass
class Rubrique:
    libelle: str
    symbole: str                     # nom SF Symbols
    page: str | None                 # nom de page, ou None (action)
    action: Callable[[], None] | None = None
    en_bas: bool = False
    nouveau: bool = False            # mention « nouveau » pendant la version qui l'apporte (0.9)


RUBRIQUES = [
    Rubrique("Accueil", "house", "Accueil"),
    Rubrique("Applis", "square.grid.2x2", "Applis"),
    Rubrique("Processeur", "cpu", "Processeur"),
    Rubrique("Démarrage", "power", "Démarrage", nouveau=True),
    Rubrique("Disque", "internaldrive", "Disque", nouveau=True),
    Rubrique("Bilan", "chart.xyaxis.line", "Bilan"),
    Rubrique("Conseils", "lightbulb", "Conseils"),
    Rubrique("Journal", "list.bullet.rectangle", "Journal"),
    Rubrique("Réglages", "gearshape", "Réglages", en_bas=True),
    Rubrique("À propos", "info.circle", None, en_bas=True),
]
# Le libellé français reste l'identifiant de la rubrique (et le nom de sa page) : seul l'affichage se traduit.
CLES_RUBRIQUES = {
    "Accueil": "MenuAccueil", "Applis": "MacNavApplis", "Processeur": "MenuProcesseur", "Démarrage": "MenuDemarrage",
    "Disque": "MenuDisque", "Bilan": "MenuBilan", "Conseils": "MenuConseils", "Journal": "MenuJournal",
    "Réglages": "MenuReglages", "À propos": "MenuAPropos",
}


def symbole(nom: str, code: int, taille: float = 15) -> NSImage | None:
    """Icône SF Symbols teintée dans la couleur de la charte (macOS 12 et plus)."""
    image = NSImage.imageWithSystemSymbolName_accessibilityDescription_(nom, None)
    if image is None:
        return None
    taille_conf = NSImageSymbolConfiguration.configurationWithPointSize_weight_(taille, 0.0)
    teinte = NSImageSymbolConfiguration.configurationWithHierarchicalColor_(couleur(code))
    configuration = taille_conf.configurationByApplyingConfiguration_(teinte)
    return image.imageWithSymbolConfiguration_(configuration)


def _rectangle(x: float, y: float, largeur: float, hauteur: float) -> None:
    NSBezierPath.fillRect_(NSMakeRect(x, y, largeur, hauteur))


def _arrondi(x: float, y: float, largeur: float, hauteur: float, rayon: float) -> None:
    NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(NSMakeRect(x, y, largeur, hauteur), rayon, rayon).fill()


class VueFenetre(NSView):
    def initAvecHote_(self, hote):
        self = objc.super(VueFenetre, self).initWithFrame_(NSMakeRect(0, 0, LARGEUR, HAUTEUR))
        if self is None:
            return None
        self.hote = hote
        self.survolee = None
        self.addTrackingArea_(NSTrackingArea.alloc().initWithRect_options_owner_userInfo_(
            NSZeroRect, NSTrackingMouseMoved | NSTrackingActiveInKeyWindow | NSTrackingInVisibleRect, self, None))
        return self

    def isFlipped(self):
        return True

    def acceptsFirstResponder(self):
        return True

    def acceptsFirstMouse_(self, _evenement):
        return True

    def drawRect_(self, _rect):
        h = self.hote
        p = charte.palette(h.donnees.clair)
        largeur, hauteur = self.bounds().size.width, self.bounds().size.height
        couleur(p["nuit900"]).setFill()
        _rectangle(0, 0, largeur, hauteur)
        self._menu(p, hauteur)
        h.page_courante.dessiner(LARGEUR_MENU, 0, largeur - LARGEUR_MENU, hauteur)

    @objc.python_method
    def _menu(self, p, hauteur):
        h = self.hote
        couleur(p["nuit950"]).setFill()
        _rectangle(0, 0, LARGEUR_MENU, hauteur)
        logo = NSApplication.sharedApplication().applicationIconImage()
        if logo is not None:
            logo.drawInRect_fromRect_operation_fraction_respectFlipped_hints_(
                NSMakeRect(16, 44, TAILLE_LOGO, TAILLE_LOGO), NSZeroRect, 2, 1.0, True, None)
        ecrire("RamWatch", 56, 50, 120, 15, p["texte"], gras=True)
        h.zones_menu = []
        y_haut, y_bas = HAUT_RUBRIQUES, hauteur - 14 - 2 * HAUTEUR_RUBRIQUE
        for r in RUBRIQUES:
            if r.en_bas:
                y, y_bas = y_bas, y_bas + HAUTEUR_RUBRIQUE
            else:
                y, y_haut = y_haut, y_haut + HAUTEUR_RUBRIQUE + 2
            active = r.page is not None and r.page == h.nom_page
            x, larg = 10, LARGEUR_MENU - 20
            if active or r.libelle == self.survolee:
                couleur(p["nuit800"] if active else p["nuit600"]).setFill()
                _arrondi(x, y, larg, HAUTEUR_RUBRIQUE, 6)
            if active:  # filet Or de 3 pt à gauche (charte § 7)
                couleur(charte.OR).setFill()
                _rectangle(x, y + 8, 3, HAUTEUR_RUBRIQUE - 16)
            icone = symbole(r.symbole, p["or_texte"] if active else p["texte_second"])
            if icone is not None:
                taille = icone.size()
                icone.drawInRect_fromRect_operation_fraction_respectFlipped_hints_(
                    NSMakeRect(x + 14 + (18 - taille.width) / 2, y + (HAUTEUR_RUBRIQUE - taille.height) / 2,
                               taille.width, taille.height), NSZeroRect, 2, 1.0, True, None)
            ecrire(textes.t(CLES_RUBRIQUES[r.libelle]), x + 42, y + 9, 120, 13, p["texte"] if active else p["texte_second"])
            if r.nouveau:  # comme la maquette : « nouveau » en Vert clair, à droite de la rubrique
                mention = textes.t("MacNavNouveau")
                l_nouveau = texte(mention, 11, 0).size().width
                ecrire(mention, x + larg - 10 - l_nouveau, y + 11, l_nouveau + 2, 11, p["vert_texte"])
            nb = h.nb_conseils() if r.page == "Conseils" else 0
            if nb:  # pastille de compteur : fond Or, texte Nuit 950
                couleur(charte.OR).setFill()
                _arrondi(x + larg - 34, y + 9, 22, 18, 9)
                ecrire(str(nb), x + larg - 34, y + 10, 22, 11, charte.ENCRE_APLAT, gras=True, centre=True)
            h.zones_menu.append((x, y, larg, HAUTEUR_RUBRIQUE, r))

    # --- Souris et clavier -----------------------------------------------------------

    @objc.python_method
    def _point(self, evenement):
        point = self.convertPoint_fromView_(evenement.locationInWindow(), None)
        return point.x, point.y

    @objc.python_method
    def _rubrique(self, x, y):
        for rx, ry, rl, rh, r in self.hote.zones_menu:
            if rx <= x <= rx + rl and ry <= y <= ry + rh:
                return r
        return None

    def mouseMoved_(self, evenement):
        x, y = self._point(evenement)
        r = self._rubrique(x, y) if x < LARGEUR_MENU else None
        change = (r.libelle if r else None) != self.survolee
        self.survolee = r.libelle if r else None
        page = self.hote.page_courante
        if x >= LARGEUR_MENU and page.survoler(x, y):
            change = True
        elif x < LARGEUR_MENU and page.survoler(-1, -1):
            change = True
        self.setToolTip_(page.infobulle() if x >= LARGEUR_MENU else None)
        if change:
            self.setNeedsDisplay_(True)

    def mouseDown_(self, evenement):
        x, y = self._point(evenement)
        if x < LARGEUR_MENU:
            r = self._rubrique(x, y)
            if r is not None:
                self.hote.choisir(r)
            return
        if self.hote.page_courante.clic(x, y):
            self.hote.actualiser()

    def scrollWheel_(self, evenement):
        if self.hote.page_courante.molette(evenement.scrollingDeltaY()):
            self.setNeedsDisplay_(True)

    def keyDown_(self, evenement):
        code, drapeaux = evenement.keyCode(), evenement.modifierFlags()
        page = self.hote.page_courante
        if code == TOUCHE_TAB and drapeaux & COMMANDE:
            return  # Cmd+Tab appartient à macOS
        if code == TOUCHE_TAB:
            traite = page.touche(tab=True, arriere=bool(drapeaux & MAJ))
        elif code in (TOUCHE_ENTREE, TOUCHE_ESPACE):
            traite = page.touche(valider=True)
        else:
            traite = False
        if traite:
            self.setNeedsDisplay_(True)
        else:
            objc.super(VueFenetre, self).keyDown_(evenement)


class _DelegueFenetre(NSObject):
    """Arrête les minuteurs quand la fenêtre se ferme ou se réduit : rien ne tourne pour un écran invisible."""

    def initAvecHote_(self, hote):
        self = objc.super(_DelegueFenetre, self).init()
        if self is None:
            return None
        self.hote = hote
        return self

    def windowWillClose_(self, _notification):
        self.hote.arreter()

    def windowDidMiniaturize_(self, _notification):
        self.hote.arreter()

    def windowDidDeminiaturize_(self, _notification):
        self.hote.demarrer()


class FenetrePrincipale:
    """La fenêtre, ses pages et ses minuteurs."""

    def __init__(self, donnees: Donnees, pages: dict[str, Page], nb_conseils: Callable[[], int],
                 ouvrir_a_propos: Callable[[], None]) -> None:
        self.donnees, self.pages = donnees, pages
        self.nb_conseils = nb_conseils
        self.nom_page = "Accueil"
        self.zones_menu = []
        for r in RUBRIQUES:
            if r.page is None:
                r.action = ouvrir_a_propos
        self.fenetre = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, LARGEUR, HAUTEUR), STYLE_FENETRE, NSBackingStoreBuffered, False)
        self.fenetre.setTitle_("RamWatch")
        self.fenetre.setTitlebarAppearsTransparent_(True)
        self.fenetre.setTitleVisibility_(1)  # NSWindowTitleHidden : le nom est dans le menu latéral
        self.fenetre.setReleasedWhenClosed_(False)
        self.fenetre.setMinSize_((LARGEUR, HAUTEUR))
        self.vue = VueFenetre.alloc().initAvecHote_(self)
        self.fenetre.setContentView_(self.vue)
        self.delegue = _DelegueFenetre.alloc().initAvecHote_(self)
        self.fenetre.setDelegate_(self.delegue)
        self._rafraichir = None
        self._animation = None
        self._menu_ouvert = None
        self._clair_applique: bool | None = None   # thème de la barre de titre et du fond, déjà posé
        donnees.menu_contextuel = self.ouvrir_menu

    def ouvrir_menu(self, menu, x: float, y: float) -> None:
        """Menu déroulant ancré dans la page (coordonnées de la vue, y vers le bas)."""
        self._menu_ouvert = menu  # gardé en vie le temps du menu
        menu.ns.popUpMenuPositioningItem_atLocation_inView_(None, (x, y), self.vue)
        self.actualiser()

    @property
    def page_courante(self) -> Page:
        return self.pages[self.nom_page]

    def choisir(self, r: Rubrique) -> None:
        if r.page is None:
            if r.action is not None:
                r.action()
            return
        self.montrer(r.page)

    def montrer(self, nom: str) -> None:
        """Ouvre la fenêtre sur une page (menu de l'icône, boutons du panneau)."""
        if nom in self.pages:
            self.nom_page = nom
        # À chaque arrivée sur l'Accueil, ses jauges se remplissent depuis zéro (0.8.0).
        rejouer = getattr(self.page_courante, "rejouer", None)
        if rejouer is not None:
            rejouer()
        self.appliquer_theme()
        if not self.fenetre.isVisible():
            self.fenetre.center()
        NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        self.fenetre.makeKeyAndOrderFront_(None)
        self.fenetre.makeFirstResponder_(self.vue)
        self.demarrer()
        self.actualiser()

    def appliquer_theme(self) -> None:
        self.donnees.clair = self._clair_applique = theme_clair(self.donnees.reglages)
        # Barre de titre et boutons de fenêtre accordés au thème choisi dans Réglages.
        self.fenetre.setAppearance_(NSAppearance.appearanceNamed_(
            NSAppearanceNameAqua if self.donnees.clair else NSAppearanceNameDarkAqua))
        self.fenetre.setBackgroundColor_(couleur(charte.palette(self.donnees.clair)["nuit950"]))

    @property
    def est_affichee(self) -> bool:
        """Vraiment à l'écran : visible et pas réduite dans le Dock."""
        return bool(self.fenetre.isVisible()) and not self.fenetre.isMiniaturized()

    def demarrer(self) -> None:
        if self._rafraichir is None:
            self._rafraichir = NSTimer.scheduledTimerWithTimeInterval_repeats_block_(
                RAFRAICHISSEMENT_S, True, lambda _m: self.actualiser())

    def arreter(self) -> None:
        # Une fermeture suivie (page Applis) garde le minuteur pour en noter l'issue.
        if any(p.occupee for p in self.pages.values()):
            return
        for minuteur in (self._rafraichir, self._animation):
            if minuteur is not None:
                minuteur.invalidate()
        self._rafraichir = self._animation = None

    def actualiser(self) -> None:
        """Relit les données de toutes les pages (une fermeture lancée depuis Applis doit être
        suivie même si l'on a changé de page), relance l'animation si la page courante bouge."""
        # Thème changé dans Réglages, ou apparence de macOS changée en « Automatique » : appliqué aussitôt.
        if theme_clair(self.donnees.reglages) != self._clair_applique:
            self.appliquer_theme()
        animer = False
        for nom, page in self.pages.items():
            if page.actualiser() and nom == self.nom_page:
                animer = True
        if animer and self._animation is None:
            self._animation = NSTimer.scheduledTimerWithTimeInterval_repeats_block_(IMAGE_S, True, lambda _m: self._image())
        if self.est_affichee:
            self.vue.setNeedsDisplay_(True)
        elif not any(p.occupee for p in self.pages.values()):
            self.arreter()

    def _image(self) -> None:
        if not self.page_courante.animer() and self._animation is not None:
            self._animation.invalidate()
            self._animation = None
        self.vue.setNeedsDisplay_(True)

    def capturer(self, chemin: str, nom: str) -> None:
        """PNG d'une page sans afficher la fenêtre (vérification et CI)."""
        self.nom_page = nom
        for page in self.pages.values():
            page.actualiser()
        while self.page_courante.animer():  # valeurs finales, sans fondu
            pass
        rep = self.vue.bitmapImageRepForCachingDisplayInRect_(self.vue.bounds())
        self.vue.cacheDisplayInRect_toBitmapImageRep_(self.vue.bounds(), rep)
        rep.representationUsingType_properties_(4, {}).writeToFile_atomically_(chemin, True)

