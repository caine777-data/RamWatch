"""
Petits outils de dessin AppKit partagés par l'icône et le panneau : couleurs, texte, formes.

Le panneau est dessiné à la main, comme sous Windows (Panneau.cs) : la charte impose des
aplats, des rayons et des tailles précis que les contrôles standard de macOS ne donnent pas.
"""

from AppKit import (
    NSBezierPath, NSColor, NSFont, NSFontAttributeName, NSForegroundColorAttributeName,
    NSLineBreakByTruncatingTail, NSLineBreakByWordWrapping, NSMakeRect, NSMutableParagraphStyle, NSParagraphStyleAttributeName,
    NSTextAlignmentCenter,
)
from Foundation import NSAttributedString

from .charte import rgb

POIDS_NORMAL = 0.0     # NSFontWeightRegular
POIDS_SEMIBOLD = 0.3   # NSFontWeightSemibold


def couleur(code: int, alpha: float = 1.0) -> NSColor:
    r, g, b = rgb(code)
    return NSColor.colorWithSRGBRed_green_blue_alpha_(r, g, b, alpha)


def police(taille: float, gras: bool = False, chiffres: bool = False) -> NSFont:
    """Police du système. chiffres : chasse fixe des chiffres, pour qu'ils ne dansent pas (charte § 3)."""
    poids = POIDS_SEMIBOLD if gras else POIDS_NORMAL
    if chiffres:
        return NSFont.monospacedDigitSystemFontOfSize_weight_(taille, poids)
    return NSFont.systemFontOfSize_weight_(taille, poids)


def texte(chaine: str, taille: float, code: int, gras: bool = False, chiffres: bool = False,
          centre: bool = False, multiligne: bool = False) -> NSAttributedString:
    style = NSMutableParagraphStyle.alloc().init()
    # Une ligne : un nom trop long finit par « … ». Un paragraphe (avis) : retour à la ligne entre les mots.
    style.setLineBreakMode_(NSLineBreakByWordWrapping if multiligne else NSLineBreakByTruncatingTail)
    if centre:
        # Constante d'AppKit et non un nombre : elle vaut 1 sur puce Apple et 2 sur Intel.
        style.setAlignment_(NSTextAlignmentCenter)
    return NSAttributedString.alloc().initWithString_attributes_(chaine, {
        NSFontAttributeName: police(taille, gras, chiffres),
        NSForegroundColorAttributeName: couleur(code),
        NSParagraphStyleAttributeName: style,
    })


def ecrire(chaine: str, x: float, y: float, largeur: float, taille: float, code: int, **options) -> float:
    """Écrit sur une ligne dans la largeur donnée ; renvoie la largeur réellement occupée."""
    attribue = texte(chaine, taille, code, **options)
    hauteur = attribue.size().height
    attribue.drawInRect_(NSMakeRect(x, y, largeur, hauteur))
    return min(largeur, attribue.size().width)


def rectangle_arrondi(x: float, y: float, larg: float, h: float, rayon: float, code: int, alpha: float = 1.0) -> None:
    couleur(code, alpha).setFill()
    NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(NSMakeRect(x, y, larg, h), rayon, rayon).fill()


def anneau(cx: float, cy: float, rayon: float, epaisseur: float, piste: int, arc: int, pourcent: float,
           alpha_piste: float = 1.0, vue_inversee: bool = True) -> None:
    """Jauge en anneau : piste complète, puis arc proportionnel depuis midi, dans le sens des aiguilles."""
    couleur(piste, alpha_piste).setStroke()
    cercle = NSBezierPath.bezierPathWithOvalInRect_(NSMakeRect(cx - rayon, cy - rayon, 2 * rayon, 2 * rayon))
    cercle.setLineWidth_(epaisseur)
    cercle.stroke()
    balayage = 360.0 * max(0.0, min(100.0, pourcent)) / 100.0
    if balayage < 0.5:
        return
    chemin = NSBezierPath.bezierPath()
    # Dans une vue inversée (y vers le bas), midi est à -90° et l'horaire va vers les angles croissants.
    debut = -90.0 if vue_inversee else 90.0
    fin = debut + balayage if vue_inversee else debut - balayage
    chemin.appendBezierPathWithArcWithCenter_radius_startAngle_endAngle_clockwise_(
        (cx, cy), rayon, debut, fin, not vue_inversee)
    chemin.setLineWidth_(epaisseur)
    chemin.setLineCapStyle_(1)  # NSLineCapStyleRound
    couleur(arc).setStroke()
    chemin.stroke()
