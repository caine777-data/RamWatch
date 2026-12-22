"""
Mode efficacité pendant un jeu ou une tâche lourde (cahier § 5.10), pendant d'Efficacite.cs.

Pendant les profils Jeu et Création, les applis inactives en arrière-plan passent dans
l'« arrière-plan » de macOS (PRIO_DARWIN_BG : processeur, disque et réseau servis en dernier).
Leurs réveils périodiques ne volent plus de temps au jeu ou au rendu. Elles retrouvent leur
vitesse dès qu'elles se remettent à travailler, passent au premier plan, ou que le profil finit.

Jamais sur ce qui est protégé, ni sur un lanceur, un jeu ou le système. Les appels au système
sont passés au constructeur : les tests y branchent des faux.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from . import chemins, horloge, journal, textes
from . import format as fmt
from .groupes import Groupe
from .protections import est_lanceur, est_un_jeu

INACTIVITE = timedelta(minutes=5)
REVUE = timedelta(seconds=60)          # les protections coûtent : une revue par minute suffit
ACTIVITE_RECENTE = timedelta(minutes=1)
TAILLE_MIN_OCTETS = 50 * 1024 * 1024
NB_NOMS_JOURNAL = 3
NOM_FICHIER = "efficacite.txt"


@dataclass
class _Ralenti:
    nom: str
    libelle: str


class ModeEfficacite:
    def __init__(self, ralentir: Callable[[int], bool], rendre: Callable[[int], None],
                 premier_plan: Callable[[], str | None], date_creation: Callable[[int], int]) -> None:
        self._ralentir, self._rendre = ralentir, rendre
        self._premier_plan, self._date_creation = premier_plan, date_creation
        self._ralentis: dict[int, _Ralenti] = {}
        self._annonces: set[str] = set()
        self._prochaine_revue: datetime | None = None
        self._profil = ""
        self._retablir_oubliees()

    @property
    def libelles(self) -> list[str]:
        return sorted({r.libelle for r in self._ralentis.values()}, key=str.casefold)

    def concerne(self, nom: str) -> bool:
        return any(r.nom.casefold() == nom.casefold() for r in self._ralentis.values())

    def suivre(self, voulu: bool, profil: str, groupes: list[Groupe], proteger: Callable[[list[Groupe]], None]) -> None:
        """Appelé à chaque relevé en mode automatique. voulu : profil Jeu ou Création et réglage actif."""
        if not voulu:
            if self._ralentis:
                self.tout_retablir("fin du profil " + self._profil)
            return
        self._profil = profil
        self._retablir_reveillees(groupes)
        maintenant = horloge.maintenant()
        if self._prochaine_revue is not None and maintenant < self._prochaine_revue:
            return
        self._prochaine_revue = maintenant + REVUE
        proteger(groupes)
        premier_plan = (self._premier_plan() or "").casefold()
        nouveaux, a_change = [], False
        for g in groupes:
            if not self._est_candidat(g, premier_plan):
                continue
            for pid in g.pids:
                if pid not in self._ralentis and self._ralentir(pid):
                    self._ralentis[pid] = _Ralenti(g.nom, g.libelle)
                    a_change = True
            if self.concerne(g.nom) and g.nom.casefold() not in self._annonces:
                self._annonces.add(g.nom.casefold())
                nouveaux.append(g.libelle)
        if a_change:
            self._noter()
        # Une ligne par revue au plus, et chaque appli n'y figure qu'une fois par profil.
        if len(nouveaux) == 1:
            journal.ecrire("Efficacité", nouveaux[0], textes.fr("JdEfficacitePendantProfil", profil))
        elif nouveaux:
            journal.ecrire("Efficacité", textes.fr("JaApplisArrierePlan", len(nouveaux)),
                           textes.fr("JdEfficaciteListe", profil, fmt.enumeration(nouveaux, NB_NOMS_JOURNAL, "fr")))

    @staticmethod
    def _est_candidat(g: Groupe, premier_plan: str) -> bool:
        return (g.protection is None and g.inactivite >= INACTIVITE and g.octets >= TAILLE_MIN_OCTETS
                and g.nom.casefold() != premier_plan and not g.est_systeme
                and not est_lanceur(g) and not est_un_jeu(g))

    def _retablir_reveillees(self, groupes: list[Groupe]) -> None:
        """Une appli qui se remet à travailler ou passe au premier plan reprend sa vitesse aussitôt."""
        if not self._ralentis:
            return
        reveillees = {g.nom.casefold() for g in groupes if g.inactivite < ACTIVITE_RECENTE}
        premier_plan = self._premier_plan()
        if premier_plan:
            reveillees.add(premier_plan.casefold())
        a_rendre = [pid for pid, r in self._ralentis.items() if r.nom.casefold() in reveillees]
        for pid in a_rendre:
            self._rendre(pid)
            del self._ralentis[pid]
        if a_rendre:
            self._noter()

    def tout_retablir(self, raison: str) -> None:
        """Rend leur vitesse à toutes les applis (fin du profil, mode automatique coupé, arrêt)."""
        if not self._ralentis:
            return
        nb = len({r.nom.casefold() for r in self._ralentis.values()})
        for pid in self._ralentis:
            self._rendre(pid)
        self._ralentis.clear()
        self._annonces.clear()
        self._prochaine_revue = None
        self._noter()
        # La raison arrive déjà en français : textes_journal reconnaît la phrase entière à l'affichage.
        compte = textes.fr("JaCotComptePlusieurs" if nb > 1 else "JaCotCompteUne", nb)
        journal.ecrire("Efficacité", compte, "vitesse normale rendue, " + raison)

    # --- Filet de sécurité : un RamWatch arrêté de force ne laisse rien de ralenti -----------

    def _retablir_oubliees(self) -> None:
        fichier = chemins.fichier(NOM_FICHIER)
        if not fichier.exists():
            return
        for ligne in fichier.read_text(encoding="utf-8").splitlines():
            c = ligne.split(";")
            # La date de création écarte un numéro que macOS aurait donné à un autre processus.
            if len(c) >= 2 and c[0].isdigit() and c[1].isdigit() and int(c[1]) and self._date_creation(int(c[0])) == int(c[1]):
                self._rendre(int(c[0]))
        fichier.unlink(missing_ok=True)

    def _noter(self) -> None:
        fichier = chemins.fichier(NOM_FICHIER)
        if not self._ralentis:
            fichier.unlink(missing_ok=True)
            return
        # Même format que Windows (pid;création;priorité touchée), la priorité n'est jamais touchée sur Mac.
        fichier.write_text("".join(f"{pid};{self._date_creation(pid)};0\n" for pid in self._ralentis), encoding="utf-8")
