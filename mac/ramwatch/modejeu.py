"""
Mode jeu (cahier § 5.5), pendant de ModeJeu.cs : quand un jeu démarre, ferme les applis de
la liste « avant de jouer » ; quand il se termine, relance celles qu'il a fermées.

La liste vaut consentement : le mode jeu marche même mode automatique coupé. Seul un jeu
reconnu (dossier ou catégorie, pas un simple plein écran) le déclenche. Fermer et rouvrir
passent par MiseDeCote (decote.py) : jamais un lanceur ni une appli protégée, jamais de
force, et la liste à rouvrir survit à RamWatch quitté pendant la partie (0.6).
"""

from collections.abc import Callable

from . import journal, textes
from .decote import A_LA_MAIN, AVANT_JEU, MiseDeCote
from .groupes import Groupe
from .protections import est_un_jeu


class ModeJeu:
    def __init__(self, de_cote: MiseDeCote, notifier: Callable[[str], None]) -> None:
        self._de_cote, self._notifier = de_cote, notifier
        self._jeu_precedent = False

    def suivre(self, groupes: list[Groupe]) -> None:
        """À appeler à chaque relevé."""
        jeu = next((g for g in groupes if est_un_jeu(g)), None)
        if jeu is not None and not self._jeu_precedent:
            journal.ecrire("Partie", jeu.libelle, textes.fr("JdJeuDetecte"))
            self._de_cote.mettre_de_cote(groupes, AVANT_JEU)
        if jeu is None and self._jeu_precedent:
            journal.ecrire("Partie", textes.fr("JaJeu"), textes.fr("JdPartieTerminee"))
            # Mis de côté à la main avant ou pendant la partie : c'est l'utilisateur qui reprendra.
            if self._de_cote.origine != A_LA_MAIN:
                relancees = self._de_cote.reprendre(groupes, textes.fr("JdApresPartie"))
                if relancees:
                    self._notifier(textes.t("JeuRelance", ", ".join(relancees)))
        self._jeu_precedent = jeu is not None
