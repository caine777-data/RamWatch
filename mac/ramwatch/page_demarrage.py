"""
Page « Démarrage » de la grande fenêtre (Mac 0.9.0), pendant de PageDemarrage.cs (cahier § 5.14,
maquette maquettes/mac-demarrage.html validée par Cédric le 2026-12-15). Trois cartes qui défilent :
- le dernier démarrage (SuiviDemarrage), les 10 derniers en barres, le gain constaté ;
- ce qui s'ouvre avec la session : interrupteur pour les agents de l'utilisateur, renvoi aux
  Réglages pour les éléments d'ouverture et les agents installés pour tous, « protégé » sinon ;
- les applis que vous n'ouvrez plus, montrées dans le Finder (sur Mac, on désinstalle en glissant
  l'appli dans la corbeille : RamWatch ne la déplace pas lui-même).

Lire les entrées lance launchctl et lit des paquets, chercher les applis dormantes interroge
Spotlight appli par appli : ces deux lectures tournent en fond (EnFond), jamais au dessin.
"""

import subprocess
from datetime import datetime, timedelta

from AppKit import NSMakeRect, NSWorkspace, NSZeroRect

from . import applis_dormantes, charte, entrees_demarrage, horloge, suivi_demarrage, textes
from .entrees_demarrage import EntreeDemarrage, Source
from .pages import COURANT, DETAIL, ECART, GRAND_CHIFFRE, MARGE, PETIT, TITRE_CARTE, Donnees, EnFond, Page
from .veilleur_disque import taille

HAUTEUR_RANGEE = 50
RELECTURE_ENTREES_S = 30
RELECTURE_DORMANTES_S = 10 * 60
NB_BARRES = 10
REGLAGES_OUVERTURE = "x-apple.systempreferences:com.apple.LoginItems-Settings.extension"


class _Ligne:
    """Une rangée de la carte « Ce qui s'ouvre » : l'entrée et ce qu'elle coûte."""

    def __init__(self, entree: EntreeDemarrage) -> None:
        self.entree = entree
        self.octets = -1          # -1 : l'appli ne tourne pas
        self.processeur = -1.0    # -1 : pas de mesure de démarrage pour elle
        self.coupee = None        # Desactivation notée par RamWatch, ou None


def quand_lisible(date: datetime) -> str:
    """« ce matin à 8 h 12 », « hier à 18 h 03 », « le 12/12 à 9 h 40 » (comme QuandLisible de Windows)."""
    aujourdhui = horloge.maintenant().date()
    # Le français écrit « 8 h 12 » dans ces phrases ; les autres langues suivent l'horloge de textes.heure.
    heure = f"{date.hour} h {date.minute:02d}" if textes.langue() == textes.REFERENCE else textes.heure(date)
    if date.date() == aujourdhui:
        moment = "DemCeMatin" if date.hour < 12 else "DemCetApresMidi" if date.hour < 18 else "DemCeSoir"
        return textes.t(moment, heure)
    if (aujourdhui - date.date()).days == 1:
        return textes.t("DemHier", heure)
    return textes.t("DemLeDate", textes.date_courte(date), heure)


def _ouvrir(*arguments: str) -> None:
    """open de macOS (URL des Réglages, ou -R pour montrer dans le Finder) ; une erreur n'est pas fatale."""
    try:
        subprocess.Popen(["open", *arguments])
    except OSError:
        pass


class PageDemarrage(Page):
    titre = "Démarrage"

    def __init__(self, donnees: Donnees) -> None:
        super().__init__(donnees)
        self._entrees = EnFond(entrees_demarrage.lire, RELECTURE_ENTREES_S, [])
        self._dormantes = EnFond(self._chercher_dormantes, RELECTURE_DORMANTES_S, [])
        self._icones: dict[str, object] = {}

    @property
    def _suivi(self):
        return self.d.suivi_demarrage

    def _chercher_dormantes(self) -> list:
        suivi = self._suivi
        if suivi is None:
            return []
        return applis_dormantes.trouver(suivi.derniere_vue, suivi.donnees.temoin_depuis)


    # --- Dessin -------------------------------------------------------------------------------

    def dessiner_page(self, x: float, y: float, largeur: float, hauteur: float) -> None:
        # Lectures demandées au dessin et non dans actualiser : la fenêtre actualise toutes ses pages
        # chaque seconde, et ces lectures ne servent que si la page est regardée.
        self._entrees.demander()
        self._dormantes.demander()
        p = self.p
        gauche, large = x + MARGE, largeur - 2 * MARGE
        self.titre_page(textes.t("DemTitre"), gauche, y + 20)
        self.texte(textes.t("MacDemSousTitre"), gauche, y + 52, DETAIL, p["texte_second"])
        haut = y + 80
        yc = self.debut_defilement(gauche, haut, large, y + hauteur - MARGE - haut)
        l_carte = large - 12   # place pour l'ascenseur
        if self._suivi is None:
            self.texte(textes.t("MacDemPasPret"), gauche, yc, COURANT, p["texte_second"])
            self.fin_defilement(yc + 20)
            return
        yc = self._dernier(gauche, yc, l_carte) + ECART
        yc = self._entrees_carte(gauche, yc, l_carte) + ECART
        yc = self._dormantes_carte(gauche, yc, l_carte)
        self.fin_defilement(yc)

    def _sous_titre_carte(self, titre: str, chaine: str, cx: float, cy: float, limite: float | None = None) -> None:
        """Écrit à la suite du titre ; avec une limite (un bouton à droite), passe à la ligne avant elle."""
        apres = cx + 16 + self.largeur_texte(titre, TITRE_CARTE, gras=True) + 8
        if limite is None:
            self.texte(chaine, apres, cy + 16, DETAIL, self.p["texte_second"])
        else:
            self.paragraphe(chaine, apres, cy + 16, limite - apres, DETAIL, self.p["texte_second"])

    # --- Carte 1 : le dernier démarrage ---------------------------------------------------------

    def _dernier(self, cx: float, cy: float, cw: float) -> float:
        p = self.p
        d = self._suivi.donnees
        dernier = d.demarrages[-1] if d.demarrages else None
        titre = textes.t("DemDernierDemarrage")
        ch = 84 if dernier is None else 156
        self.carte(cx, cy, cw, ch, titre)
        if dernier is None:
            attente = textes.t("MacDemMesureEnCours" if self._suivi.mesure_en_cours else "MacDemPremierReleve")
            self.paragraphe(attente, cx + 16, cy + 46, cw - 32, COURANT, p["texte_second"])
            return cy + ch
        self._sous_titre_carte(titre, quand_lisible(dernier.date), cx, cy)
        gx = cx + 16
        chiffre = textes.t("DemPlusDe10") if dernier.secondes < 0 else textes.t("DemSecondes", dernier.secondes)
        self.texte(chiffre, gx, cy + 42, GRAND_CHIFFRE, p["texte"], gras=True, chiffres=True)
        self.texte(textes.t("MacDemJusquaUtilisable"), gx, cy + 78, DETAIL, p["texte_second"])
        mesures = [m.secondes for m in d.demarrages if m.secondes >= 0][-NB_BARRES:]
        if len(mesures) >= 2:
            self.texte(textes.t("DemMoyenne", len(mesures), round(sum(mesures) / len(mesures))), gx, cy + 100,
                       DETAIL, p["texte_second"], chiffres=True)
        gain = suivi_demarrage.gain(d)
        if gain is not None:
            montant = (textes.t("DemGainSecondes", gain.secondes, taille(gain.octets)) if gain.secondes > 0
                       else textes.t("DemGain", taille(gain.octets)))
            l_montant = self.texte(montant, gx, cy + 124, DETAIL, p["or_texte"], gras=True)
            self.texte(textes.t("DemDepuisQue", gain.libelle), gx + l_montant + 6, cy + 124, DETAIL, p["texte_second"])
        self._barres(cx + cw - 16 - 250, cy + 46, 250, 64)
        return cy + ch

    def _barres(self, bx: float, by: float, bl: float, bh: float) -> None:
        """Les 10 derniers démarrages, le plus récent à droite et en vert, hauteur relative au plus long."""
        p = self.p
        derniers = self._suivi.donnees.demarrages[-NB_BARRES:]
        if len(derniers) < 2:
            return
        valeurs = [suivi_demarrage.ABANDON_S if m.secondes < 0 else m.secondes for m in derniers]
        maximum = max(1, max(valeurs))
        pas, l_barre = 20, 14
        x0 = bx + bl - pas * (NB_BARRES - 1) - l_barre
        for i, s in enumerate(valeurs):
            h = max(4, bh * s / maximum)
            couleur_barre = charte.VERT_VEILLEUR if i == len(valeurs) - 1 else p["nuit700"]
            self.remplir(x0 + pas * (NB_BARRES - len(valeurs) + i), by + bh - h, l_barre, h, 3, couleur_barre)
        self.texte(textes.t("DemIlYaDemarrages", len(valeurs)), x0, by + bh + 6, PETIT, p["texte_second"])
        self.texte_a_droite(textes.t("DemLeDernier"), bx + bl, by + bh + 6, PETIT, p["texte_second"])

    # --- Carte 2 : ce qui s'ouvre avec la session -----------------------------------------------

    def _lignes(self) -> list[_Ligne]:
        """Les entrées actives, puis celles de l'utilisateur coupées (pour pouvoir les remettre).
        Une entrée de la machine déjà coupée n'apprend rien : masquée, comme sous Windows."""
        d = self._suivi.donnees
        groupes = self.d.groupes or []
        deja = set()
        lignes = []
        for e in self._entrees.resultat:
            coupee = next((x for x in d.desactivations if x.cle == e.cle), None)
            if not e.actif and not e.modifiable and coupee is None:
                continue
            ligne = _Ligne(e)
            ligne.coupee = coupee
            groupe = self._groupe_de(e, groupes)
            # Une même appli lancée par deux entrées (agent et élément) n'est comptée qu'une fois.
            if groupe is not None and groupe.nom not in deja:
                deja.add(groupe.nom)
                cout = d.couts.get(groupe.nom)
                if cout is not None:
                    ligne.octets, ligne.processeur = cout.octets, cout.processeur
                else:
                    ligne.octets = groupe.octets
            lignes.append(ligne)
        lignes.sort(key=lambda lg: (not lg.entree.actif, lg.entree.protection is not None, -lg.octets))
        return lignes

    @staticmethod
    def _groupe_de(e: EntreeDemarrage, groupes: list):
        if not e.chemin:
            return None
        if e.source is Source.ELEMENT_OUVERTURE:
            return next((g for g in groupes if g.bundle == e.chemin), None)
        return next((g for g in groupes if g.chemin and suivi_demarrage.chemin_correspond(g.chemin, e.chemin)), None)

    def _entrees_carte(self, cx: float, cy: float, cw: float) -> float:
        p = self.p
        lignes = self._lignes()
        titre = textes.t("MacDemOuvreSession")
        pied = textes.t("MacDemPiedOuverture")
        h_pied = self.hauteur_paragraphe(pied, cw - 32, DETAIL)
        corps = 24 + len(lignes) * HAUTEUR_RANGEE if lignes else 30
        ch = 52 + corps + 12 + h_pied + 14
        self.carte(cx, cy, cw, ch, titre)
        d = self._suivi.donnees
        couts = bool(d.couts)
        total = sum(lg.octets for lg in lignes if lg.entree.actif and lg.octets > 0)
        bouton = textes.t("MacDemBoutonReglages")
        x_bouton = cx + cw - 16 - (self.largeur_texte(bouton, 12.5) + 28)
        if lignes:
            mesure = (textes.t("MacDemMesuresLe", quand_lisible(d.date_couts)) if couts
                      else textes.t("MacDemMesuresMaintenant"))
            self._sous_titre_carte(titre, textes.t("MacDemTotal", taille(total), mesure), cx, cy, x_bouton - 8)
        self.bouton("dem:reglages", bouton, x_bouton, cy + 10, clic=lambda: _ouvrir(REGLAGES_OUVERTURE))

        ry = cy + 52
        if not lignes:
            vide = textes.t("FaitsEnCours" if not self._entrees.pret else "MacDemRienNeSOuvre")
            self.texte(vide, cx + 16, ry, COURANT, p["texte_second"])
            ry += 30
        else:
            # Colonnes : appli, mémoire (à droite), processeur (jauge et niveau), état (à droite).
            x_appli, x_memoire = cx + 24, cx + cw * 0.58
            x_proc, x_etat = x_memoire + 16, cx + cw - 24
            self.texte(textes.t("DemColAppli"), x_appli, ry, DETAIL, p["texte_second"])
            self.texte_a_droite(textes.t("DemColMemoire"), x_memoire, ry, DETAIL, p["texte_second"])
            self.texte(textes.t("DemProcesseurCouts" if couts else "DemProcesseur"), x_proc, ry, DETAIL, p["texte_second"])
            self.texte_a_droite(textes.t("DemColDemarrage"), x_etat, ry, DETAIL, p["texte_second"])
            ry += 24
            for lg in lignes:
                self._rangee(lg, cx, ry, cw, x_appli, x_memoire, x_proc, x_etat)
                ry += HAUTEUR_RANGEE
        self.paragraphe(pied, cx + 16, ry + 12, cw - 32, DETAIL, p["texte_second"])
        return cy + ch

    def _rangee(self, lg: _Ligne, cx, ry, cw, x_appli, x_memoire, x_proc, x_etat) -> None:
        p = self.p
        e = lg.entree
        self.ligne(cx + 16, ry, cx + cw - 16, ry, p["nuit700"])
        encre = p["texte"] if e.actif else p["texte_second"]
        self._icone(e.chemin, x_appli - 8, ry + 14)
        x_texte = x_appli + 24
        l_texte = x_memoire - x_texte - 70
        self.texte_coupe(e.libelle, x_texte, ry + 7, l_texte, COURANT, encre, gras=True)
        self.texte_coupe(self._sous_ligne(lg), x_texte, ry + 26, l_texte, DETAIL, p["texte_second"])
        milieu = ry + 16
        self.texte_a_droite(taille(lg.octets) if e.actif and lg.octets > 0 else "–", x_memoire, milieu, COURANT, encre,
                            chiffres=True)
        if not e.actif:
            self.texte(textes.t("DemNeDemarrePlus"), x_proc, milieu + 1, DETAIL, p["texte_second"])
        elif lg.processeur >= 0:
            niveau = suivi_demarrage.niveau_processeur(lg.processeur)
            self.remplir(x_proc, milieu + 6, 70, 6, 3, p["nuit700"])
            part = min(1.0, lg.processeur / 15.0)
            if part * 70 >= 2:
                self.remplir(x_proc, milieu + 6, part * 70, 6, 3, charte.AMBRE if niveau == "élevé" else charte.VERT_VEILLEUR)
            self.texte(suivi_demarrage.nom_niveau(niveau), x_proc + 78, milieu + 1, DETAIL, p["texte_second"])
        else:
            self.texte(textes.t("DemAuProchain"), x_proc, milieu + 1, DETAIL, p["texte_second"])
        self._etat(lg, x_etat, ry + 14)

    def _etat(self, lg: _Ligne, droite: float, y: float) -> None:
        """Interrupteur pour un agent de la session ; sinon une pastille qui dit pourquoi, ou mène aux Réglages."""
        p = self.p
        e = lg.entree
        ident = "dem:" + e.cle
        if e.modifiable:
            survole = self.survol == ident
            fond = (charte.VERT_CLAIR_APLAT if survole else charte.VERT_VEILLEUR) if e.actif else \
                (p["nuit600"] if survole else p["nuit700"])
            self.remplir(droite - 36, y, 36, 20, 10, fond)
            self.remplir(droite - 18 if e.actif else droite - 34, y + 2, 16, 16, 8, 0xFFFFFF)
            self.cliquable(ident, droite - 42, y - 6, 48, 32, lambda: self._basculer(lg),
                           textes.t("MacDemNePlusLancer" if e.actif else "MacDemRelancer"))
            return
        libelle = textes.t("DemProtege" if e.protection else "MenuReglages")
        largeur = self.largeur_texte(libelle, PETIT) + 16
        x = droite - largeur
        if self.survol == ident and not e.protection:
            self.remplir(x, y - 1, largeur, 22, 11, p["nuit600"])
            self.texte(libelle, x + 8, y + 3, PETIT, p["vert_texte"])
        else:
            self.pastille(libelle, x, y - 1, p["vert_texte"])
        if not e.protection:
            # Éléments d'ouverture et agents de la machine : seul macOS sait les couper, on y mène.
            self.cliquable(ident, x, y - 1, largeur, 22, lambda: _ouvrir(REGLAGES_OUVERTURE),
                           textes.t("MacDemOuvrirReglages"))

    @staticmethod
    def _sous_ligne(lg: _Ligne) -> str:
        e = lg.entree
        if lg.coupee is not None and not e.actif:
            quand = textes.date_courte(lg.coupee.date)
            if lg.coupee.octets > 0:
                return textes.t("DemDesactiveRendus", quand, taille(lg.coupee.octets))
            return textes.t("DemDesactiveLe", quand)
        if e.protection:
            return e.nom_protection
        return e.source.nom

    def _basculer(self, lg: _Ligne) -> None:
        actif = not lg.entree.actif
        if not entrees_demarrage.basculer(lg.entree, actif):
            return
        if actif:
            self._suivi.noter_reactivation(lg.entree.cle)
        else:
            self._suivi.noter_desactivation(lg.entree.cle, lg.entree.libelle, max(0, lg.octets))

    # --- Carte 3 : applis dormantes ---------------------------------------------------------------

    def _dormantes_carte(self, cx: float, cy: float, cw: float) -> float:
        p = self.p
        dormantes = self._dormantes.resultat
        n = len(dormantes)
        titre = textes.t("DemDormantesTitre")
        pied = textes.t("MacDemPiedDormantes")
        h_pied = self.hauteur_paragraphe(pied, cw - 32, DETAIL)
        suivi = self._suivi.donnees
        maintenant = horloge.maintenant()
        if n == 0:
            # Avant 90 jours d'observation, RamWatch ne peut pas juger : il le dit, avec la date.
            depuis = suivi.temoin_depuis
            if applis_dormantes.observation_suffisante(maintenant, depuis):
                vide = textes.t("DemAucuneDormante", applis_dormantes.JOURS)
            else:
                fin = depuis + timedelta(days=applis_dormantes.JOURS)
                vide = textes.t("MacDemObservation", textes.date_courte(depuis), textes.date_longue(fin))
            h_vide = self.hauteur_paragraphe(vide, cw - 32, COURANT)
            corps = h_vide + 8
        else:
            vide, corps = "", 24 + n * 40
        ch = 46 + corps + 12 + h_pied + 14
        self.carte(cx, cy, cw, ch, titre)
        self._sous_titre_carte(titre, textes.t("DemDormantesSous", applis_dormantes.JOURS), cx, cy)
        ry = cy + 46
        if n == 0:
            self.paragraphe(vide, cx + 16, ry, cw - 32, COURANT, p["texte_second"])
            ry += corps
        else:
            x_nom, x_quand, x_taille = cx + 24, cx + cw * 0.40, cx + cw * 0.70
            self.texte(textes.t("DemColAppli"), x_nom, ry, DETAIL, p["texte_second"])
            self.texte(textes.t("DemColDerniere"), x_quand, ry, DETAIL, p["texte_second"])
            self.texte_a_droite(textes.t("DemColDisque"), x_taille, ry, DETAIL, p["texte_second"])
            ry += 24
            bouton = textes.t("MacDemMontrerFinder")
            l_bouton = self.largeur_texte(bouton, 12.5) + 28
            for a in dormantes:
                self.ligne(cx + 16, ry, cx + cw - 16, ry, p["nuit700"])
                self._icone(a.dossier, x_nom - 8, ry + 9)
                self.texte_coupe(a.nom, x_nom + 24, ry + 11, x_quand - x_nom - 36, COURANT, p["texte"], gras=True)
                self.texte(applis_dormantes.depuis_quand(a, maintenant), x_quand, ry + 12, DETAIL, p["texte_second"])
                self.texte_a_droite(taille(a.octets) if a.octets > 0 else "–", x_taille, ry + 11, COURANT, p["texte"],
                                    chiffres=True)
                dossier = a.dossier
                self.bouton("dor:" + dossier, bouton, cx + cw - 16 - l_bouton, ry + 4,
                            clic=lambda chemin=dossier: _ouvrir("-R", chemin))
                ry += 40
        self.paragraphe(pied, cx + 16, ry + 12, cw - 32, DETAIL, p["texte_second"])
        return cy + ch

    # --- Outils ---------------------------------------------------------------------------------

    def _icone(self, chemin: str, x: float, y: float) -> None:
        """Icône du paquet ou du programme, gardée pour la vie de la page (la relire coûterait un accès disque)."""
        image = self._icones.get(chemin) if chemin else None
        if chemin and chemin not in self._icones:
            paquet = suivi_demarrage.paquet_app(chemin) or chemin
            image = NSWorkspace.sharedWorkspace().iconForFile_(paquet)
            self._icones[chemin] = image
        if image is None:
            self.remplir(x, y, 22, 22, 5, self.p["nuit700"])
            return
        image.drawInRect_fromRect_operation_fraction_respectFlipped_hints_(
            NSMakeRect(x, y, 22, 22), NSZeroRect, 2, 1.0, True, None)
