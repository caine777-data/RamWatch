"""
Socle des pages de la grande fenêtre (0.4), pendant de Composants.cs : composants de la charte
dessinés à la main et zones cliquables.

Une page enregistre pendant son dessin les zones cliquables qu'elle vient de tracer (boutons,
rangées, en-têtes de colonne). Le survol et le clic se décident sur ces zones : ce qui est
cliquable est exactement ce qui est visible, sans second calcul de mise en page à tenir à jour.

Les pages sont des objets Python ordinaires, dessinés par fenetre.py dans une vue retournée
(y vers le bas, comme GDI). Tailles en points macOS : ce que Windows écrit en 10 pt s'écrit ici
en 13 (Windows compte 96 pixels par pouce, macOS 72 points).

Données : chaque page reçoit un objet Donnees (état mémoire, applis, réglages, arbitre, actions)
et ne relève rien elle-même.
"""

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from AppKit import NSBezierPath, NSGraphicsContext, NSMakeRect, NSMakeSize

from . import charte, hibou
from .dessin import couleur, texte

# Rôles typographiques de la charte (§ 3), convertis en points macOS.
TITRE_PAGE = 20.0     # 15 pt Windows
TITRE_CARTE = 14.0    # 10,5 pt
COURANT = 13.0        # 10 pt
BOUTON = 12.5         # 9,5 pt
DETAIL = 12.0         # 9 pt
PETIT = 11.0          # 8,5 pt
GRAND_CHIFFRE = 26.0  # 20 pt
MARGE = 24
ECART = 12
PAS_MOLETTE = 60      # points défilés par cran de molette


@dataclass
class Donnees:
    """Ce que les pages lisent et peuvent déclencher. Rempli par appli.py ; les tests en fabriquent."""

    reglages: Any                          # Reglages
    etat: Any = None                       # EtatMemoire du dernier relevé, ou None
    niveau: int = 0
    groupes: list = field(default_factory=list)   # toutes les applis, la plus grosse en premier
    processeur: Any = None                 # ProcesseurTotal (total, recents)
    arbitre: Any = None                    # profil, libelles_en_efficacite, redemarrer, duree emballé
    suivi: Any = None                      # SuiviFermetures partagé avec le panneau
    fermer: Callable = lambda g: None
    forcer: Callable = lambda g: None
    redemarrer: Callable = lambda g: None
    basculer_mode_auto: Callable = lambda: None
    definir_langue: Callable = lambda code: None   # applique et enregistre le choix des Réglages
    ouvrir_journal: Callable = lambda: None
    icone: Callable = lambda g: None       # NSImage d'une appli, ou None
    montrer_page: Callable = lambda nom: None
    # Ouvre un menus.Menu à la position (x, y) de la page (bouton « + Ajouter » des Réglages).
    menu_contextuel: Callable = lambda menu, x, y: None
    clair: bool = False
    suivi_demarrage: Any = None            # SuiviDemarrage (0.9) : temps de démarrage, coûts, applis vues
    alerte_disque: str | None = None       # « Macintosh HD presque plein · 18 Go libres », ou None (0.9)


class EnFond:
    """Calcul lent d'une page (commandes, parcours de dossiers) fait sur un fil à part.

    Le dessin a lieu chaque seconde sur le fil principal : y lancer launchctl ou mdls figerait la
    fenêtre. La page demande un calcul, continue de dessiner l'ancien résultat, et reprend le
    nouveau quand il arrive. Un seul calcul à la fois, au plus une fois par période.
    """

    def __init__(self, calcul: Callable[[], Any], periode_s: float, initial: Any = None) -> None:
        self._calcul, self._periode = calcul, periode_s
        self.resultat = initial
        self.pret = False                 # vrai après le premier calcul abouti
        self._en_cours = False
        self._dernier = float("-inf")

    @property
    def en_cours(self) -> bool:
        return self._en_cours

    def demander(self, forcer: bool = False) -> None:
        if self._en_cours or (not forcer and time.monotonic() - self._dernier < self._periode):
            return
        self._en_cours, self._dernier = True, time.monotonic()
        threading.Thread(target=self._executer, daemon=True).start()

    def _executer(self) -> None:
        try:
            self.resultat = self._calcul()   # une affectation : le fil principal voit l'ancien ou le nouveau, jamais un mélange
            self.pret = True
        except Exception:
            logging.getLogger("ramwatch").exception("calcul de fond impossible")
        finally:
            self._en_cours = False


@dataclass
class _Zone:
    ident: str
    x: float
    y: float
    largeur: float
    hauteur: float
    clic: Callable[[], None]
    infobulle: str | None = None


class Page:
    """Une page de la grande fenêtre. Les sous-classes écrivent dessiner_page et actualiser."""

    # Nom français de la page : il sert d'identifiant (appli, fenêtre). Le titre affiché vient de la table.
    titre = ""

    def __init__(self, donnees: Donnees) -> None:
        self.d = donnees
        self._zones: list[_Zone] = []
        self.survol: str | None = None        # identifiant de la zone sous la souris
        self.focus: str | None = None         # élément choisi au clavier (Tab)
        self._defilement = 0.0
        self._hauteur_contenu = 0.0
        self._visible: tuple[float, float, float, float] | None = None

    # --- À écrire par chaque page ----------------------------------------------------

    def actualiser(self) -> bool:
        """Relit les données (chaque seconde, fenêtre ouverte) ; vrai si une animation doit tourner."""
        return False

    def animer(self) -> bool:
        """Une image d'animation (30 par seconde au plus) ; vrai tant que quelque chose bouge."""
        return False

    def dessiner_page(self, x: float, y: float, largeur: float, hauteur: float) -> None:
        raise NotImplementedError

    @property
    def occupee(self) -> bool:
        """Vrai tant qu'une action suivie est en cours : la fenêtre garde alors son minuteur."""
        return False

    # --- Appelé par la fenêtre ---------------------------------------------------------

    @property
    def p(self) -> dict[str, int]:
        """Palette du thème courant (charte § 2 et § 9)."""
        return charte.palette(self.d.clair)

    def dessiner(self, x: float, y: float, largeur: float, hauteur: float) -> None:
        self._zones = []
        self.dessiner_page(x, y, largeur, hauteur)
        choisie = next((z for z in self._zones if z.ident == self.focus), None)
        if choisie is not None:  # anneau de focus clavier, Vert clair, 2 pt (charte § 3)
            self.contour(choisie.x - 2, choisie.y - 2, choisie.largeur + 4, choisie.hauteur + 4, 8, self.p["vert_texte"], 2)

    def _sous(self, px: float, py: float) -> _Zone | None:
        # La dernière zone tracée est au-dessus des autres (un bouton sur une rangée).
        for z in reversed(self._zones):
            if z.x <= px <= z.x + z.largeur and z.y <= py <= z.y + z.hauteur:
                return z
        return None

    def clic(self, px: float, py: float) -> bool:
        z = self._sous(px, py)
        if z is None:
            return False
        self.focus = None  # un clic à la souris efface l'anneau du clavier
        z.clic()
        return True

    def survoler(self, px: float, py: float) -> bool:
        """Vrai si l'élément survolé a changé (il faut redessiner)."""
        z = self._sous(px, py)
        ident = z.ident if z else None
        if ident == self.survol:
            return False
        self.survol = ident
        return True

    def infobulle(self) -> str | None:
        return next((z.infobulle for z in self._zones if z.ident == self.survol), None)

    def molette(self, delta: float) -> bool:
        maximum = max(0.0, self._hauteur_contenu - (self._visible_hauteur or 0))
        avant = self._defilement
        pas = PAS_MOLETTE if delta < 0 else -PAS_MOLETTE
        self._defilement = max(0.0, min(maximum, self._defilement + pas))
        return self._defilement != avant

    _visible_hauteur: float = 0.0

    def touche(self, tab: bool = False, arriere: bool = False, valider: bool = False) -> bool:
        """Tab et Maj+Tab parcourent les éléments cliquables dans l'ordre du dessin ; Entrée ou Espace les activent."""
        if tab:
            if not self._zones:
                return False
            idents = [z.ident for z in self._zones]
            i = idents.index(self.focus) if self.focus in idents else (-1 if not arriere else 0)
            self.focus = idents[(i + (-1 if arriere else 1)) % len(idents)]
            return True
        if valider:
            choisie = next((z for z in self._zones if z.ident == self.focus), None)
            if choisie is not None:
                choisie.clic()
                return True
        return False

    # --- Zones cliquables et défilement ------------------------------------------------

    def cliquable(self, ident: str, x: float, y: float, largeur: float, hauteur: float,
                  clic: Callable[[], None], infobulle: str | None = None) -> None:
        """Déclare une zone cliquable tracée à l'instant."""
        if self._visible is not None:
            # Dans une zone qui défile, seule la partie visible répond au clic.
            vx, vy, vl, vh = self._visible
            haut, bas = max(y, vy), min(y + hauteur, vy + vh)
            if bas <= haut:
                return
            y, hauteur = haut, bas - haut
        self._zones.append(_Zone(ident, x, y, largeur, hauteur, clic, infobulle))

    def debut_defilement(self, x: float, y: float, largeur: float, hauteur: float) -> float:
        """Ouvre une zone qui défile ; renvoie le haut du contenu, décalé du défilement.
        Ce qui est dessiné ensuite est coupé aux bords de la zone."""
        self._visible = (x, y, largeur, hauteur)
        self._visible_hauteur = hauteur
        NSGraphicsContext.saveGraphicsState()
        NSBezierPath.bezierPathWithRect_(NSMakeRect(x, y, largeur, hauteur)).addClip()
        return y - self._defilement

    def fin_defilement(self, bas_contenu: float) -> None:
        """Ferme la zone ; bas_contenu : bas du dernier élément dessiné. Dessine l'ascenseur au besoin."""
        x, y, largeur, hauteur = self._visible
        NSGraphicsContext.restoreGraphicsState()
        self._visible = None
        self._hauteur_contenu = bas_contenu + self._defilement - y
        # Contenu raccourci (une liste vidée) : on ne reste pas défilé dans le vide.
        self._defilement = max(0.0, min(self._defilement, max(0.0, self._hauteur_contenu - hauteur)))
        if self._hauteur_contenu <= hauteur:
            return
        px, py, ph = x + largeur - 6, y + 4, hauteur - 8
        self.remplir(px, py, 4, ph, 2, self.p["nuit700"])
        part = hauteur / self._hauteur_contenu
        self.remplir(px, py + ph * self._defilement / self._hauteur_contenu, 4, max(16, ph * part), 2, self.p["nuit600"])

    def revenir_en_haut(self) -> None:
        self._defilement = 0.0

    # --- Formes ---------------------------------------------------------------------------

    @staticmethod
    def remplir(x: float, y: float, largeur: float, hauteur: float, rayon: float, code: int, alpha: float = 1.0) -> None:
        couleur(code, alpha).setFill()
        NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(NSMakeRect(x, y, largeur, hauteur), rayon, rayon).fill()

    @staticmethod
    def contour(x: float, y: float, largeur: float, hauteur: float, rayon: float, code: int, epaisseur: float = 1.0) -> None:
        couleur(code).setStroke()
        chemin = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            NSMakeRect(x + epaisseur / 2, y + epaisseur / 2, largeur - epaisseur, hauteur - epaisseur), rayon, rayon)
        chemin.setLineWidth_(epaisseur)
        chemin.stroke()

    @staticmethod
    def ligne(x1: float, y1: float, x2: float, y2: float, code: int, epaisseur: float = 1.0, pointilles: bool = False) -> None:
        chemin = NSBezierPath.bezierPath()
        chemin.moveToPoint_((x1, y1))
        chemin.lineToPoint_((x2, y2))
        chemin.setLineWidth_(epaisseur)
        if pointilles:
            chemin.setLineDash_count_phase_([4.0, 3.0], 2, 0.0)
        couleur(code).setStroke()
        chemin.stroke()

    @staticmethod
    def trace(points: list[tuple[float, float]], code: int, epaisseur: float = 2.0, pointilles: bool = False,
              remplissage: int | None = None, bas: float | None = None) -> None:
        """Courbe brisée (Bilan, Processeur) ; remplissage : aplat léger jusqu'à « bas »."""
        if len(points) < 2:
            return
        if remplissage is not None and bas is not None:
            aire = NSBezierPath.bezierPath()
            aire.moveToPoint_((points[0][0], bas))
            for pt in points:
                aire.lineToPoint_(pt)
            aire.lineToPoint_((points[-1][0], bas))
            aire.closePath()
            couleur(remplissage, 0.18).setFill()
            aire.fill()
        chemin = NSBezierPath.bezierPath()
        chemin.moveToPoint_(points[0])
        for pt in points[1:]:
            chemin.lineToPoint_(pt)
        chemin.setLineWidth_(epaisseur)
        chemin.setLineJoinStyle_(1)  # angles arrondis
        if pointilles:
            chemin.setLineDash_count_phase_([5.0, 4.0], 2, 0.0)
        couleur(code).setStroke()
        chemin.stroke()

    # --- Texte ------------------------------------------------------------------------------

    @staticmethod
    def largeur_texte(chaine: str, taille: float = COURANT, gras: bool = False, chiffres: bool = False) -> float:
        return texte(chaine, taille, 0, gras=gras, chiffres=chiffres).size().width

    @staticmethod
    def texte(chaine: str, x: float, y: float, taille: float = COURANT, code: int = 0, gras: bool = False,
              chiffres: bool = False) -> float:
        """Texte sur une ligne, sans limite de largeur ; renvoie sa largeur."""
        attribue = texte(chaine, taille, code, gras=gras, chiffres=chiffres)
        taille_reelle = attribue.size()
        attribue.drawInRect_(NSMakeRect(x, y, taille_reelle.width + 1, taille_reelle.height))
        return taille_reelle.width

    @classmethod
    def texte_a_droite(cls, chaine: str, droite: float, y: float, taille: float = COURANT, code: int = 0,
                       gras: bool = False, chiffres: bool = False) -> float:
        largeur = cls.largeur_texte(chaine, taille, gras, chiffres)
        cls.texte(chaine, droite - largeur, y, taille, code, gras, chiffres)
        return largeur

    @staticmethod
    def texte_coupe(chaine: str, x: float, y: float, largeur: float, taille: float = COURANT, code: int = 0,
                    gras: bool = False, chiffres: bool = False, centre: bool = False) -> None:
        """Texte sur une ligne, coupé par « … » s'il dépasse la largeur."""
        attribue = texte(chaine, taille, code, gras=gras, chiffres=chiffres, centre=centre)
        attribue.drawInRect_(NSMakeRect(x, y, largeur, attribue.size().height))

    @staticmethod
    def hauteur_paragraphe(chaine: str, largeur: float, taille: float = COURANT) -> float:
        attribue = texte(chaine, taille, 0, multiligne=True)
        return attribue.boundingRectWithSize_options_(NSMakeSize(largeur, 10000), 1 << 0).size.height + 2

    @classmethod
    def paragraphe(cls, chaine: str, x: float, y: float, largeur: float, taille: float = COURANT, code: int = 0) -> float:
        """Paragraphe qui passe à la ligne dans la largeur donnée ; renvoie sa hauteur."""
        hauteur = cls.hauteur_paragraphe(chaine, largeur, taille)
        texte(chaine, taille, code, multiligne=True).drawInRect_(NSMakeRect(x, y, largeur, hauteur))
        return hauteur

    # --- Composants de la charte (§ 7) --------------------------------------------------

    def carte(self, x: float, y: float, largeur: float, hauteur: float, titre: str | None = None) -> None:
        """Carte : fond Nuit 800, rayon 12, filet Nuit 700 en thème clair (sinon elle se fond dans le fond)."""
        self.remplir(x, y, largeur, hauteur, 12, self.p["nuit800"])
        if self.d.clair:
            self.contour(x, y, largeur, hauteur, 12, self.p["nuit700"])
        if titre:
            self.texte(titre, x + 16, y + 14, TITRE_CARTE, self.p["texte"], gras=True)

    def titre_page(self, titre: str, x: float, y: float) -> float:
        """Titre de page ; renvoie où commence ce qui le suit sur la ligne, mesuré sur le titre réel."""
        return x + self.texte(titre, x, y, TITRE_PAGE, self.p["texte"], gras=True) + 16

    def bouton(self, ident: str, libelle: str, x: float, y: float, principal: bool = False, actif: bool = True,
               clic: Callable[[], None] = lambda: None, infobulle: str | None = None) -> float:
        """Bouton de la charte ; renvoie sa largeur. Un seul bouton principal (vert) par vue."""
        largeur = self.largeur_texte(libelle, BOUTON) + 28
        survole = actif and self.survol == ident
        if principal and actif:
            self.remplir(x, y, largeur, 32, 8, charte.VERT_CLAIR_APLAT if survole else charte.VERT_VEILLEUR)
            code = charte.ENCRE_APLAT  # texte Nuit 950 sur le vert, jamais blanc (contraste 3,4)
        else:
            if survole:
                self.remplir(x, y, largeur, 32, 8, self.p["nuit600"])
            self.contour(x, y, largeur, 32, 8, self.p["nuit700"])
            code = self.p["texte_discret"] if not actif else self.p["texte"]
        self.texte_coupe(libelle, x, y + 8, largeur, BOUTON, code, centre=True)
        if actif:
            self.cliquable(ident, x, y, largeur, 32, clic, infobulle)
        return largeur

    def interrupteur(self, ident: str, libelle: str, droite: float, y: float, actif: bool,
                     clic: Callable[[], None]) -> None:
        """Interrupteur de la charte (piste verte si actif, pastille blanche), libellé à gauche."""
        rail_x = droite - 40
        self.remplir(rail_x, y + 5, 40, 22, 11, charte.VERT_VEILLEUR if actif else self.p["nuit700"])
        cx = rail_x + (29 if actif else 11)
        self.remplir(cx - 8, y + 8, 16, 16, 8, 0xFFFFFF)
        self.texte_a_droite(libelle, rail_x - 10, y + 7, BOUTON, self.p["texte_second"])
        self.cliquable(ident, droite - 190, y, 190, 28, clic)

    def pastille(self, libelle: str, x: float, y: float, code: int) -> float:
        """Pastille (fond Nuit 700) ; renvoie sa largeur."""
        largeur = self.largeur_texte(libelle, PETIT) + 16
        self.remplir(x, y, largeur, 22, 11, self.p["nuit700"])
        self.texte(libelle, x + 8, y + 4, PETIT, code)
        return largeur

    def hibou_vide(self, cx: float, y: float, phrase: str) -> None:
        """Écran vide (charte § 6) : le hibou en petit, qui veille, et une phrase dessous."""
        hibou.dessiner(cx, y + 40, 0.45, 0, 0, 0, 0, 0.0, 0.0)
        largeur = self.largeur_texte(phrase, COURANT)
        self.texte(phrase, cx - largeur / 2, y + 92, COURANT, self.p["texte_second"])
