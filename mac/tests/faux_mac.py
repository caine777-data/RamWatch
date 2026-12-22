"""
Faux modules AppKit, Foundation, Quartz et objc : juste assez pour importer, dessiner et cliquer
l'interface de RamWatch sans Mac, en notant tout texte qui serait affiché.

installer() les pose dans sys.modules ; il n'est appelé que par releve_textes.py, lancé dans son
propre processus : les essais ordinaires (dont test_macos.py, sauté hors macOS) ne les voient jamais.
Les classes qui portent du texte sont écrites une à une : une méthode inconnue fait échouer le
relevé au lieu de laisser passer un texte sans le noter. Seules les classes de pur dessin
(couleurs, tracés, styles) acceptent n'importe quel appel.
"""

import math
import sys
import types

# Mesure approchée d'un texte : la mise en page en dépend (retour des puces, étiquettes qui se
# chevauchent), il faut seulement qu'elle soit la même d'un relevé à l'autre.
# Largeur moyenne d'un caractère de la police de macOS, mesurée sur les images de la machine Mac.
# Des pages choisissent leur mise en page d'après la largeur d'un texte : elles doivent décider ici
# comme sur un Mac.
CHASSE = 0.46
INTERLIGNE = 1.25


class Carnet:
    """Ce que l'interface factice a montré depuis le dernier vider()."""

    def __init__(self) -> None:
        self.vider()

    def vider(self) -> None:
        self.textes: list[str] = []          # textes affichés, dans l'ordre
        self.dessins: list[tuple] = []       # (texte ou None, x, y, largeur, hauteur) : pour survoler et cliquer
        self.fenetres: list = []             # fenêtres mises à l'écran
        self.minuteurs: list = []
        self.boutons_barre: list = []
        self.dernier_menu = None
        self.evenement = None                # ce que rend NSApplication.currentEvent()

    def noter(self, texte, genre: str = "") -> None:
        if texte is None:
            return
        self.textes.append(f"{genre} : {texte}" if genre else str(texte))

    def noter_menu(self, menu) -> None:
        self.dernier_menu = menu
        self.noter(menu.titre, "menu")
        self.textes.extend(lignes_menu(menu))


CARNET = Carnet()


def lignes_menu(menu, retrait: str = "  "):
    """Un menu en lignes de texte, avec coches, grisés et sous-menus : tout cela se voit à l'écran."""
    for el in menu.elements:
        if el.separateur:
            yield retrait + "---"
            continue
        coche = "[x] " if el.coche else ""
        grise = "" if el.actif else " (grisé)"
        yield f"{retrait}{coche}{el.titre}{grise}"
        if el.sous_menu is not None:
            yield from lignes_menu(el.sous_menu, retrait + "    ")


# --- Géométrie et événements ------------------------------------------------------------

class Point:
    def __init__(self, x=0.0, y=0.0):
        self.x, self.y = x, y


class Taille:
    def __init__(self, width=0.0, height=0.0):
        self.width, self.height = width, height


class Rect:
    def __init__(self, x=0.0, y=0.0, width=0.0, height=0.0):
        self.origin, self.size = Point(x, y), Taille(width, height)


class Evenement:
    def __init__(self, x=0.0, y=0.0, genre=2, drapeaux=0, touche=0):
        self._point, self._genre, self._drapeaux, self._touche = Point(x, y), genre, drapeaux, touche

    def locationInWindow(self):
        return self._point

    def type(self):
        return self._genre

    def modifierFlags(self):
        return self._drapeaux

    def keyCode(self):
        return self._touche


def _forme(rect) -> None:
    CARNET.dessins.append((None, rect.origin.x, rect.origin.y, rect.size.width, rect.size.height))


# --- Pur dessin : aucun texte ne passe par là ---------------------------------------------

class _MetaPermissive(type):
    def __getattr__(cls, _nom):
        return lambda *_a, **_k: cls()


class Permissif(metaclass=_MetaPermissive):
    def __getattr__(self, _nom):
        return lambda *_a, **_k: self


class NSColor(Permissif):
    pass


class NSAppearance(Permissif):
    pass


class NSMutableParagraphStyle(Permissif):
    pass


class NSTrackingArea(Permissif):
    pass


class NSImageSymbolConfiguration(Permissif):
    pass


class NSGraphicsContext(Permissif):
    pass


class NSURL(Permissif):
    pass


class NSBezierPath(Permissif):
    # Les rectangles sont notés : un interrupteur n'a pas de texte, on le retrouve par sa forme.
    @classmethod
    def fillRect_(cls, rect):
        _forme(rect)

    @classmethod
    def bezierPathWithRoundedRect_xRadius_yRadius_(cls, rect, _rx, _ry):
        _forme(rect)
        return cls()

    @classmethod
    def bezierPathWithOvalInRect_(cls, _rect):
        return cls()

    @classmethod
    def bezierPathWithRect_(cls, _rect):
        return cls()


def NSRectFill(rect):
    _forme(rect)


class NSFont:
    def __init__(self, taille):
        self.taille = taille

    @classmethod
    def systemFontOfSize_weight_(cls, taille, _poids):
        return cls(taille)

    @classmethod
    def monospacedDigitSystemFontOfSize_weight_(cls, taille, _poids):
        return cls(taille)


class NSImage:
    def __init__(self):
        self._taille = Taille(16, 16)

    @classmethod
    def imageWithSystemSymbolName_accessibilityDescription_(cls, _nom, description):
        CARNET.noter(description, "description d'image")
        return cls()

    @classmethod
    def imageWithSize_flipped_drawingHandler_(cls, taille, _retournee, dessiner):
        dessiner(Rect(0, 0, taille.width, taille.height))
        return cls()

    def imageWithSymbolConfiguration_(self, _configuration):
        return self

    def size(self):
        return self._taille

    def setTemplate_(self, _modele):
        pass

    def setAccessibilityDescription_(self, description):
        CARNET.noter(description, "description d'image")

    def drawInRect_fromRect_operation_fraction_respectFlipped_hints_(self, *_a):
        pass


# --- Texte -----------------------------------------------------------------------------

NSFontAttributeName = "NSFont"
NSForegroundColorAttributeName = "NSColor"
NSParagraphStyleAttributeName = "NSParagraphStyle"


class NSAttributedString:
    def __init__(self):
        self.chaine, self.taille = "", 13.0

    @classmethod
    def alloc(cls):
        return cls()

    def initWithString_(self, chaine):
        self.chaine = str(chaine)
        return self

    def initWithString_attributes_(self, chaine, attributs):
        police = (attributs or {}).get(NSFontAttributeName)
        if police is not None:
            self.taille = police.taille
        return self.initWithString_(chaine)

    def string(self):
        return self.chaine

    def size(self):
        return Taille(len(self.chaine) * self.taille * CHASSE, self.taille * INTERLIGNE)

    def boundingRectWithSize_options_(self, place, _options):
        entiere = self.size()
        lignes = max(1, math.ceil(entiere.width / max(1.0, place.width)))
        return Rect(0, 0, min(entiere.width, place.width), lignes * entiere.height)

    def drawInRect_(self, rect):
        CARNET.noter(self.chaine)
        CARNET.dessins.append((self.chaine, rect.origin.x, rect.origin.y, rect.size.width, rect.size.height))

    def drawAtPoint_(self, point):
        taille = self.size()
        self.drawInRect_(Rect(point[0], point[1], taille.width, taille.height))


# --- Vues et fenêtres --------------------------------------------------------------------

class NSObject:
    @classmethod
    def alloc(cls):
        return cls.__new__(cls)

    def init(self):
        return self


class NSView(NSObject):
    def initWithFrame_(self, cadre):
        self._cadre = cadre
        self._fenetre = None
        self.infobulle_posee = None
        return self

    def bounds(self):
        return Rect(0, 0, self._cadre.size.width, self._cadre.size.height)

    def frame(self):
        return self._cadre

    def setFrame_(self, cadre):
        self._cadre = cadre

    def window(self):
        return self._fenetre

    def addTrackingArea_(self, _zone):
        pass

    def setNeedsDisplay_(self, _oui):
        pass

    def convertPoint_fromView_(self, point, _vue):
        return point

    def setToolTip_(self, texte):
        self.infobulle_posee = texte

    def keyDown_(self, _evenement):
        pass

    def bitmapImageRepForCachingDisplayInRect_(self, _rect):
        return Permissif()

    def cacheDisplayInRect_toBitmapImageRep_(self, rect, _image):
        self.drawRect_(rect)


class NSWindow(NSObject):
    def initWithContentRect_styleMask_backing_defer_(self, cadre, _style, _fond, _differe):
        self._cadre, self._visible, self._vue, self.titre = cadre, False, None, None
        return self

    def setTitle_(self, titre):
        self.titre = titre
        CARNET.noter(titre, "titre de fenêtre")

    def setSubtitle_(self, titre):
        CARNET.noter(titre, "sous-titre de fenêtre")

    def setContentView_(self, vue):
        self._vue = vue
        vue._fenetre = self

    def contentView(self):
        return self._vue

    def isVisible(self):
        return self._visible

    def isMiniaturized(self):
        return False

    def _montrer(self):
        self._visible = True
        CARNET.fenetres.append(self)

    def makeKeyAndOrderFront_(self, _expediteur):
        self._montrer()

    def orderFrontRegardless(self):
        self._montrer()

    def orderOut_(self, _expediteur):
        self._visible = False

    def frame(self):
        return self._cadre

    def screen(self):
        return NSScreen()

    def center(self):
        pass

    def setFrameOrigin_(self, _origine):
        pass

    def setOpaque_(self, _oui):
        pass

    def setBackgroundColor_(self, _couleur):
        pass

    def setHasShadow_(self, _oui):
        pass

    def setLevel_(self, _niveau):
        pass

    def setHidesOnDeactivate_(self, _oui):
        pass

    def setTitlebarAppearsTransparent_(self, _oui):
        pass

    def setTitleVisibility_(self, _mode):
        pass

    def setReleasedWhenClosed_(self, _oui):
        pass

    def setMinSize_(self, _taille):
        pass

    def makeFirstResponder_(self, _vue):
        pass

    def setDelegate_(self, _delegue):
        pass

    def setAppearance_(self, _apparence):
        pass


class NSPanel(NSWindow):
    pass


class NSScreen:
    @classmethod
    def mainScreen(cls):
        return cls()

    @classmethod
    def screens(cls):
        return [cls()]

    def visibleFrame(self):
        return Rect(0, 0, 1440, 875)

    def frame(self):
        return Rect(0, 0, 1440, 900)


class NSEvent:
    @staticmethod
    def addGlobalMonitorForEventsMatchingMask_handler_(_masque, _fonction):
        return object()

    @staticmethod
    def addLocalMonitorForEventsMatchingMask_handler_(_masque, _fonction):
        return object()

    @staticmethod
    def removeMonitor_(_moniteur):
        pass


# --- Menus et barre des menus -------------------------------------------------------------

class NSMenu(NSObject):
    def init(self):
        return self.initWithTitle_("")

    def initWithTitle_(self, titre):
        self.titre, self.elements = titre, []
        return self

    def setAutoenablesItems_(self, _oui):
        pass

    def addItem_(self, element):
        self.elements.append(element)

    @staticmethod
    def popUpContextMenu_withEvent_forView_(menu, _evenement, _vue):
        CARNET.noter_menu(menu)

    def popUpMenuPositioningItem_atLocation_inView_(self, _element, _point, _vue):
        CARNET.noter_menu(self)


class NSMenuItem(NSObject):
    def initWithTitle_action_keyEquivalent_(self, titre, action, _touche):
        self.titre, self.action, self.cible = titre, action, None
        self.actif, self.coche, self.separateur, self.sous_menu = True, False, False, None
        return self

    @classmethod
    def separatorItem(cls):
        element = cls.alloc().initWithTitle_action_keyEquivalent_("", None, "")
        element.separateur = True
        return element

    def title(self):
        return self.titre

    def setTitle_(self, titre):
        self.titre = titre

    def setTarget_(self, cible):
        self.cible = cible

    def setAction_(self, action):
        self.action = action

    def setEnabled_(self, actif):
        self.actif = bool(actif)

    def setState_(self, etat):
        self.coche = bool(etat)

    def setSubmenu_(self, menu):
        self.sous_menu = menu

    def setToolTip_(self, texte):
        CARNET.noter(texte, "infobulle de menu")


class _BoutonBarre(NSView):
    def setTarget_(self, cible):
        self.cible = cible

    def setAction_(self, action):
        self.action = action

    def sendActionOn_(self, _masque):
        pass

    def setImage_(self, _image):
        pass

    def setTitle_(self, titre):
        CARNET.noter(titre, "titre dans la barre des menus")

    def setToolTip_(self, texte):
        CARNET.noter(texte, "infobulle de l'icône")

    def performClick_(self, _expediteur):
        # macOS ouvre ici le menu attaché à l'icône : c'est le moment où son texte est visible.
        if self.element.menu is not None:
            CARNET.noter_menu(self.element.menu)


class _ElementBarre:
    def __init__(self):
        self.menu = None
        self._bouton = _BoutonBarre.alloc().initWithFrame_(Rect(1200, 875, 24, 24))
        self._bouton.element = self
        fenetre = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(Rect(1200, 875, 24, 24), 0, 2, False)
        fenetre.setContentView_(self._bouton)
        CARNET.boutons_barre.append(self._bouton)

    def button(self):
        return self._bouton

    def setMenu_(self, menu):
        self.menu = menu


class NSStatusBar:
    @classmethod
    def systemStatusBar(cls):
        return cls()

    def statusItemWithLength_(self, _longueur):
        return _ElementBarre()


# --- Application, espace de travail, minuteurs --------------------------------------------

NSAppearanceNameAqua = "NSAppearanceNameAqua"
NSAppearanceNameDarkAqua = "NSAppearanceNameDarkAqua"


class _Apparence:
    def bestMatchFromAppearancesWithNames_(self, _noms):
        return NSAppearanceNameDarkAqua


class _Application:
    def currentEvent(self):
        return CARNET.evenement

    def activateIgnoringOtherApps_(self, _oui):
        pass

    def applicationIconImage(self):
        return NSImage()

    def effectiveAppearance(self):
        return _Apparence()

    def orderFrontStandardAboutPanelWithOptions_(self, options):
        for cle, valeur in options.items():
            CARNET.noter(getattr(valeur, "chaine", valeur), f"À propos, {cle}")

    def setActivationPolicy_(self, _politique):
        pass

    def setDelegate_(self, _delegue):
        pass

    def run(self):
        pass

    def terminate_(self, _expediteur):
        pass


_APPLICATION = _Application()


class NSApplication:
    @staticmethod
    def sharedApplication():
        return _APPLICATION


class _EspaceDeTravail:
    def openFile_(self, _chemin):
        return True

    def openURL_(self, _adresse):
        return True

    def iconForFile_(self, _chemin):
        return NSImage()

    def accessibilityDisplayShouldReduceMotion(self):
        # Animations réduites : l'horloge du relevé est arrêtée, un clignement du hibou n'y finirait jamais.
        return True

    def runningApplications(self):
        return []

    def frontmostApplication(self):
        return None


class NSWorkspace:
    @staticmethod
    def sharedWorkspace():
        return _EspaceDeTravail()


class NSRunningApplication:
    @staticmethod
    def runningApplicationWithProcessIdentifier_(_pid):
        return None


class Minuteur:
    def __init__(self, fonction):
        self._fonction, self.valide = fonction, True
        CARNET.minuteurs.append(self)

    def declencher(self):
        if self.valide:
            self._fonction(self)

    def invalidate(self):
        self.valide = False


class NSTimer:
    @staticmethod
    def scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(_s, cible, selecteur, _info, _repete):
        return Minuteur(lambda m: getattr(cible, selecteur.replace(":", "_"))(m))

    @staticmethod
    def scheduledTimerWithTimeInterval_repeats_block_(_s, _repete, fonction):
        return Minuteur(fonction)


class NSLocale:
    @staticmethod
    def preferredLanguages():
        return ["fr-FR"]

    @staticmethod
    def currentLocale():
        return None


class NSDateFormatter:
    @staticmethod
    def dateFormatFromTemplate_options_locale_(_gabarit, _options, _locale):
        return "HH"


def _module(nom: str, **contenu) -> types.ModuleType:
    module = types.ModuleType(nom)
    module.__dict__.update(contenu)
    return module


def installer() -> Carnet:
    """Pose les faux modules dans sys.modules (à la place des vrais, même sur un Mac) et rend le carnet."""
    classes = (
        NSAppearance, NSApplication, NSAttributedString, NSBezierPath, NSColor, NSEvent, NSFont, NSGraphicsContext,
        NSImage, NSImageSymbolConfiguration, NSMenu, NSMenuItem, NSMutableParagraphStyle, NSPanel, NSRunningApplication,
        NSScreen, NSStatusBar, NSTrackingArea, NSView, NSWindow, NSWorkspace,
    )
    appkit = {c.__name__: c for c in classes}
    appkit.update(
        NSApp=_APPLICATION, NSRectFill=NSRectFill, NSZeroRect=Rect(), NSObject=NSObject,
        NSMakeRect=Rect, NSMakeSize=Taille,
        NSApplicationActivationPolicyAccessory=1, NSBackingStoreBuffered=2,
        NSAppearanceNameAqua=NSAppearanceNameAqua, NSAppearanceNameDarkAqua=NSAppearanceNameDarkAqua,
        NSFontAttributeName=NSFontAttributeName, NSForegroundColorAttributeName=NSForegroundColorAttributeName,
        NSParagraphStyleAttributeName=NSParagraphStyleAttributeName,
        NSLineBreakByTruncatingTail=4, NSLineBreakByWordWrapping=0, NSTextAlignmentCenter=1,
        NSTrackingActiveAlways=0x80, NSTrackingActiveInKeyWindow=0x20, NSTrackingInVisibleRect=0x200,
        NSTrackingMouseEnteredAndExited=0x01, NSTrackingMouseMoved=0x02,
    )
    sys.modules["AppKit"] = _module("AppKit", **appkit)
    sys.modules["Foundation"] = _module(
        "Foundation", NSObject=NSObject, NSTimer=NSTimer, NSAttributedString=NSAttributedString, NSMakeSize=Taille,
        NSURL=NSURL, NSLocale=NSLocale, NSDateFormatter=NSDateFormatter)
    sys.modules["Quartz"] = _module(
        "Quartz", CGWindowListCopyWindowInfo=lambda *_a: [], kCGNullWindowID=0, kCGWindowBounds="bounds",
        kCGWindowLayer="layer", kCGWindowListExcludeDesktopElements=16, kCGWindowListOptionOnScreenOnly=1,
        kCGWindowOwnerPID="pid")
    sys.modules["objc"] = _module("objc", super=super, python_method=lambda fonction: fonction)
    return CARNET
