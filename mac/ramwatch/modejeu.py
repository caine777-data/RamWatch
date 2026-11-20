"""
Mode jeu (cahier § 5.5), pendant de ModeJeu.cs : quand un jeu démarre, ferme les applis de
la liste « avant de jouer » ; quand il se termine, relance celles qu'il a fermées.

La liste vaut consentement : le mode jeu marche même mode automatique coupé. Seul un jeu
reconnu (dossier ou catégorie, pas un simple plein écran) le déclenche. Il ne ferme jamais
un lanceur ni une appli protégée, et ne force jamais.
Limite : si RamWatch est quitté pendant la partie, la liste à relancer est perdue.
"""

from collections.abc import Callable
from dataclasses import dataclass

from . import format as fmt
from . import journal
from .groupes import Groupe
from .protections import ContexteProtections, analyser, est_lanceur, est_un_jeu
from .reglages import Reglages


@dataclass
class _AppliFermee:
    nom: str
    libelle: str
    chemin: str   # .app à rouvrir


class ModeJeu:
    def __init__(self, reglages: Reglages, fermer: Callable[[Groupe], bool], relancer: Callable[[str], bool],
                 lire_contexte: Callable[[], ContexteProtections], notifier: Callable[[str], None]) -> None:
        self._reglages = reglages
        self._fermer, self._relancer = fermer, relancer
        self._lire_contexte, self._notifier = lire_contexte, notifier
        self._fermees: list[_AppliFermee] = []
        self._jeu_precedent = False

    def suivre(self, groupes: list[Groupe]) -> None:
        """À appeler à chaque relevé."""
        jeu = next((g for g in groupes if est_un_jeu(g)), None)
        if jeu is not None and not self._jeu_precedent:
            self._fermer_avant_de_jouer(jeu, groupes)
        if jeu is None and self._jeu_precedent:
            self._relancer_apres_jeu(groupes)
        self._jeu_precedent = jeu is not None

    def _fermer_avant_de_jouer(self, jeu: Groupe, groupes: list[Groupe]) -> None:
        journal.ecrire("Partie", jeu.libelle, "jeu détecté")
        if not self._reglages.avant_de_jouer:
            return
        analyser(groupes, self._reglages, self._lire_contexte())
        fermees, total = [], 0
        for g in groupes:
            if not self._reglages.est_avant_de_jouer(g.nom) or est_lanceur(g):
                continue
            if g.protection is not None:
                journal.ecrire("Gardé", g.libelle, f"avant de jouer : protégé ({g.protection})")
                continue
            if not g.fermable_poliment or not self._fermer(g):
                journal.ecrire("Non fermé", g.libelle, "avant de jouer : pas une appli qu'on peut quitter")
                continue
            fermees.append(g.libelle)
            total += g.octets
            if g.bundle:
                self._fermees.append(_AppliFermee(g.nom, g.libelle, g.bundle))
        # Une ligne pour toutes les fermetures demandées.
        if fermees:
            journal.ecrire("Avant jeu", f"{len(fermees)} " + ("applis" if len(fermees) > 1 else "appli"),
                           fmt.go(total) + ", fermeture demandée : " + fmt.enumeration(fermees, 3))

    def _relancer_apres_jeu(self, groupes: list[Groupe]) -> None:
        journal.ecrire("Partie", "jeu", "terminée")
        ouvertes = {g.nom.casefold() for g in groupes}
        relancees = []
        for a in self._fermees:
            # Déjà rouverte par l'utilisateur pendant la partie : on ne la double pas.
            if a.nom.casefold() in ouvertes:
                continue
            if self._relancer(a.chemin):
                relancees.append(a.libelle)
                journal.ecrire("Relancé", a.libelle, "après la partie")
            else:
                journal.ecrire("Non relancé", a.libelle, "macOS n'a pas pu l'ouvrir")
        self._fermees.clear()
        if relancees:
            self._notifier("Partie terminée. Relancé : " + ", ".join(relancees) + ".")
