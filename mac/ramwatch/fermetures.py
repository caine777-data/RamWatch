"""
Suivi des fermetures demandées depuis le panneau (même déroulé que Panneau.cs) :
compte à rebours de 10 s, puis « Fermé » si l'appli est partie, sinon « Ne se ferme pas »
et le bouton Forcer. Chaque issue est notée au journal et dans l'historique.

Logique sans AppKit : les actions sont passées au constructeur, les tests en donnent des fausses.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from . import format as fmt
from . import historique, horloge, journal, textes
from .groupes import Groupe
from .reglages import Reglages

DELAI_FERMETURE = timedelta(seconds=10)       # temps laissé à l'appli pour proposer d'enregistrer
DUREE_AVANT_RETRAIT = timedelta(seconds=1.5)  # une appli fermée reste visible ce temps-là, puis s'efface
CONTROLE = timedelta(seconds=1)

FERMETURE, FERME, RESISTE = "fermeture", "fermé", "résiste"


@dataclass
class EtatLigne:
    """Ce qui se passe sur une ligne du panneau ; survit aux relevés toutes les 5 s."""

    groupe: Groupe
    mode: str
    texte: str
    depuis: datetime
    jusqua: datetime | None = None
    dernier_controle: datetime | None = None


class SuiviFermetures:
    def __init__(self, fermer: Callable[[Groupe], bool], forcer: Callable[[Groupe], None],
                 compter_vivants: Callable[[Groupe], int], reglages: Reglages,
                 apres_fermeture: Callable[[Groupe, int], None] | None = None) -> None:
        self._fermer, self._forcer, self._vivants = fermer, forcer, compter_vivants
        # Reçoit l'appli fermée et son nombre de fermetures à la main (apprentissage, cahier § 5.6).
        self._apres_fermeture = apres_fermeture
        self._reglages = reglages
        self._etats: dict[str, EtatLigne] = {}

    def etat(self, groupe: Groupe) -> EtatLigne | None:
        return self._etats.get(groupe.nom.casefold())

    @property
    def a_du_travail(self) -> bool:
        """Vrai tant qu'un compte à rebours ou un retrait est en cours (minuteur nécessaire)."""
        return any(e.mode in (FERMETURE, FERME) for e in self._etats.values())

    def demander(self, groupe: Groupe) -> None:
        """Clic sur Fermer : demande polie à l'appli, puis compte à rebours."""
        maintenant = horloge.maintenant()
        attente = textes.t("PanFermeture", int(DELAI_FERMETURE.total_seconds()))
        self._etats[groupe.nom.casefold()] = EtatLigne(groupe, FERMETURE, attente, maintenant)
        self._fermer(groupe)

    def forcer(self, groupe: Groupe) -> None:
        """Clic sur Forcer, après un refus : un éventuel travail non enregistré est perdu."""
        self._forcer(groupe)
        # Deux valeurs séparées par « , » : textes_journal les reconnaît chacune.
        detail = f"{textes.fr('JdLibere', fmt.go(groupe.octets, 'fr'))}, {textes.fr('JdForceMain')}"
        journal.ecrire("Forcé", groupe.libelle, detail)
        self._terminer(groupe, textes.t("MacPanForce", fmt.go(groupe.octets)))

    def avancer(self) -> bool:
        """Fait progresser les lignes (appelé deux fois par seconde) ; vrai si l'affichage change."""
        maintenant = horloge.maintenant()
        change = False
        for cle, e in list(self._etats.items()):
            if e.mode == FERME and e.jusqua and maintenant >= e.jusqua:
                del self._etats[cle]
                change = True
            elif e.mode == FERMETURE:
                change |= self._suivre(e, maintenant)
        return change

    def _suivre(self, e: EtatLigne, maintenant: datetime) -> bool:
        restant = DELAI_FERMETURE - (maintenant - e.depuis)
        e.texte = textes.t("PanFermeture", max(0, int(restant.total_seconds() + 0.999)))
        # Un contrôle par seconde suffit, sauf à l'échéance : le verdict ne doit pas attendre.
        if e.dernier_controle and maintenant - e.dernier_controle < CONTROLE and restant > timedelta(0):
            return True
        e.dernier_controle = maintenant
        if self._vivants(e.groupe) == 0:
            journal.ecrire("Fermé", e.groupe.libelle, textes.fr("JdLibere", fmt.go(e.groupe.octets, "fr")))
            self._terminer(e.groupe, textes.t("PanFerme", fmt.go(e.groupe.octets)))
            return True
        if restant > timedelta(0):
            return True
        # macOS laisse l'appli refuser (feuille « Enregistrer ? ») : RamWatch n'insiste pas.
        e.mode, e.texte = RESISTE, textes.t("PanNeSeFermePas")
        journal.ecrire("Résiste", e.groupe.libelle, textes.fr("JdMacResistePanneau"))
        return True

    def _terminer(self, groupe: Groupe, texte: str) -> None:
        maintenant = horloge.maintenant()
        historique.gain("Fermeture", groupe.libelle, groupe.octets, True)
        total = self._reglages.compter_fermeture_manuelle(groupe.nom)
        self._etats[groupe.nom.casefold()] = EtatLigne(groupe, FERME, texte, maintenant, maintenant + DUREE_AVANT_RETRAIT)
        if self._apres_fermeture is not None:
            self._apres_fermeture(groupe, total)

    def lignes(self, plus_grosses: list[Groupe], nombre: int = 3) -> list[Groupe]:
        """Lignes à afficher : une appli en cours de fermeture garde sa place, même si un
        relevé l'a fait sortir des plus grosses (elle rend déjà sa mémoire)."""
        suivies = [e.groupe for e in self._etats.values()]
        noms_suivis = {g.nom.casefold() for g in suivies}
        autres = [g for g in plus_grosses if g.nom.casefold() not in noms_suivis]
        retenues = suivies + autres[: max(0, nombre - len(suivies))]
        return sorted(retenues, key=lambda g: g.octets, reverse=True)
