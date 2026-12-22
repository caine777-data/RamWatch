"""
Applis pilotées (cahier § 5.7), portées de Pilotes.cs, PiloteComfyUI.cs, PiloteOllama.cs
et PiloteDemons.cs.

Certaines applis gardent en mémoire des données qu'elles savent rendre sans être fermées
(modèles d'IA chargés, démons de compilation au repos). RamWatch passe par leur propre
mécanisme plutôt que de les fermer : c'est ce qui le distingue des « nettoyeurs de RAM »,
dont le gain disparaît en une minute. Sur Mac il n'y a pas de dégonflage de processus : la
taille minimale ne sert qu'à ne pas déranger une appli pour quelques Mo.

Contenu : la classe de base Pilote, le client HTTP local, GestionPilotes (la règle commune :
au repos depuis le délai d'inactivité, une libération par période de repos, gain mesuré au
journal) et les trois pilotes. Les appels réseau partent sur des fils d'arrière-plan et
leurs résultats se lisent au relevé suivant : l'interface Cocoa n'attend jamais le réseau.
Les accès au monde extérieur (HTTP, psutil, signaux) sont des fonctions injectables, pour
que les tests ne touchent ni au réseau ni aux vrais processus.
"""

from __future__ import annotations

import http.client
import json
import os
import signal
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import psutil

from . import format as fmt
from . import historique, horloge, journal, textes
from .groupes import Groupe
from .seuils import TAILLE_MIN_FERMETURE_OCTETS

# Pas de dégonflage sur Mac : ce n'est qu'une taille minimale (200 Mo) sous laquelle arrêter
# un démon ne rendrait rien qui vaille le dérangement.
TAILLE_MIN_LIBERATION_DEMONS_OCTETS = 200 * 1024 * 1024

INACTIVITE_MIN_DEFAUT = 15  # minutes, comme Seuils.InactiviteMin
DELAI_REPONSE_S = 1.5       # en local, une réponse arrive en quelques ms
INTERVALLE_PRESENT_S = 15   # assez fin pour voir une génération démarrer
INTERVALLE_ABSENT_S = 60    # absent : une connexion refusée par minute suffit

# Fonctions d'accès au monde extérieur, remplaçables par les tests.
Requete = Callable[[int, str, str, str | None], str | None]
Lanceur = Callable[[Callable[[], None]], None]


# --- Accès extérieurs par défaut ---------------------------------------------------


def requete_locale(port: int, methode: str, chemin: str, corps: str | None) -> str | None:
    """Appel HTTP vers une appli de la machine (127.0.0.1). Corps de la réponse, ou None.

    None si l'appli ne répond pas (absente, port pris par autre chose, délai dépassé).
    Bloquant : à appeler depuis un fil d'arrière-plan. http.client ne passe jamais par le
    proxy du système, ce qui évite de perdre des secondes sur un appel local.
    """
    connexion = http.client.HTTPConnection("127.0.0.1", port, timeout=DELAI_REPONSE_S)
    try:
        entetes = {"Content-Type": "application/json"} if corps is not None else {}
        connexion.request(methode, chemin, body=corps.encode("utf-8") if corps is not None else None, headers=entetes)
        return connexion.getresponse().read().decode("utf-8", errors="replace")
    except (OSError, http.client.HTTPException):
        return None
    finally:
        connexion.close()


def lancer_en_arriere_plan(travail: Callable[[], None]) -> None:
    """Exécute le travail sur un fil daemon : il ne retient pas la fermeture de l'appli."""
    threading.Thread(target=travail, daemon=True, name="ramwatch-pilote").start()


def lancer_tout_de_suite(travail: Callable[[], None]) -> None:
    """Exécute le travail sur place (tests : pas de fil, résultat immédiat)."""
    travail()


def lire_ligne_de_commande(pid: int) -> str | None:
    """Ligne de commande d'un processus, ou None si macOS la refuse ou s'il a disparu."""
    try:
        return " ".join(psutil.Process(pid).cmdline())
    except (psutil.Error, OSError):
        return None


def lire_temps_cpu(pid: int) -> float | None:
    """Temps processeur cumulé (utilisateur + système) en secondes, ou None."""
    try:
        t = psutil.Process(pid).cpu_times()
        return t.user + t.system
    except (psutil.Error, OSError):
        return None


def lire_memoire(pid: int) -> int | None:
    """Mémoire résidente en octets, ou None."""
    try:
        return psutil.Process(pid).memory_info().rss
    except (psutil.Error, OSError):
        return None


def arreter_processus(pid: int) -> bool:
    """Demande l'arrêt (SIGTERM) : le démon se ferme proprement, comme « gradle --stop »."""
    try:
        os.kill(pid, signal.SIGTERM)
        return True
    except OSError:
        return False


# --- Classe de base ----------------------------------------------------------------


class Pilote:
    """Ce que GestionPilotes attend d'une appli pilotée (équivalent de IPilote)."""

    nom = ""
    protection_si_occupe = ""
    # Vrai si une seule libération a un sens jusqu'à la prochaine activité (des modèles
    # déchargés ne se redéchargent pas). Faux pour des démons qui renaissent.
    une_liberation_par_repos = True
    taille_min_octets = TAILLE_MIN_FERMETURE_OCTETS

    @property
    def explication(self) -> str:
        """Fin de la ligne de journal après une libération (« modèles déchargés »)."""
        return ""

    @property
    def est_occupe(self) -> bool:
        return False

    @property
    def peut_liberer(self) -> bool:
        """Présent, avec des données libérables et au repos selon ses propres critères."""
        return False

    @property
    def derniere_activite(self) -> datetime:
        """Dernière activité connue ; datetime.min si le pilote juge le repos lui-même."""
        return datetime.min

    def actualiser(self, groupes: list[Groupe], groupes_frais: bool) -> None:
        """Appelé à chaque relevé : doit rester léger, le réseau part en arrière-plan."""

    def est_concerne(self, g: Groupe) -> bool:
        """Groupe que ce pilote gère : protégé pendant le travail, mémoire comptée pour le gain."""
        return False

    def octets_geres(self, groupes: list[Groupe]) -> int:
        """Mémoire que ce pilote peut rendre, pour la taille minimale et le gain mesuré."""
        return sum(g.octets for g in groupes if self.est_concerne(g))

    def liberer(self, groupes: list[Groupe]) -> None:
        """Rend la mémoire par le mécanisme propre à l'appli."""


class _PiloteHttp(Pilote):
    """Socle commun de ComfyUI et d'Ollama : sondage périodique d'une API locale."""

    def __init__(self, inactivite_min: int, requete: Requete, lanceur: Lanceur) -> None:
        self._inactivite_min = inactivite_min
        self._requete = requete
        self._lanceur = lanceur
        self._present = False
        self._interrogation_en_cours = False
        self._prochaine_interrogation = datetime.min

    @property
    def est_present(self) -> bool:
        return self._present

    def _sonder(self) -> None:
        """Lance un sondage de l'API si l'intervalle est écoulé et qu'aucun n'est en cours."""
        if self._interrogation_en_cours or horloge.maintenant() < self._prochaine_interrogation:
            return
        pause = INTERVALLE_PRESENT_S if self._present else INTERVALLE_ABSENT_S
        self._prochaine_interrogation = horloge.maintenant() + timedelta(seconds=pause)
        self._interrogation_en_cours = True
        self._lanceur(self._interroger_et_clore)

    def _interroger_et_clore(self) -> None:
        try:
            self._interroger()
        finally:
            self._interrogation_en_cours = False

    def _interroger(self) -> None:
        raise NotImplementedError


# --- ComfyUI -----------------------------------------------------------------------


class PiloteComfyUI(_PiloteHttp):
    """ComfyUI (images en local) : garde ses modèles en mémoire entre deux générations.

    25 Go mesurés le 2026-11-12 sur le PC de Cédric, file d'attente vide. POST /free les
    décharge et la génération suivante les recharge en quelques secondes. L'activité se lit
    dans GET /queue, interrogée en arrière-plan : un ComfyUI figé ne doit jamais bloquer l'icône.
    """

    nom = "ComfyUI"
    protection_si_occupe = "ComfyUI génère des images"
    PORTS = (8188, 8000)  # portable sur 8188, ComfyUI Desktop sur 8000
    # ComfyUI tourne dans un interpréteur Python : son groupe porte ce nom.
    # Sur Mac : « Python » (Python.app des installations framework), « python3.12 » (Homebrew),
    # ou l'appli de bureau « ComfyUI ».
    NOMS_PROCESSUS = ("python", "python3", "comfyui")

    def __init__(self, inactivite_min: int = INACTIVITE_MIN_DEFAUT, requete: Requete = requete_locale,
                 lanceur: Lanceur = lancer_en_arriere_plan) -> None:
        super().__init__(inactivite_min, requete, lanceur)
        self._occupe = False
        self._au_calme = False
        self._port = self.PORTS[0]
        self._derniere_activite = horloge.maintenant()

    @property
    def explication(self) -> str:
        return f"modèles déchargés après {self._inactivite_min} min sans génération"

    @property
    def est_occupe(self) -> bool:
        return self._occupe

    @property
    def peut_liberer(self) -> bool:
        # Présent et processeur calme : une génération lancée hors de la file se voit aussi.
        return self._present and self._au_calme

    @property
    def derniere_activite(self) -> datetime:
        """Dernière génération vue, ou apparition de ComfyUI."""
        return self._derniere_activite

    def est_concerne(self, g: Groupe) -> bool:
        nom = g.nom.lower()
        return self._present and (nom in self.NOMS_PROCESSUS or nom.startswith("python3."))

    def actualiser(self, groupes: list[Groupe], groupes_frais: bool) -> None:
        if groupes_frais:
            minutes = self._inactivite_min * 60
            self._au_calme = all(g.inactivite.total_seconds() >= minutes for g in groupes if self.est_concerne(g))
        self._sonder()

    def liberer(self, groupes: list[Groupe]) -> None:
        """Décharge les modèles et vide le cache. Sans attente : le gain se mesure au relevé suivant."""
        port = self._port
        self._lanceur(lambda: self._requete(port, "POST", "/free", '{"unload_models":true,"free_memory":true}'))

    def _interroger(self) -> None:
        for port in self.PORTS:
            reponse = self._requete(port, "GET", "/queue", None)
            if reponse is None:
                continue
            occupe = _file_non_vide(reponse)
            # ComfyUI qui apparaît : on ignore son passé, l'inactivité part de maintenant.
            if occupe or not self._present:
                self._derniere_activite = horloge.maintenant()
            self._port = port
            self._occupe = occupe
            self._present = True
            return
        self._present = False
        self._occupe = False


def _file_non_vide(texte: str) -> bool:
    """Réponse de /queue : {"queue_running": [...], "queue_pending": [...]}."""
    try:
        file = json.loads(texte)
    except ValueError:
        return False  # réponse inattendue : on ne conclut rien
    if not isinstance(file, dict):
        return False
    return sum(len(file.get(cle) or []) for cle in ("queue_running", "queue_pending")
               if isinstance(file.get(cle), list)) > 0


# --- Ollama ------------------------------------------------------------------------


class PiloteOllama(_PiloteHttp):
    """Ollama (modèles de langage en local, port 11434).

    Chaque modèle reste chargé le temps de son keep_alive (5 min par défaut, souvent réglé à
    plusieurs heures). Une demande de génération vide avec keep_alive à 0 le décharge tout de
    suite (FAQ Ollama « How do I unload a model ») ; GET /api/ps liste les modèles chargés.
    Ollama n'a pas de file d'attente consultable : son activité se lit au processeur.
    """

    nom = "Ollama"
    protection_si_occupe = "Ollama répond à une requête"
    PORT = 11434
    # Le serveur (« ollama ») et, selon la version, ses moteurs (« ollama_llama_server »).
    NOMS_PROCESSUS = ("ollama", "ollama_llama_server")
    ACTIVITE_RECENTE_MIN = 1  # occupé = a travaillé dans la dernière minute

    def __init__(self, inactivite_min: int = INACTIVITE_MIN_DEFAUT, requete: Requete = requete_locale,
                 lanceur: Lanceur = lancer_en_arriere_plan) -> None:
        super().__init__(inactivite_min, requete, lanceur)
        self._modeles: list[str] = []
        self._occupe = False
        self._derniere_activite = horloge.maintenant()

    @property
    def explication(self) -> str:
        return f"modèles déchargés après {self._inactivite_min} min sans requête"

    @property
    def est_occupe(self) -> bool:
        return self._occupe

    @property
    def peut_liberer(self) -> bool:
        return self._present and bool(self._modeles)

    @property
    def derniere_activite(self) -> datetime:
        return self._derniere_activite

    def est_concerne(self, g: Groupe) -> bool:
        return self._present and g.nom.lower() in self.NOMS_PROCESSUS

    def actualiser(self, groupes: list[Groupe], groupes_frais: bool) -> None:
        if groupes_frais:
            minutes = self.ACTIVITE_RECENTE_MIN * 60
            self._occupe = any(self.est_concerne(g) and g.inactivite.total_seconds() < minutes for g in groupes)
            if self._occupe:
                self._derniere_activite = horloge.maintenant()
        self._sonder()

    def liberer(self, groupes: list[Groupe]) -> None:
        """Décharge les modèles un par un, en arrière-plan."""
        modeles = list(self._modeles)

        def decharger() -> None:
            for modele in modeles:
                corps = json.dumps({"model": modele, "keep_alive": 0})
                self._requete(self.PORT, "POST", "/api/generate", corps)

        self._lanceur(decharger)

    def _interroger(self) -> None:
        reponse = self._requete(self.PORT, "GET", "/api/ps", None)
        self._present = reponse is not None
        self._modeles = [] if reponse is None else _modeles_charges(reponse)


def _modeles_charges(texte: str) -> list[str]:
    """Réponse de /api/ps : {"models": [{"name": "llama3.2:latest", ...}]}."""
    try:
        ps = json.loads(texte)
    except ValueError:
        return []
    liste = ps.get("models") if isinstance(ps, dict) else None
    if not isinstance(liste, list):
        return []
    return [m["name"] for m in liste if isinstance(m, dict) and isinstance(m.get("name"), str) and m["name"]]


# --- Démons Java -------------------------------------------------------------------


@dataclass
class _Demon:
    type: str
    releve: datetime
    derniere_activite: datetime
    temps_cpu_s: float = -1.0  # -1 : pas encore de mesure de référence
    octets: int = 0


class PiloteDemons(Pilote):
    """Démons de compilation Gradle et Kotlin.

    Après une compilation, ils restent en mémoire des heures (3 h par défaut pour Gradle),
    souvent 0,5 à 1,5 Go chacun. Un démon au repos ne contient aucun travail de l'utilisateur :
    la compilation suivante en relance un. On l'arrête donc sans question, comme
    « gradle --stop ». On le reconnaît à la classe principale de sa ligne de commande, jamais
    au seul nom « java », que portent aussi des applis (Minecraft, éditeurs). Son activité se
    mesure processus par processus : le groupe « java » peut mêler un démon endormi et une
    appli active.
    """

    nom = "Démons Java"
    une_liberation_par_repos = False  # un nouveau démon renaît à la compilation suivante
    taille_min_octets = TAILLE_MIN_LIBERATION_DEMONS_OCTETS
    NOMS_JAVA = ("java", "javaw")
    # Classe principale -> nom affiché : les points d'entrée documentés des deux démons.
    DEMONS = {
        "org.gradle.launcher.daemon.bootstrap.GradleDaemon": "Gradle",
        "org.jetbrains.kotlin.daemon.KotlinCompileDaemon": "Kotlin",
    }
    SEUIL_ACTIVITE = 0.01  # actif au-dessus de 1 % d'un cœur depuis le relevé précédent

    def __init__(self, inactivite_min: int = INACTIVITE_MIN_DEFAUT,
                 lire_ligne: Callable[[int], str | None] = lire_ligne_de_commande,
                 lire_cpu: Callable[[int], float | None] = lire_temps_cpu,
                 lire_octets: Callable[[int], int | None] = lire_memoire,
                 arreter: Callable[[int], bool] = arreter_processus) -> None:
        self._inactivite_min = inactivite_min
        self._lire_ligne = lire_ligne
        self._lire_cpu = lire_cpu
        self._lire_octets = lire_octets
        self._arreter = arreter
        self._demons: dict[int, _Demon] = {}
        self._autres_java: set[int] = set()  # ligne déjà lue : pas un démon
        self._explication = ""

    @property
    def explication(self) -> str:
        return self._explication

    @property
    def peut_liberer(self) -> bool:
        return bool(self._demons_au_repos())

    def octets_geres(self, groupes: list[Groupe]) -> int:
        return sum(d.octets for _, d in self._demons_au_repos())

    # est_concerne reste faux : le groupe « java » reste dégonflable et protégeable,
    # il peut contenir d'autres applis que les démons.

    def actualiser(self, groupes: list[Groupe], groupes_frais: bool) -> None:
        if not groupes_frais:
            return
        vivants: set[int] = set()
        for g in groupes:
            if g.nom.lower() not in self.NOMS_JAVA:
                continue
            for pid in g.pids:
                vivants.add(pid)
                self._suivre(pid)
        # Processus terminés : on oublie leurs pid, macOS les réattribuera.
        for pid in [p for p in self._demons if p not in vivants]:
            del self._demons[pid]
        self._autres_java &= vivants

    def liberer(self, groupes: list[Groupe]) -> None:
        arretes: list[str] = []
        for pid, demon in self._demons_au_repos():
            if not self._arreter(pid):
                continue
            arretes.append(demon.type)
            del self._demons[pid]
        pluriel = "démons arrêtés" if len(arretes) > 1 else "démon arrêté"
        types = ", ".join(dict.fromkeys(arretes))
        self._explication = f"{len(arretes)} {pluriel} ({types}), au repos depuis {self._inactivite_min} min"

    def _demons_au_repos(self) -> list[tuple[int, _Demon]]:
        limite = timedelta(minutes=self._inactivite_min)
        maintenant = horloge.maintenant()
        return [(p, d) for p, d in self._demons.items() if maintenant - d.derniere_activite >= limite]

    def _suivre(self, pid: int) -> None:
        if pid in self._autres_java:
            return
        demon = self._demons.get(pid)
        if demon is None:
            type_demon = self._type_de_demon(self._lire_ligne(pid))
            if type_demon is None:
                self._autres_java.add(pid)
                return
            # Premier relevé : on ignore son passé, le repos se compte à partir de maintenant.
            maintenant = horloge.maintenant()
            demon = _Demon(type=type_demon, releve=maintenant, derniere_activite=maintenant)
            self._demons[pid] = demon
        self._mesurer(pid, demon)

    def _mesurer(self, pid: int, demon: _Demon) -> None:
        cpu = self._lire_cpu(pid)
        if cpu is not None:
            maintenant = horloge.maintenant()
            intervalle = (maintenant - demon.releve).total_seconds()
            if demon.temps_cpu_s >= 0 and intervalle > 0 and (cpu - demon.temps_cpu_s) / intervalle > self.SEUIL_ACTIVITE:
                demon.derniere_activite = maintenant
            demon.temps_cpu_s = cpu
            demon.releve = maintenant
        octets = self._lire_octets(pid)
        if octets is not None:
            demon.octets = octets

    def _type_de_demon(self, ligne: str | None) -> str | None:
        if not ligne:
            return None
        for classe, type_demon in self.DEMONS.items():
            if classe in ligne:
                return type_demon
        return None


# --- Règle commune -----------------------------------------------------------------

MESURE_LIBERATION_S = 20  # déchargement et ramasse-miettes terminés
# Au-delà de 1 Go repris depuis la libération, les données ont été rechargées : on pourra relibérer.
RECHARGEMENT_OCTETS = 1024**3


@dataclass
class _Etat:
    pilote: Pilote
    libere: bool = False                        # libéré et pas réutilisé depuis
    avant_octets: int = 0
    apres_octets: int = 0
    mesure: datetime = field(default=datetime.max)  # quand mesurer la mémoire rendue
    reprise_vue: datetime = field(default=datetime.min)


class GestionPilotes:
    """Applique la même règle de libération à tous les pilotes (utilisé par l'arbitre)."""

    def __init__(self, *pilotes: Pilote, inactivite_min: int = INACTIVITE_MIN_DEFAUT) -> None:
        self._inactivite_min = inactivite_min
        self._etats = [_Etat(p) for p in pilotes]

    @classmethod
    def par_defaut(cls, inactivite_min: int = INACTIVITE_MIN_DEFAUT) -> GestionPilotes:
        """Les trois pilotes réels, branchés sur le réseau et psutil."""
        return cls(PiloteComfyUI(inactivite_min), PiloteOllama(inactivite_min), PiloteDemons(inactivite_min),
                   inactivite_min=inactivite_min)

    def suivre(self, groupes: list[Groupe], groupes_frais: bool) -> None:
        """À chaque relevé : actualise les pilotes, repère une reprise d'activité, note le gain mesuré."""
        for e in self._etats:
            e.pilote.actualiser(groupes, groupes_frais)
            if not groupes_frais:
                continue

            # Données rechargées : une activité a eu lieu, même si le pilote ne l'a pas vue passer.
            # Elle compte comme telle, sinon on relibérerait aussitôt.
            if e.libere and (e.pilote.est_occupe or e.pilote.octets_geres(groupes) > e.apres_octets + RECHARGEMENT_OCTETS):
                e.libere = False
                e.reprise_vue = horloge.maintenant()

            if horloge.maintenant() < e.mesure:
                continue
            e.mesure = datetime.max
            e.apres_octets = e.pilote.octets_geres(groupes)
            rendus = max(0, e.avant_octets - e.apres_octets)
            # explication reste en français : textes_journal reconnaît la ligne entière à l'affichage.
            journal.ecrire("Libéré", e.pilote.nom,
                           f"{textes.fr('JdRendus', fmt.go(rendus, 'fr'))}, {e.pilote.explication}")
            historique.gain("Pilote", e.pilote.nom, rendus, True)

    def liberer_au_repos(self, groupes: list[Groupe]) -> None:
        """Libère chaque pilote au repos. À n'appeler que si la mémoire est tendue."""
        for e in self._etats:
            if not self._est_au_repos(e, groupes):
                continue
            e.avant_octets = e.pilote.octets_geres(groupes)
            e.pilote.liberer(groupes)
            e.libere = e.pilote.une_liberation_par_repos
            e.mesure = horloge.maintenant() + timedelta(seconds=MESURE_LIBERATION_S)

    @property
    def travailleur(self) -> str | None:
        """Nom d'une appli pilotée qui travaille en ce moment, ou None (profil Création)."""
        return next((e.pilote.nom for e in self._etats if e.pilote.est_occupe), None)

    def proteger(self, groupes: list[Groupe]) -> None:
        """Une appli pilotée qui travaille compte comme un jeu : on n'y touche pas."""
        for e in self._etats:
            if not e.pilote.est_occupe:
                continue
            for g in groupes:
                if e.pilote.est_concerne(g):
                    g.protection = e.pilote.protection_si_occupe

    def gere(self, g: Groupe) -> bool:
        """Vrai si un pilote gère ce groupe : on n'en ferme pas les données sans passer par lui."""
        return any(e.pilote.est_concerne(g) for e in self._etats)

    def _est_au_repos(self, e: _Etat, groupes: list[Groupe]) -> bool:
        p = e.pilote
        if not p.peut_liberer or p.est_occupe or e.libere or e.mesure != datetime.max:
            return False
        derniere = max(p.derniere_activite, e.reprise_vue)
        if horloge.maintenant() - derniere < timedelta(minutes=self._inactivite_min):
            return False
        return p.octets_geres(groupes) >= p.taille_min_octets
