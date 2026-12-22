"""
Page Bilan de la grande fenêtre (cahier § 5.8), portée de PageBilan.cs : ce que la mémoire a
vécu sur 24 h et ce que RamWatch a réellement rendu.

Différences avec Windows : la courbe montre la pression mémoire (colonne « commit % » de
l'historique) et la part libre annoncée par macOS. Il n'y a pas de dégonflage sur Mac, donc
aucun gain temporaire : tous les gains notés sont durables et l'or leur est réservé (charte § 2).

Le dessin passe uniquement par les aides de Page ; les calculs (épisodes de pic, segments de
courbe) sont des fonctions pures de ce module, les récits de ralentissement viennent de recits.py.
"""

from collections.abc import Callable
from datetime import datetime, timedelta

from . import charte, historique, horloge, journal, recits, textes
from . import format as fmt
from .historique import GainHistorique, PointHistorique
from .pages import COURANT, DETAIL, ECART, GRAND_CHIFFRE, MARGE, PETIT, Donnees, Page

HAUT_CARTES = 64
HAUTEUR_CARTE = 96
HAUTEUR_COURBE = 300           # la page défile ; à 300, le premier récit reste visible sans défiler
NB_RECITS = 3
HEURES = 24
SEUIL_PIC = 90                 # % de pression mémoire
NB_PICS_NOMMES = 3
TROU_MAX_MIN = 3               # au-delà, RamWatch ne tournait pas : on coupe la ligne
RELECTURE_S = 30               # l'historique grossit d'une ligne par minute
GRADUATIONS = (0, 50, 100)
PAS_HEURES_REPERES = 3         # une heure repère toutes les 3 h

Segment = list[tuple[float, float]]


# --- Calculs purs ----------------------------------------------------------------------------

def episodes(points: list[PointHistorique]) -> list[PointHistorique]:
    """Un sommet par épisode au-dessus du seuil : mesures consécutives regroupées."""
    sommets: list[PointHistorique] = []
    sommet: PointHistorique | None = None
    precedent: PointHistorique | None = None
    for p in points:
        suite = precedent is not None and (p.quand - precedent.quand) <= timedelta(minutes=TROU_MAX_MIN)
        if p.commit >= SEUIL_PIC:
            if sommet is None or not suite:
                if sommet is not None:
                    sommets.append(sommet)
                sommet = p
            elif p.commit > sommet.commit:
                sommet = p
        elif sommet is not None:
            sommets.append(sommet)
            sommet = None
        precedent = p
    if sommet is not None:
        sommets.append(sommet)
    return sommets


def _se_chevauchent(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


class PageBilan(Page):
    titre = "Bilan"

    def __init__(self, donnees: Donnees) -> None:
        super().__init__(donnees)
        self._points: list[PointHistorique] = []
        self._gains: list[GainHistorique] = []
        self._fin = horloge.maintenant()
        self._debut = self._fin - timedelta(hours=HEURES)
        self._prochaine_lecture: datetime | None = None
        self._recits: list[tuple[int, str]] = []   # (niveau, texte), le plus récent d'abord

    def actualiser(self) -> bool:
        maintenant = horloge.maintenant()
        if self._prochaine_lecture is not None and maintenant < self._prochaine_lecture:
            return False
        self._prochaine_lecture = maintenant + timedelta(seconds=RELECTURE_S)
        self._fin = maintenant
        self._debut = maintenant - timedelta(hours=HEURES)
        self._points, self._gains = historique.lire(self._debut)
        self._recits = self._raconter(maintenant)
        return False

    def _raconter(self, maintenant: datetime) -> list[tuple[int, str]]:
        # Ralentissements de mémoire et « ce n'est pas la mémoire » (§ 5.12), mêlés dans l'ordre du temps.
        seuils = self.d.reglages.seuils
        trouves = sorted(recits.episodes(self._points, seuils, maintenant)
                         + recits.episodes_autres(self._points, seuils, maintenant), key=lambda e: e.debut)[-NB_RECITS:]
        if not trouves:
            return []
        # Le journal garde 30 jours : seules les lignes des dernières 24 h (et la veille, pour l'état
        # du mode automatique ou d'une partie au début de la période) servent au récit.
        depuis = (self._debut - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
        lignes = []
        if journal.chemin().exists():
            for brute in journal.chemin().read_text(encoding="utf-8-sig").splitlines():
                if brute[:19] >= depuis and (li := recits.lire_ligne(brute)) is not None:
                    lignes.append(li)
        mode_auto = self.d.reglages.mode_auto
        return [(e.niveau_max, recits.raconter(e, self._points, lignes, self._gains, mode_auto, maintenant))
                for e in reversed(trouves)]

    # --- Dessin ----------------------------------------------------------------------------

    def dessiner_page(self, x: float, y: float, largeur: float, hauteur: float) -> None:
        gauche, utile = x + MARGE, largeur - 2 * MARGE
        apres_titre = self.titre_page(textes.t("BilTitre"), gauche, y + 20)
        self.texte(textes.t("MacBilSousTitre"), apres_titre, y + 26, COURANT, self.p["texte_second"])

        haut = y + HAUT_CARTES
        cy = self.debut_defilement(gauche, haut, utile, y + hauteur - MARGE - haut)
        largeur_cartes = utile - ECART  # place pour l'ascenseur
        self._dessiner_cartes(gauche, cy, largeur_cartes)
        cy += HAUTEUR_CARTE + ECART
        self._dessiner_courbe(gauche, cy, largeur_cartes, HAUTEUR_COURBE)
        cy += HAUTEUR_COURBE + ECART
        cy += self._dessiner_recits(gauche, cy, largeur_cartes)
        self.fin_defilement(cy)

    def _dessiner_recits(self, x: float, y: float, largeur: float) -> float:
        """Carte « Ce qui s'est passé » : un récit par ralentissement ; renvoie sa hauteur."""
        p = self.p
        largeur_texte = largeur - 32 - 18
        if not self._recits:
            self.carte(x, y, largeur, 84, textes.t("BilPasse"))
            self.texte(textes.t("BilAucunRalentissement"), x + 16, y + 46, COURANT, p["texte_second"])
            return 84
        hauteurs = [self.hauteur_paragraphe(texte, largeur_texte, COURANT) for _, texte in self._recits]
        hauteur = 46 + sum(hauteurs) + ECART * (len(hauteurs) - 1) + 16
        self.carte(x, y, largeur, hauteur, textes.t("BilPasse"))
        ty = y + 46
        for (niveau, texte), h in zip(self._recits, hauteurs, strict=True):
            # Pastille orange ou rouge : le pire niveau atteint pendant l'épisode.
            self.remplir(x + 16, ty + 5, 10, 10, 5, charte.aplat_niveau(niveau))
            self.paragraphe(texte, x + 16 + 18, ty, largeur_texte, COURANT, p["texte"])
            ty += h + ECART
        return hauteur

    def _dessiner_cartes(self, x: float, y: float, largeur: float) -> None:
        p = self.p
        durable = sum(g.octets for g in self._gains if g.durable)
        pics = len(episodes(self._points))
        plus_gros = max(self._points, key=lambda pt: pt.plus_grosse_octets, default=None)

        un_tiers = (largeur - 2 * ECART) / 3
        # L'or est réservé aux gains durables (charte § 2).
        self._chiffre(x, y, un_tiers, fmt.go(durable), p["or_texte"], textes.t("BilRendusDurablement"),
                      textes.t("MacBilApplisFermees"))
        self._chiffre(x + un_tiers + ECART, y, un_tiers, str(pics), p["texte"],
                      textes.t("BilPics" if pics > 1 else "BilPic", SEUIL_PIC),
                      textes.t("BilPasSature" if pics == 0 else "MacBilDePression"))
        self._chiffre(x + 2 * (un_tiers + ECART), y, un_tiers,
                      "–" if plus_gros is None else fmt.go(plus_gros.plus_grosse_octets), p["texte"],
                      textes.t("BilPlusGros"),
                      textes.t("BilPasDeMesure") if plus_gros is None else plus_gros.plus_grosse)

    def _chiffre(self, x: float, y: float, largeur: float, valeur: str, code: int, libelle: str, detail: str) -> None:
        self.carte(x, y, largeur, HAUTEUR_CARTE)
        self.texte(valeur, x + 16, y + 10, GRAND_CHIFFRE, code, gras=True, chiffres=True)
        self.texte(libelle, x + 16, y + 50, COURANT, self.p["texte"])
        self.texte_coupe(detail, x + 16, y + 70, largeur - 28, DETAIL, self.p["texte_second"])

    def _dessiner_courbe(self, x: float, y: float, largeur: float, hauteur: float) -> None:
        p = self.p
        self.carte(x, y, largeur, hauteur, textes.t("MacBilCourbeTitre"))
        cadre = (x + 56, y + 52, max(1.0, largeur - 76), max(1.0, hauteur - 116))  # gauche, haut, largeur, hauteur
        gauche, haut, larg, h = cadre

        # Graduations : 0, 50 et 100 %, puis une heure repère toutes les 3 h.
        for pct in GRADUATIONS:
            self.ligne(gauche, self._y(cadre, pct), gauche + larg, self._y(cadre, pct), p["nuit700"])
            self.texte_a_droite(textes.t("FmtPourcent", pct), gauche - 8, self._y(cadre, pct) - 8, PETIT, p["texte_second"])
        repere = self._debut.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        while repere < self._fin:
            if repere.hour % PAS_HEURES_REPERES == 0:
                self.texte(self._heure_repere(repere), self._x(cadre, repere) - 10, haut + h + 6, PETIT, p["texte_second"])
            repere += timedelta(hours=1)

        # Sur Mac, l'orange et le rouge viennent de la mémoire libre (seuils « RAM ») : la pression les
        # atteint à 100 moins ces seuils (85 et 90 % par défaut). Les seuils « Commit » sont ceux de Windows.
        seuils = self.d.reglages.seuils
        for seuil, code in ((100 - seuils.RamOrange, charte.AMBRE), (100 - seuils.RamRouge, charte.ROUGE_APLAT)):
            self.ligne(gauche, self._y(cadre, seuil), gauche + larg, self._y(cadre, seuil), code, 1, pointilles=True)

        if not self._points:
            self.texte(textes.t("BilAttente"),
                       gauche + 16, haut + h / 2 - 10, COURANT, p["texte_second"])
        else:
            # Du fond vers le devant : processeur, part libre, puis pression (la ligne qui compte).
            for segment in self._segments(cadre, lambda pt: pt.processeur):
                self.trace(segment, p["texte_second"], 1.0, pointilles=True)
            for segment in self._segments(cadre, lambda pt: pt.disponible):
                self.trace(segment, p["texte_second"], 1.2)
            for segment in self._segments(cadre, lambda pt: pt.commit):
                self.trace(segment, charte.VERT_VEILLEUR, 2.2)
            self._dessiner_gains(cadre)
            self._nommer_pics(cadre)
        self._dessiner_legende(x + 56, y + hauteur - 30)

    @staticmethod
    def _heure_repere(repere: datetime) -> str:
        """« 09 h » en français ; ailleurs l'heure comme la langue l'écrit (12 heures comprises)."""
        if textes.langue() == textes.REFERENCE:
            return textes.t("MacBilHeureRepere", f"{repere.hour:02d}")
        return textes.heure(repere)

    def _x(self, cadre: tuple[float, float, float, float], quand: datetime) -> float:
        minutes = (quand - self._debut).total_seconds() / 60
        return cadre[0] + minutes / (HEURES * 60) * cadre[2]

    @staticmethod
    def _y(cadre: tuple[float, float, float, float], pourcent: float) -> float:
        return cadre[1] + cadre[3] - max(0.0, min(100.0, pourcent)) / 100 * cadre[3]

    def _segments(self, cadre: tuple[float, float, float, float], valeur: Callable[[PointHistorique], int]) -> list[Segment]:
        """Courbes coupées là où RamWatch ne tournait pas ou là où la valeur manque (négative)."""
        segments: list[Segment] = []
        courant: Segment = []
        precedent: PointHistorique | None = None
        for pt in self._points:
            if valeur(pt) < 0 or (precedent is not None and (pt.quand - precedent.quand) > timedelta(minutes=TROU_MAX_MIN)):
                if len(courant) > 1:
                    segments.append(courant)
                courant = []
            if valeur(pt) >= 0:
                courant.append((self._x(cadre, pt.quand), self._y(cadre, valeur(pt))))
            precedent = pt
        if len(courant) > 1:
            segments.append(courant)
        return segments

    def _dessiner_gains(self, cadre: tuple[float, float, float, float]) -> None:
        """Un point or au pied de la courbe par gain (tous durables sur Mac)."""
        rayon = 3.5
        for gain in self._gains:
            if gain.durable:
                self.remplir(self._x(cadre, gain.quand) - rayon, cadre[1] + cadre[3] - 2 * rayon - 2,
                             2 * rayon, 2 * rayon, rayon, charte.OR)

    def _nommer_pics(self, cadre: tuple[float, float, float, float]) -> None:
        """Les plus hauts pics reçoivent le nom de l'appli la plus grosse à ce moment-là.

        Deux pics proches se nommeraient l'un sur l'autre : une étiquette qui en chevauche une
        déjà posée descend d'une ligne, puis d'une autre ; au-delà, on la laisse tomber.
        """
        posees: list[tuple[float, float, float, float]] = []
        plus_hauts = sorted(episodes(self._points), key=lambda pt: pt.commit, reverse=True)[:NB_PICS_NOMMES]
        for sommet in plus_hauts:
            nom = f"{sommet.plus_grosse} {fmt.go(sommet.plus_grosse_octets)}" if sommet.plus_grosse else ""
            chaine = f"{textes.t('FmtPourcent', sommet.commit)} · {nom}".rstrip(" ·")
            largeur = self.largeur_texte(chaine, PETIT)
            px = min(self._x(cadre, sommet.quand), cadre[0] + cadre[2] - largeur)
            for essai in range(3):
                zone = (px, self._y(cadre, sommet.commit) - 18 + essai * 17, largeur, 16.0)
                if any(_se_chevauchent(zone, autre) for autre in posees):
                    continue
                posees.append(zone)
                self.texte(chaine, zone[0], zone[1], PETIT, self.p["texte"])
                break

    def _dessiner_legende(self, x: float, y: float) -> None:
        p = self.p
        for libelle, code, epaisseur, pointilles in (
                (textes.t("MacBilPression"), charte.VERT_VEILLEUR, 2.2, False),
                (textes.t("MacBilMemoireLibre"), p["texte_second"], 2.2, False),
                (textes.t("BilLegProcesseur"), p["texte_second"], 2.2, True)):
            self.ligne(x, y + 8, x + 16, y + 8, code, epaisseur, pointilles)
            x += 22 + self.texte(libelle, x + 22, y, DETAIL, p["texte_second"]) + 16
        self.remplir(x, y + 4, 8, 8, 4, charte.OR)
        self.texte(textes.t("BilLegGainDurable"), x + 14, y, DETAIL, p["texte_second"])
