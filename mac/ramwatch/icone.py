"""
Icône de la barre des menus : petit anneau de la couleur du niveau, sans chiffre
(décision du cadrage Mac : la barre est trop étroite pour un pourcentage lisible).

L'arc montre la pression mémoire ; la piste suit l'apparence de la barre des menus
(claire ou sombre), parce que l'image est redessinée par macOS à chaque changement.
"""

from AppKit import NSBezierPath, NSColor, NSImage, NSMakeRect
from Foundation import NSMakeSize

from . import charte
from .dessin import couleur

TAILLE_PT = 18.0       # hauteur utile de la barre des menus
EPAISSEUR_PT = 2.6
MARGE_PT = 2.5


def anneau_barre(niveau: int, pourcent: float) -> NSImage:
    """Image de l'icône pour un niveau (vert, orange, rouge) et une pression de 0 à 100."""

    def dessiner(rect) -> bool:
        rayon = TAILLE_PT / 2 - MARGE_PT
        centre = TAILLE_PT / 2
        piste = NSBezierPath.bezierPathWithOvalInRect_(NSMakeRect(centre - rayon, centre - rayon, 2 * rayon, 2 * rayon))
        piste.setLineWidth_(EPAISSEUR_PT)
        NSColor.labelColor().colorWithAlphaComponent_(0.28).setStroke()
        piste.stroke()
        balayage = 360.0 * max(0.0, min(100.0, pourcent)) / 100.0
        if balayage >= 0.5:
            arc = NSBezierPath.bezierPath()
            # Image non inversée : midi à 90°, sens des aiguilles = angles décroissants.
            arc.appendBezierPathWithArcWithCenter_radius_startAngle_endAngle_clockwise_(
                (centre, centre), rayon, 90.0, 90.0 - balayage, True)
            arc.setLineWidth_(EPAISSEUR_PT)
            arc.setLineCapStyle_(1)  # bouts arrondis, comme la jauge du panneau
            couleur(charte.aplat_niveau(niveau)).setStroke()
            arc.stroke()
        return True

    image = NSImage.imageWithSize_flipped_drawingHandler_(NSMakeSize(TAILLE_PT, TAILLE_PT), False, dessiner)
    # Pas une image « modèle » : macOS la teindrait en noir ou blanc et la couleur du niveau serait perdue.
    image.setTemplate_(False)
    image.setAccessibilityDescription_("RamWatch")
    return image
