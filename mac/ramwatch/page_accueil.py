"""
Page Accueil de la grande fenêtre (maquette Windows validée le 2026-11-14), pendant de PageAccueil.cs :
en-tête (profil, mode automatique), le hibou et ses yeux-jauges, ce qui pèse, les gains du jour,
les dernières actions.

Sur Mac, l'œil gauche montre la mémoire libre annoncée par macOS, l'œil droit la pression
mémoire (la jauge du panneau). Pas de gain « temporaire » : il n'y a pas de dégonflage.
"""

import random
from collections.abc import Callable
from datetime import datetime, timedelta

from . import charte, hibou, historique, horloge, journal, textes, textes_journal
from .animation_hibou import AnimationHibou, animations_reduites
from . import format as fmt
from .groupes import plus_grosses
from .page_journal import heure_journal, lire_entree, redire
from .pages import COURANT, DETAIL, GRAND_CHIFFRE, MARGE, PETIT, Page

ECART = 12
HAUT_HERO, HAUTEUR_HERO = 64, 212
HAUTEUR_RANGEE = 156
NB_APPLIS, NB_ACTIONS = 4, 5
RELECTURE_GAINS = timedelta(seconds=30)  # l'historique grossit d'une ligne par minute
DUREE_CONTENT = timedelta(seconds=3)     # éclat d'or après un gain durable (charte § 6)
VITESSE = 0.2                            # part de l'écart rattrapée à chaque image (fondu d'environ 300 ms)


def _rapprocher(valeur: float, cible: float, tolerance: float) -> tuple[float, bool]:
    if abs(cible - valeur) <= tolerance:
        return cible, False
    return valeur + (cible - valeur) * VITESSE, True


class PageAccueil(Page):
    titre = "Accueil"

    def __init__(self, donnees, annonce_diagnostic: Callable[[], str | None] = lambda: None) -> None:
        super().__init__(donnees)
        # « Ce n'est pas la mémoire : … » (§ 5.12), ou None ; affichée quand la mémoire n'a pas de cause à donner.
        self._annonce_diagnostic = annonce_diagnostic
        # Valeurs affichées, qui rejoignent les valeurs réelles en douceur (jamais de clignotement).
        self._gauche = self._droite = self._paupieres = self._eclat = 0.0
        self._cibles = [0.0, 0.0, 0.0, 0.0]
        self._durable = -1
        self._relecture: datetime | None = None
        self._content_jusqua: datetime | None = None
        self._actions: list[str] = []
        self._animation_hibou = AnimationHibou(random.Random())
        self._reduire = False   # l'utilisateur a demandé à macOS de réduire les animations

    def actualiser(self) -> bool:
        e = self.d.etat
        self._reduire = animations_reduites()
        if e is not None:
            self._cibles[0], self._cibles[1] = e.libre_pourcent, e.pourcent_pression
            self._animation_hibou.suivre(e.niveau(self.d.reglages.seuils), self._reduire)
        self._cibles[2] = 0.0 if self.d.reglages.mode_auto else 1.0   # endormi, mode automatique coupé
        self._lire_gains()
        self._actions = journal.dernieres_lignes(NB_ACTIONS)
        maintenant = horloge.maintenant()
        self._cibles[3] = 1.0 if self._content_jusqua and maintenant < self._content_jusqua else 0.0
        return self.animer()

    def animer(self) -> bool:
        if self._reduire:
            # Animations réduites : chaque valeur prend aussitôt sa cible.
            self._gauche, self._droite, self._paupieres, self._eclat = self._cibles
            return False
        mouvement = self._animation_hibou.avancer(self._cibles[2] >= 1, self._reduire)
        self._gauche, b1 = _rapprocher(self._gauche, self._cibles[0], 0.3)
        self._droite, b2 = _rapprocher(self._droite, self._cibles[1], 0.3)
        self._paupieres, b3 = _rapprocher(self._paupieres, self._cibles[2], 0.01)
        self._eclat, b4 = _rapprocher(self._eclat, self._cibles[3], 0.01)
        return mouvement or b1 or b2 or b3 or b4

    def rejouer(self) -> None:
        """La fenêtre s'ouvre sur l'Accueil : les jauges repartent de zéro et se remplissent."""
        if not self._reduire:
            self._gauche = self._droite = 0.0

    def _lire_gains(self) -> None:
        """Gains durables du jour, relus toutes les 30 s ; un nouveau gain rend le hibou « content » 3 s."""
        maintenant = horloge.maintenant()
        if self._relecture and maintenant < self._relecture:
            return
        self._relecture = maintenant + RELECTURE_GAINS
        _, gains = historique.lire(maintenant.replace(hour=0, minute=0, second=0, microsecond=0))
        durable = sum(g.octets for g in gains if g.durable)
        if self._durable >= 0 and durable > self._durable:
            self._content_jusqua = maintenant + DUREE_CONTENT
        self._durable = durable

    # --- Dessin ------------------------------------------------------------------------

    def dessiner_page(self, x0: float, y0: float, largeur_zone: float, hauteur_zone: float) -> None:
        x, largeur = x0 + MARGE, largeur_zone - 2 * MARGE
        self._entete(x, y0 + 20, largeur)
        e = self.d.etat
        if e is None:
            self.texte(textes.t("MacAccPremierReleve"), x, y0 + HAUT_HERO, COURANT, self.p["texte_second"])
            return
        haut = y0 + HAUT_HERO
        self.carte(x, haut, largeur, HAUTEUR_HERO)
        seuils = self.d.reglages.seuils
        # Le chiffre de l'œil a sa propre clé : une espace fine insécable le fait tenir sans toucher l'anneau.
        # Clignement : les paupières se ferment entièrement, par-dessus le mi-clos du sommeil.
        paupieres = max(self._paupieres, self._animation_hibou.clignement * hibou.PAUPIERES_FERMEES)
        hibou.dessiner(x + 150 + self._animation_hibou.sursaut, haut + HAUTEUR_HERO / 2, 1.0, self._gauche, self._droite,
                       e.niveau_libre(seuils), e.niveau_pression(), paupieres, self._eclat,
                       textes.t("MacAccOeil", round(self._gauche)), textes.t("MacAccOeil", round(self._droite)))
        self._etat(e, x + 300, haut + 36, largeur - 316)

        y_rangee = haut + HAUTEUR_HERO + ECART
        largeur_applis = (largeur - ECART) * 0.58
        self._applis(x, y_rangee, largeur_applis)
        self._gains(x + largeur_applis + ECART, y_rangee, largeur - largeur_applis - ECART)
        y_actions = y_rangee + HAUTEUR_RANGEE + ECART
        self._dernieres_actions(x, y_actions, largeur, y0 + hauteur_zone - y_actions - MARGE)

    def _entete(self, x: float, y: float, largeur: float) -> None:
        apres = self.titre_page(textes.t("MenuAccueil"), x, y)
        profil = getattr(self.d.arbitre, "profil", None) or "Bureau"
        apres += self.pastille(textes.t("MacAccProfil", textes_journal.nom_profil(profil)), apres, y + 4,
                               self.p["vert_texte"]) + 8
        alerte = self.d.alerte_disque
        if alerte:  # disque sous le seuil (cahier § 5.15) : pastille ambre, un clic mène à la page Disque
            largeur = self.pastille(alerte, apres, y + 4, self.p["ambre_texte"])
            self.cliquable("alerte-disque", apres, y + 4, largeur, 22, lambda: self.d.montrer_page("Disque"),
                           textes.t("MacAccVoirDisque"))
        self.interrupteur("mode-auto", textes.t("VeilleAuto"), x + largeur, y - 2, self.d.reglages.mode_auto,
                          self.d.basculer_mode_auto)

    def _etat(self, e, x: float, y: float, largeur: float) -> None:
        seuils = self.d.reglages.seuils
        niveau = e.niveau(seuils)
        cle = ("MacAccHibouDort" if not self.d.reglages.mode_auto
               else "MacAccHibouAlarme" if niveau >= 2
               else "MacAccHibouAttentif" if niveau == 1
               else "MacAccHibouVeille")
        self.texte(textes.t(cle), x, y, 17, self.p["texte"], gras=True)
        self._ligne(charte.aplat_niveau(e.niveau_libre(seuils)),
                    textes.t("MacAccMemoireLibre", e.libre_pourcent, fmt.go(e.ram_installee_octets)), x, y + 36)
        self._ligne(charte.aplat_niveau(e.niveau_pression()),
                    textes.t("MacAccPression", e.nom_pression, e.pourcent_pression), x, y + 60)
        # Le terme de macOS ne parle pas à tout le monde : une phrase dit ce qu'il mesure et pourquoi il compte.
        self.texte_coupe(textes.t("MacAccPressionAide"),
                         x + 18, y + 80, largeur - 18, PETIT, self.p["texte_second"])
        self._ligne(self.p["nuit600"], textes.t("MacAccSwap", fmt.go(e.swap_utilise_octets)), x, y + 102)
        total = getattr(self.d.processeur, "total", None)
        if total is not None:
            self._ligne(self.p["nuit600"], textes.t("MacAccProcesseur", total), x, y + 124)
        # Mémoire en alerte : sa cause. Mémoire au vert mais Mac qui rame : ce qui sature à la place.
        phrase_cause = e.cause(seuils) if niveau else self._annonce_diagnostic()
        if phrase_cause:
            self.texte(phrase_cause, x, y + 148, COURANT, charte.texte_niveau(max(niveau, 1), self.d.clair))

    def _ligne(self, pastille: int, libelle: str, x: float, y: float) -> None:
        self.remplir(x, y + 4, 10, 10, 5, pastille)
        self.texte(libelle, x + 18, y, COURANT, self.p["texte_second"], chiffres=True)

    def _applis(self, x: float, y: float, largeur: float) -> None:
        self.carte(x, y, largeur, HAUTEUR_RANGEE, textes.t("MacAccCeQuiPese"))
        ligne_y = y + 44
        applis = plus_grosses(self.d.groupes, NB_APPLIS)
        for i, a in enumerate(applis):
            detail = fmt.go(a.octets) + " · " + (textes.t("FmtActif") if a.inactivite < timedelta(minutes=1) else fmt.duree(a.inactivite))
            self.texte_coupe(a.libelle, x + 16, ligne_y, largeur * 0.55, DETAIL + 0.5, self.p["texte"])
            self.texte_a_droite(detail, x + largeur - 16, ligne_y, DETAIL + 0.5, self.p["texte_second"], chiffres=True)
            ligne_y += 26
            if i < len(applis) - 1:
                self.ligne(x + 16, ligne_y - 4, x + largeur - 16, ligne_y - 4, self.p["nuit700"])

    def _gains(self, x: float, y: float, largeur: float) -> None:
        self.carte(x, y, largeur, HAUTEUR_RANGEE, textes.t("Jour0"))
        self.texte(fmt.go(max(0, self._durable)), x + 16, y + 44, GRAND_CHIFFRE, self.p["or_texte"], gras=True, chiffres=True)
        self.texte(textes.t("BilRendusDurablement"), x + 16, y + 86, DETAIL + 0.5, self.p["texte_second"])
        self.texte(textes.t("MacAccEnFermant"), x + 16, y + 108, PETIT, self.p["texte_second"])

    def _dernieres_actions(self, x: float, y: float, largeur: float, hauteur: float) -> None:
        self.carte(x, y, largeur, hauteur, textes.t("MacAccDernieresActions"))
        if not self._actions:
            self.texte(textes.t("JournalVide"), x + 16, y + 44, DETAIL + 0.5, self.p["texte_second"])
            return
        ligne_y = y + 44
        for brute in self._actions:
            if ligne_y + 20 > y + hauteur - 8:
                break  # seulement les lignes qui tiennent (petit écran)
            # « 2026-11-07 10:12:03  Fermé   Safari : … » : l'heure, puis le reste aux espaces resserrés.
            heure, reste = heure_journal(brute[11:16]), brute[21:]
            entree = lire_entree(brute)
            # Hors du français, la ligne est redite si l'action tient dans sa colonne : une action plus longue
            # (collée à l'appli) ne se découpe pas sans la couper en deux, elle reste telle qu'elle est écrite.
            colonne_separee = brute[21 + journal.LARGEUR_ACTION - 1:21 + journal.LARGEUR_ACTION] == " "
            if textes.langue() != textes.REFERENCE and entree is not None and colonne_separee:
                reste = " ".join(redire(entree.action, entree.texte))
            reste = " ".join(reste.split())
            self.texte(heure, x + 16, ligne_y, DETAIL + 0.5, self.p["texte_second"], chiffres=True)
            self.texte_coupe(reste, x + 64, ligne_y, largeur - 80, DETAIL + 0.5, self.p["texte"])
            ligne_y += 24

