"""
Avis du mode automatique (cahier § 5.4 et 5.6), pendant d'Avis.cs : petite fenêtre en haut
à droite de l'écran, sous la barre des menus (là où macOS montre ses propres notifications),
qui ne prend pas le focus : on peut continuer à taper dans son appli.

Formes :
- question, la première fois pour une appli : Fermer, Toujours autoriser, Jamais (60 s, sinon rien) ;
- préavis, pour une appli déjà autorisée : fermeture dans 10 s, sauf Annuler ;
- redémarrage (fuite, taille inhabituelle, appli emballée) : Redémarrer ou Ignorer (120 s) ;
- proposition de l'apprentissage : Autoriser ou Non merci ;
- information, sans choix, qui se retire seule.

Pourquoi des fenêtres maison et pas les notifications de macOS : une appli non signée peut se
les voir refuser (cadrage § 6), et elles ne savent pas afficher un compte à rebours.
"""

from collections.abc import Callable
from dataclasses import dataclass

import objc
from AppKit import (
    NSApplication, NSBackingStoreBuffered, NSColor, NSMakeRect, NSPanel, NSScreen, NSView, NSZeroRect,
)
from Foundation import NSMakeSize, NSTimer

from . import arbitre, charte, textes
from . import format as fmt
from .dessin import ecrire, rectangle_arrondi, texte
from .groupes import Groupe
from .panneau import NIVEAU_FENETRE_STATUT, STYLE_PANNEAU_NON_ACTIVANT, STYLE_SANS_BORD, theme_clair
from .reglages import Reglages

LARGEUR = 340
MARGE = 16
ECART_ECRAN = 12
TAILLE_LOGO = 20
HAUTEUR_BOUTON = 26
TAILLE_TEXTE = 12.5
DELAI_QUESTION_S = 60
DELAI_PREAVIS_S = 10
DELAI_REDEMARRAGE_S = 120
DELAI_INFORMATION_S = 8


@dataclass
class Choix:
    texte: str
    reponse: str
    principal: bool = False


class VueAvis(NSView):
    def initAvecAvis_(self, avis):
        self = objc.super(VueAvis, self).initWithFrame_(NSMakeRect(0, 0, LARGEUR, avis.hauteur))
        if self is None:
            return None
        self.avis = avis
        self.boutons = []
        return self

    def isFlipped(self):
        return True

    def acceptsFirstMouse_(self, _evenement):
        return True

    def drawRect_(self, _rect):
        a = self.avis
        p = charte.palette(a.clair)
        largeur, hauteur = LARGEUR, a.hauteur
        rectangle_arrondi(0.5, 0.5, largeur - 1, hauteur - 1, 12, p["nuit700"])
        rectangle_arrondi(1.5, 1.5, largeur - 3, hauteur - 3, 11, p["nuit900"])
        ecrire("RamWatch", MARGE, 12, 200, 11, p["texte_second"])
        # Le logo du hibou à gauche du titre (charte § 6) : on sait d'un coup d'œil qui parle.
        logo = NSApplication.sharedApplication().applicationIconImage()
        if logo is not None:
            logo.drawInRect_fromRect_operation_fraction_respectFlipped_hints_(
                NSMakeRect(MARGE, 30, TAILLE_LOGO, TAILLE_LOGO), NSZeroRect, 2, 1.0, True, None)
        decalage = TAILLE_LOGO + 8
        ecrire(a.titre(), MARGE + decalage, 31, largeur - 2 * MARGE - decalage, 14, p["texte"], gras=True, chiffres=True)
        a.paragraphe(p["texte"]).drawInRect_(NSMakeRect(MARGE, 58, largeur - 2 * MARGE, a.hauteur_texte))
        self._dessiner_boutons(p)

    @objc.python_method
    def _dessiner_boutons(self, p):
        a = self.avis
        self.boutons = []
        x, y = LARGEUR - MARGE, a.hauteur - MARGE - HAUTEUR_BOUTON
        for c in a.choix:  # de droite à gauche, l'action principale à droite (convention macOS)
            largeur = texte(c.texte, 12.5, p["texte"]).size().width + 24
            x -= largeur
            if c.principal:  # un seul bouton vert par vue, texte Nuit 950 (charte § 2)
                rectangle_arrondi(x, y, largeur, HAUTEUR_BOUTON, 8, charte.VERT_VEILLEUR)
                ecrire(c.texte, x, y + 5, largeur, 12.5, charte.ENCRE_APLAT, gras=True, centre=True)
            else:
                rectangle_arrondi(x, y, largeur, HAUTEUR_BOUTON, 8, p["nuit700"])
                rectangle_arrondi(x + 1, y + 1, largeur - 2, HAUTEUR_BOUTON - 2, 7, p["nuit900"])
                ecrire(c.texte, x, y + 5, largeur, 12.5, p["texte"], centre=True)
            self.boutons.append((x, y, largeur, HAUTEUR_BOUTON, c.reponse))
            x -= 6

    def mouseDown_(self, evenement):
        point = self.convertPoint_fromView_(evenement.locationInWindow(), None)
        for x, y, larg, h, reponse in self.boutons:
            if x <= point.x <= x + larg and y <= point.y <= y + h:
                self.avis.terminer(reponse)
                return


class FenetreAvis:
    """Un avis à l'écran : titre (avec compte à rebours éventuel), texte, choix."""

    def __init__(self, titre: Callable[[int], str], corps: str, delai_s: int, reponse_au_delai: str,
                 choix: list[Choix], rappel: Callable[[str], None] | None, clair: bool, decompte_visible: bool) -> None:
        self._titre, self.corps, self.choix = titre, corps, choix
        self._rappel, self._reponse_au_delai = rappel, reponse_au_delai
        self.clair, self._decompte_visible = clair, decompte_visible
        self.restant = delai_s
        self.termine = False
        self.hauteur_texte = self.paragraphe(0).boundingRectWithSize_options_(
            NSMakeSize(LARGEUR - 2 * MARGE, 10000), 1 << 0).size.height + 2  # NSStringDrawingUsesLineFragmentOrigin
        self.hauteur = 58 + self.hauteur_texte + 14 + (HAUTEUR_BOUTON + MARGE if choix else MARGE - 6)
        self.fenetre = NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, LARGEUR, self.hauteur), STYLE_SANS_BORD | STYLE_PANNEAU_NON_ACTIVANT, NSBackingStoreBuffered, False)
        self.fenetre.setOpaque_(False)
        self.fenetre.setBackgroundColor_(NSColor.clearColor())
        self.fenetre.setHasShadow_(True)
        self.fenetre.setLevel_(NIVEAU_FENETRE_STATUT)
        self.fenetre.setHidesOnDeactivate_(False)
        self.vue = VueAvis.alloc().initAvecAvis_(self)
        self.fenetre.setContentView_(self.vue)
        self._minuteur = None

    def titre(self) -> str:
        return self._titre(self.restant)

    def paragraphe(self, code: int):
        return texte(self.corps, TAILLE_TEXTE, code, multiligne=True)

    def afficher(self, rang: int = 0) -> None:
        """En haut à droite de l'écran principal ; rang décale vers le bas un second avis."""
        zone = NSScreen.mainScreen().visibleFrame()
        x = zone.origin.x + zone.size.width - LARGEUR - ECART_ECRAN
        y = zone.origin.y + zone.size.height - self.hauteur - ECART_ECRAN - rang * 140
        self.fenetre.setFrameOrigin_((x, y))
        self.fenetre.orderFrontRegardless()
        self._minuteur = NSTimer.scheduledTimerWithTimeInterval_repeats_block_(1.0, True, lambda _m: self._seconde())

    def _seconde(self) -> None:
        self.restant -= 1
        if self.restant <= 0:
            self.terminer(self._reponse_au_delai)
        elif self._decompte_visible:
            self.vue.setNeedsDisplay_(True)

    def terminer(self, reponse: str) -> None:
        if self.termine:
            return
        self.abandonner()
        if self._rappel is not None:
            self._rappel(reponse)

    def abandonner(self) -> None:
        """Retire l'avis sans réponse (mode automatique coupé, RamWatch qui quitte)."""
        self.termine = True
        if self._minuteur is not None:
            self._minuteur.invalidate()
            self._minuteur = None
        self.fenetre.orderOut_(None)

    def capturer(self, chemin: str) -> None:
        """PNG de l'avis sans l'afficher (vérification et CI)."""
        rep = self.vue.bitmapImageRepForCachingDisplayInRect_(self.vue.bounds())
        self.vue.cacheDisplayInRect_toBitmapImageRep_(self.vue.bounds(), rep)
        rep.representationUsingType_properties_(4, {}).writeToFile_atomically_(chemin, True)


def _phrase(etat_texte: str) -> str:
    return etat_texte[:1].upper() + etat_texte[1:]


class Avis:
    """Implémentation macOS de arbitre.Avis : construit, montre et range les fenêtres d'avis."""

    def __init__(self, reglages: Reglages) -> None:
        self._r = reglages
        self._courant: FenetreAvis | None = None
        self._informations: list[FenetreAvis] = []

    def _montrer(self, fenetre: FenetreAvis) -> FenetreAvis:
        # Une question ou un préavis à la fois (l'arbitre y veille) ; les informations s'empilent dessous.
        if fenetre.choix:
            self._courant = fenetre
            fenetre.afficher(0)
            return fenetre
        self._informations = [f for f in self._informations if not f.termine]
        courant_visible = self._courant is not None and not self._courant.termine
        fenetre.afficher(len(self._informations) + (1 if courant_visible else 0))
        self._informations.append(fenetre)
        return fenetre

    def _clair(self) -> bool:
        return theme_clair(self._r)

    def question(self, g: Groupe, etat_texte: str, rappel) -> FenetreAvis:
        corps = textes.t("MacAvisQuestionTexte", g.libelle, fmt.duree(g.inactivite), fmt.go(g.octets), _phrase(etat_texte))
        return self._montrer(FenetreAvis(lambda s: textes.t("AviLiberer"), corps, DELAI_QUESTION_S, arbitre.SANS_REPONSE,
                                         [Choix(textes.t("AviFermer"), arbitre.FERMER, True),
                                          Choix(textes.t("AviToujours"), arbitre.TOUJOURS),
                                          Choix(textes.t("AviJamais"), arbitre.JAMAIS)], rappel, self._clair(), False))

    def preavis(self, g: Groupe, etat_texte: str, rappel) -> FenetreAvis:
        corps = textes.t("MacAvisPreavisTexte", _phrase(etat_texte), g.libelle, fmt.duree(g.inactivite))
        libelle = g.libelle
        return self._montrer(FenetreAvis(lambda s: textes.t("AviPreavisTitre", libelle, s), corps, DELAI_PREAVIS_S,
                                         arbitre.DELAI, [Choix(textes.t("AviAnnuler"), arbitre.ANNULER, True)], rappel, self._clair(), True))

    def redemarrage(self, titre: str, corps: str, rappel) -> FenetreAvis:
        return self._montrer(FenetreAvis(lambda s: titre, corps, DELAI_REDEMARRAGE_S, arbitre.SANS_REPONSE,
                                         [Choix(textes.t("AviRedemarrer"), arbitre.REDEMARRER, True),
                                          Choix(textes.t("AviIgnorer"), arbitre.IGNORER)],
                                         rappel, self._clair(), False))

    def proposition(self, g: Groupe, total: int, rappel) -> FenetreAvis:
        # total vaut au moins FERMETURES_AVANT_PROPOSITION (3) : pas de forme au singulier.
        corps = textes.t("PanPropose", g.libelle, total)
        return self._montrer(FenetreAvis(lambda s: textes.t("MacAvisPropositionTitre", g.libelle), corps, DELAI_QUESTION_S,
                                         arbitre.SANS_REPONSE, [Choix(textes.t("PanAutoriser"), arbitre.AUTORISER, True),
                                                                Choix(textes.t("PanNonMerci"), arbitre.NON_MERCI)],
                                         rappel, self._clair(), False))

    def information(self, corps: str) -> FenetreAvis:
        return self._montrer(FenetreAvis(lambda s: textes.t("MacAvisInformation"), corps, DELAI_INFORMATION_S, "", [], None, self._clair(), False))

    def abandonner(self) -> None:
        if self._courant is not None:
            self._courant.abandonner()
            self._courant = None
