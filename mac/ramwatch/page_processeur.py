"""
Page « Processeur » de la grande fenêtre (0.4), portée de PageProcesseur.cs : la courbe des
10 dernières minutes, ce qui calcule en ce moment, le mode efficacité et les applis emballées
(un cœur entier en arrière-plan, signalées au bout de 10 min).

Sur Mac, le « mode efficacité » est l'arrière-plan de macOS : RamWatch y range les applis
endormies pour laisser le processeur à ce qui travaille. La page garde le nom de la version
Windows mais l'explique avec les mots de macOS.

Tout est relu au dessin : les mesures viennent du relevé de RamWatch, toutes les 5 s.
Aucun NSView ici, tout passe par les aides de Page (pages.py).
"""

import os
from datetime import timedelta

from . import charte, textes, textes_journal
from . import format as fmt
from .detecteurs import DetecteurEmballes
from .groupes import NOM_RAMWATCH, Groupe
from .pages import COURANT, DETAIL, ECART, MARGE, PETIT, TITRE_CARTE, Donnees, Page

HAUTEUR_COURBE = 176
NB_CALCULS = 8                              # les huit premières, pour que la carte tienne
NB_NOMS_ARRIERE_PLAN = 4
COEURS_VISIBLES = 0.001                     # même calmes, les huit premières : la carte ne reste pas vide
DUREE_EMBALLE_MIN = DetecteurEmballes.DUREE_MIN  # 10 min, le seuil du détecteur
DUREE_EMBALLE_ORANGE = timedelta(minutes=1)      # une barre passe à l'ambre dès qu'un emballement commence
POINTS_PAR_COURBE = 120                     # 10 min à un relevé toutes les 5 s (ProcesseurTotal.NB_POINTS)


class PageProcesseur(Page):
    titre = "Processeur"

    def __init__(self, donnees: Donnees) -> None:
        super().__init__(donnees)
        self._nb_coeurs = os.cpu_count() or 1

    # --- Données ------------------------------------------------------------------------

    def _applis(self) -> list[Groupe]:
        """Les applis qu'on peut nommer à l'utilisateur : ni le système, ni RamWatch."""
        return [g for g in (self.d.groupes or []) if not g.est_systeme and g.nom != NOM_RAMWATCH]

    def _duree_emballe(self, g: Groupe) -> timedelta:
        arbitre = self.d.arbitre
        return arbitre.duree_emballe(g.nom) if arbitre is not None else timedelta(0)

    def _basculer_efficacite(self) -> None:
        reglages = self.d.reglages
        reglages.definir_mode_efficacite(not reglages.mode_efficacite)

    # --- Dessin -------------------------------------------------------------------------------

    def dessiner_page(self, x: float, y: float, largeur: float, hauteur: float) -> None:
        p = self.p
        gauche, large = x + MARGE, largeur - 2 * MARGE
        haut = y + 20
        apres_titre = self.titre_page(textes.t("CpuTitre"), gauche, haut)
        if self.d.processeur is not None:
            self.pastille(textes.t("CpuEnCeMoment", self.d.processeur.total), apres_titre, haut + 1, p["vert_texte"])
        self.interrupteur("efficacite", textes.t("CpuModeEfficacite"), gauche + large, haut - 2,
                          self.d.reglages.mode_efficacite, self._basculer_efficacite)

        self._dessiner_courbe(gauche, y + 64, large, HAUTEUR_COURBE)

        y_rangee = y + 64 + HAUTEUR_COURBE + ECART
        haut_cartes = y + hauteur - MARGE - y_rangee
        l_gauche = (large - ECART) * 0.56
        self._dessiner_calculs(gauche, y_rangee, l_gauche, haut_cartes)
        x_droite = gauche + l_gauche + ECART
        l_droite = large - l_gauche - ECART
        haut_efficacite = (haut_cartes - ECART) / 2
        self._dessiner_efficacite(x_droite, y_rangee, l_droite, haut_efficacite)
        self._dessiner_emballes(x_droite, y_rangee + haut_efficacite + ECART, l_droite, haut_cartes - haut_efficacite - ECART)

    def _dessiner_courbe(self, cx: float, cy: float, cw: float, ch: float) -> None:
        p = self.p
        self.carte(cx, cy, cw, ch, textes.t("CpuDixMinutes"))
        self.texte_a_droite(textes.t("CpuCoeurs", self._nb_coeurs), cx + cw - 16, cy + 16, DETAIL, p["texte_second"])

        tx, ty = cx + 52, cy + 48
        tl, th = cw - 52 - 16, ch - 48 - 18
        bas = ty + th
        for pourcent in (0, 50, 100):
            yp = bas - th * pourcent / 100
            self.ligne(tx, yp, tx + tl, yp, p["nuit700"])
            self.texte_a_droite(textes.t("FmtPourcent", pourcent), tx - 8, yp - 7, PETIT, p["texte_second"], chiffres=True)

        recents = list(self.d.processeur.recents) if self.d.processeur is not None else []
        if len(recents) < 2:
            self.texte(textes.t("CpuCourbe"), tx + 16, ty + th / 4 - 8,
                       COURANT, p["texte_second"])  # entre deux lignes du quadrillage
            return

        # Toujours 10 min de large, le plus récent à droite : la courbe naît à droite et s'étend.
        pas = tl / (POINTS_PAR_COURBE - 1)
        x0 = tx + tl - pas * (len(recents) - 1)
        points = [(x0 + pas * i, bas - th * max(0, min(100, v)) / 100) for i, v in enumerate(recents)]
        # Aplat léger sous la courbe (pas de dégradé, charte § 4), puis le trait vert.
        self.trace(points, charte.VERT_VEILLEUR, 2.0, remplissage=charte.VERT_VEILLEUR, bas=bas)

    def _dessiner_calculs(self, cx: float, cy: float, cw: float, ch: float) -> None:
        p = self.p
        self.carte(cx, cy, cw, ch, textes.t("CpuCalcule"))
        calculs = sorted((g for g in self._applis() if g.coeurs >= COEURS_VISIBLES), key=lambda g: g.coeurs, reverse=True)
        calculs = calculs[:NB_CALCULS]
        if not calculs:
            self.texte(textes.t("CpuRienNeCalcule"), cx + 16, cy + 48, COURANT, p["texte_second"])
            return
        y = cy + 46
        l_barre = 110
        x_barre = cx + cw - 16 - 70 - l_barre
        for g in calculs:
            pourcent = 100 * g.coeurs / self._nb_coeurs
            emballe = self._duree_emballe(g) >= DUREE_EMBALLE_ORANGE
            self.texte_coupe(g.libelle, cx + 16, y, max(0.0, x_barre - cx - 28), COURANT, p["texte"])
            self.remplir(x_barre, y + 6, l_barre, 8, 4, p["nuit700"])
            rempli = min(1.0, pourcent / 100) * l_barre
            if rempli >= 2:
                self.remplir(x_barre, y + 6, rempli, 8, 4, charte.AMBRE if emballe else charte.VERT_VEILLEUR)
            chiffre = "<1" if pourcent < 1 else str(round(pourcent))
            self.texte_a_droite(textes.t("FmtPourcent", chiffre), cx + cw - 16, y, COURANT, p["ambre_texte"] if emballe else p["texte_second"],
                                chiffres=True)
            y += 30
            if y > cy + ch - 30:
                break

    def _dessiner_efficacite(self, cx: float, cy: float, cw: float, ch: float) -> None:
        p = self.p
        self.carte(cx, cy, cw, ch, textes.t("CpuModeEfficacite"))
        x, y, largeur = cx + 16, cy + 44, cw - 32
        arbitre = self.d.arbitre
        ralenties = [g.libelle for g in self._applis() if arbitre is not None and arbitre.en_efficacite(g.nom)]
        if ralenties:
            pluriel = len(ralenties) > 1
            self.texte(textes.t("JaApplisArrierePlan" if pluriel else "MacCpuArrierePlanUn", len(ralenties)),
                       x, y, TITRE_CARTE, p["texte"], gras=True)
            liste = fmt.enumeration(ralenties, NB_NOMS_ARRIERE_PLAN)
            qui = (textes.t("MacCpuListeProfil", textes_journal.nom_profil(arbitre.profil), liste) if arbitre.profil
                   else f"{liste}.")
            suite = textes.t("MacCpuReprennent" if pluriel else "MacCpuReprend")
            self.paragraphe(f"{qui} {suite}", x, y + 30, largeur, COURANT, p["texte_second"])
            return
        reglages = self.d.reglages
        if not reglages.mode_efficacite:
            explication = textes.t("MacCpuCoupe")
        elif not reglages.mode_auto:
            explication = textes.t("CpuEnPause")
        else:
            explication = textes.t("MacCpuPret")
        self.paragraphe(explication, x, y, largeur, COURANT, p["texte_second"])

    def _dessiner_emballes(self, cx: float, cy: float, cw: float, ch: float) -> None:
        p = self.p
        self.carte(cx, cy, cw, ch, textes.t("MacCpuEmballees"))
        emballes = sorted(((self._duree_emballe(g), g) for g in self._applis()
                           if self._duree_emballe(g) >= DUREE_EMBALLE_MIN), key=lambda t: t[0], reverse=True)
        if not emballes:
            minutes = int(DUREE_EMBALLE_MIN.total_seconds() // 60)
            self.paragraphe(textes.t("MacCpuAucune", minutes),
                            cx + 16, cy + 44, cw - 32, COURANT, p["texte_second"])
            return
        y = cy + 44
        for duree, g in emballes:
            self.texte_coupe(g.libelle, cx + 16, y, max(0.0, cw - 130), COURANT, p["texte"])
            self.texte_a_droite(textes.t("CpuDepuis", fmt.duree(duree)), cx + cw - 16, y, COURANT, p["ambre_texte"], chiffres=True)
            y += 26
            if y > cy + ch - 26:
                break
