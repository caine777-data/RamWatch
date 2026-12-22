"""
Ce qui s'ouvre avec la session (cahier § 5.14, pendant de EntreesDemarrage.cs) : lecture et interrupteur.

Trois sortes d'entrées, parce que macOS ne range pas tout au même endroit :
- « agent de votre session » : les .plist de ~/Library/LaunchAgents. Seuls ceux-là ont un
  interrupteur, par `launchctl disable|enable gui/<uid>/<label>` : réversible, n'arrête pas ce qui
  tourne, vaut à la connexion suivante. Le .plist n'est JAMAIS déplacé, modifié ni supprimé.
- « agent installé pour tous les comptes » : /Library/LaunchAgents, listés sans interrupteur
  (il faudrait des droits d'administrateur : la page ouvrira les Réglages).
- « élément d'ouverture » : macOS ne laisse pas lire la liste des éléments d'ouverture de
  l'utilisateur. On montre donc les applis dont un processus est né dans les 60 s après l'ouverture
  de session et qu'aucun agent n'explique. Même remarque : pas d'interrupteur, les Réglages.

L'état « désactivé » vient de `launchctl print-disabled gui/<uid>` ; l'analyse du texte est pure.
Les commandes passent par un exécuteur injectable (défaut subprocess.run) : les tests n'appellent
jamais launchctl. Aucun import d'AppKit : le module s'importe aussi sous Windows.
"""

import os
import plistlib
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from xml.parsers.expat import ExpatError

from . import demarrage, journal, textes
from .suivi_demarrage import ProcessusDate, chemin_correspond, lire_processus_utilisateur, ouverture_de_session, paquet_app

Executeur = Callable[..., "subprocess.CompletedProcess[str]"]

DELAI_COMMANDE_S = 15
FENETRE_OUVERTURE_S = 60   # un élément d'ouverture naît dans la minute qui suit la session
DOSSIER_AGENTS_MACHINE = Path("/Library/LaunchAgents")
DOSSIERS_APPLIS = (Path("/Applications"), Path.home() / "Applications")

# Ce qu'on ne propose jamais de couper (cadrage § 3). Repérés par le préfixe du label ou de
# l'identifiant du paquet, qui suit une règle sur Mac contrairement aux noms d'entrées de Windows.
PREFIXES_SECURITE = (
    "com.kaspersky.", "com.bitdefender.", "com.eset.", "com.sophos.", "com.malwarebytes.", "com.crowdstrike.",
    "com.objective-see.", "com.avast.", "com.avg.", "com.norton.", "com.symantec.", "com.mcafee.",
    "com.trendmicro.", "com.intego.",
)
# Mêmes éditeurs de pilotes que sous Windows (nvidia, realtek, intel, amd, synaptics, elan, dolby, conexant, waves).
PREFIXES_PILOTES = (
    "com.nvidia.", "com.realtek.", "com.intel.", "com.amd.", "com.synaptics.", "com.elan.", "com.dolby.",
    "com.conexant.", "com.waves.",
)
PREFIXE_APPLE = "com.apple."
CHEMINS_SYSTEME = ("/system/", "/usr/libexec/", "/usr/sbin/", "/usr/bin/", "/bin/", "/sbin/", "/library/apple/")
RACINES_EDITEUR = {"com", "org", "fr", "io", "net", "de", "co", "app"}

PROTECTION_RAMWATCH = "RamWatch mesure votre démarrage"
PROTECTION_MACOS = "composant de macOS"
PROTECTION_SECURITE = "pilote ou sécurité"
# Les valeurs ci-dessus restent en français (le code les compare) ; ces clés les redisent à l'écran.
_CLES_PROTECTION = {PROTECTION_RAMWATCH: "MacEntProtegeRamWatch", PROTECTION_MACOS: "MacEntProtegeMacos",
                    PROTECTION_SECURITE: "EntProtegePilote"}


class Source(Enum):
    AGENT_UTILISATEUR = "agent de votre session"
    AGENT_MACHINE = "agent installé pour tous les comptes"
    ELEMENT_OUVERTURE = "élément d'ouverture"

    @property
    def nom(self) -> str:
        """L'origine dans la langue affichée."""
        return textes.t(_CLES_SOURCE[self.name])


_CLES_SOURCE = {"AGENT_UTILISATEUR": "MacEntAgentSession", "AGENT_MACHINE": "MacEntAgentMachine",
                "ELEMENT_OUVERTURE": "MacEntElementOuverture"}


@dataclass
class EntreeDemarrage:
    cle: str                      # identifiant stable : source et label (ou paquet)
    nom: str                      # label de l'agent, ou nom du paquet .app
    libelle: str                  # nom lisible
    editeur: str                  # déduit du label, ou ""
    chemin: str                   # programme lancé, paquet .app pour un élément d'ouverture, ou ""
    source: Source
    actif: bool = True
    protection: str | None = None  # raison de ne pas y toucher (macOS, sécurité, RamWatch), ou None
    plist: Path | None = None      # le .plist de l'agent : lu, jamais modifié
    identifiant: str = ""          # identifiant du paquet d'un élément d'ouverture (vide pour un agent)

    @property
    def nom_protection(self) -> str:
        """La raison de protéger dans la langue affichée, ou "" si l'entrée ne l'est pas."""
        return textes.t(_CLES_PROTECTION[self.protection]) if self.protection else ""

    @property
    def modifiable(self) -> bool:
        """Vrai si RamWatch peut basculer l'entrée lui-même (agent de la session, non protégé)."""
        return self.protection is None and self.source is Source.AGENT_UTILISATEUR

    @property
    def ouvre_reglages(self) -> bool:
        """Vrai si le bouton de la page doit ouvrir les Réglages (ni interrupteur, ni « protégé »)."""
        return self.protection is None and self.source is not Source.AGENT_UTILISATEUR


# --- Règles pures (testées) -----------------------------------------------------------------

_LIGNE_ETAT = re.compile(r'^\s*"([^"]+)"\s*=>\s*(\w+)\s*;?\s*$')


def analyser_print_disabled(texte: str) -> dict[str, bool]:
    """Lit la sortie de `launchctl print-disabled gui/<uid>` : label -> True si désactivé.

    Formes récentes : `"label" => disabled` / `=> enabled`. Anciennes : `=> true` (désactivé)
    et `=> false`. Les lignes qu'on ne comprend pas sont ignorées ; un label absent est actif.
    """
    etats: dict[str, bool] = {}
    for ligne in texte.splitlines():
        trouve = _LIGNE_ETAT.match(ligne)
        if not trouve:
            continue
        valeur = trouve.group(2).lower()
        if valeur in ("disabled", "true"):
            etats[trouve.group(1)] = True
        elif valeur in ("enabled", "false"):
            etats[trouve.group(1)] = False
    return etats


def protection(label: str, chemin: str = "", identifiant: str = "") -> str | None:
    """Raison de protéger une entrée, ou None. Label, programme et identifiant du paquet sont tous regardés."""
    noms = [x.casefold() for x in (label, identifiant) if x]
    c = (chemin or "").casefold()
    if demarrage.LABEL.casefold() in noms or "/ramwatch.app/" in c or c.endswith("/ramwatch"):
        return PROTECTION_RAMWATCH
    if any(n.startswith(PREFIXE_APPLE) for n in noms) or any(c.startswith(p) for p in CHEMINS_SYSTEME):
        return PROTECTION_MACOS
    if any(n.startswith(PREFIXES_SECURITE + PREFIXES_PILOTES) for n in noms):
        return PROTECTION_SECURITE
    return None


def lisible(nom: str) -> str:
    """« IntelArcSoftware » devient « Intel Arc Software » : les noms de paquets collent les mots."""
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", nom or "")


def editeur_depuis_identifiant(identifiant: str) -> str:
    """« com.dropbox.client » devient « Dropbox » ; « » si l'identifiant ne suit pas la forme habituelle."""
    morceaux = (identifiant or "").split(".")
    if len(morceaux) >= 3 and morceaux[0].lower() in RACINES_EDITEUR and morceaux[1]:
        return morceaux[1].capitalize()
    return ""


def _libelle(label: str, programme: str) -> str:
    """Nom lisible d'un agent : le paquet .app de son programme, sinon son fichier, sinon la fin du label."""
    paquet = paquet_app(programme)
    if paquet:
        return Path(paquet).stem
    if programme:
        return Path(programme).name
    return lisible(label.rsplit(".", 1)[-1])


def lire_identifiant_paquet(paquet: str) -> str:
    """CFBundleIdentifier du .app (vide si illisible), lu dans son Info.plist."""
    try:
        with open(Path(paquet) / "Contents" / "Info.plist", "rb") as f:
            return str(plistlib.load(f).get("CFBundleIdentifier", ""))
    except (OSError, plistlib.InvalidFileException, ExpatError, ValueError):
        return ""


def elements_ouverture(processus: list[ProcessusDate], ouverture: datetime | None, agents: list[EntreeDemarrage],
                       dossiers_applis: tuple[Path, ...] | None = None,
                       lire_identifiant: Callable[[str], str] = lire_identifiant_paquet) -> list[EntreeDemarrage]:
    """Applis ouvertes avec la session sans qu'aucun agent l'explique (fonction pure, sauf lire_identifiant).

    Retenue : un processus d'un .app rangé dans /Applications ou ~/Applications (un sous-dossier
    toléré), né entre 0 et 60 s après l'ouverture de session, qu'aucun agent des deux premières
    sortes ne lance. Une appli lancée à la main plus tard est écartée par la fenêtre de 60 s.
    """
    if ouverture is None:
        return []
    racines = [d.as_posix().rstrip("/") + "/" for d in (dossiers_applis or DOSSIERS_APPLIS)]
    programmes = [a.chemin for a in agents if a.chemin]
    retenus: dict[str, EntreeDemarrage] = {}
    for p in sorted(processus, key=lambda x: x.creation):
        ecart = (p.creation - ouverture).total_seconds()
        paquet = paquet_app(p.chemin)
        if not paquet or paquet in retenus or not 0 <= ecart <= FENETRE_OUVERTURE_S:
            continue
        racine = next((r for r in racines if paquet.startswith(r)), None)
        if racine is None or paquet[len(racine):].count("/") > 1:
            continue  # hors des dossiers d'applis, ou plus profond qu'un sous-dossier
        if any(chemin_correspond(p.chemin, prog) or chemin_correspond(paquet, prog) for prog in programmes):
            continue
        identifiant = lire_identifiant(paquet)
        nom = Path(paquet).stem
        retenus[paquet] = EntreeDemarrage(
            cle=f"{Source.ELEMENT_OUVERTURE.name}|{paquet}", nom=nom, libelle=nom,
            editeur=editeur_depuis_identifiant(identifiant), chemin=paquet, source=Source.ELEMENT_OUVERTURE, actif=True,
            protection=protection(identifiant, paquet, identifiant), identifiant=identifiant)
    return list(retenus.values())


# --- Commandes ------------------------------------------------------------------------------

def lancer_commande(executeur: Executeur | None, commande: list[str], delai: float = DELAI_COMMANDE_S,
                    env: dict[str, str] | None = None) -> "subprocess.CompletedProcess[str] | None":
    """Lance une commande par l'exécuteur ; None si elle n'a pas pu partir ou a dépassé le délai.

    Jamais de shell : la commande est une liste. Les commandes de RamWatch
    (launchctl, mdls, osascript, pip, npm) passent toutes par ici, ce qui permet de les remplacer
    par un faux exécuteur dans les tests.
    """
    lancer = executeur or subprocess.run
    options: dict = {"capture_output": True, "text": True, "encoding": "utf-8", "errors": "replace",
                     "timeout": delai, "check": False}
    if env is not None:
        options["env"] = env
    try:
        return lancer(commande, **options)
    except (OSError, subprocess.TimeoutExpired):
        return None


def _uid(uid: int | None) -> int:
    return os.getuid() if uid is None else uid


def lire_etats_desactives(executeur: Executeur | None = None, uid: int | None = None) -> dict[str, bool]:
    """États « désactivé » des agents de la session. Vide si launchctl ne répond pas : tout est alors actif."""
    resultat = lancer_commande(executeur, ["launchctl", "print-disabled", f"gui/{_uid(uid)}"])
    if resultat is None or resultat.returncode != 0:
        return {}
    return analyser_print_disabled(resultat.stdout or "")


# --- Lecture des sources --------------------------------------------------------------------

def _lire_agents(dossier: Path, source: Source, desactives: dict[str, bool]) -> list[EntreeDemarrage]:
    """Les agents d'un dossier qui se lancent à l'ouverture de session. Un .plist illisible est sauté."""
    try:
        fichiers = sorted(dossier.glob("*.plist"))
    except OSError:
        return []
    entrees = []
    for fichier in fichiers:
        try:
            with open(fichier, "rb") as f:
                contenu = plistlib.load(f)
        except (OSError, plistlib.InvalidFileException, ExpatError, ValueError):
            continue
        if not isinstance(contenu, dict) or not contenu.get("RunAtLoad"):
            continue
        label = contenu.get("Label")
        label = label if isinstance(label, str) and label else fichier.stem
        arguments = contenu.get("ProgramArguments")
        programme = contenu.get("Program") or (arguments[0] if isinstance(arguments, list) and arguments else "")
        programme = programme if isinstance(programme, str) else ""
        entrees.append(EntreeDemarrage(
            cle=f"{source.name}|{label}", nom=label, libelle=_libelle(label, programme),
            editeur=editeur_depuis_identifiant(label), chemin=programme, source=source,
            actif=not desactives.get(label, False), protection=protection(label, programme), plist=fichier))
    return entrees


def lire(dossier_utilisateur: Path | None = None, dossier_machine: Path | None = None,
         dossiers_applis: tuple[Path, ...] | None = None, processus: list[ProcessusDate] | None = None,
         ouverture: datetime | None = None, executeur: Executeur | None = None, uid: int | None = None,
         lire_identifiant: Callable[[str], str] = lire_identifiant_paquet) -> list[EntreeDemarrage]:
    """Toutes les entrées, actives ou non. Une source illisible est sautée, jamais fatale.

    Les dossiers et les processus se passent en paramètre pour les tests. Sans processus fournis,
    ils sont lus sur le Mac (psutil), et l'ouverture de session vient du Finder.
    """
    desactives = lire_etats_desactives(executeur, uid)
    agents = _lire_agents(dossier_utilisateur or Path.home() / "Library" / "LaunchAgents", Source.AGENT_UTILISATEUR, desactives)
    agents += _lire_agents(dossier_machine or DOSSIER_AGENTS_MACHINE, Source.AGENT_MACHINE, desactives)
    if processus is None:
        processus = lire_processus_utilisateur()
    if ouverture is None:
        ouverture = ouverture_de_session(processus)
    return agents + elements_ouverture(processus, ouverture, agents, dossiers_applis, lire_identifiant)


def basculer(entree: EntreeDemarrage, actif: bool, executeur: Executeur | None = None, uid: int | None = None) -> bool:
    """Active ou désactive un agent de la session par launchctl, sans toucher à son .plist.

    La bascule est réversible ici comme dans Réglages Système. Rend False si l'entrée n'est pas
    modifiable ou si launchctl refuse ; l'interrupteur reste alors où il était.
    """
    if not entree.modifiable:
        return False
    verbe = "enable" if actif else "disable"
    resultat = lancer_commande(executeur, ["launchctl", verbe, f"gui/{_uid(uid)}/{entree.nom}"])
    if resultat is None or resultat.returncode != 0:
        journal.ecrire("Démarrage", entree.libelle, textes.fr("JdMacEntreeRefusee"))
        return False
    entree.actif = actif
    journal.ecrire("Démarrage", entree.libelle, textes.fr("JdEntreeRemise" if actif else "JdMacEntreeRetiree"))
    return True
