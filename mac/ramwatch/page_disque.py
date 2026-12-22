"""
Page « Disque » de la grande fenêtre (Mac 0.9.0), pendant de PageDisque.cs (cahier § 5.15,
maquette maquettes/mac-disque.html validée par Cédric le 2026-12-15). Trois cartes qui défilent :
- vos disques : place occupée, place libre, courbe de 30 jours, alerte sous 10 % ou 20 Go ;
- ce qui a grossi : le parcours quotidien du dossier personnel comparé à celui d'il y a 7 jours ;
- ce qui peut partir sans risque : RamWatch ne vide lui-même que la corbeille, par le Finder et
  après une confirmation sur la ligne ; pip et npm vident leurs caches ; le reste s'ouvre.

Ouvrir cette page autorise le parcours du dossier personnel (Reglages.page_disque_vue) : macOS
demande alors l'accès à Bureau, Documents et Téléchargements pendant que l'utilisateur regarde ce
qu'il sert. Les mesures lentes (tailles des catégories, ménage) tournent en fond, jamais au dessin.
"""

import subprocess
from collections.abc import Callable
from datetime import datetime, timedelta
from functools import partial
from pathlib import Path

from . import charte, menage_disque, textes, veilleur_disque
from .menage_disque import ActionMenage, CategorieMenage
from .pages import COURANT, DETAIL, ECART, MARGE, TITRE_CARTE, Donnees, EnFond, Page
from .veilleur_disque import MINI_GAIN, taille

RELECTURE_S = 60                 # disque.csv : un relevé par heure, une relecture par minute suffit
MESURE_CATEGORIES_S = 10 * 60    # cahier § 5.15 : au plus toutes les 10 min, page regardée
HAUTEUR_RANGEE = 50

# Les dossiers du profil ont un nom traduit dans le Finder : c'est celui que l'utilisateur reconnaît.
CLES_DOSSIERS = {"Movies": "MacDsqDossierFilms", "Downloads": "DsqDossierTelechargements",
                 "Pictures": "DsqDossierImages", "Music": "DsqDossierMusique", "Desktop": "DsqDossierBureau",
                 "Library": "MacDsqDossierBibliotheque", "Applications": "MacDsqDossierApplications"}


def nom_lisible(relatif: str) -> str:
    """« Movies/Montages » devient « Films › Montages »."""
    parties = relatif.split("/")
    if parties[0] in CLES_DOSSIERS:
        parties[0] = textes.t(CLES_DOSSIERS[parties[0]])
    return " › ".join(parties)


def rythme(jours: int) -> str:
    if jours <= 1:
        return textes.t("DsqPleinJour")
    return textes.t("DsqPleinJours", jours)


def _bilan_menage(identifiant: str, gain: int) -> Callable[[], str]:
    """Ce qu'on dit d'un ménage fini. Renvoie la phrase à composer au dessin, pour qu'elle suive la langue."""
    if gain > 0:
        return lambda: textes.t("DsqRecuperes", taille(gain))
    if gain < 0:
        return partial(textes.t, "MacDsqNeRepondPas", identifiant)
    return partial(textes.t, "MacDsqRienMesurable" if identifiant == "corbeille" else "DsqRienARecuperer")


def _ouvrir(*arguments: str) -> None:
    try:
        subprocess.Popen(["open", *arguments])
    except OSError:
        pass


class PageDisque(Page):
    titre = "Disque"

    def __init__(self, donnees: Donnees) -> None:
        super().__init__(donnees)
        self._donnees_disque = EnFond(veilleur_disque.lire, RELECTURE_S, None)
        self._categories = EnFond(menage_disque.mesurer, MESURE_CATEGORIES_S, [])
        self._a_confirmer: str | None = None       # catégorie dont la confirmation est affichée
        self._en_cours: str | None = None          # un seul ménage à la fois
        self._resultats: dict[str, Callable[[], str]] = {}   # message laissé sur la ligne après un ménage
        self._menage: EnFond | None = None

    @property
    def occupee(self) -> bool:
        return self._en_cours is not None


    # --- Dessin -------------------------------------------------------------------------------

    def dessiner_page(self, x: float, y: float, largeur: float, hauteur: float) -> None:
        # Au dessin et non dans actualiser : la fenêtre actualise toutes ses pages chaque seconde,
        # or la page ne compte comme vue, et ses mesures ne servent, que si elle est à l'écran.
        self.d.reglages.noter_page_disque_vue()   # sans effet après la première fois
        self._donnees_disque.demander()
        self._categories.demander()
        p = self.p
        gauche, large = x + MARGE, largeur - 2 * MARGE
        self.titre_page(textes.t("DsqTitre"), gauche, y + 20)
        self.texte(textes.t("MacDsqSousTitre"), gauche, y + 52, DETAIL, p["texte_second"])
        haut = y + 80
        yc = self.debut_defilement(gauche, haut, large, y + hauteur - MARGE - haut)
        l_carte = large - 12   # place pour l'ascenseur
        d = self._donnees_disque.resultat
        if d is None:
            self.texte(textes.t("MacDsqLecture"), gauche, yc, COURANT, p["texte_second"])
            self.fin_defilement(yc + 20)
            return
        yc = self._disques(d, gauche, yc, l_carte) + ECART
        yc = self._grossis(d, gauche, yc, l_carte) + ECART
        yc = self._menage_carte(d, gauche, yc, l_carte)
        self.fin_defilement(yc)

    def _sous_titre_carte(self, titre: str, chaine: str, cx: float, cy: float) -> None:
        apres = cx + 16 + self.largeur_texte(titre, TITRE_CARTE, gras=True) + 8
        self.texte(chaine, apres, cy + 16, DETAIL, self.p["texte_second"])

    # --- Carte 1 : vos disques ------------------------------------------------------------------

    def _disques(self, d, cx: float, cy: float, cw: float) -> float:
        p = self.p
        n = max(1, len(d.disques))
        ch = 46 + n * 54
        titre = textes.t("DsqVosDisques")
        self.carte(cx, cy, cw, ch, titre)
        self._sous_titre_carte(titre, textes.t("DsqLibre30"), cx, cy)
        ry = cy + 46
        if not d.disques:
            self.texte(textes.t("DsqAucunDisque"), cx + 16, ry + 8, COURANT, p["texte_second"])
            return cy + ch
        for i, e in enumerate(d.disques):
            if i:
                self.ligne(cx + 16, ry - 6, cx + cw - 16, ry - 6, p["nuit700"])
            self.texte_coupe(e.nom, cx + 16, ry + 2, 140, COURANT, p["texte"], gras=True)
            self.texte(taille(e.total), cx + 16, ry + 21, DETAIL, p["texte_second"], chiffres=True)
            # Barre de place occupée, ambre seulement sous le seuil (le reste du temps, rien d'alarmant).
            bx, bl = cx + 182, cw - 182 - 16 - 166
            occupe = 1 - e.libre / e.total if e.total else 0
            self.remplir(bx, ry + 4, bl, 10, 5, p["nuit700"])
            self.remplir(bx, ry + 4, max(10.0, bl * occupe), 10, 5, charte.AMBRE if e.alerte else charte.VERT_VEILLEUR)
            libre = textes.t("DsqLibres", taille(e.libre))
            l_libre = self.texte(libre, bx, ry + 22, DETAIL, p["ambre_texte"] if e.alerte else p["texte_second"],
                                 gras=e.alerte, chiffres=True)
            suite = rythme(e.jours_avant_plein) if e.jours_avant_plein >= 0 else ""
            if suite:
                self.texte(f" · {suite}", bx + l_libre, ry + 22, DETAIL, p["texte_second"])
            self._courbe(e, cx + cw - 16 - 150, ry, 150, 36)
            ry += 54
        return cy + ch

    def _courbe(self, e, x: float, y: float, largeur: float, hauteur: float) -> None:
        """Place libre sur 30 jours, montrée seulement après 24 h de relevés (cahier § 5.15)."""
        points = e.courbe
        if len(points) < 2 or points[-1][0] - points[0][0] < timedelta(hours=24):
            return
        debut, fin = points[0][0], points[-1][0]
        duree = max(1.0, (fin - debut).total_seconds())
        haut, bas = max(v for _, v in points), min(v for _, v in points)
        ecart = max(1, haut - bas)
        trace = [(x + largeur * (q - debut).total_seconds() / duree, y + 4 + (hauteur - 8) * (haut - v) / ecart)
                 for q, v in points]
        self.trace(trace, charte.AMBRE if e.alerte else charte.VERT_VEILLEUR, 2.0)

    # --- Carte 2 : ce qui a grossi ----------------------------------------------------------------

    def _grossis(self, d, cx: float, cy: float, cw: float) -> float:
        p = self.p
        grossis = d.grossis
        titre = textes.t("DsqGrossiTitre")
        if grossis:
            ch = 46 + 24 + len(grossis) * HAUTEUR_RANGEE + 8
        else:
            attente = self._attente(d)
            ch = 46 + self.hauteur_paragraphe(attente, cw - 32, COURANT) + 16
        self.carte(cx, cy, cw, ch, titre)
        self._sous_titre_carte(titre, textes.t("MacDsqReleveCalme"), cx, cy)
        ry = cy + 46
        if not grossis:
            self.paragraphe(attente, cx + 16, ry, cw - 32, COURANT, p["texte_second"])
            return cy + ch
        x_nom, x_auj, x_gain, x_lien = cx + 24, cx + cw * 0.62, cx + cw * 0.80, cx + cw - 24
        self.texte(textes.t("DsqColDossier"), x_nom, ry, DETAIL, p["texte_second"])
        self.texte_a_droite(textes.t("DsqColAujourdhui"), x_auj, ry, DETAIL, p["texte_second"])
        self.texte_a_droite(textes.t("MacDsqEn7Jours"), x_gain, ry, DETAIL, p["texte_second"])
        ry += 24
        accueil = Path.home()
        for c in grossis:
            ident = "gro:" + c.dossier
            if self.survol == ident:
                self.remplir(cx + 16, ry, cw - 32, HAUTEUR_RANGEE, 0, p["nuit700"])
            self.ligne(cx + 16, ry, cx + cw - 16, ry, p["nuit700"])
            self.texte_coupe(nom_lisible(c.dossier), x_nom, ry + 8, x_auj - x_nom - 90, COURANT, p["texte"], gras=True)
            self.texte_coupe("~/" + c.dossier, x_nom, ry + 27, x_auj - x_nom - 90, DETAIL, p["texte_second"])
            self.texte_a_droite(taille(c.octets), x_auj, ry + 16, COURANT, p["texte"], chiffres=True)
            self.texte_a_droite(f"+ {taille(c.gain)}", x_gain, ry + 16, COURANT, p["or_texte"], gras=True, chiffres=True)
            self.texte_a_droite(textes.t("MacDsqMontrer"), x_lien, ry + 17, DETAIL, p["vert_texte"])
            chemin = str(accueil / c.dossier)
            self.cliquable(ident, cx + 16, ry, cw - 32, HAUTEUR_RANGEE, lambda ch_=chemin: _ouvrir(ch_),
                           textes.t("MacDsqOuvrirDossier"))
            ry += HAUTEUR_RANGEE
        return cy + ch

    def _attente(self, d) -> str:
        """Rien à comparer encore : on dit pourquoi et quand, comme la page Démarrage."""
        if d.dernier_parcours == datetime.min:
            return textes.t("MacDsqPremierAVenir")
        if d.parcours_compare == datetime.min:
            return textes.t("MacDsqPremierFait", textes.date_courte(d.dernier_parcours),
                            textes.date_courte(d.dernier_parcours + timedelta(days=5)))
        return textes.t("DsqAucunDossier", taille(MINI_GAIN), textes.date_courte(d.parcours_compare))

    # --- Carte 3 : ce qui peut partir sans risque ------------------------------------------------

    def _menage_carte(self, d, cx: float, cy: float, cw: float) -> float:
        p = self.p
        categories = self._categories.resultat
        titre = textes.t("DsqSansRisque")
        pied = textes.t("MacDsqPied")
        h_pied = self.hauteur_paragraphe(pied, cw - 32, DETAIL)
        mesure = not self._categories.pret
        if mesure:
            corps = 40
        elif not categories:
            corps = 30
        else:
            corps = sum(self._hauteur_rangee(c, cx, cw) for c in categories)
        cumul = d.recupere_ce_mois > 0
        ch = 46 + corps + 12 + h_pied + (26 if cumul else 0) + 14
        self.carte(cx, cy, cw, ch, titre)
        ry = cy + 46
        if mesure:
            self._sous_titre_carte(titre, textes.t("DsqMesureEnCours"), cx, cy)
            self.paragraphe(textes.t("MacDsqMesureDetail"), cx + 16, ry, cw - 32, COURANT, p["texte_second"])
        elif not categories:
            self.texte(textes.t("MacDsqRienAFaire"), cx + 16, ry, COURANT, p["texte_second"])
        else:
            total = sum(c.octets for c in categories if c.octets)
            if total > 0:
                self._sous_titre_carte(titre, textes.t("DsqARecuperer", taille(total)), cx, cy)
            for c in categories:
                self._rangee(c, cx, ry, cw)
                ry += self._hauteur_rangee(c, cx, cw)
        ry = cy + 46 + corps
        self.paragraphe(pied, cx + 16, ry + 12, cw - 32, DETAIL, p["texte_second"])
        if cumul:
            yb = ry + 12 + h_pied + 8
            montant = textes.t("DsqRecupereMois", taille(d.recupere_ce_mois))
            l_montant = self.texte(montant, cx + 16, yb, DETAIL, p["or_texte"], gras=True)
            self.texte(textes.t("DsqAvantApres"), cx + 16 + l_montant + 8, yb, DETAIL, p["texte_second"])
        return cy + ch

    def _confirmation(self, c: CategorieMenage, cx: float, cw: float) -> tuple[float, float, bool]:
        """Bords gauches des boutons Annuler et Confirmer, et vrai si la question tient à leur gauche."""
        annuler = cx + cw - 16 - (self.largeur_texte(textes.t("DsqAnnuler"), 12.5) + 28)
        confirmer = annuler - 8 - (self.largeur_texte(textes.t("DsqConfirmer"), 12.5) + 28)
        question = self.largeur_texte(textes.t("MacDsqViderDefinitivement"), DETAIL)
        # La colonne des tailles finit à 55 % de la carte : au-delà, la question la recouvrirait.
        return annuler, confirmer, confirmer - 10 - question >= cx + cw * 0.55 + 10

    def _seconde_ligne(self, c: CategorieMenage, cx: float, cw: float) -> tuple[str, int]:
        """Ce qu'on écrit sous le nom d'une catégorie, et sa couleur."""
        p = self.p
        # Question trop longue pour tenir près des boutons (espagnol, italien) : elle prend cette ligne.
        if self._a_confirmer == c.id and self._en_cours != c.id and not self._confirmation(c, cx, cw)[2]:
            return textes.t("MacDsqViderDefinitivement"), p["ambre_texte"]
        if c.outil_introuvable:
            return textes.t("MacDsqOutilIntrouvable", c.outil_introuvable), p["texte_second"]
        message = self._resultats.get(c.id)
        resultat = message() if message else None
        return (resultat, p["or_texte"]) if resultat else (c.explication, p["texte_second"])

    def _largeur_seconde(self, cx: float, cw: float) -> float:
        return cx + cw * 0.55 - (cx + 24) - 70

    def _hauteur_rangee(self, c: CategorieMenage, cx: float, cw: float) -> float:
        """La rangée grandit quand sa seconde ligne en prend deux : les traductions sont plus longues."""
        seconde = self._seconde_ligne(c, cx, cw)[0]
        return max(HAUTEUR_RANGEE, 33 + self.hauteur_paragraphe(seconde, self._largeur_seconde(cx, cw), DETAIL))

    def _rangee(self, c: CategorieMenage, cx: float, ry: float, cw: float) -> None:
        p = self.p
        self.ligne(cx + 16, ry, cx + cw - 16, ry, p["nuit700"])
        droite = cx + cw - 16
        x_taille = cx + cw * 0.55
        x_nom = cx + 24
        self.texte_coupe(c.nom, x_nom, ry + 8, x_taille - x_nom - 80, COURANT, p["texte"], gras=True)
        seconde, encre = self._seconde_ligne(c, cx, cw)
        self.paragraphe(seconde, x_nom, ry + 27, self._largeur_seconde(cx, cw), DETAIL, encre)
        inconnue = c.octets is None
        self.texte_a_droite(textes.t("DsqAVoir") if inconnue else taille(c.octets), x_taille, ry + 16, COURANT,
                            p["texte_second"] if inconnue else p["texte"], chiffres=True)

        y_bouton = ry + 9
        if self._en_cours == c.id:
            self.texte_a_droite(textes.t("DsqEnCours"), droite, ry + 17, DETAIL, p["texte_second"])
            return
        if c.action is ActionMenage.AUCUNE:
            return
        libre = self._en_cours is None
        if self._a_confirmer == c.id:
            # Confirmation sur la ligne même (cahier § 5.15) : jamais de vidage sur un seul clic.
            x_annuler, x_confirmer, question_tient = self._confirmation(c, cx, cw)
            self.bouton("men:non", textes.t("DsqAnnuler"), x_annuler, y_bouton, clic=self._annuler)
            self.bouton("men:oui", textes.t("DsqConfirmer"), x_confirmer, y_bouton, principal=True, actif=libre,
                        clic=lambda: self._lancer(c))
            if question_tient:
                self.texte_a_droite(textes.t("MacDsqViderDefinitivement"), x_confirmer - 10, ry + 17, DETAIL,
                                    p["ambre_texte"])
            return
        l_bouton = self.largeur_texte(c.bouton, 12.5) + 28
        self.bouton("men:" + c.id, c.bouton, droite - l_bouton, y_bouton, actif=libre, clic=lambda: self._choisir(c))

    def _annuler(self) -> None:
        self._a_confirmer = None

    def _choisir(self, c: CategorieMenage) -> None:
        if c.action is ActionMenage.RAMWATCH_VIDE:
            self._a_confirmer = c.id
        elif c.action is ActionMenage.OUTIL_OFFICIEL:
            self._lancer(c)
        else:
            menage_disque.executer(c)   # Réglages ou Finder : s'ouvre, rien n'est touché

    def _lancer(self, c: CategorieMenage) -> None:
        """Ménage sur un fil : pip et npm peuvent mettre une minute. Le résultat reste sur la ligne."""
        if self._en_cours is not None:
            return
        self._a_confirmer = None
        self._en_cours = c.id

        def menage() -> None:
            try:
                gain = menage_disque.executer(c)
                message = _bilan_menage(c.id, gain)
            except Exception as erreur:  # un ménage raté ne doit jamais faire tomber RamWatch
                message = partial(textes.t, "DsqInterrompu", str(erreur))
            self._resultats[c.id] = message
            self._en_cours = None
            # La place du mois et les tailles changent : relecture au prochain tour.
            self._donnees_disque.demander(forcer=True)
            self._categories.demander(forcer=True)

        self._menage = EnFond(menage, 0)
        self._menage.demander(forcer=True)
