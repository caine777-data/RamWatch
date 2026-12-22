"""
Ménage du disque (cahier § 5.15, pendant de MenageDisque.cs) : ce qui peut partir sans risque,
mesuré, puis libéré.

Règle d'or du cadrage : RamWatch ne supprime jamais un fichier lui-même. La corbeille est vidée
par le Finder (osascript), les caches de pip et de npm par pip et npm (ils savent ce qui est sûr),
les recommandations de macOS par les Réglages, les vieux téléchargements par l'utilisateur : la
page ouvre le dossier dans le Finder et ne touche à rien. Pas de catégorie « temporaires » sur
Mac : macOS nettoie le sien.

La place récupérée est mesurée, jamais estimée : taille avant et après chaque ménage.

Une appli lancée par le Finder n'a que le PATH /usr/bin:/bin:/usr/sbin:/sbin : python3 et npm
sont donc cherchés dans les dossiers habituels (Homebrew, pyenv, nvm...), sans dépendre du PATH.
/usr/bin/python3 n'est utilisé que si les outils de développement sont installés (sinon macOS
ouvrirait une fenêtre d'installation à l'appel). Toutes les commandes passent par un exécuteur
injectable : les tests ne lancent ni osascript, ni pip, ni npm. Aucun import d'AppKit.
"""

import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path

from . import horloge, journal, textes, veilleur_disque
from .entrees_demarrage import Executeur, lancer_commande
from .veilleur_disque import SF_DATALESS, taille

JOURS_TELECHARGEMENTS = 90
DELAI_OUTIL_S = 120          # même patience que Windows pour pip et npm
OUTIL_MANQUANT = -1          # rendu par executer quand l'outil de la catégorie est introuvable
URL_STOCKAGE = "x-apple.systempreferences:com.apple.settings.Storage"
COMMANDE_CORBEILLE = ["osascript", "-e", 'tell application "Finder" to empty trash']
PYTHON_SYSTEME = "/usr/bin/python3"
RACINES_OUTILS = (
    Path("/opt/homebrew/bin"), Path("/usr/local/bin"),
    Path("/Library/Frameworks/Python.framework/Versions/Current/bin"),
)
PATH_MINIMAL = "/usr/bin:/bin:/usr/sbin:/sbin"
# Seules catégories que RamWatch vide, donc seules à entrer au journal.
_NOMS_AU_JOURNAL = {"corbeille": "JaMenCorbeille", "pip": "JaMenPip", "npm": "JaMenNpm"}


class ActionMenage(Enum):
    RAMWATCH_VIDE = "vider par le Finder"       # corbeille : après confirmation sur la ligne
    OUTIL_OFFICIEL = "outil officiel"            # pip, npm
    REGLAGES = "Réglages Système"                # recommandations de macOS
    MONTRER_DANS_FINDER = "montrer dans le Finder"
    AUCUNE = "aucune"                            # outil introuvable : rien à proposer


@dataclass
class CategorieMenage:
    id: str
    nom: str
    explication: str
    bouton: str
    action: ActionMenage
    dossier: str = ""
    octets: int | None = 0                # None : taille inconnue (illisible, ou que seul macOS connaît)
    outil: str | None = None              # chemin de python3 ou de npm pour les catégories pip et npm
    outil_introuvable: str | None = None  # « pip » ou « npm » quand l'outil manque : la page le dit, sans bouton


# --- Mesure -----------------------------------------------------------------------------------

def taille_dossier(dossier: str | Path, avant: datetime | None = None,
                   lire_stat: Callable[[str], os.stat_result] = os.lstat) -> int | None:
    """Octets des fichiers du dossier (sous-dossiers compris), 0 s'il n'existe pas, None s'il est illisible.

    avant : ne compter que les fichiers modifiés ET arrivés avant cette date. Un fichier téléchargé
    garde parfois la date de modification du serveur ; la date de création (st_birthtime) est celle
    de son arrivée sur ce Mac. Les liens ne sont pas suivis, les fichiers restés dans iCloud pas comptés.
    lire_stat est injectable : les tests ne peuvent pas fixer la date de création d'un fichier.
    """
    limite = avant.timestamp() if avant else None
    total = 0
    pile = [str(dossier)]
    racine = True
    while pile:
        courant = pile.pop()
        try:
            with os.scandir(courant) as contenu:
                for entree in contenu:
                    try:
                        if entree.is_symlink():
                            continue
                        if entree.is_dir(follow_symlinks=False):
                            pile.append(entree.path)
                            continue
                        infos = lire_stat(entree.path)
                    except OSError:
                        continue
                    if getattr(infos, "st_flags", 0) & SF_DATALESS:
                        continue
                    arrivee = getattr(infos, "st_birthtime", infos.st_mtime)
                    if limite is None or (infos.st_mtime < limite and arrivee < limite):
                        total += infos.st_size
        except (FileNotFoundError, NotADirectoryError):
            if racine:
                return 0
        except OSError:
            if racine:
                return None  # dossier de premier niveau fermé (corbeille protégée) : taille inconnue
        racine = False
    return total


def _version(nom: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", nom))


def dossiers_outils(accueil: Path, racines: tuple[Path, ...] = RACINES_OUTILS) -> list[Path]:
    """Dossiers où chercher python3 et npm, dans l'ordre : Homebrew, /usr/local, Python.org, pyenv, nvm (le plus récent)."""
    dossiers = [*racines, accueil / ".pyenv" / "shims"]
    nvm = accueil / ".nvm" / "versions" / "node"
    try:
        versions = sorted((v for v in nvm.iterdir() if (v / "bin").is_dir()), key=lambda v: _version(v.name), reverse=True)
    except OSError:
        versions = []
    if versions:
        dossiers.append(versions[0] / "bin")
    return dossiers


def trouver_outil(nom: str, accueil: Path, racines: tuple[Path, ...] = RACINES_OUTILS, executeur: Executeur | None = None,
                  python_systeme: str = PYTHON_SYSTEME) -> str | None:
    """Chemin complet de l'outil (« python3 » ou « npm »), sans dépendre du PATH ; None s'il est introuvable."""
    for dossier in dossiers_outils(accueil, racines):
        candidat = dossier / nom
        if candidat.is_file() and os.access(candidat, os.X_OK):
            return str(candidat)
    if nom == "python3":
        # /usr/bin/python3 n'est qu'un raccourci : sans les outils de développement, l'appeler
        # ouvre la fenêtre d'installation de macOS. xcode-select -p dit s'ils sont là.
        resultat = lancer_commande(executeur, ["xcode-select", "-p"])
        if resultat is not None and resultat.returncode == 0:
            return python_systeme
    return None


def mesurer(accueil: Path | None = None, executeur: Executeur | None = None, maintenant: datetime | None = None,
            racines_outils: tuple[Path, ...] = RACINES_OUTILS,
            lire_stat: Callable[[str], os.stat_result] = os.lstat) -> list[CategorieMenage]:
    """Les catégories présentes sur ce Mac, avec leur poids. Une catégorie vide ou absente
    (pas de pip, corbeille déjà vide) n'est pas proposée. À lancer en arrière-plan : c'est lent."""
    accueil = accueil or Path.home()
    maintenant = maintenant or horloge.maintenant()
    python3 = trouver_outil("python3", accueil, racines_outils, executeur)
    npm = trouver_outil("npm", accueil, racines_outils, executeur)
    telechargements = accueil / "Downloads"

    liste = [
        CategorieMenage("corbeille", textes.t("MenCorbeille"), textes.t("MenCorbeilleExpl"), textes.t("MenCorbeilleBouton"),
                        ActionMenage.RAMWATCH_VIDE, str(accueil / ".Trash"), taille_dossier(accueil / ".Trash")),
        _categorie_outil("pip", textes.t("MenPip"), textes.t("MenPipExpl"), textes.t("MenPipBouton"),
                         accueil / "Library" / "Caches" / "pip", python3),
        _categorie_outil("npm", textes.t("MenNpm"), textes.t("MenNpmExpl"), textes.t("MenNpmBouton"),
                         accueil / ".npm" / "_cacache", npm),
        CategorieMenage("macos", textes.t("MacMenMacos"), textes.t("MacMenMacosExpl"), textes.t("MacMenMacosBouton"),
                        ActionMenage.REGLAGES, octets=None),
        CategorieMenage("telechargements", textes.t("MenTelechargements", JOURS_TELECHARGEMENTS),
                        textes.t("MacMenTelechargementsExpl"), textes.t("MacMenTelechargementsBouton"),
                        ActionMenage.MONTRER_DANS_FINDER, str(telechargements),
                        taille_dossier(telechargements, maintenant - timedelta(days=JOURS_TELECHARGEMENTS), lire_stat)),
    ]
    return [c for c in liste if c.octets != 0]


def _categorie_outil(id_: str, nom: str, explication: str, bouton: str, cache: Path, outil: str | None) -> CategorieMenage:
    """Catégorie d'un cache vidé par son outil ; sans l'outil, la catégorie le dit et n'offre aucune action."""
    if outil is None:
        return CategorieMenage(id_, nom, explication, "", ActionMenage.AUCUNE, str(cache), taille_dossier(cache),
                               outil_introuvable=id_)
    return CategorieMenage(id_, nom, explication, bouton, ActionMenage.OUTIL_OFFICIEL, str(cache), taille_dossier(cache), outil)


# --- Actions ----------------------------------------------------------------------------------

def executer(c: CategorieMenage, executeur: Executeur | None = None,
             lire_libre: Callable[[], int | None] = lambda: _libre_du_volume()) -> int:
    """Exécute l'action d'une catégorie (après confirmation de la page pour la corbeille).

    Rend la place récupérée en octets, 0 si rien, OUTIL_MANQUANT si l'outil manque. Ouvrir les
    Réglages ou le Finder ne récupère rien et rend 0.
    """
    if c.action is ActionMenage.AUCUNE:
        return OUTIL_MANQUANT
    if c.action is ActionMenage.REGLAGES:
        lancer_commande(executeur, ["open", URL_STOCKAGE])
        return 0
    if c.action is ActionMenage.MONTRER_DANS_FINDER:
        lancer_commande(executeur, ["open", c.dossier])
        return 0
    if c.id == "corbeille":
        gain = _vider(c, COMMANDE_CORBEILLE, executeur, None, lire_libre)
    elif c.id == "pip" and c.outil:
        gain = _vider(c, [c.outil, "-m", "pip", "cache", "purge"], executeur, c.outil)
    elif c.id == "npm" and c.outil:
        gain = _vider(c, [c.outil, "cache", "clean", "--force"], executeur, c.outil)
    else:
        return OUTIL_MANQUANT
    if gain > 0:
        veilleur_disque.noter_recupere(c.id, gain)
        # c.nom est dans la langue affichée : le journal reprend le nom français d'après l'identifiant.
        journal.ecrire("Ménage du disque", textes.fr(_NOMS_AU_JOURNAL[c.id]), textes.fr("JdMenage", taille(gain, "fr")))
    return gain


def _libre_du_volume() -> int | None:
    """Place libre du volume de démarrage, None s'il ne répond pas."""
    volume = veilleur_disque.lire_volume("/")
    return volume.libre if volume else None


def _vider(c: CategorieMenage, commande: list[str], executeur: Executeur | None, outil: str | None,
           lire_libre: Callable[[], int | None] | None = None) -> int:
    """Mesure le dossier, lance la commande, le mesure à nouveau : le gain est la différence, jamais une estimation.

    La corbeille (~/.Trash) est protégée par macOS : sans « Accès complet au disque », RamWatch ne
    peut pas la lire. On mesure alors la place libre du disque avant et après, ce qui reste une
    mesure (lire_libre n'est donné que pour la corbeille, que seul le Finder vide).
    """
    avant = taille_dossier(c.dossier)
    libre_avant = lire_libre() if lire_libre is not None and avant is None else None
    env = None
    if outil:
        # npm est un script « #!/usr/bin/env node » : sans le dossier de l'outil dans le PATH,
        # un npm installé par nvm ou Homebrew ne trouve pas node quand RamWatch vient du Finder.
        env = {**os.environ, "PATH": f"{Path(outil).parent}:{os.environ.get('PATH', PATH_MINIMAL)}"}
    lancer_commande(executeur, commande, DELAI_OUTIL_S, env)
    if libre_avant is not None:
        libre_apres = lire_libre()
        return max(0, libre_apres - libre_avant) if libre_apres is not None else 0
    apres = taille_dossier(c.dossier)
    if avant is None or apres is None:
        return 0  # illisible avant ou après : impossible de mesurer, donc rien à annoncer
    return max(0, avant - apres)


def recupere_ce_mois(maintenant: datetime | None = None) -> int:
    """Place récupérée ce mois-ci par le ménage (lignes R de disque.csv), pour le cumul de la page."""
    return veilleur_disque.lire(lambda: [], maintenant).recupere_ce_mois
