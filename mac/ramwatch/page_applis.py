"""
Page « Applis » de la grande fenêtre (0.4), portée de PageApplis.cs : toutes les applis ouvertes,
triables par mémoire, processeur ou inactivité, avec ce que RamWatch sait d'elles (emballée,
en arrière-plan, listes « jamais » et « sacrifiable »), et les actions sur l'appli choisie.

Les actions suivent les règles du panneau : la fermeture est polie (l'appli peut proposer
d'enregistrer), le forçage n'est proposé qu'après un refus, et toujours sur un clic explicite.
Le déroulé de la fermeture (compte à rebours, verdict) est tenu par SuiviFermetures, partagé
avec le panneau : la page ne fait que le lire.

Écart voulu avec Windows : pas de « Dégonfler », macOS ne permet pas de vider la mémoire
d'un processus étranger.

Tout passe par les aides de Page (pages.py) ; aucun NSView ici, donc la logique se construit
et se teste sans écran.
"""

import os
from datetime import timedelta

from . import format as fmt
from . import horloge, journal, textes
from .detecteurs import DetecteurEmballes
from .fermetures import FERMETURE, FERME, RESISTE
from .groupes import NOM_RAMWATCH, Groupe
from .pages import BOUTON, COURANT, DETAIL, ECART, MARGE, PETIT, TITRE_CARTE, Donnees, Page

HAUTEUR_RANGEE = 30
HAUTEUR_ACTIONS = 116
TAILLE_MIN_OCTETS = 50 * 1024 * 1024   # en dessous, une appli n'a pas de nom lisible pour l'utilisateur
COEURS_MIN = 0.05                       # ...sauf si elle calcule un peu : on la montre quand même
DUREE_MESSAGE = timedelta(seconds=8)
DUREE_EMBALLEE_MENTION = timedelta(minutes=1)  # seuil d'affichage de « emballée » dans la colonne d'état
LARGEUR_ETAT = 190
LARGEUR_COLONNE = 90
SEPARATEUR = " · "   # entre les deux mentions de la dernière colonne

# Colonnes triables.
TRI_APPLI, TRI_MEMOIRE, TRI_PROCESSEUR, TRI_INACTIVITE = "appli", "memoire", "processeur", "inactivite"


class PageApplis(Page):
    titre = "Applis"

    def __init__(self, donnees: Donnees) -> None:
        super().__init__(donnees)
        self._liste: list[Groupe] = []
        self._tri = TRI_MEMOIRE
        self._croissant = False
        self._choisie: str | None = None       # nom de l'appli choisie, gardé d'un relevé à l'autre
        self._message: str | None = None
        self._message_alerte = False
        self._message_jusqua = None
        self._nb_coeurs = os.cpu_count() or 1

    # --- Données ------------------------------------------------------------------------

    @property
    def occupee(self) -> bool:
        # Une fermeture suivie par le panneau ou par cette page garde le minuteur de la fenêtre.
        suivi = self.d.suivi
        return suivi is not None and suivi.a_du_travail

    def actualiser(self) -> bool:
        self._relever()
        if self._message is not None and self._message_jusqua is not None and horloge.maintenant() > self._message_jusqua:
            self._message = None
        return False

    @staticmethod
    def _montrable(g: Groupe) -> bool:
        # Ni le système, ni RamWatch : fermer l'un casserait la session, l'autre se fermerait lui-même.
        if g.est_systeme or g.nom == NOM_RAMWATCH:
            return False
        return g.octets >= TAILLE_MIN_OCTETS or g.coeurs >= COEURS_MIN

    def _relever(self) -> None:
        self._liste = [g for g in (self.d.groupes or []) if self._montrable(g)]
        self._trier()

    def _trier(self) -> None:
        cles = {
            TRI_APPLI: lambda g: g.libelle.casefold(),
            TRI_PROCESSEUR: lambda g: g.coeurs,
            TRI_INACTIVITE: lambda g: g.inactivite,
            TRI_MEMOIRE: lambda g: g.octets,
        }
        # Les nombres vont du plus grand au plus petit, les noms de A à Z.
        self._liste.sort(key=cles[self._tri], reverse=self._tri != TRI_APPLI)
        if self._croissant:
            self._liste.reverse()

    def _changer_tri(self, tri: str) -> None:
        # Second clic sur la même colonne : ordre inverse.
        if self._tri == tri:
            self._croissant = not self._croissant
        else:
            self._tri, self._croissant = tri, False
        self.revenir_en_haut()
        self._trier()

    def _choisir(self, nom: str) -> None:
        self._choisie = nom
        self._message = None

    def _groupe_choisi(self) -> Groupe | None:
        if self._choisie is None:
            return None
        return next((g for g in self._liste if g.nom.casefold() == self._choisie.casefold()), None)

    def _annoncer(self, texte: str, alerte: bool = False) -> None:
        self._message, self._message_alerte = texte, alerte
        self._message_jusqua = horloge.maintenant() + DUREE_MESSAGE

    def _etat_suivi(self, g: Groupe):
        suivi = self.d.suivi
        return suivi.etat(g) if suivi is not None else None

    # --- Ce que RamWatch sait de l'appli -----------------------------------------------------

    def _mentions(self, g: Groupe) -> tuple[str, bool]:
        """Au plus deux mentions, la plus importante d'abord ; ambre seulement pour un emballement."""
        mentions: list[str] = []
        alerte = False
        arbitre = self.d.arbitre
        if arbitre is not None:
            emballe = arbitre.duree_emballe(g.nom)
            if emballe >= DUREE_EMBALLEE_MENTION:
                mentions.append(textes.t("ApplEmballee", fmt.duree(emballe)))
                alerte = True
            if arbitre.en_efficacite(g.nom):
                mentions.append(textes.t("MacApplisArrierePlan"))
        if self.d.reglages.est_jamais(g.nom):
            mentions.append(textes.t("ApplJamaisFermee"))
        elif self.d.reglages.est_sacrifiable(g.nom):
            mentions.append(textes.t("ApplSacrifiable"))
        return SEPARATEUR.join(mentions[:2]), alerte

    def _pourcent(self, g: Groupe) -> str:
        pourcent = 100 * g.coeurs / self._nb_coeurs
        return textes.t("FmtPourcent", 0 if pourcent < 0.5 else round(pourcent))

    # --- Dessin -------------------------------------------------------------------------------

    def dessiner_page(self, x: float, y: float, largeur: float, hauteur: float) -> None:
        self._relever()
        p = self.p
        gauche, large = x + MARGE, largeur - 2 * MARGE
        apres_titre = self.titre_page(textes.t("MacApplisTitre"), gauche, y + 20)
        total = sum(g.octets for g in self._liste)
        cle = "MacApplisOuvertesUn" if len(self._liste) == 1 else "ApplOuvertes"
        resume = textes.t(cle, len(self._liste), fmt.go(total))
        self.texte(resume, apres_titre, y + 26, COURANT, p["texte_second"])

        haut_actions = y + hauteur - MARGE - HAUTEUR_ACTIONS
        haut_liste = y + 64
        self._dessiner_liste(gauche, haut_liste, large, haut_actions - ECART - haut_liste)
        self._dessiner_actions(gauche, haut_actions, large, HAUTEUR_ACTIONS)

    def _colonnes(self, cx: float, cw: float) -> tuple[float, float, float, float]:
        """Bords droits des colonnes, de droite à gauche : état (bord gauche), inactivité, processeur, mémoire."""
        x_etat = cx + cw - 16 - LARGEUR_ETAT
        x_inactivite = x_etat - 24
        x_processeur = x_inactivite - LARGEUR_COLONNE
        x_memoire = x_processeur - LARGEUR_COLONNE
        return x_memoire, x_processeur, x_inactivite, x_etat

    def _dessiner_liste(self, cx: float, cy: float, cw: float, ch: float) -> None:
        p = self.p
        self.carte(cx, cy, cw, ch)
        x_memoire, x_processeur, x_inactivite, x_etat = self._colonnes(cx, cw)

        y_entete = cy + 12
        self._en_tete(textes.t("ApplColAppli"), TRI_APPLI, cx + 16, y_entete, False)
        self._en_tete(textes.t("ApplColMemoire"), TRI_MEMOIRE, x_memoire, y_entete, True)
        self._en_tete(textes.t("ApplColProcesseur"), TRI_PROCESSEUR, x_processeur, y_entete, True)
        self._en_tete(textes.t("ApplColInactivite"), TRI_INACTIVITE, x_inactivite, y_entete, True)
        self.texte(textes.t("MacApplisEnSait"), x_etat, y_entete + 5, DETAIL, p["texte_second"])
        self.ligne(cx + 16, y_entete + 30, cx + cw - 16, y_entete + 30, p["nuit700"])

        # Les rangées défilent dans leur zone ; la molette et l'ascenseur sont ceux du socle.
        y_liste = y_entete + 36
        haut = max(0.0, cy + ch - 8 - y_liste)
        origine = self.debut_defilement(cx + 8, y_liste, cw - 16, haut)
        for i, g in enumerate(self._liste):
            y = origine + i * HAUTEUR_RANGEE
            if y + HAUTEUR_RANGEE < y_liste or y > y_liste + haut:
                continue  # hors de la zone visible : ni dessin ni zone cliquable
            self._dessiner_rangee(g, cx + 8, y, cw - 16 - 12, x_memoire, x_processeur, x_inactivite, x_etat)
        self.fin_defilement(origine + len(self._liste) * HAUTEUR_RANGEE)

        if not self._liste:
            self.hibou_vide(cx + cw / 2, y_liste + 8, textes.t("MacApplisAucune"))

    def _en_tete(self, libelle: str, tri: str, x: float, y: float, a_droite: bool) -> None:
        p = self.p
        actif = self._tri == tri
        # ▾ du plus grand au plus petit ; pour les noms, de A à Z.
        chaine = libelle + ((" ▴" if self._croissant else " ▾") if actif else "")
        largeur = self.largeur_texte(chaine, DETAIL)
        gauche = x - largeur if a_droite else x
        ident = "tri:" + tri
        if self.survol == ident:
            self.remplir(gauche - 6, y, largeur + 12, 26, 6, p["nuit700"])
        self.texte(chaine, gauche, y + 5, DETAIL, p["texte"] if actif else p["texte_second"])
        self.cliquable(ident, gauche - 6, y, largeur + 12, 26, lambda: self._changer_tri(tri))

    def _dessiner_rangee(self, g: Groupe, x: float, y: float, largeur: float,
                         x_memoire: float, x_processeur: float, x_inactivite: float, x_etat: float) -> None:
        p = self.p
        ident = "appli:" + g.nom
        choisie = self._choisie is not None and g.nom.casefold() == self._choisie.casefold()
        hauteur = HAUTEUR_RANGEE - 2
        if choisie:
            self.remplir(x, y, largeur, hauteur, 6, p["nuit600"])
        elif self.survol == ident:
            self.remplir(x, y, largeur, hauteur, 6, p["nuit700"])

        y_texte = y + 6
        self.texte_coupe(g.libelle, x + 8, y_texte, max(0.0, x_memoire - LARGEUR_COLONNE - x - 16), COURANT, p["texte"])
        self.texte_a_droite(fmt.go(g.octets), x_memoire, y_texte, COURANT, p["texte"], chiffres=True)
        chaud = g.coeurs >= DetecteurEmballes.SEUIL_COEURS
        self.texte_a_droite(self._pourcent(g), x_processeur, y_texte, COURANT,
                            p["ambre_texte"] if chaud else p["texte_second"], chiffres=True)
        inactif = textes.t("FmtActif") if g.inactivite.total_seconds() < 60 else fmt.duree(g.inactivite)
        self.texte_a_droite(inactif, x_inactivite, y_texte, COURANT, p["texte_second"], chiffres=True)
        etat, alerte = self._mentions(g)
        encre = p["ambre_texte"] if alerte else p["texte_second"]
        l_etat = max(0.0, x + largeur - x_etat)
        mentions = etat.split(SEPARATEUR)
        if len(mentions) > 1 and self.largeur_texte(etat, COURANT) > l_etat:
            # Une par ligne : en espagnol ou en allemand, les deux ne tiennent pas côte à côte.
            for rang, mention in enumerate(mentions):
                self.texte_coupe(mention, x_etat, y + 1 + 13 * rang, l_etat, PETIT, encre)
        else:
            self.texte_coupe(etat, x_etat, y_texte, l_etat, COURANT, encre)

        nom = g.nom
        self.cliquable(ident, x, y, largeur, hauteur, lambda: self._choisir(nom))

    def _dessiner_actions(self, cx: float, cy: float, cw: float, ch: float) -> None:
        p = self.p
        self.carte(cx, cy, cw, ch)
        g = self._groupe_choisi()
        if g is None:
            phrase = textes.t("ApplChoisir" if self._choisie is None else "ApplPlusOuverte")
            if self._message is not None and self._message_alerte:
                code = p["rouge_texte"]
            else:
                code = p["texte_second"]
            self.texte_coupe(self._message or phrase, cx + 16, cy + 16, cw - 32, COURANT, code)
            return

        self.texte_coupe(g.libelle, cx + 16, cy + 14, cw * 0.45, TITRE_CARTE, p["texte"], gras=True)
        etat = self._etat_suivi(g)
        if self._message is not None:
            detail = self._message
            code = p["rouge_texte"] if self._message_alerte else p["vert_texte"]
        elif etat is not None:
            # Compte à rebours, verdict ou refus : le texte vient du suivi, partagé avec le panneau.
            detail = etat.texte
            code = p["ambre_texte"] if etat.mode == RESISTE else p["vert_texte"] if etat.mode == FERME else p["texte_second"]
        else:
            cle = "MacApplisDetailUn" if len(g.pids) == 1 else "ApplDetail"
            detail = textes.t(cle, fmt.go(g.octets), self._pourcent(g), fmt.inactivite(g.inactivite), len(g.pids))
            code = p["texte_second"]
        self.texte_coupe(detail, cx + 16, cy + 40, cw - 32, COURANT, code)
        self._dessiner_boutons(cx, cy, cw, ch, g)

    def _dessiner_boutons(self, cx: float, cy: float, cw: float, ch: float, g: Groupe) -> None:
        etat = self._etat_suivi(g)
        en_cours = etat is not None and etat.mode in (FERMETURE, FERME)
        forcer = etat is not None and etat.mode == RESISTE
        y = cy + ch - 16 - 32
        x = cx + 16

        # Fermer d'abord ; « Forcer » ne remplace le bouton qu'après un refus de l'appli.
        if forcer:
            x += self.bouton("fermer", textes.t("ApplForcer"), x, y, clic=lambda: self.d.forcer(g),
                             infobulle=textes.t("MacApplisTravailPerdu")) + 8
        else:
            x += self.bouton("fermer", textes.t("ApplFermer"), x, y, actif=not en_cours, clic=lambda: self.d.fermer(g),
                             infobulle=textes.t("MacApplisDemandeQuitter")) + 8
        sait_relancer = bool(g.bundle or g.chemin)
        self.bouton("redemarrer", textes.t("ApplRedemarrer"), x, y, actif=not en_cours and sait_relancer, clic=lambda: self._redemarrer(g))

        # Listes, à droite : l'état se lit sur le bouton (« ✓ »), un clic l'inverse.
        jamais = self.d.reglages.est_jamais(g.nom)
        sacrifiable = self.d.reglages.est_sacrifiable(g.nom)
        texte_sacrifiable = ("✓ " if sacrifiable else "") + textes.t("ApplSacrifiableBouton")
        texte_jamais = ("✓ " if jamais else "") + textes.t("ApplJamaisFermer")
        droite = cx + cw - 16
        l_sacrifiable = self.largeur_texte(texte_sacrifiable, BOUTON) + 28
        l_jamais = self.largeur_texte(texte_jamais, BOUTON) + 28
        self.bouton("sacrifiable", texte_sacrifiable, droite - l_sacrifiable, y,
                    clic=lambda: self._basculer_sacrifiable(g, sacrifiable))
        self.bouton("jamais", texte_jamais, droite - l_sacrifiable - 8 - l_jamais, y,
                    clic=lambda: self._basculer_jamais(g, jamais))

    # --- Actions ----------------------------------------------------------------------------------

    def _redemarrer(self, g: Groupe) -> None:
        self.d.redemarrer(g)
        self._annoncer(textes.t("MacApplisRedemarrage", g.libelle))

    def _basculer_jamais(self, g: Groupe, etait_jamais: bool) -> None:
        # Une appli n'est jamais dans les deux listes : ajouter_jamais retire déjà de « sacrifiable ».
        if etait_jamais:
            self.d.reglages.retirer_des_listes(g.nom)
            journal.ecrire("Réglage", g.libelle, textes.fr("JdRetireJamais"))
        else:
            self.d.reglages.ajouter_jamais(g.nom)
            journal.ecrire("Jamais", g.libelle, textes.fr("JdAjouteJamais"))

    def _basculer_sacrifiable(self, g: Groupe, etait_sacrifiable: bool) -> None:
        if etait_sacrifiable:
            self.d.reglages.retirer_des_listes(g.nom)
            journal.ecrire("Réglage", g.libelle, textes.fr("JdRetireSacrifiable"))
        else:
            self.d.reglages.ajouter_sacrifiable(g.nom)
            journal.ecrire("Autorisé", g.libelle, textes.fr("JdAjouteSacrifiable"))
