"""
Veilleur du disque (cahier § 5.15, pendant de VeilleurDisque.cs).

Deux mesures, de coûts très différents :
- l'espace libre du disque interne, une fois par heure : quasi gratuit ;
- la taille des dossiers du dossier personnel, une fois par jour : un parcours complet, donc lent.
  Sur Mac, pas de fil à priorité réduite : le parcours (ParcoursProfil) avance par petites tranches
  que la boucle de relevé lui donne toutes les 5 s, se met en pause quand le Mac travaille
  (processeur > 50 % ou jeu), et n'est enregistré que s'il est allé au bout : un parcours partiel
  ferait croire qu'un dossier a maigri.

Tout va dans disque.csv (dossier des données), séparateur « ; », une ligne par fait, comme sous Windows :
  E;date;/;libre;total             espace d'un disque (« / » : le volume de démarrage)
  D;date;Movies/Montages;octets    taille d'un dossier du profil (profondeur 1 à 3, 50 Mo au moins)
  F;date;secondes                  fin d'un parcours complet : ses lignes D valent quelque chose
  R;date;catégorie;octets          place récupérée par le ménage (menage_disque.py)

Spécificités Mac : seul le volume « / » est suivi ; un fichier resté dans iCloud (drapeau
SF_DATALESS) n'occupe pas le disque et n'est pas compté ; les dossiers que macOS protège
(Containers, Mail, Messages, Safari, Corbeille) ne sont jamais ouverts : y entrer ferait surgir
des demandes d'autorisation. Aucun import d'AppKit ni de Foundation au niveau du module.
"""

import math
import os
import shutil
import threading
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, time as heure_du_jour, timedelta
from pathlib import Path

from . import chemins, format as mise_en_forme, horloge, journal, textes

SEUIL_POURCENT = 10
SEUIL_OCTETS = 20 << 30
JOURS_COURBE, JOURS_PENTE, JOURS_CONSERVES, JOURS_RECUPERES = 30, 14, 35, 400
RELEVES_MINI_PENTE = 24      # au moins 24 relevés...
JOURS_MINI_PENTE = 7         # ...couvrant au moins 7 des 14 derniers jours
R2_MINI = 0.7
JOURS_PLEIN_MAX = 90         # au-delà, « plein dans N jours » ne dit plus rien d'utile
PROFONDEUR = 3               # Library/Application Support/Docker : il faut 3 niveaux
MINI_LIGNE = 50 << 20        # en dessous, un dossier n'intéresse personne
MINI_GAIN = 500 << 20        # « a grossi » : au moins 500 Mo en une semaine
CHARGE_MAX = 50              # au-delà de 50 % de processeur, le parcours attend
BUDGET_ACTIF_S = 20 * 60     # abandon après 20 min de travail effectif (les pauses ne comptent pas)
TRANCHE_S = 1.0              # travail par relevé de 5 s : le parcours occupe au plus un cinquième du temps
ATTENTE_APRES_LANCEMENT = timedelta(minutes=10)
INTERVALLE_ESSAI = timedelta(hours=2)
INTERVALLE_ESPACE = timedelta(hours=1)
SF_DATALESS = 0x40000000     # st_flags : contenu resté dans iCloud, taille « logique » sans place occupée
NOM_FICHIER = "disque.csv"
FORMAT_DATE = "%Y-%m-%dT%H:%M:%S"
NOM_PAR_DEFAUT = "Macintosh HD"

# Protégés par macOS (confidentialité) : relatifs au dossier personnel. Y entrer ferait afficher
# des demandes d'autorisation, et ce que ces dossiers contiennent n'est pas à nous.
DOSSIERS_PROTEGES = ("Library/Containers", "Library/Group Containers", "Library/Mail", "Library/Messages",
                     "Library/Safari", ".Trash")

_verrou = threading.Lock()  # la page lit pendant que la boucle de relevé écrit : le verrou évite les lignes mêlées


@dataclass
class Volume:
    identifiant: str      # point de montage, « / » pour le volume de démarrage
    nom: str              # « Macintosh HD » ou le nom réel
    libre: int
    total: int


@dataclass
class EspaceDisque(Volume):
    courbe: list[tuple[datetime, int]] = field(default_factory=list)   # place libre, 30 jours
    jours_avant_plein: int = -1                                         # -1 : pas de tendance fiable

    @property
    def alerte(self) -> bool:
        return sous_le_seuil(self.libre, self.total)


@dataclass
class Croissance:
    dossier: str          # relatif au dossier personnel : « Movies/Montages »
    octets: int
    gain: int


@dataclass
class DonneesDisque:
    disques: list[EspaceDisque] = field(default_factory=list)
    dernier_parcours: datetime = datetime.min
    parcours_compare: datetime = datetime.min
    tailles: dict[str, int] = field(default_factory=dict)
    grossis: list[Croissance] = field(default_factory=list)
    recupere_ce_mois: int = 0


def chemin() -> Path:
    return chemins.fichier(NOM_FICHIER)


def _date(quand: datetime) -> str:
    return quand.strftime(FORMAT_DATE)


def taille(octets: int, code: str | None = None) -> str:
    """« 410 Mo » sous le gigaoctet, « 1,8 Go » au-delà (Format.Taille de Windows ; format.py n'a que go).

    Sans code, la langue affichée ; « fr » pour le journal.
    """
    if octets < (1 << 30):
        return textes.dire(code, "FmtMo", max(1, round(octets / 1048576)))
    return mise_en_forme.go(octets, code)


# --- Lecture du disque (seule partie qui touche au système) -------------------------------------

def _nom_du_volume_de_demarrage(dossier_volumes: str = "/Volumes") -> str:
    """Nom du volume de démarrage : sur macOS, /Volumes/<nom> est un lien vers « / »."""
    try:
        with os.scandir(dossier_volumes) as contenu:
            for entree in sorted(contenu, key=lambda e: e.name):
                if entree.is_symlink() and os.path.realpath(entree.path) == "/":
                    return entree.name
    except OSError:
        pass
    return NOM_PAR_DEFAUT


def lire_volume(racine: str = "/") -> Volume | None:
    """Espace et nom d'un volume. Foundation d'abord (il compte la place « récupérable » comme le
    Finder), sinon shutil.disk_usage ; None si le disque ne répond pas."""
    nom = _nom_du_volume_de_demarrage() if racine == "/" else Path(racine).name or NOM_PAR_DEFAUT
    try:
        from Foundation import (  # import tardif : absent hors Mac, et inutile aux tests
            NSURL,
            NSURLVolumeAvailableCapacityForImportantUsageKey,
            NSURLVolumeNameKey,
            NSURLVolumeTotalCapacityKey,
        )
        cles = [NSURLVolumeAvailableCapacityForImportantUsageKey, NSURLVolumeTotalCapacityKey, NSURLVolumeNameKey]
        valeurs, _erreur = NSURL.fileURLWithPath_(racine).resourceValuesForKeys_error_(cles, None)
        libre = int(valeurs[NSURLVolumeAvailableCapacityForImportantUsageKey])
        total = int(valeurs[NSURLVolumeTotalCapacityKey])
        if total > 0:
            return Volume(racine, str(valeurs.get(NSURLVolumeNameKey) or nom), libre, total)
    except (ImportError, AttributeError, TypeError, ValueError, KeyError):
        pass  # pas de pyobjc ou clé absente : le repli ci-dessous donne le chiffre du système
    try:
        usage = shutil.disk_usage(racine)
    except OSError:
        return None
    return Volume(racine, nom, usage.free, usage.total) if usage.total > 0 else None


def disques_internes() -> list[Volume]:
    """Les disques internes suivis : le volume de démarrage seulement (ni clé USB, ni réseau, ni image disque)."""
    volume = lire_volume("/")
    return [volume] if volume else []


# --- Règles pures (testées) -------------------------------------------------------------------

def sous_le_seuil(libre: int, total: int) -> bool:
    """Alerte sous 10 % libres ou 20 Go, le plus bas des deux : un grand disque n'alerte pas à
    200 Go libres, un petit pas à 20 Go sur 64."""
    if total <= 0:
        return False
    return libre < min(total * SEUIL_POURCENT // 100, SEUIL_OCTETS)


def alerte_accueil(espaces: Sequence[Volume]) -> str | None:
    """Texte de la pastille d'alerte de l'Accueil pour le premier disque sous le seuil, sinon None."""
    for e in espaces:
        if sous_le_seuil(e.libre, e.total):
            return textes.t("MacVeiPresquePlein", e.nom, taille(e.libre))
    return None


def jours_avant_plein(points: Sequence[tuple[datetime, int]], maintenant: datetime) -> int:
    """Jours avant que le disque soit plein, d'après la pente des 14 derniers jours.

    -1 si la place ne baisse pas, si l'historique compte moins de 24 relevés ou couvre moins de
    7 jours, si les points s'écartent trop d'une droite (R² < 0,7) ou si le plein est à plus de
    90 jours : une prédiction instable ferait peur pour rien.
    """
    recents = [p for p in points if p[0] >= maintenant - timedelta(days=JOURS_PENTE)]
    if len(recents) < RELEVES_MINI_PENTE or (maintenant - recents[0][0]).total_seconds() / 86400 < JOURS_MINI_PENTE:
        return -1
    n = float(len(recents))
    sx = sy = sxx = sxy = syy = 0.0
    for quand, libre in recents:
        x, y = (quand - maintenant).total_seconds() / 86400, libre / 1e9
        sx += x
        sy += y
        sxx += x * x
        sxy += x * y
        syy += y * y
    vx, vy = n * sxx - sx * sx, n * syy - sy * sy
    if vx <= 0 or vy <= 0:
        return -1
    pente = (n * sxy - sx * sy) / vx                      # Go par jour
    r2 = (n * sxy - sx * sy) ** 2 / (vx * vy)
    if pente >= 0 or r2 < R2_MINI:
        return -1
    jours = recents[-1][1] / 1e9 / -pente
    return -1 if jours > JOURS_PLEIN_MAX else math.ceil(jours)


def ancetres(relatif: str) -> list[str]:
    """« a/b/c/d » donne « a », « a/b », « a/b/c » : les clés qui reçoivent la taille d'un dossier."""
    if not relatif:
        return []
    morceaux = relatif.split("/")
    return ["/".join(morceaux[:n]) for n in range(1, min(PROFONDEUR, len(morceaux)) + 1)]


def _parente(a: str, b: str) -> bool:
    return a.casefold().startswith(b.casefold() + "/") or b.casefold().startswith(a.casefold() + "/")


def grossis(avant: dict[str, int], apres: dict[str, int], maximum: int) -> list[Croissance]:
    """Les dossiers qui ont le plus grossi, sans doublon.

    Si un sous-dossier explique à lui seul 80 % de la hausse de son parent, c'est lui qu'on
    montre (plus parlant) ; un dossier dont le parent ou l'enfant est déjà listé est sauté.
    """
    gains = {cle: t - avant.get(cle, 0) for cle, t in apres.items() if t - avant.get(cle, 0) >= MINI_GAIN}
    candidats = [cle for cle in gains
                 if not any(k.startswith(cle + "/") and v >= gains[cle] * 0.8 for k, v in gains.items())]
    retenus: list[Croissance] = []
    for cle in sorted(candidats, key=lambda c: gains[c], reverse=True):
        if any(_parente(r.dossier, cle) for r in retenus):
            continue
        retenus.append(Croissance(cle, apres[cle], gains[cle]))
        if len(retenus) == maximum:
            break
    return retenus


# --- Parcours quotidien du dossier personnel ----------------------------------------------------

class ParcoursProfil:
    """Taille de chaque dossier de profondeur 1 à 3 sous la racine, mesurée par tranches.

    avancer() fait un peu de travail et rend vrai quand le parcours est fini (réussi ou abandonné).
    Le budget de 20 min ne compte que le travail effectif : une pause (Mac occupé) ne le consomme
    pas. Les liens symboliques ne sont pas suivis (ils mènent ailleurs, parfois en boucle).
    """

    def __init__(self, racine: str | Path, occupe: Callable[[], bool] = lambda: False,
                 chronometre: Callable[[], float] = time.monotonic, lire_stat: Callable[[str], os.stat_result] = os.lstat,
                 budget_s: float = BUDGET_ACTIF_S) -> None:
        self._racine = str(racine)
        self._occupe, self._chrono, self._lire_stat, self._budget_s = occupe, chronometre, lire_stat, budget_s
        self._exclus = {os.path.join(self._racine, *d.split("/")) for d in DOSSIERS_PROTEGES}
        self._pile = [self._racine]
        self.tailles: dict[str, int] = {}
        self.actif_s = 0.0
        self.termine = False
        self.abandonne = False

    def avancer(self, tranche_s: float = TRANCHE_S) -> bool:
        if self.termine:
            return True
        depart = self._chrono()
        while self._pile:
            if self._occupe():
                break  # pause : le Mac travaille, et le temps de pause n'entame pas le budget
            if self.actif_s + (self._chrono() - depart) >= self._budget_s:
                self.abandonne = True
                break
            self._mesurer_un_dossier(self._pile.pop())
            if self._chrono() - depart >= tranche_s:
                break
        self.actif_s += self._chrono() - depart
        self.termine = self.abandonne or not self._pile
        return self.termine

    def _mesurer_un_dossier(self, dossier: str) -> None:
        ici = 0
        try:
            with os.scandir(dossier) as contenu:
                for entree in contenu:
                    if entree.path in self._exclus:
                        continue
                    try:
                        if entree.is_symlink():
                            continue
                        if entree.is_dir(follow_symlinks=False):
                            self._pile.append(entree.path)
                        elif entree.is_file(follow_symlinks=False):
                            infos = self._lire_stat(entree.path)
                            if getattr(infos, "st_flags", 0) & SF_DATALESS:
                                continue  # resté dans iCloud : ne prend pas de place ici
                            ici += infos.st_size
                    except OSError:
                        continue
        except OSError:
            return  # PermissionError comprise : un dossier fermé est sauté, jamais une erreur
        if ici == 0:
            return
        relatif = dossier[len(self._racine):].strip(os.sep).replace(os.sep, "/")
        for cle in ancetres(relatif):
            self.tailles[cle] = self.tailles.get(cle, 0) + ici


def mesurer(racine: str | Path, **options) -> dict[str, int] | None:
    """Parcours complet d'une traite (outil et tests) ; None s'il a dû être abandonné."""
    parcours = ParcoursProfil(racine, **options)
    while not parcours.avancer(float("inf")):
        pass
    return None if parcours.abandonne else parcours.tailles


# --- Fichier ------------------------------------------------------------------------------------

def _lignes() -> list[list[str]]:
    try:
        with _verrou:
            fichier = chemin()
            texte = fichier.read_text(encoding="utf-8") if fichier.exists() else ""
    except OSError:
        return []  # fichier pris un instant : page vide, pas d'erreur
    return [ligne.split(";") for ligne in texte.splitlines() if ligne]


def _ajouter(lignes: Iterable[str]) -> None:
    contenu = "".join(ligne + "\n" for ligne in lignes)
    if not contenu:
        return
    try:
        with _verrou, open(chemin(), "a", encoding="utf-8", newline="\n") as f:
            f.write(contenu)
    except OSError:
        pass  # une mesure perdue n'empêche rien : la suivante arrive dans l'heure


def noter_recupere(categorie: str, octets: int) -> None:
    """Note une place récupérée par le ménage (menage_disque.py)."""
    if octets > 0:
        _ajouter([";".join(["R", _date(horloge.maintenant()), categorie.replace(";", ","), str(octets)])])


def purger() -> None:
    """Retire les relevés de plus de 35 jours ; la place récupérée se garde 400 jours."""
    fichier = chemin()
    if not fichier.exists():
        return
    maintenant = horloge.maintenant()
    limite, limite_r = _date(maintenant - timedelta(days=JOURS_CONSERVES)), _date(maintenant - timedelta(days=JOURS_RECUPERES))
    try:
        with _verrou:
            lignes = fichier.read_text(encoding="utf-8").splitlines()
            # « E;2026-12-14T... » : la date commence au 3e caractère et se compare comme du texte.
            gardees = [ligne for ligne in lignes if len(ligne) > 2 and ligne[2:] >= (limite_r if ligne[0] == "R" else limite)]
            if len(gardees) != len(lignes):
                fichier.write_text("".join(ligne + "\n" for ligne in gardees), encoding="utf-8", newline="\n")
    except OSError:
        pass


def _date_de(texte: str) -> datetime | None:
    try:
        return datetime.strptime(texte, FORMAT_DATE)
    except ValueError:
        return None


def dernier_parcours() -> datetime:
    """Date du dernier parcours complet (ligne F), datetime.min s'il n'y en a pas."""
    dernier = datetime.min
    for c in _lignes():
        quand = _date_de(c[1]) if c[0] == "F" and len(c) >= 2 else None
        if quand and quand > dernier:
            dernier = quand
    return dernier


def lire(lire_disques: Callable[[], list[Volume]] = disques_internes, maintenant: datetime | None = None) -> DonneesDisque:
    """Tout ce que la page affiche : disques et courbes, dernier parcours comparé à celui d'au
    moins 5 jours plus tôt (le plus proche de 7 jours), place récupérée ce mois-ci."""
    d = DonneesDisque()
    maintenant = maintenant or horloge.maintenant()
    disques: dict[str, EspaceDisque] = {}
    parcours: dict[datetime, dict[str, int]] = {}
    complets: set[datetime] = set()

    for c in _lignes():
        quand = _date_de(c[1]) if len(c) >= 3 else None
        if quand is None:
            continue
        try:
            if c[0] == "E" and len(c) >= 5:
                e = disques.setdefault(c[2], EspaceDisque(c[2], "", 0, 0))
                e.libre, e.total = int(c[3]), int(c[4])
                if quand >= maintenant - timedelta(days=JOURS_COURBE):
                    e.courbe.append((quand, e.libre))
            elif c[0] == "D" and len(c) >= 4:
                parcours.setdefault(quand, {})[c[2]] = int(c[3])
            elif c[0] == "F":
                complets.add(quand)
            elif c[0] == "R" and len(c) >= 4 and (quand.year, quand.month) == (maintenant.year, maintenant.month):
                d.recupere_ce_mois += int(c[3])
        except ValueError:
            continue  # ligne abîmée : on la saute, les autres restent valables

    # L'espace du moment prime sur la dernière ligne (jusqu'à une heure de retard).
    vivants = set()
    for v in lire_disques():
        e = disques.setdefault(v.identifiant, EspaceDisque(v.identifiant, v.nom, v.libre, v.total))
        e.nom, e.libre, e.total = v.nom, v.libre, v.total
        vivants.add(v.identifiant)
    for cle in sorted(vivants):
        disques[cle].jours_avant_plein = jours_avant_plein(disques[cle].courbe, maintenant)
        d.disques.append(disques[cle])

    dates = sorted(x for x in complets if x in parcours)
    if dates:
        d.dernier_parcours = dates[-1]
        d.tailles = parcours[d.dernier_parcours]
        anciens = [x for x in dates if (d.dernier_parcours - x).total_seconds() / 86400 >= 5]
        if anciens:
            d.parcours_compare = min(anciens, key=lambda x: abs((d.dernier_parcours - x).total_seconds() / 86400 - 7))
            d.grossis = grossis(parcours[d.parcours_compare], d.tailles, 5)
    return d


# --- Boucle de relevé ---------------------------------------------------------------------------

class VeilleurDisque:
    """État du veilleur : à appeler à chaque relevé (toutes les 5 s) par relever()."""

    def __init__(self, profil: str | Path | None = None, lire_disques: Callable[[], list[Volume]] = disques_internes,
                 chronometre: Callable[[], float] = time.monotonic,
                 lire_stat: Callable[[str], os.stat_result] = os.lstat,
                 autorise: Callable[[], bool] = lambda: True) -> None:
        """autorise : vrai une fois la page Disque ouverte (décision de Cédric, 2026-12-15).
        Parcourir Bureau, Documents et Téléchargements fait demander à macOS l'accès à ces dossiers ;
        attendre la page, c'est faire apparaître ces demandes quand l'utilisateur regarde ce qu'elles servent."""
        self._profil = str(profil or Path.home())
        self._autorise = autorise
        self._lire_disques, self._chrono, self._lire_stat = lire_disques, chronometre, lire_stat
        self._prochain_espace = datetime.min
        self._prochain_essai = datetime.min
        self._lancement: datetime | None = None
        self._occupe = False
        self._parcours: ParcoursProfil | None = None

    @property
    def parcours_en_cours(self) -> bool:
        return self._parcours is not None

    def relever(self, processeur: int, jeu: bool) -> None:
        maintenant = horloge.maintenant()
        if self._lancement is None:
            self._lancement = maintenant
            purger()
        self._occupe = processeur > CHARGE_MAX or jeu

        if maintenant >= self._prochain_espace:
            self._prochain_espace = maintenant + INTERVALLE_ESPACE
            _ajouter([";".join(["E", _date(maintenant), v.identifiant, str(v.libre), str(v.total)])
                      for v in self._lire_disques()])
        self._avancer_parcours(maintenant)

    def _avancer_parcours(self, maintenant: datetime) -> None:
        if self._parcours is None:
            # Un parcours par jour, jamais dans les 10 premières minutes : c'est le moment où le Mac démarre.
            if maintenant < self._prochain_essai or maintenant - self._lancement < ATTENTE_APRES_LANCEMENT:
                return
            if not self._autorise():
                return
            self._prochain_essai = maintenant + INTERVALLE_ESSAI
            if dernier_parcours().date() == maintenant.date():
                return
            self._parcours = ParcoursProfil(self._profil, lambda: self._occupe, self._chrono, self._lire_stat)
        if not self._parcours.avancer(TRANCHE_S):
            return
        fini, self._parcours = self._parcours, None
        if fini.abandonne:
            journal.ecrire("Veilleur du disque", "", textes.fr("JdMacParcoursLong"))
            self._prochain_essai = datetime.combine(maintenant.date() + timedelta(days=1), heure_du_jour.min)
            return
        date = _date(horloge.maintenant())
        lignes = [";".join(["D", date, cle.replace(";", ","), str(t)]) for cle, t in fini.tailles.items() if t >= MINI_LIGNE]
        lignes.append(";".join(["F", date, str(int(fini.actif_s))]))
        _ajouter(lignes)
