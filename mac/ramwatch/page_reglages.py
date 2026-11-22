"""
Page Réglages de la grande fenêtre, pendant de PageReglages.cs : Général, Seuils d'alerte, Listes.

Chaque changement est enregistré aussitôt (Reglages.enregistrer) : il n'y a pas de bouton
« Enregistrer » à oublier. Tout est relu au dessin, les réglages étant en mémoire.

Différences avec Windows, voulues :
- pas de seuils « mémoire engagée » (Commit*) : macOS n'a pas cette notion. Ils restent dans
  reglages.json, intacts, pour qu'un fichier partagé avec Windows reste valable ;
- l'ouverture à la connexion passe par un LaunchAgent et n'est proposée que dans l'appli construite ;
- la liste « avant de jouer » ne filtre pas les lanceurs : le Mac n'a pas cette protection.

Tout le dessin passe par les aides de pages.Page ; aucune vue AppKit propre.
"""

from collections.abc import Callable

from . import VERSION, charte, demarrage, journal
from .groupes import NOM_RAMWATCH
from .menus import Menu
from .pages import BOUTON, COURANT, DETAIL, ECART, MARGE, Donnees, Page
from .panneau import theme_clair
from .seuils import ValeursSeuils

NB_APPLIS_PROPOSEES = 20
LARGEUR_PAS = 104       # largeur d'un champ « − valeur + »
ECART_COLONNES = 12
HAUT_ZONE = 64          # sous le titre
HAUTEUR_LIGNE_REGLAGE = 56
HAUTEUR_PUCE = 30
PAS_LIGNE_PUCES = 36

# Les trois seuils que le Mac utilise (RamOrange, RamRouge, InactiviteMin) : « Rétablir » ne touche qu'à eux.
CHAMPS_MAC = ("RamOrange", "RamRouge", "InactiviteMin")

EXPLICATION_SEUILS = ("Les deux premiers seuils sont la part de mémoire libre sous laquelle RamWatch passe à l'orange puis "
                      "au rouge. Sur Mac, la pression mémoire de macOS décide aussi du niveau : le plus sévère des deux "
                      "l'emporte.")


class PageReglages(Page):
    titre = "Réglages"

    def __init__(self, donnees: Donnees) -> None:
        super().__init__(donnees)
        self._erreur_demarrage = ""   # dernier échec d'écriture du LaunchAgent, montré sous l'interrupteur

    @property
    def _r(self):
        return self.d.reglages

    # Tout est relu au dessin : rien à rafraîchir.
    def actualiser(self) -> bool:
        return False

    def dessiner_page(self, x: float, y: float, largeur: float, hauteur: float) -> None:
        gauche, largeur_utile = x + MARGE, largeur - 2 * MARGE
        apres_titre = self.titre_page(self.titre, gauche, y + 20)
        self.texte("Chaque changement s'enregistre aussitôt.", apres_titre, y + 27, BOUTON, self.p["texte_second"])

        haut = y + HAUT_ZONE
        pos = self.debut_defilement(gauche, haut, largeur_utile, max(0.0, y + hauteur - MARGE - haut))
        largeur_carte = largeur_utile - 12  # place de l'ascenseur
        pos = self._dessiner_general(gauche, pos, largeur_carte) + ECART
        pos = self._dessiner_seuils(gauche, pos, largeur_carte) + ECART
        pos = self._dessiner_listes(gauche, pos, largeur_carte)
        self.texte(f"RamWatch {VERSION}", gauche, pos + 14, DETAIL, self.p["texte_second"])
        self.fin_defilement(pos + 36)

    # --- Général -------------------------------------------------------------------------

    def _dessiner_general(self, x: float, y: float, largeur: float) -> float:
        hauteur = 48 + 4 * HAUTEUR_LIGNE_REGLAGE
        self.carte(x, y, largeur, hauteur, "Général")
        pos = y + 48
        installee = demarrage.executable_appli() is not None
        if self._erreur_demarrage:
            explication = self._erreur_demarrage
        elif installee:
            explication = "RamWatch s'ouvre dans la barre des menus à chaque connexion."
        else:
            explication = "Disponible dans l'appli RamWatch installée, pas en lançant le code source."
        pos = self._ligne_interrupteur("demarrage", x, pos, largeur, "Ouvrir à la connexion", explication,
                                       demarrage.est_actif(), self._basculer_demarrage if installee else None,
                                       erreur=bool(self._erreur_demarrage))
        pos = self._ligne_interrupteur("auto", x, pos, largeur, "Mode automatique",
                                       "Ferme les applis inactives quand la mémoire sature.",
                                       self._r.mode_auto, self.d.basculer_mode_auto)
        pos = self._ligne_interrupteur("efficacite", x, pos, largeur, "Mode efficacité",
                                       "Pendant un jeu ou une tâche lourde, ralentit les applis endormies en arrière-plan.",
                                       self._r.mode_efficacite, self._basculer_efficacite)
        self._ligne_theme(x, pos, largeur)
        return y + hauteur

    def _ligne_interrupteur(self, ident: str, x: float, y: float, largeur: float, libelle: str, explication: str,
                            actif: bool, clic: Callable[[], None] | None, erreur: bool = False) -> float:
        """Une ligne entière cliquable : libellé, explication, interrupteur à droite. Sans clic, elle est grisée."""
        p = self.p
        ligne_x, ligne_l = x + 8, largeur - 16
        grise = clic is None
        if clic is not None and self.survol == ident:
            self.remplir(ligne_x, y, ligne_l, 50, 8, p["nuit700"])
        rail_x = x + largeur - 16 - 40
        place = rail_x - 16 - (x + 16)  # largeur disponible pour les textes, avant l'interrupteur
        self.texte_coupe(libelle, x + 16, y + 6, place, COURANT, p["texte_discret"] if grise else p["texte"])
        code_explication = p["rouge_texte"] if erreur else (p["texte_discret"] if grise else p["texte_second"])
        self.texte_coupe(explication, x + 16, y + 27, place, DETAIL, code_explication)
        piste = p["nuit700"] if grise else (charte.VERT_VEILLEUR if actif else p["nuit600"])
        self.remplir(rail_x, y + 14, 40, 22, 11, piste)
        centre = rail_x + (29 if actif else 11)
        self.remplir(centre - 8, y + 17, 16, 16, 8, 0xFFFFFF, 0.5 if grise else 1.0)
        if clic is not None:
            self.cliquable(ident, ligne_x, y, ligne_l, 50, clic)
        return y + HAUTEUR_LIGNE_REGLAGE

    def _ligne_theme(self, x: float, y: float, largeur: float) -> None:
        """Thème : trois choix côte à côte à droite, celui en cours en vert comme un interrupteur actif."""
        p = self.p
        self.texte("Thème", x + 16, y + 6, COURANT, p["texte"])
        self.texte("Automatique suit le mode clair ou sombre de macOS.", x + 16, y + 27, DETAIL, p["texte_second"])
        choix = (charte.THEME_AUTO, charte.THEME_CLAIR, charte.THEME_SOMBRE)
        largeurs = [self.largeur_texte(c, BOUTON) + 24 for c in choix]
        pos = x + largeur - 16 - sum(largeurs) - 4 * (len(choix) - 1)
        for valeur, larg in zip(choix, largeurs, strict=True):
            ident = "theme:" + valeur
            actif = self._r.theme == valeur
            fond = charte.VERT_VEILLEUR if actif else (p["nuit600"] if self.survol == ident else p["nuit700"])
            self.remplir(pos, y + 10, larg, HAUTEUR_PUCE, 15, fond)
            self.texte_coupe(valeur, pos, y + 17, larg, BOUTON, charte.ENCRE_APLAT if actif else p["texte"], centre=True)
            if not actif:
                self.cliquable(ident, pos, y + 10, larg, HAUTEUR_PUCE, lambda v=valeur: self._choisir_theme(v))
            pos += larg + 4

    def _choisir_theme(self, theme: str) -> None:
        self._r.definir_theme(theme)
        # Palette de la page tout de suite ; la barre de titre suit à la prochaine ouverture de la fenêtre.
        self.d.clair = theme_clair(self._r)

    def _basculer_efficacite(self) -> None:
        self._r.definir_mode_efficacite(not self._r.mode_efficacite)

    def _basculer_demarrage(self) -> None:
        """Active ou retire le LaunchAgent ; un échec d'écriture est dit sous l'interrupteur, jamais avalé."""
        try:
            if demarrage.est_actif():
                demarrage.desactiver()
                journal.ecrire("Démarrage", "RamWatch", "ouverture à la connexion désactivée")
            else:
                demarrage.activer(demarrage.executable_appli())
                journal.ecrire("Démarrage", "RamWatch", "ouverture à la connexion activée")
            self._erreur_demarrage = ""
        except OSError:
            self._erreur_demarrage = "macOS n'a pas permis de modifier l'ouverture à la connexion."

    # --- Seuils --------------------------------------------------------------------------

    def _dessiner_seuils(self, x: float, y: float, largeur: float) -> float:
        l_explication = largeur - 32
        h_explication = self.hauteur_paragraphe(EXPLICATION_SEUILS, l_explication, DETAIL)
        haut_bouton = 76 + 2 * 44 + 4 + h_explication + 10
        hauteur = haut_bouton + 32 + 16
        self.carte(x, y, largeur, hauteur, "Seuils d'alerte")
        # Deux colonnes (orange, rouge) : la ligne d'inactivité n'utilise que la première.
        x_col = x + largeur - 16 - 2 * LARGEUR_PAS - ECART_COLONNES - 36
        pas_col = LARGEUR_PAS + ECART_COLONNES
        for i, (nom, aplat) in enumerate((("orange", charte.AMBRE), ("rouge", charte.ROUGE_APLAT))):
            debut = x_col + i * pas_col
            xt = debut + (LARGEUR_PAS - self.largeur_texte(nom, DETAIL) - 12) / 2  # pastille + mot, centrés sur la colonne
            self.remplir(xt, y + 52, 8, 8, 4, aplat)
            self.texte(nom, xt + 12, y + 48, DETAIL, self.p["texte_second"])

        pos = y + 76
        pos = self._ligne_seuils(x, x_col, pos, "Mémoire libre", "%", ("RamOrange", "RamRouge"))
        pos = self._ligne_seuils(x, x_col, pos, "Inactivité avant d'agir", "min", ("InactiviteMin",))
        self.paragraphe(EXPLICATION_SEUILS, x + 16, pos + 4, l_explication, DETAIL, self.p["texte_second"])
        self.bouton("retablir", "Rétablir les valeurs conseillées", x + 16, y + haut_bouton, clic=self._retablir_seuils)
        return y + hauteur

    def _ligne_seuils(self, x: float, x_col: float, y: float, libelle: str, unite: str, champs: tuple[str, ...]) -> float:
        self.texte(libelle, x + 16, y + 7, COURANT, self.p["texte"])
        pas_col = LARGEUR_PAS + ECART_COLONNES
        for i, champ in enumerate(champs):
            self._pas_a_pas(champ, x_col + i * pas_col, y)
        self.texte(unite, x_col + len(champs) * pas_col - 4, y + 7, COURANT, self.p["texte_second"])
        return y + 44

    def _pas_a_pas(self, champ: str, x: float, y: float) -> None:
        """Champ « − valeur + » : un clic change la valeur d'un cran, enregistrée aussitôt."""
        p = self.p
        self.contour(x, y, LARGEUR_PAS, 34, 8, p["nuit700"])
        for signe, debut, delta in (("−", x, -1), ("+", x + LARGEUR_PAS - 32, 1)):
            ident = champ + signe
            if self.survol == ident:
                self.remplir(debut + 3, y + 3, 26, 28, 6, p["nuit600"])
            self.texte_coupe(signe, debut, y + 9, 32, COURANT, p["texte"], centre=True)
            self.cliquable(ident, debut, y, 32, 34, lambda c=champ, d=delta: self._changer_seuil(c, d))
        self.texte_coupe(str(getattr(self._r.seuils, champ)), x + 32, y + 9, LARGEUR_PAS - 64, COURANT, p["texte"],
                         chiffres=True, centre=True)

    def _changer_seuil(self, champ: str, delta: int) -> None:
        seuils = self._r.seuils
        setattr(seuils, champ, getattr(seuils, champ) + delta)
        seuils.corriger()  # garde l'ordre orange puis rouge : peut décaler le seuil voisin
        self._r.enregistrer()

    def _retablir_seuils(self) -> None:
        # Modifié en place : l'arbitre et le panneau gardent une référence vers cet objet.
        conseilles = ValeursSeuils()
        for champ in CHAMPS_MAC:
            setattr(self._r.seuils, champ, getattr(conseilles, champ))
        self._r.seuils.corriger()
        self._r.enregistrer()

    # --- Listes --------------------------------------------------------------------------

    def _dessiner_listes(self, x: float, y: float, largeur: float) -> float:
        # La hauteur de la carte ne se connaît qu'une fois les puces placées : un premier passage
        # sans dessin la mesure, avec le même code que le second.
        hauteur = self._listes(x, y, largeur, False) - y
        self.carte(x, y, largeur, hauteur, "Listes")
        self._listes(x, y, largeur, True)
        return y + hauteur

    def _listes(self, x: float, y: float, largeur: float, dessiner: bool) -> float:
        r = self._r
        pos = y + 48
        pos = self._bloc_liste(x, pos, largeur, "Jamais fermer", "Protégées, même quand la mémoire sature.", r.jamais,
                               r.retirer_des_listes, r.ajouter_jamais, dessiner)
        pos = self._bloc_liste(x, pos, largeur, "Fermer sans demander", "Avec un préavis que vous pouvez annuler.",
                               r.sacrifiables, r.retirer_des_listes, r.ajouter_sacrifiable, dessiner)
        pos = self._bloc_liste(x, pos, largeur, "Applis à mettre de côté",
                               "Fermées d'un clic, ou pour jouer, puis rouvertes.",
                               r.avant_de_jouer, r.basculer_avant_de_jouer, r.basculer_avant_de_jouer, dessiner)
        return pos + 4

    def _bloc_liste(self, x: float, y: float, largeur: float, titre: str, explication: str, liste: list[str],
                    retirer: Callable[[str], None], ajouter: Callable[[str], None], dessiner: bool) -> float:
        if dessiner:
            self.texte(titre, x + 16, y, COURANT, self.p["texte"])
            self.texte(explication, x + 16, y + 21, DETAIL, self.p["texte_second"])
        debut, droite = x + 16, x + largeur - 16
        pos_x, pos_y = debut, y + 46
        libelles = {g.nom: g.libelle for g in self.d.groupes}
        for nom in sorted(liste, key=str.casefold):
            texte = libelles.get(nom, nom) + "  ✕"
            pos_x, pos_y = self._puce(f"puce:{titre}:{nom}", texte, False, debut, pos_x, pos_y, droite, dessiner,
                                      lambda _x, _y, n=nom: retirer(n))
        pos_x, pos_y = self._puce(f"ajouter:{titre}", "+ Ajouter", True, debut, pos_x, pos_y, droite, dessiner,
                                  lambda ax, ay: self._proposer_ajout(liste, ajouter, ax, ay))
        return pos_y + HAUTEUR_PUCE + 18

    def _puce(self, ident: str, texte: str, ajout: bool, debut: float, x: float, y: float, droite: float, dessiner: bool,
              clic: Callable[[float, float], None]) -> tuple[float, float]:
        """Puce arrondie : une appli de la liste (clic : la retirer) ou « + Ajouter » en vert. Renvoie la place suivante.

        Le clic reçoit le point juste sous la puce, où « + Ajouter » ouvre son menu."""
        larg = self.largeur_texte(texte, BOUTON) + 24
        # Passage à la ligne quand la puce ne tient plus, sauf en début de ligne (puce très longue).
        if x + larg > droite and x > debut:
            x, y = debut, y + PAS_LIGNE_PUCES
        if dessiner:
            p = self.p
            survole = self.survol == ident
            if ajout:
                self.contour(x, y, larg, HAUTEUR_PUCE, 15, charte.VERT_CLAIR_APLAT if survole else charte.VERT_VEILLEUR)
                code = p["vert_texte"]
            else:
                self.remplir(x, y, larg, HAUTEUR_PUCE, 15, p["nuit600"] if survole else p["nuit700"])
                code = p["texte"]
            self.texte_coupe(texte, x, y + 7, larg, BOUTON, code, centre=True)
            self.cliquable(ident, x, y, larg, HAUTEUR_PUCE, lambda: clic(x, y + HAUTEUR_PUCE + 2))
        return x + larg + 8, y

    def _proposer_ajout(self, liste: list[str], ajouter: Callable[[str], None], x: float, y: float) -> None:
        """Menu des applis ouvertes qui ne sont pas déjà dans la liste, ouvert sous la puce « + Ajouter »."""
        deja = {n.casefold() for n in liste}
        candidats = [g for g in self.d.groupes
                     if not g.est_systeme and g.nom != NOM_RAMWATCH and g.nom.casefold() not in deja]
        candidats = sorted(candidats[:NB_APPLIS_PROPOSEES], key=lambda g: g.libelle.casefold())
        menu = Menu()
        for g in candidats:
            menu.element(g.libelle, lambda n=g.nom: ajouter(n))
        if not candidats:
            menu.element("Aucune autre appli ouverte")  # sans fonction : ligne grisée
        self.d.menu_contextuel(menu, x, y)
