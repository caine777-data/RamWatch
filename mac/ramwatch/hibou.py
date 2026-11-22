"""
Le hibou de RamWatch dessiné en grand (charte § 6), pendant de DessinHibou.cs : silhouette de
l'icône, deux yeux-jauges (gauche : mémoire libre, droit : pression), bec ambre, paupières et
éclat d'or pour ses états. Géométrie de la maquette validée (boîte de 230 × 150 points), centrée
sur le point donné. Il garde ses couleurs de nuit dans les deux thèmes, comme l'icône.

À dessiner dans une vue retournée (y vers le bas), comme toutes les pages.
"""

from AppKit import NSBezierPath, NSGraphicsContext, NSMakeRect

from . import charte
from .charte import AMBRE, OR
from .dessin import couleur, texte

_NUIT = charte.palette(False)

# Yeux séparés (84 entre centres pour 76 de diamètre) : collés, ils se lisaient comme des lunettes.
ECART_YEUX, DECALAGE_YEUX = 42, 6
RAYON_BLANC, RAYON_FOND, RAYON_JAUGE, EPAISSEUR_JAUGE = 38, 31, 25, 9
GROSSISSEMENT_ALERTE = 2   # yeux grands ouverts au rouge
# Le voile du sommeil couvre 55 % de l'œil (paupieres = 1) ; à PAUPIERES_FERMEES, il le couvre en entier.
PART_MI_CLOS = 0.55
PAUPIERES_FERMEES = 1 / PART_MI_CLOS
TAILLE_CHIFFRES = 17       # 13 pt sous Windows, en points macOS


def dessiner(cx: float, cy: float, echelle: float, valeur_gauche: float, valeur_droite: float,
             niveau_gauche: int, niveau_droite: int, paupieres: float, eclat: float,
             texte_gauche: str | None = None, texte_droite: str | None = None) -> None:
    """Dessine le hibou. paupieres : 0 ouverts, 1 mi-clos (endormi), PAUPIERES_FERMEES fermés
    (clignement) ; eclat : 0 à 1 (content)."""
    couleur(_NUIT["nuit900"]).setFill()
    _silhouette(cx, cy, echelle).fill()
    y_yeux = cy + DECALAGE_YEUX * echelle
    _oeil(cx - ECART_YEUX * echelle, y_yeux, echelle, valeur_gauche, niveau_gauche, paupieres, 0, texte_gauche)
    _oeil(cx + ECART_YEUX * echelle, y_yeux, echelle, valeur_droite, niveau_droite, paupieres, eclat, texte_droite)
    # Bec ambre entre les yeux, sous leur ligne, comme sur l'icône.
    bx, by = cx, cy + 38 * echelle
    bec = NSBezierPath.bezierPath()
    bec.moveToPoint_((bx - 7 * echelle, by))
    bec.lineToPoint_((bx, by + 14 * echelle))
    bec.lineToPoint_((bx + 7 * echelle, by))
    bec.closePath()
    couleur(AMBRE).setFill()
    bec.fill()


def _silhouette(cx: float, cy: float, e: float) -> NSBezierPath:
    """Corps en forme de barrette à deux oreilles, comme l'icône (ramwatch.svg)."""
    def p(x, y):
        return (cx + (x - 115) * e, cy + (y - 82) * e)

    chemin = NSBezierPath.bezierPath()
    chemin.moveToPoint_(p(30, 20))
    for point in ((55, 45), (175, 45), (200, 20), (200, 125)):
        chemin.lineToPoint_(p(*point))
    chemin.curveToPoint_controlPoint1_controlPoint2_(p(180, 145), p(200, 138), p(193, 145))
    chemin.lineToPoint_(p(50, 145))
    chemin.curveToPoint_controlPoint1_controlPoint2_(p(30, 125), p(37, 145), p(30, 138))
    chemin.closePath()
    return chemin


def _disque(x: float, y: float, rayon: float, code: int) -> None:
    couleur(code).setFill()
    NSBezierPath.bezierPathWithOvalInRect_(NSMakeRect(x - rayon, y - rayon, 2 * rayon, 2 * rayon)).fill()


def _oeil(ox: float, oy: float, e: float, valeur: float, niveau: int, paupieres: float, eclat: float,
          chiffre: str | None) -> None:
    grossi = GROSSISSEMENT_ALERTE * e if niveau >= 2 else 0
    rb, rf, rj = RAYON_BLANC * e + grossi, RAYON_FOND * e + grossi, RAYON_JAUGE * e + grossi
    _disque(ox, oy, rb, _NUIT["texte"])
    _disque(ox, oy, rf, _NUIT["nuit900"])
    piste = NSBezierPath.bezierPathWithOvalInRect_(NSMakeRect(ox - rj, oy - rj, 2 * rj, 2 * rj))
    piste.setLineWidth_(EPAISSEUR_JAUGE * e)
    couleur(_NUIT["nuit700"]).setStroke()
    piste.stroke()
    balayage = 360.0 * max(0.0, min(100.0, valeur)) / 100.0
    if balayage > 0.5:
        arc = NSBezierPath.bezierPath()
        arc.appendBezierPathWithArcWithCenter_radius_startAngle_endAngle_clockwise_((ox, oy), rj, -90, -90 + balayage, False)
        arc.setLineWidth_(EPAISSEUR_JAUGE * e)
        arc.setLineCapStyle_(1)
        couleur(charte.aplat_niveau(niveau)).setStroke()
        arc.stroke()
    if chiffre is not None:
        attribue = texte(chiffre, TAILLE_CHIFFRES * e, _NUIT["texte"], gras=True, chiffres=True, centre=True)
        hauteur = attribue.size().height
        attribue.drawInRect_(NSMakeRect(ox - rf, oy - hauteur / 2, 2 * rf, hauteur))
    # Paupières : un voile couleur du corps qui descend sur le haut de l'œil (endormi).
    if paupieres > 0.01:
        NSGraphicsContext.saveGraphicsState()
        NSBezierPath.bezierPathWithOvalInRect_(NSMakeRect(ox - rb, oy - rb, 2 * rb, 2 * rb)).addClip()
        couleur(_NUIT["nuit800"]).setFill()
        NSBezierPath.fillRect_(NSMakeRect(ox - rb, oy - rb, 2 * rb, 2 * rb * PART_MI_CLOS * paupieres))
        NSGraphicsContext.restoreGraphicsState()
    if eclat > 0.01:
        couleur(OR, min(1.0, eclat)).setFill()
        NSBezierPath.bezierPathWithOvalInRect_(NSMakeRect(ox + rf * 0.45, oy - rf * 0.75, 7 * e, 7 * e)).fill()
