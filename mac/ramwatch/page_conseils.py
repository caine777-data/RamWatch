"""
Page Conseils de la grande fenêtre (cahier § 5.8), portée de PageConseils.cs : seulement ce qui
est vrai sur ce Mac (RAM insuffisante, swap très utilisé, outil qui vide la mémoire).
RamWatch explique, il ne modifie rien. Le nombre de conseils s'affiche en pastille or dans le menu.

Le calcul est dans conseils.py (logique pure) ; cette page lit l'historique, appelle ce calcul
et dessine le résultat avec les aides de Page. En tête, la carte « Assez de mémoire ? » (resume.py)
répond sur 30 jours ; elle ne compte dans la pastille que si elle recommande plus de mémoire.
"""

from datetime import datetime, timedelta

from . import historique, horloge, resume
from .conseils import Conseil, conseils
from .pages import COURANT, ECART, MARGE, TITRE_CARTE, Donnees, Page

RECALCUL_S = 60        # l'historique gagne une mesure par minute : inutile de relire plus souvent
JOURS_HISTORIQUE = 7   # ce que l'historique conserve


class PageConseils(Page):
    titre = "Conseils"

    def __init__(self, donnees: Donnees) -> None:
        super().__init__(donnees)
        self._conseils: list[Conseil] = []
        self._avis: resume.Avis | None = None
        self._prochain_calcul: datetime | None = None

    @property
    def nombre(self) -> int:
        """Nombre de conseils au dernier calcul, pour la pastille du menu.

        Vaut 0 tant qu'actualiser() n'a pas tourné : la fenêtre doit l'appeler une fois
        avant de lire ce nombre.
        """
        return len(self._conseils) + (1 if self._avis and self._avis.recommande else 0)

    def actualiser(self) -> bool:
        maintenant = horloge.maintenant()
        if self._prochain_calcul is not None and maintenant < self._prochain_calcul:
            return False
        self._prochain_calcul = maintenant + timedelta(seconds=RECALCUL_S)
        semaine, _gains = historique.lire(maintenant - timedelta(days=JOURS_HISTORIQUE))
        self._conseils = conseils(semaine, self.d.groupes or [])
        self._avis = resume.avis_memoire(resume.lire(), "ce Mac", "Au prochain Mac")
        return False

    def dessiner_page(self, x: float, y: float, largeur: float, hauteur: float) -> None:
        gauche, utile = x + MARGE, largeur - 2 * MARGE
        apres_titre = self.titre_page(self.titre, gauche, y + 20)
        self.texte("Seulement ce qui est vrai sur ce Mac. RamWatch explique, il ne modifie rien.",
                   apres_titre, y + 26, COURANT, self.p["texte_second"])

        haut = y + 64
        visible_hauteur = max(0.0, y + hauteur - MARGE - haut)
        if not self._conseils and self._avis is None:
            self.hibou_vide(gauche + utile / 2, haut + visible_hauteur / 2 - 90,
                            "Rien à signaler : ce Mac gère bien sa mémoire.")
            return

        # Zone qui défile : la carte est un peu plus étroite que la zone pour laisser place à l'ascenseur.
        cy = self.debut_defilement(gauche, haut, utile, visible_hauteur)
        largeur_texte = utile - 32 - ECART
        a_afficher = list(self._conseils)
        if self._avis is not None:
            a_afficher.insert(0, Conseil("Assez de mémoire ?", self._avis.texte))
        for c in a_afficher:
            hauteur_carte = 44 + self.hauteur_paragraphe(c.texte, largeur_texte, COURANT) + 16
            self.carte(gauche, cy, utile - ECART, hauteur_carte)
            self.texte(c.titre, gauche + 16, cy + 14, TITRE_CARTE, self.p["texte"], gras=True)
            self.paragraphe(c.texte, gauche + 16, cy + 44, largeur_texte, COURANT, self.p["texte_second"])
            cy += hauteur_carte + ECART
        self.fin_defilement(cy - ECART)

