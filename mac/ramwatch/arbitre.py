"""
Mode automatique de RamWatch pour Mac (cahier § 5), pendant d'Arbitre.cs.

Sur Mac, il n'y a ni dégonflage ni priorité mémoire : le seul levier est de fermer, après
une question la première fois, ou un préavis de 10 s pour une appli déjà autorisée.
Les seuils (cahier § 5.1, fin) : pression « élevée » tenue deux relevés (≈ mémoire engagée
rouge sous Windows) déclenche la fermeture de l'appli la plus sacrifiable ; pression
« critique » tenue deux relevés permet, faute d'appli autorisée, de fermer le lanceur le
plus inactif avec un préavis plutôt qu'une question.

Ce qui tourne même mode automatique coupé, parce qu'on ne fait que proposer : fuites,
tailles inhabituelles, applis emballées (avis Redémarrer ou Ignorer), apprentissage.

Tout ce qui touche le système ou l'écran passe par Branchements : les tests y mettent des faux.
"""

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Protocol

from . import format as fmt
from . import historique, horloge, journal
from .anticipation import Anticipation
from .detecteurs import DetecteurEmballes, DetecteurFuites
from .efficacite import ModeEfficacite
from .groupes import NOM_RAMWATCH, Groupe
from .niveaux import ORANGE, PRESSION_CRITIQUE, PRESSION_ELEVEE, EtatMemoire
from .pilotes import GestionPilotes
from .protections import ContexteProtections, analyser, est_lanceur, est_un_jeu, jeu_en_cours
from .reglages import Reglages
from .seuils import RELEVES_CONFIRMATION, TAILLE_MIN_FERMETURE_OCTETS

OUBLI_MIN = 30                              # une appli refusée ou sans réponse est laissée tranquille
OUBLI = timedelta(minutes=OUBLI_MIN)
PAUSE_ENTRE_QUESTIONS = timedelta(minutes=5)
PAUSE_APRES_FERMETURE = timedelta(seconds=15)  # le temps qu'elle se ferme et qu'on remesure
PAUSE_SI_TOUT_PROTEGE = timedelta(seconds=30)  # inutile de relire les protections à chaque relevé
VERIFICATION = timedelta(seconds=10)
OUBLI_FUITE_H = 24                          # une fuite ignorée n'est reproposée que le lendemain
OUBLI_FUITE = timedelta(hours=OUBLI_FUITE_H)
ANTICIPATION_POINTS = 10                    # + 10 points de pression en 30 s…
ANTICIPATION_RELEVES = 7                    # … soit 7 relevés à 5 s
ANTICIPATION_JOURNAL = timedelta(minutes=10)
BONUS_LANCEUR = 3
ACTIVITE_RECENTE = timedelta(minutes=1)
SORTIE_CREATION = timedelta(minutes=5)
FERMETURES_AVANT_PROPOSITION = 3            # apprentissage (cahier § 5.6)

PROFIL_JEU, PROFIL_CREATION, PROFIL_BUREAU = "Jeu", "Création", "Bureau"

# Réponses d'un avis.
FERMER, TOUJOURS, JAMAIS, SANS_REPONSE = "fermer", "toujours", "jamais", "sans réponse"
ANNULER, DELAI, REDEMARRER, IGNORER = "annuler", "délai", "redémarrer", "ignorer"
AUTORISER, NON_MERCI = "autoriser", "non merci"


class Avis(Protocol):
    """Fenêtres d'avis (avis.py sur Mac). rappel reçoit la réponse, une seule fois."""

    def question(self, g: Groupe, etat_texte: str, rappel: Callable[[str], None]) -> None: ...
    def preavis(self, g: Groupe, etat_texte: str, rappel: Callable[[str], None]) -> None: ...
    def redemarrage(self, titre: str, texte: str, rappel: Callable[[str], None]) -> None: ...
    def proposition(self, g: Groupe, total: int, rappel: Callable[[str], None]) -> None: ...
    def information(self, texte: str) -> None: ...
    def abandonner(self) -> None: ...


@dataclass
class Branchements:
    """Accès au système et à l'écran, remplacés par des faux dans les tests."""

    fermer: Callable[[Groupe], bool]
    forcer: Callable[[Groupe], None]
    compter_vivants: Callable[[Groupe], int]
    relancer: Callable[[str], bool]
    lire_contexte: Callable[[], ContexteProtections]
    plein_ecran: Callable[[], bool]
    avis: Avis


@dataclass
class _Verification:
    groupe: Groupe
    echeance: datetime
    relancer: bool = False   # redémarrage après une fuite


def texte_etat(etat: EtatMemoire) -> str:
    """« Pression mémoire élevée (72 %) » : ce que les avis et le journal disent de la mémoire."""
    return f"pression mémoire {etat.nom_pression} ({etat.pourcent_pression} %)"


@dataclass
class _Compteurs:
    eleve: int = 0
    critique: int = 0
    montee: int = 0
    pressions: deque = field(default_factory=lambda: deque(maxlen=ANTICIPATION_RELEVES))


class Arbitre:
    def __init__(self, reglages: Reglages, branchements: Branchements, pilotes: GestionPilotes,
                 anticipation: Anticipation, efficacite: ModeEfficacite, emballes: DetecteurEmballes,
                 fuites: DetecteurFuites) -> None:
        self._r, self._b = reglages, branchements
        self._pilotes, self._anticipation, self._efficacite = pilotes, anticipation, efficacite
        self._emballes, self._fuites = emballes, fuites
        self._c = _Compteurs()
        self._avis_en_cours = False
        self._oubliees: dict[str, datetime] = {}
        self._fuites_ignorees: dict[str, datetime] = {}
        self._resistantes: set[str] = set()
        self._verifications: list[_Verification] = []
        self._fermees_pendant_jeu: list[str] = []
        self._prochaine_fermeture: datetime | None = None
        self._prochaine_question: datetime | None = None
        self._prochain_journal_anticipation: datetime | None = None
        self._anticipation_en_cours = False
        self._jeu_en_cours = False
        self.profil = PROFIL_BUREAU
        self._derniere_creation: datetime | None = None

    # --- Entrée à chaque relevé ------------------------------------------------------

    def surveiller(self, etat: EtatMemoire, groupes: list[Groupe]) -> None:
        """Appelé à chaque relevé. Le reste du mode automatique n'agit que s'il est activé."""
        # L'apprentissage tourne même mode automatique coupé : il ne fait qu'observer.
        self._anticipation.suivre(groupes)
        if self._r.mode_auto:
            self.evaluer(etat, groupes)
        else:
            self._traiter_verifications()
        self._fuites.enregistrer(groupes)
        self._emballes.enregistrer(groupes)
        self._proposer_redemarrage(groupes)

    def evaluer(self, etat: EtatMemoire, groupes: list[Groupe]) -> None:
        """Décisions du mode automatique (accessible seul pour les tests)."""
        self._compter_releves(etat)
        self._traiter_verifications()
        self._pilotes.suivre(groupes, True)

        jeu = jeu_en_cours(groupes, self._b.plein_ecran())
        if self._jeu_en_cours and not jeu:
            self._resumer_partie()
        self._jeu_en_cours = jeu
        self._choisir_profil(groupes)
        # Pendant un jeu ou une tâche lourde, les applis endormies passent en arrière-plan.
        self._efficacite.suivre(self._r.mode_efficacite and self.profil != PROFIL_BUREAU, self.profil, groupes,
                                self._proteger_tout)
        # Une grosse tâche connue démarre : on fait de la place avant le pic, même mémoire détendue.
        for lance in self._anticipation.lancements:
            self._preparer(lance, groupes)

        if not etat.est_tendu(self._r.seuils) and not self._fermees_pendant_jeu:
            return
        montee = self._c.montee >= RELEVES_CONFIRMATION
        self._signaler_anticipation(etat, montee)
        # Premier levier : les applis pilotées au repos rendent leur mémoire sans rien fermer.
        self._pilotes.liberer_au_repos(groupes)
        if (self._c.eleve >= RELEVES_CONFIRMATION or montee) and self._fermeture_envisageable(groupes):
            self._proteger_tout(groupes)
            self._fermer_une_appli(etat, groupes)

    def desactiver(self) -> None:
        """Mode automatique coupé ou RamWatch qui quitte : on rend tout comme avant."""
        self._efficacite.tout_retablir("mode automatique coupé ou RamWatch arrêté")
        if self._avis_en_cours:
            self._b.avis.abandonner()
            self._avis_en_cours = False
        self._c = _Compteurs()
        self._anticipation.enregistrer()  # ce qui est appris survit à l'arrêt

    @property
    def libelles_en_efficacite(self) -> list[str]:
        return self._efficacite.libelles

    def en_efficacite(self, nom: str) -> bool:
        return self._efficacite.concerne(nom)

    def duree_emballe(self, nom: str) -> timedelta:
        """Depuis combien de temps l'appli occupe un cœur entier en arrière-plan (page Processeur)."""
        return self._emballes.duree(nom)

    def est_grosse_tache(self, nom: str) -> bool:
        return self._anticipation.est_grosse_tache(nom)

    # --- Relevés et tendances ------------------------------------------------------

    def _compter_releves(self, etat: EtatMemoire) -> None:
        seuils = self._r.seuils
        eleve = etat.pression_noyau >= PRESSION_ELEVEE or etat.libre_pourcent < seuils.RamRouge
        self._c.eleve = self._c.eleve + 1 if eleve else 0
        self._c.critique = self._c.critique + 1 if etat.pression_noyau >= PRESSION_CRITIQUE else 0
        # Montée rapide : + 10 points de pression en 30 s, au-dessus de l'orange, tenue deux relevés.
        self._c.pressions.append(etat.pourcent_pression)
        montee = (len(self._c.pressions) == ANTICIPATION_RELEVES and etat.niveau(seuils) >= ORANGE
                  and etat.pourcent_pression - min(self._c.pressions) >= ANTICIPATION_POINTS)
        self._c.montee = self._c.montee + 1 if montee else 0

    def _signaler_anticipation(self, etat: EtatMemoire, rapide: bool) -> None:
        """Une ligne de journal par épisode, et au plus une toutes les 10 min."""
        maintenant = horloge.maintenant()
        if rapide and not self._anticipation_en_cours and (
                self._prochain_journal_anticipation is None or maintenant >= self._prochain_journal_anticipation):
            journal.ecrire("Anticipation", "Mémoire", "hausse rapide : " + texte_etat(etat))
            self._prochain_journal_anticipation = maintenant + ANTICIPATION_JOURNAL
        self._anticipation_en_cours = rapide

    # --- Profils et protections ----------------------------------------------------

    def _grosse_tache_active(self, g: Groupe) -> bool:
        return self._anticipation.est_grosse_tache(g.nom) and g.inactivite < ACTIVITE_RECENTE

    def _choisir_profil(self, groupes: list[Groupe]) -> None:
        """Jeu : un jeu tourne. Création : une appli pilotée ou une grosse tâche travaille
        (on y reste 5 min après le dernier signe d'activité). Bureau : le reste."""
        maintenant = horloge.maintenant()
        raison = self._pilotes.travailleur and f"{self._pilotes.travailleur} travaille"
        if not raison:
            lourde = next((g for g in groupes if self._grosse_tache_active(g)), None)
            raison = lourde and f"{lourde.libelle} travaille"
        if raison:
            self._derniere_creation = maintenant
        if self._jeu_en_cours:
            profil = PROFIL_JEU
        elif self._derniere_creation and maintenant - self._derniere_creation < SORTIE_CREATION:
            profil = PROFIL_CREATION
        else:
            profil = PROFIL_BUREAU
        if profil == self.profil:
            return
        self.profil = profil
        detail = {PROFIL_JEU: "un jeu est en cours",
                  PROFIL_CREATION: (raison or "tâche lourde en cours") + " : elle est protégée",
                  PROFIL_BUREAU: "retour au fonctionnement habituel"}[profil]
        journal.ecrire("Profil", profil, detail)

    def _proteger_tout(self, groupes: list[Groupe]) -> None:
        """Tout ce qui ne doit pas être touché : écran, son, listes, pilotes au travail, grosses tâches."""
        analyser(groupes, self._r, self._b.lire_contexte())
        self._pilotes.proteger(groupes)
        for g in groupes:
            if g.protection is None and self._grosse_tache_active(g):
                g.protection = "tâche lourde en cours"

    def _preparer(self, lance: Groupe, groupes: list[Groupe]) -> None:
        """Une grosse tâche connue vient de démarrer : les pilotes au repos rendent leurs modèles
        avant le pic. Sur Mac, pas de dégonflage : c'est le seul levier sans rien fermer."""
        self._proteger_tout(groupes)
        lance.protection = "vient de démarrer"
        self._pilotes.liberer_au_repos(groupes)
        journal.ecrire("Préparation", lance.libelle, "grosse tâche qui prend d'habitude "
                       + fmt.go(self._anticipation.taille_attendue(lance.nom)) + " : modèles au repos libérés")

    # --- Fermer ----------------------------------------------------------------------

    def _est_oubliee(self, nom: str) -> bool:
        jusqua = self._oubliees.get(nom.casefold())
        return jusqua is not None and horloge.maintenant() < jusqua

    def _oublier(self, nom: str) -> None:
        self._oubliees[nom.casefold()] = horloge.maintenant() + OUBLI

    def _fermable_peut_etre(self, g: Groupe) -> bool:
        """Partie peu coûteuse du choix : utilisable avant d'avoir lu les protections."""
        return (g.inactivite >= timedelta(minutes=self._r.seuils.InactiviteMin) and not self._est_oubliee(g.nom)
                and g.nom.casefold() not in self._resistantes and g.octets >= TAILLE_MIN_FERMETURE_OCTETS
                and not g.est_systeme and g.nom != NOM_RAMWATCH)

    def _est_candidate(self, g: Groupe) -> bool:
        # Un lanceur sans interface reste candidat : le forçage lui est permis (décision du 2026-11-07).
        return self._fermable_peut_etre(g) and g.protection is None and (g.fermable_poliment or est_lanceur(g))

    def _fermeture_envisageable(self, groupes: list[Groupe]) -> bool:
        """Vrai si _fermer_une_appli a une chance d'agir ce tour-ci (évite de lire l'écran pour rien)."""
        maintenant = horloge.maintenant()
        if self._avis_en_cours or (self._prochaine_fermeture and maintenant < self._prochaine_fermeture):
            return False
        possibles = [g for g in groupes if self._fermable_peut_etre(g)]
        if not possibles:
            return False
        return (self._prochaine_question is None or maintenant >= self._prochaine_question
                or self._c.critique >= RELEVES_CONFIRMATION or any(self._r.est_sacrifiable(g.nom) for g in possibles))

    @staticmethod
    def score(g: Groupe) -> float:
        """Score de sacrifice (cahier § 5.3) : Go × minutes d'inactivité × bonus de catégorie."""
        minutes = g.inactivite.total_seconds() / 60
        return g.octets / 1024**3 * minutes * (BONUS_LANCEUR if est_lanceur(g) else 1)

    def _fermer_une_appli(self, etat: EtatMemoire, groupes: list[Groupe]) -> None:
        candidates = sorted((g for g in groupes if self._est_candidate(g)), key=self.score, reverse=True)
        if not candidates:
            self._prochaine_fermeture = horloge.maintenant() + PAUSE_SI_TOUT_PROTEGE
            return
        autorisee = next((g for g in candidates if self._r.est_sacrifiable(g.nom)), None)

        # Pendant une partie, un avis gênerait le jeu : seulement ce qui est déjà autorisé, sans préavis.
        if self._jeu_en_cours:
            if autorisee:
                self._fermer(autorisee, etat, "pendant une partie, sans préavis")
            return
        if autorisee:
            self._montrer_preavis(autorisee, etat)
            return
        # Pression critique : on se rabat sur le lanceur le plus inactif, avec un préavis.
        if self._c.critique >= RELEVES_CONFIRMATION:
            lanceurs = [g for g in candidates if est_lanceur(g)]
            if lanceurs:
                self._montrer_preavis(max(lanceurs, key=lambda g: g.inactivite), etat)
                return
        # Une question interrompt : jamais deux de suite sans pause (§ 5.4).
        if self._prochaine_question and horloge.maintenant() < self._prochaine_question:
            return
        self._montrer_question(candidates[0], etat)

    def _pause_avant_question(self) -> None:
        self._prochaine_question = horloge.maintenant() + PAUSE_ENTRE_QUESTIONS

    def _montrer_question(self, g: Groupe, etat: EtatMemoire) -> None:
        def reponse(r: str) -> None:
            self._avis_en_cours = False
            if r == FERMER:
                self._fermer(g, etat, "accepté")
            elif r == TOUJOURS:
                self._r.ajouter_sacrifiable(g.nom)
                journal.ecrire("Autorisé", g.libelle, "ajouté à la liste « sacrifiable »")
                self._fermer(g, etat, "accepté")
            elif r == JAMAIS:
                self._r.ajouter_jamais(g.nom)
                self._pause_avant_question()
                journal.ecrire("Jamais", g.libelle, "ajouté à la liste « jamais »")
            else:
                self._oublier(g.nom)
                self._pause_avant_question()
                journal.ecrire("Sans réponse", g.libelle,
                               f"rien n'est fermé, nouvelle demande dans {OUBLI_MIN} min au plus tôt")

        self._avis_en_cours = True
        self._b.avis.question(g, texte_etat(etat), reponse)

    def _montrer_preavis(self, g: Groupe, etat: EtatMemoire) -> None:
        def reponse(r: str) -> None:
            self._avis_en_cours = False
            if r == DELAI:
                self._fermer(g, etat, "après préavis")
                return
            self._oublier(g.nom)
            self._pause_avant_question()
            journal.ecrire("Annulé", g.libelle, "fermeture annulée")

        self._avis_en_cours = True
        self._b.avis.preavis(g, texte_etat(etat), reponse)

    def _fermer(self, g: Groupe, etat: EtatMemoire, contexte: str) -> None:
        self._prochaine_fermeture = horloge.maintenant() + PAUSE_APRES_FERMETURE
        if self._b.fermer(g):
            journal.ecrire("Fermeture", g.libelle, f"{fmt.go(g.octets)}, {texte_etat(etat)}, {contexte}")
        elif est_lanceur(g):
            # Pas d'interface à qui demander de quitter : un lanceur ne contient pas de document.
            self._b.forcer(g)
            journal.ecrire("Forcé", g.libelle, f"{fmt.go(g.octets)}, lanceur sans interface, {texte_etat(etat)}, {contexte}")
        else:
            self._oublier(g.nom)
            journal.ecrire("Non fermé", g.libelle, "macOS n'a pas transmis la demande de quitter")
            return
        self._verifications.append(_Verification(g, horloge.maintenant() + VERIFICATION))
        if self._jeu_en_cours:
            self._fermees_pendant_jeu.append(g.libelle)

    def _informer(self, texte: str) -> None:
        if not self._jeu_en_cours:
            self._b.avis.information(texte)

    def _traiter_verifications(self) -> None:
        maintenant = horloge.maintenant()
        for v in [v for v in self._verifications if maintenant >= v.echeance]:
            self._verifications.remove(v)
            g = v.groupe
            if v.relancer:
                self._terminer_redemarrage(g)
            elif self._b.compter_vivants(g) == 0:
                journal.ecrire("Fermé", g.libelle, fmt.go(g.octets) + " libérés")
                historique.gain("Fermeture", g.libelle, g.octets, True)
                self._informer(f"{g.libelle} a été fermé : {fmt.go(g.octets)} libérés.")
            elif est_lanceur(g):
                # Le laisser ouvert faisait reproposer sa fermeture toutes les 30 min (Windows, 0.5.5).
                self._b.forcer(g)
                journal.ecrire("Forcé", g.libelle, fmt.go(g.octets) + " libérés, lanceur qui refusait de se fermer")
                historique.gain("Fermeture", g.libelle, g.octets, True)
                self._informer(f"{g.libelle} a été fermé : {fmt.go(g.octets)} libérés.")
            else:
                # macOS laisse l'appli refuser (feuille « Enregistrer ? ») : RamWatch n'insiste pas.
                self._resistantes.add(g.nom.casefold())
                journal.ecrire("Résiste", g.libelle, "ne s'est pas fermé, plus proposé jusqu'au prochain démarrage de RamWatch")
                self._informer(f"{g.libelle} ne s'est pas fermé : il attend peut-être que vous enregistriez.")

    def _resumer_partie(self) -> None:
        if self._fermees_pendant_jeu:
            self._b.avis.information("Pendant votre partie, RamWatch a fermé : " + ", ".join(self._fermees_pendant_jeu) + ".")
            self._fermees_pendant_jeu.clear()

    # --- Fuites, tailles inhabituelles, emballements : proposer un redémarrage --------

    def _fuite_ignoree(self, nom: str) -> bool:
        jusqua = self._fuites_ignorees.get(nom.casefold())
        return jusqua is not None and horloge.maintenant() < jusqua

    def _ignorer_fuite(self, nom: str) -> None:
        self._fuites_ignorees[nom.casefold()] = horloge.maintenant() + OUBLI_FUITE

    def _proposer_redemarrage(self, groupes: list[Groupe]) -> None:
        if self._avis_en_cours or self._b.plein_ecran():
            return
        fuite = next((f for f in self._fuites.fuites(groupes) if not self._fuite_ignoree(f.groupe.nom)), None)
        if fuite:
            g = fuite.groupe
            journal.ecrire("Fuite", g.libelle, f"+{fmt.go(fuite.croissance_octets)} en {fmt.duree(fuite.duree)}")
            self._montrer_redemarrage(g, f"{g.libelle} grossit sans arrêt",
                                      f"{g.libelle} a pris {fmt.go(fuite.croissance_octets)} en {fmt.duree(fuite.duree)} "
                                      "sans jamais redescendre : c'est sans doute une fuite de mémoire. Le redémarrer rend "
                                      "cette mémoire ; il pourra vous proposer d'enregistrer.")
            return
        for g, habituel in self._anticipation.inhabituelles(groupes):
            if self._fuite_ignoree(g.nom):
                continue  # « Ignorer » vaut 24 h, fuite ou taille inhabituelle
            journal.ecrire("Inhabituel", g.libelle, f"{fmt.go(g.octets)}, d'habitude {fmt.go(habituel)}")
            self._montrer_redemarrage(g, f"{g.libelle} occupe plus que d'habitude",
                                      f"{g.libelle} occupe {fmt.go(g.octets)}, alors qu'il tourne d'habitude autour de "
                                      f"{fmt.go(habituel)} sur ce Mac. Le redémarrer rend la différence ; il pourra vous "
                                      "proposer d'enregistrer.")
            return
        # Un calcul voulu ressemble à un emballement : jamais un jeu, le système, une appli pilotée,
        # une grosse tâche connue ni la liste « jamais » (la redémarrer, c'est d'abord la fermer).
        emballe = next((g for g in self._emballes.emballes(groupes) if not self._fuite_ignoree(g.nom)
                        and not est_un_jeu(g) and not g.est_systeme and not self._pilotes.gere(g)
                        and not self._anticipation.est_grosse_tache(g.nom) and not self._r.est_jamais(g.nom)), None)
        if emballe is None:
            return
        duree = self._emballes.duree(emballe.nom)
        journal.ecrire("Emballé", emballe.libelle, "un cœur entier occupé en arrière-plan depuis " + fmt.duree(duree))
        self._montrer_redemarrage(emballe, f"{emballe.libelle} fait tourner le processeur",
                                  f"{emballe.libelle} occupe un cœur entier du processeur depuis {fmt.duree(duree)}, en "
                                  "arrière-plan. S'il ne calcule rien pour vous (rendu, encodage), il est sans doute bloqué : "
                                  "le redémarrer le calme. Il pourra vous proposer d'enregistrer.")

    def _montrer_redemarrage(self, g: Groupe, titre: str, texte: str) -> None:
        def reponse(r: str) -> None:
            self._avis_en_cours = False
            if r == REDEMARRER:
                self.redemarrer(g)
                return
            self._ignorer_fuite(g.nom)
            journal.ecrire("Ignoré", g.libelle, f"pas redémarré, rappel dans {OUBLI_FUITE_H} h au plus tôt")

        self._avis_en_cours = True
        self._b.avis.redemarrage(titre, texte, reponse)

    def redemarrer(self, g: Groupe) -> None:
        """Ferme poliment, vérifie 10 s plus tard, puis relance (aussi depuis un menu)."""
        if not (g.bundle or g.chemin) or not self._b.fermer(g):
            self._ignorer_fuite(g.nom)
            journal.ecrire("Non redémarré", g.libelle, "pas une appli qu'on peut quitter")
            self._b.avis.information(f"{g.libelle} ne peut pas être quitté par RamWatch : redémarrez-le vous-même.")
            return
        journal.ecrire("Redémarrage", g.libelle, fmt.go(g.octets) + ", fermeture demandée")
        self._fuites.oublier(g.nom)
        self._emballes.oublier(g.nom)
        self._verifications.append(_Verification(g, horloge.maintenant() + VERIFICATION, relancer=True))

    def _terminer_redemarrage(self, g: Groupe) -> None:
        if self._b.compter_vivants(g) > 0:
            self._ignorer_fuite(g.nom)
            journal.ecrire("Résiste", g.libelle, "ne s'est pas fermé, pas de relance")
            self._b.avis.information(f"{g.libelle} ne s'est pas fermé : il attend peut-être que vous enregistriez.")
            return
        if self._b.relancer(g.bundle or g.chemin):
            journal.ecrire("Redémarré", g.libelle, fmt.go(g.octets) + " rendus")
            historique.gain("Redémarrage", g.libelle, g.octets, True)
            self._b.avis.information(f"{g.libelle} a été redémarré : {fmt.go(g.octets)} rendus.")
        else:
            journal.ecrire("Non relancé", g.libelle, "macOS n'a pas pu l'ouvrir")
            self._b.avis.information(f"{g.libelle} est fermé mais n'a pas pu être relancé : rouvrez-le vous-même.")

    # --- Apprentissage : une appli fermée trois fois à la main ------------------------

    def apres_fermeture_manuelle(self, g: Groupe, total: int) -> None:
        """Après 3 fermetures à la main, propose de la ranger dans « sacrifiable ». Un refus est définitif."""
        r = self._r
        if (total < FERMETURES_AVANT_PROPOSITION or self._avis_en_cours or r.est_sacrifiable(g.nom)
                or r.est_jamais(g.nom) or r.proposition_refusee(g.nom)):
            return

        def reponse(rep: str) -> None:
            self._avis_en_cours = False
            if rep == AUTORISER:
                r.ajouter_sacrifiable(g.nom)
                journal.ecrire("Autorisé", g.libelle, f"ajouté à la liste « sacrifiable » après {total} fermetures à la main")
            elif rep == NON_MERCI:
                r.refuser_proposition(g.nom)

        self._avis_en_cours = True
        self._b.avis.proposition(g, total, reponse)
