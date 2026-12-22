"""
Mesure du démarrage (cahier § 5.14, pendant de SuiviDemarrage.cs), faite par RamWatch lui-même.

RamWatch démarre avec la session : il connaît l'heure d'ouverture de session (sur Mac, la création
du processus Finder) et suit le Mac jusqu'à ce qu'il soit « calme » (processeur sous 15 % et disque
sous 20 % pendant 10 s). Ce temps est celui d'un Mac utilisable, pas le démarrage complet depuis
l'allumage : la page le dit. Aucun journal système, aucun droit d'administrateur.

Pendant les 2 premières minutes, le coût de chaque appli (mémoire, processeur moyen) est noté.
Si RamWatch a été lancé à la main longtemps après l'ouverture de session, rien n'est mesuré :
on garde la mesure précédente.

Fichier demarrage.json, mêmes champs que sous Windows : les 30 derniers démarrages, les coûts
du dernier, les entrées coupées depuis RamWatch (bilan « gagné depuis »), et la dernière fois que
RamWatch a vu tourner chaque appli (pour ne jamais dire « dormante » une appli qu'il a vue servir).
Sur Mac, la clé d'une appli vue est son paquet .app, à défaut le dossier de son exécutable.

Logique pure et fichiers : aucun import d'AppKit. La lecture des processus (psutil) est isolée
dans lire_processus_utilisateur.
"""

import json
import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path, PurePosixPath

from . import chemins, horloge, journal, textes
from .groupes import Groupe

NB_DEMARRAGES = 30
FENETRE_COUTS_S = 120      # coûts relevés sur les 2 premières minutes
CALME_PROCESSEUR = 15
CALME_DISQUE = 20
CALME_DUREE_S = 10
ABANDON_S = 600            # pas calme en 10 min : « plus de 10 min »
RETARD_MAX_S = 180         # RamWatch lancé plus tard : ce n'était pas un démarrage
VUES_JOURS = 180
ECRITURE_VUES = timedelta(hours=1)
NOM_FICHIER = "demarrage.json"
FORMAT_DATE = "%Y-%m-%dT%H:%M:%S"

INCONNUE = datetime.min    # date inconnue, comme DateTime.MinValue sous Windows
FINDER = "/System/Library/CoreServices/Finder.app/Contents/MacOS/Finder"

PAS_ENCORE_TROUVE = -2     # secondes : le calme n'a pas encore été trouvé
ABANDONNE = -1             # secondes : pas calme en 10 min


@dataclass
class ProcessusDate:
    """Un processus tel que le voient le démarrage et les éléments d'ouverture : chemin et naissance."""

    chemin: str
    creation: datetime


@dataclass
class MesureDemarrage:
    date: datetime           # ouverture de session
    secondes: int            # jusqu'au calme ; -1 si le Mac n'a pas été calme en 10 min


@dataclass
class CoutDemarrage:
    octets: int              # mémoire à la fin de la fenêtre de mesure
    processeur: float        # occupation moyenne, en % de tout le processeur


@dataclass
class Desactivation:
    cle: str
    libelle: str
    date: datetime
    octets: int              # coût mesuré au moment de couper : la mémoire rendue


@dataclass
class DonneesDemarrage:
    demarrages: list[MesureDemarrage] = field(default_factory=list)
    couts: dict[str, CoutDemarrage] = field(default_factory=dict)       # par nom de groupe
    date_couts: datetime = INCONNUE
    desactivations: list[Desactivation] = field(default_factory=list)
    vues: dict[str, datetime] = field(default_factory=dict)             # paquet ou dossier d'appli -> dernière vue
    temoin_depuis: datetime = INCONNUE   # premier lancement : depuis quand RamWatch note les applis vues


@dataclass
class GainDemarrage:
    """Bilan « gagné depuis » : ce qu'a rendu la dernière entrée coupée depuis RamWatch."""

    libelle: str
    octets: int
    secondes: int            # 0 si le démarrage n'a pas raccourci (ou pas encore assez de mesures)


def chemin() -> Path:
    return chemins.fichier(NOM_FICHIER)


# --- Règles pures (testées) ---------------------------------------------------------------

def paquet_app(programme: str) -> str:
    """Le .app qui contient ce chemin (le plus extérieur), ou « » si ce n'en est pas un."""
    if programme.endswith(".app"):
        return programme
    position = programme.find(".app/")
    return programme[:position + 4] if position >= 0 else ""


def chemin_correspond(chemin_processus: str, programme: str) -> bool:
    """Vrai si ce processus appartient à l'entrée de démarrage de ce programme.

    Un processus se rattache par son exécutable : le même fichier, ou n'importe quel fichier du
    paquet .app de l'entrée (Chrome lance ses assistants depuis son propre paquet). La casse est
    ignorée : le volume d'un Mac l'est par défaut.
    """
    if not chemin_processus or not programme:
        return False
    p, e = chemin_processus.casefold(), programme.casefold()
    if p == e:
        return True
    paquet = paquet_app(e)
    return bool(paquet) and (p == paquet or p.startswith(paquet + "/"))


def ouverture_de_session(processus: list[ProcessusDate]) -> datetime | None:
    """Heure d'ouverture de session : la plus ancienne création d'un processus Finder, ou None.

    Le Finder est lancé par la session elle-même, avant toute appli ouverte au démarrage. La liste
    arrive en paramètre pour qu'on puisse la fabriquer dans les tests ; si le Finder a été relancé
    après un plantage, le plus ancien reste celui de la session.
    """
    creations = [p.creation for p in processus if p.chemin == FINDER]
    return min(creations) if creations else None


def gain(d: DonneesDemarrage) -> GainDemarrage | None:
    """Gain de la dernière coupure suivie d'au moins un démarrage mesuré, ou None.

    Les secondes comparent la moyenne des démarrages d'avant (10 au plus) à ceux d'après ;
    un démarrage plus lent n'est jamais présenté comme un gain.
    """
    if not d.desactivations:
        return None
    derniere = max(d.desactivations, key=lambda x: x.date)
    avant = [m.secondes for m in d.demarrages if m.date < derniere.date and m.secondes >= 0]
    apres = [m.secondes for m in d.demarrages if m.date > derniere.date and m.secondes >= 0]
    if not apres:
        return None  # pas encore redémarré : rien de constaté
    secondes = 0 if not avant else round(sum(avant[-10:]) / len(avant[-10:]) - sum(apres) / len(apres))
    return GainDemarrage(derniere.libelle, derniere.octets, max(0, secondes))


def niveau_processeur(pourcent: float) -> str:
    """Niveau du processeur moyen pendant le démarrage : « élevé », « moyen » ou « faible ».

    Toujours en français, parce que la page compare cette valeur ; nom_niveau la redit à l'écran.
    """
    return "élevé" if pourcent >= 8 else "moyen" if pourcent >= 2 else "faible"


_CLES_NIVEAU = {"élevé": "SuiNiveauEleve", "moyen": "SuiNiveauMoyen", "faible": "SuiNiveauFaible"}


def nom_niveau(niveau: str) -> str:
    """Un niveau rendu par niveau_processeur, dans la langue affichée."""
    return textes.t(_CLES_NIVEAU[niveau])


# --- Lecture des processus (seule partie qui touche au système) -----------------------------

def lire_processus_utilisateur() -> list[ProcessusDate]:
    """Processus de l'utilisateur avec leur chemin et leur date de naissance, lus par psutil.

    Un processus qui disparaît ou refuse d'être lu est ignoré : ce n'est jamais fatal.
    """
    import psutil  # import tardif : seul ce lecteur a besoin du système

    mon_uid = os.getuid() if hasattr(os, "getuid") else None
    lus = []
    for p in psutil.process_iter(["exe", "create_time", "uids"]):
        info = p.info
        if not info.get("exe") or not info.get("create_time"):
            continue
        if mon_uid is not None and info.get("uids") is not None and info["uids"].real != mon_uid:
            continue
        lus.append(ProcessusDate(info["exe"], datetime.fromtimestamp(info["create_time"])))
    return lus


# --- Le suivi -------------------------------------------------------------------------------

class SuiviDemarrage:
    def __init__(self, ouverture: datetime | None, maintenant: datetime | None = None, nb_coeurs: int | None = None) -> None:
        """ouverture : heure d'ouverture de session, None si inconnue (alors rien n'est mesuré)."""
        maintenant = maintenant or horloge.maintenant()
        self._donnees = _charger()
        if self._donnees.temoin_depuis == INCONNUE:
            self._donnees.temoin_depuis = maintenant
        self._ouverture = ouverture
        self._nb_coeurs = nb_coeurs or os.cpu_count() or 1
        self._mesure_en_cours = ouverture is not None and (maintenant - ouverture).total_seconds() <= RETARD_MAX_S
        self._couts_faits = False
        self._calme_depuis: datetime | None = None
        self._secondes = PAS_ENCORE_TROUVE
        self._somme_coeurs: dict[str, float] = {}
        self._octets: dict[str, int] = {}
        self._nb_echantillons = 0
        self._ecriture_vues = INCONNUE
        self._vues_modifiees = False

    @property
    def donnees(self) -> DonneesDemarrage:
        return self._donnees

    @property
    def mesure_en_cours(self) -> bool:
        return self._mesure_en_cours

    def relever(self, processeur: int, disque: float, groupes: list[Groupe] | None, groupes_frais: bool) -> None:
        """Un relevé (toutes les 5 s). disque : % d'occupation du disque, -1 si inconnu."""
        maintenant = horloge.maintenant()
        if groupes_frais and groupes:
            self._noter_vues(groupes, maintenant)
        if not self._mesure_en_cours:
            return
        ecoule = (maintenant - self._ouverture).total_seconds()

        # Coûts : moyenne du processeur et dernière mémoire vue, par appli, sur la fenêtre.
        if not self._couts_faits and groupes_frais and groupes and ecoule <= FENETRE_COUTS_S:
            self._nb_echantillons += 1
            for g in groupes:
                self._somme_coeurs[g.nom] = self._somme_coeurs.get(g.nom, 0.0) + g.coeurs
                self._octets[g.nom] = g.octets
        if not self._couts_faits and ecoule > FENETRE_COUTS_S:
            self._finir_couts(maintenant)

        # Calme : processeur et disque bas, tenus 10 s. Un disque inconnu ne retient pas la mesure.
        if self._secondes == PAS_ENCORE_TROUVE:
            calme = processeur < CALME_PROCESSEUR and (disque < 0 or disque < CALME_DISQUE)
            if not calme:
                self._calme_depuis = None
            elif self._calme_depuis is None:
                self._calme_depuis = maintenant
            if self._calme_depuis is not None and (maintenant - self._calme_depuis).total_seconds() >= CALME_DUREE_S:
                self._secondes = max(0, round((self._calme_depuis - self._ouverture).total_seconds()))
            elif ecoule > ABANDON_S:
                self._secondes = ABANDONNE

        # On n'enregistre qu'une fois les coûts finis : le démarrage et ses coûts vont ensemble.
        if self._secondes != PAS_ENCORE_TROUVE and self._couts_faits:
            self._mesure_en_cours = False
            self._donnees.demarrages.append(MesureDemarrage(self._ouverture, self._secondes))
            del self._donnees.demarrages[:-NB_DEMARRAGES]
            journal.ecrire("Démarrage", "macOS",
                           textes.fr("JdMacPasCalme") if self._secondes < 0 else textes.fr("JdMacUtilisable", self._secondes))
            self._enregistrer()

    def _finir_couts(self, maintenant: datetime) -> None:
        self._couts_faits = True
        if self._nb_echantillons == 0:
            return  # aucun échantillon frais : on garde les coûts précédents
        self._donnees.couts = {
            nom: CoutDemarrage(octets, 100.0 * self._somme_coeurs[nom] / self._nb_echantillons / self._nb_coeurs)
            for nom, octets in self._octets.items()
        }
        self._donnees.date_couts = maintenant

    def noter_desactivation(self, cle: str, libelle: str, octets: int) -> None:
        """Note qu'une entrée vient d'être coupée depuis RamWatch, avec ce qu'elle coûtait."""
        self._donnees.desactivations = [d for d in self._donnees.desactivations if d.cle != cle]
        self._donnees.desactivations.append(Desactivation(cle, libelle, horloge.maintenant(), octets))
        self._enregistrer()

    def noter_reactivation(self, cle: str) -> None:
        """Une entrée remise au démarrage n'a plus rien rendu."""
        restantes = [d for d in self._donnees.desactivations if d.cle != cle]
        if len(restantes) != len(self._donnees.desactivations):
            self._donnees.desactivations = restantes
            self._enregistrer()

    # --- Vues des applis ---

    def derniere_vue(self, dossier: str) -> datetime:
        """Dernière fois que RamWatch a vu tourner une appli de ce paquet ou de ce dossier (sous-dossiers compris)."""
        base = dossier.rstrip("/").casefold()
        vue = INCONNUE
        for cle, quand in self._donnees.vues.items():
            k = cle.casefold()
            if (k == base or k.startswith(base + "/")) and quand > vue:
                vue = quand
        return vue

    def _noter_vues(self, groupes: list[Groupe], maintenant: datetime) -> None:
        for g in groupes:
            cle = g.bundle or (str(PurePosixPath(g.chemin).parent) if g.chemin else "")
            if not cle or cle == ".":
                continue
            avant = self._donnees.vues.get(cle)
            if avant is not None and avant.date() == maintenant.date():
                continue
            self._donnees.vues[cle] = maintenant
            self._vues_modifiees = True
        # Une écriture par heure au plus : un jour de précision suffit pour un seuil de 90 jours.
        if self._vues_modifiees and maintenant - self._ecriture_vues >= ECRITURE_VUES:
            vieux = [k for k, v in self._donnees.vues.items() if (maintenant - v).total_seconds() > VUES_JOURS * 86400]
            for k in vieux:
                del self._donnees.vues[k]
            self._ecriture_vues = maintenant
            self._vues_modifiees = False
            self._enregistrer()

    # --- Fichier ---

    def _enregistrer(self) -> None:
        try:
            temporaire = chemin().with_name(NOM_FICHIER + ".tmp")
            temporaire.write_text(json.dumps(_vers_json(self._donnees), ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(temporaire, chemin())  # remplacé d'un bloc : jamais de fichier à moitié écrit
        except OSError:
            pass  # disque plein ou fichier pris : on réessaiera au prochain enregistrement


def _date(valeur: datetime) -> str:
    return valeur.isoformat(timespec="seconds")


def _vers_json(d: DonneesDemarrage) -> dict:
    return {
        "Demarrages": [{"Date": _date(m.date), "Secondes": m.secondes} for m in d.demarrages],
        "Couts": {nom: {"Octets": c.octets, "Processeur": c.processeur} for nom, c in d.couts.items()},
        "DateCouts": _date(d.date_couts),
        "Desactivations": [{"Cle": x.cle, "Libelle": x.libelle, "Date": _date(x.date), "Octets": x.octets}
                           for x in d.desactivations],
        "Vues": {k: _date(v) for k, v in d.vues.items()},
        "TemoinDepuis": _date(d.temoin_depuis),
    }


def _charger() -> DonneesDemarrage:
    fichier = chemin()
    if not fichier.exists():
        return DonneesDemarrage()
    try:
        brut = json.loads(fichier.read_text(encoding="utf-8"))
        return DonneesDemarrage(
            demarrages=[MesureDemarrage(datetime.fromisoformat(m["Date"]), int(m["Secondes"]))
                        for m in brut.get("Demarrages") or []],
            couts={nom: CoutDemarrage(int(c["Octets"]), float(c["Processeur"])) for nom, c in (brut.get("Couts") or {}).items()},
            date_couts=datetime.fromisoformat(brut.get("DateCouts") or _date(INCONNUE)),
            desactivations=[Desactivation(x["Cle"], x["Libelle"], datetime.fromisoformat(x["Date"]), int(x["Octets"]))
                            for x in brut.get("Desactivations") or []],
            vues={k: datetime.fromisoformat(v) for k, v in (brut.get("Vues") or {}).items()},
            temoin_depuis=datetime.fromisoformat(brut.get("TemoinDepuis") or _date(INCONNUE)),
        )
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        # Fichier abîmé : on repart de zéro plutôt que d'empêcher RamWatch de démarrer.
        return DonneesDemarrage()
