"""
Page Journal de la grande fenêtre, pendant de PageJournal.cs : ce que RamWatch a fait, jour par
jour, la plus récente en haut. Le fichier texte (journal.txt) reste la référence : le bouton
« Ouvrir le fichier » l'ouvre dans l'éditeur de macOS.

La page ne lit le fichier qu'au plus toutes les 5 secondes : la fenêtre actualise chaque seconde,
et relire trois cents lignes à ce rythme n'apporterait rien. Tout le dessin passe par les aides
de pages.Page ; aucune vue AppKit propre.
"""

import time
from dataclasses import dataclass
from datetime import date, datetime

from . import horloge, journal, textes, textes_journal
from .pages import COURANT, BOUTON, MARGE, Donnees, Page

NB_LIGNES = 300          # un peu plus d'une semaine d'activité ordinaire
HAUTEUR_LIGNE = 26
HAUTEUR_JOUR = 40
RELECTURE_S = 5          # délai minimal entre deux lectures du fichier
HAUT_CARTE = 64          # sous le titre et son bouton
COL_HEURE, COL_ACTION, COL_TEXTE = 16, 70, 186   # décalages depuis le bord gauche de la carte
LARGEUR_COL_ACTION = 110
FORMAT_JOUR = "%Y-%m-%d"
DEBUT_ACTION = 21        # « 2026-11-14 10:54:03 » (19 caractères) puis deux espaces

# Ce qui a rendu de la mémoire, et ce qui demande un regard : le reste est écrit sans couleur.
# Comparaison sans la casse, comme sous Windows. « Sans réponse » n'existe que sur Mac.
REUSSITES = {"fermé", "libéré", "redémarré", "dégonflé", "préparation"}
ALERTES = {"fuite", "emballé", "inhabituel", "résiste", "échec", "non fermé", "non redémarré", "non relancé", "forcé",
           "sans réponse"}


@dataclass
class Entree:
    jour: date
    heure: str
    action: str
    texte: str


def lire_entree(ligne: str) -> Entree | None:
    """Découpe une ligne du journal ; None si elle ne suit pas le format (ligne ajoutée à la main, tronquée)."""
    if len(ligne) < DEBUT_ACTION + 1:
        return None
    try:
        jour = datetime.strptime(ligne[:10], FORMAT_JOUR).date()
    except ValueError:
        return None
    reste = ligne[DEBUT_ACTION:]
    # L'action occupe 14 caractères (journal.LARGEUR_ACTION), le reste est l'appli et le détail.
    court = len(reste) <= journal.LARGEUR_ACTION
    return Entree(
        jour=jour,
        heure=ligne[11:16],
        action=(reste if court else reste[:journal.LARGEUR_ACTION]).strip(),
        texte="" if court else reste[journal.LARGEUR_ACTION:].strip(),
    )


def nom_du_jour(jour: date, aujourdhui: date) -> str:
    """« Aujourd'hui », « Hier », sinon « Jeudi 12 novembre » (jours et mois dans la table : pas de locale à dépendre)."""
    ecart = (aujourdhui - jour).days
    if ecart == 0:
        return textes.t("Jour0")
    if ecart == 1:
        return textes.t("Jour1")
    return textes.t("MacJrnDateJour", textes.t(f"MacJrnJour{jour.weekday() + 1}"), jour.day,
                    textes.t(f"MacJrnMois{jour.month}"))


def heure_journal(heure: str) -> str:
    """L'heure « 10:12 » d'une ligne, comme la langue l'écrit ; une ligne abîmée reste telle quelle."""
    try:
        return textes.heure(datetime.fromisoformat(f"{date.min} {heure}"))
    except ValueError:
        return heure


def redire(action: str, texte: str) -> tuple[str, str]:
    """L'action et « appli : détail » d'une ligne, redits dans la langue affichée.

    En français, textes_journal rend les valeurs stockées : la ligne ressort au caractère près.
    """
    appli, deux_points, detail = texte.partition(" : ")
    redit = textes_journal.nom_appli(appli)
    if deux_points:
        redit = textes.t("FaitAppliDetail", redit, textes_journal.nom_detail(detail))
    return textes_journal.nom_action(action), redit


class PageJournal(Page):
    titre = "Journal"

    def __init__(self, donnees: Donnees) -> None:
        super().__init__(donnees)
        self._entrees: list[Entree] = []
        self._prochaine_lecture = 0.0   # horloge monotone : un changement d'heure ne bloque pas la relecture
        self._lue = False

    def actualiser(self) -> bool:
        maintenant = time.monotonic()
        if maintenant < self._prochaine_lecture:
            return False
        self._prochaine_lecture = maintenant + RELECTURE_S
        self._lue = True
        # dernieres_lignes renvoie la plus récente en premier : l'ordre voulu à l'écran.
        entrees = (lire_entree(ligne) for ligne in journal.dernieres_lignes(NB_LIGNES))
        self._entrees = [e for e in entrees if e is not None]
        return False

    def _couleur_action(self, action: str) -> int:
        minuscules = action.casefold()
        if minuscules in REUSSITES:
            return self.p["vert_texte"]
        if minuscules in ALERTES:
            return self.p["ambre_texte"]
        return self.p["texte_second"]

    def dessiner_page(self, x: float, y: float, largeur: float, hauteur: float) -> None:
        if not self._lue:
            self.actualiser()  # première image dessinée avant le premier tour du minuteur
        gauche, largeur_utile = x + MARGE, largeur - 2 * MARGE
        self.titre_page(textes.t("MenuJournal"), gauche, y + 20)
        libelle = textes.t("JournalFichier")
        l_bouton = self.largeur_texte(libelle, BOUTON) + 28  # même formule que Page.bouton, pour l'aligner à droite
        self.bouton("fichier", libelle, gauche + largeur_utile - l_bouton, y + 18, clic=self.d.ouvrir_journal)

        haut_carte = y + HAUT_CARTE
        bas_carte = y + hauteur - MARGE
        hauteur_carte = max(0.0, bas_carte - haut_carte)
        self.carte(gauche, haut_carte, largeur_utile, hauteur_carte)
        droite_carte = gauche + largeur_utile
        if not self._entrees:
            self.hibou_vide(gauche + largeur_utile / 2, haut_carte + hauteur_carte / 2 - 70,
                            textes.t("JournalVide"))
            return

        # Zone visible un peu en retrait de la carte pour que le défilement ne morde pas sur ses coins arrondis.
        pos = self.debut_defilement(gauche + 4, haut_carte + 8, largeur_utile - 8, hauteur_carte - 16)
        aujourdhui = horloge.maintenant().date()
        jour_courant: date | None = None
        for e in self._entrees:
            if e.jour != jour_courant:
                if jour_courant is not None:  # filet entre deux jours
                    self.ligne(gauche + 16, pos + 6, droite_carte - 16, pos + 6, self.p["nuit700"])
                jour_courant = e.jour
                self.texte(nom_du_jour(e.jour, aujourdhui), gauche + COL_HEURE, pos + 14, COURANT, self.p["texte"],
                           gras=True)
                pos += HAUTEUR_JOUR
            action, texte = redire(e.action, e.texte)
            self.texte(heure_journal(e.heure), gauche + COL_HEURE, pos, BOUTON, self.p["texte_second"], chiffres=True)
            self.texte_coupe(action, gauche + COL_ACTION, pos, LARGEUR_COL_ACTION, BOUTON, self._couleur_action(e.action))
            largeur_texte = max(40.0, droite_carte - 28 - (gauche + COL_TEXTE))
            self.texte_coupe(texte, gauche + COL_TEXTE, pos, largeur_texte, BOUTON, self.p["texte"])
            pos += HAUTEUR_LIGNE
        self.fin_defilement(pos + 8)
