"""
Récit des ralentissements (« Ce qui s'est passé », page Bilan), pendant de Recits.cs.

Un ralentissement est un passage à l'orange ou au rouge d'au moins 2 minutes ; deux alertes
séparées de moins de 10 minutes n'en font qu'un. Chacun se raconte en quelques phrases tirées
de l'historique (une mesure par minute) et du journal : quand, jusqu'où, quelle appli pesait,
ce que RamWatch ou l'utilisateur a fait.

Depuis le diagnostic (cahier § 5.12), un ralentissement peut aussi venir d'ailleurs, mémoire au vert :
disque saturé, processeur bridé ou saturé. Ces minutes forment leurs propres épisodes
(episodes_autres), racontés par « la mémoire allait bien : … ».

Logique pure : aucun import d'AppKit, testable sous Windows. Sur Mac, le niveau d'une mesure
passée se lit sur la part libre (colonne « disponible ») : le niveau de pression de macOS
n'est pas gardé dans l'historique, la part libre en est l'équivalent chiffré.
"""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta

from . import diagnostic, textes, textes_journal
from . import format as fmt
from .historique import GainHistorique, PointHistorique
from .seuils import ValeursSeuils

DUREE_MIN = timedelta(minutes=2)          # en dessous, un simple à-coup : rien à raconter
FUSION_MAX = timedelta(minutes=10)        # deux alertes plus proches forment un seul épisode
INTERVALLE = timedelta(minutes=1)         # une mesure couvre la minute qui la suit
EN_COURS_MAX = timedelta(minutes=3)       # dernière mesure plus ancienne : RamWatch ne tournait plus
AVANT_EPISODE = timedelta(minutes=10)     # fenêtre où l'on cherche la taille de départ de l'appli
MARGE_JOURNAL = timedelta(minutes=2)      # une fermeture juste avant l'alerte (anticipation) en fait partie
CROISSANCE_MIN = 500 * 1024 * 1024        # en dessous, « est passé de 2,0 à 2,3 Go » n'apprend rien
NB_NOMS_MAX = 3

# Actions du journal qui rendent de la mémoire, et la clé de ce qu'elles deviennent dans le récit
# (« fermé {0} » : le verbe et ses applis forment une clé, l'ordre des mots change selon la langue).
# « De côté » et « Avant jeu » ne rendent pas de ligne G (pas de vérification après coup) :
# leur appli est un compte (« 4 applis »), et le récit dit seulement qu'elles ont été mises de côté.
VERBES_GAIN = {"Fermé": "MacRecFerme", "Forcé": "MacRecForce", "Redémarré": "MacRecRedemarre",
               "Libéré": "MacRecAllege", "De côté": "MacRecCote", "Avant jeu": "MacRecCote"}
# Une fermeture précédée de l'une de ces lignes vient de RamWatch ; sinon, de l'utilisateur.
DECISIONS_RAMWATCH = ("Fermeture", "Forcé", "Redémarrage", "Libéré", "Avant jeu")


@dataclass(frozen=True)
class LigneJournal:
    """Une ligne de journal.txt découpée : « 2026-11-20 14:12:03  Fermé         Teams : 1,8 Go libérés »."""

    quand: datetime
    action: str
    appli: str
    detail: str


@dataclass
class Episode:
    debut: datetime
    fin: datetime               # début de la dernière minute en alerte
    pic: PointHistorique        # mesure la plus haute (pression ou mémoire engagée)
    niveau_max: int             # 1 orange, 2 rouge
    en_cours: bool
    cause: str = ""             # vide : épisode de mémoire ; sinon diagnostic.DISQUE, PROCESSEUR…
    appli_cause: str = ""

    @property
    def duree(self) -> timedelta:
        return self.fin - self.debut + INTERVALLE


# --- Lecture du journal ---------------------------------------------------------------

def lire_ligne(ligne: str) -> LigneJournal | None:
    """Découpe une ligne du journal ; None si elle ne suit pas le format."""
    try:
        quand = datetime.strptime(ligne[:19], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    # Action sur 14 caractères à partir du 22e (PadRight(14) de Windows), puis « Appli : détail ».
    action, reste = ligne[21:35].strip(), ligne[35:].strip()
    appli, _, detail = reste.partition(" : ")
    return LigneJournal(quand, action, appli.strip(), detail.strip())


# --- Épisodes ---------------------------------------------------------------------------

def niveau_point(p: PointHistorique, seuils: ValeursSeuils) -> int:
    """Niveau d'une mesure passée, d'après la part libre (voir l'en-tête)."""
    if p.disponible < seuils.RamRouge:
        return 2
    return 1 if p.disponible < seuils.RamOrange else 0


def episodes(points: list[PointHistorique], seuils: ValeursSeuils, maintenant: datetime) -> list[Episode]:
    """Épisodes d'alerte, du plus ancien au plus récent. points : dans l'ordre chronologique."""
    trouves: list[Episode] = []
    courant: Episode | None = None
    for p in points:
        niveau = niveau_point(p, seuils)
        if niveau == 0:
            continue
        if courant is not None and p.quand - courant.fin <= FUSION_MAX:
            courant.fin = p.quand
            courant.niveau_max = max(courant.niveau_max, niveau)
            if p.commit > courant.pic.commit:
                courant.pic = p
            continue
        if courant is not None:
            trouves.append(courant)
        courant = Episode(p.quand, p.quand, p, niveau, False)
    if courant is not None:
        trouves.append(courant)
    gardes = [e for e in trouves if e.duree >= DUREE_MIN]
    # En cours : la dernière mesure de l'historique est en alerte et récente.
    if gardes and points and gardes[-1].fin == points[-1].quand and maintenant - points[-1].quand <= EN_COURS_MAX:
        gardes[-1].en_cours = True
    return gardes


def episodes_autres(points: list[PointHistorique], seuils: ValeursSeuils, maintenant: datetime) -> list[Episode]:
    """Épisodes « ce n'est pas la mémoire » : minutes au vert dont l'historique note une cause,
    mêmes règles de durée et de fusion. La cause et l'appli retenues sont les plus fréquentes."""
    trouves: list[Episode] = []
    dedans: list[PointHistorique] = []
    courant: Episode | None = None
    for p in points:
        if niveau_point(p, seuils) > 0 or not p.cause:
            continue
        if courant is not None and p.quand - courant.fin <= FUSION_MAX:
            courant.fin = p.quand
            dedans.append(p)
            continue
        if courant is not None:
            trouves.append(_conclure(courant, dedans))
        courant, dedans = Episode(p.quand, p.quand, p, 1, False), [p]
    if courant is not None:
        trouves.append(_conclure(courant, dedans))
    gardes = [e for e in trouves if e.duree >= DUREE_MIN]
    if gardes and points and gardes[-1].fin == points[-1].quand and maintenant - points[-1].quand <= EN_COURS_MAX:
        gardes[-1].en_cours = True
    return gardes


def _conclure(e: Episode, dedans: list[PointHistorique]) -> Episode:
    """Fixe la cause la plus fréquente de l'épisode, et l'appli la plus fréquente pour cette cause."""
    e.cause = Counter(p.cause for p in dedans).most_common(1)[0][0]
    applis = [p.appli_cause for p in dedans if p.cause == e.cause and p.appli_cause]
    e.appli_cause = Counter(applis).most_common(1)[0][0] if applis else ""
    return e


# --- Récit ------------------------------------------------------------------------------

def _heure(quand: datetime) -> str:
    # L'anglais suit l'horloge du Mac (12 ou 24 heures) ; ailleurs la langue a sa forme (« 14 h 05 »).
    if textes.langue() == "en":
        return textes.heure(quand)
    return textes.t("RecHeure", quand.hour, f"{quand.minute:02d}")


def _debut(e: Episode) -> str:
    if e.en_cours:
        return textes.t("RecDepuis", _heure(e.debut), fmt.duree(e.duree))
    return textes.t("RecDeA", _heure(e.debut), _heure(e.fin + INTERVALLE), fmt.duree(e.duree))


def _phrase_moment(e: Episode) -> str:
    return textes.t("MacRecMoment", _debut(e), e.pic.commit)


def _phrase_appli(e: Episode, points: list[PointHistorique]) -> str:
    """L'appli la plus lourde au sommet, et sa croissance si elle était déjà là juste avant."""
    nom = e.pic.plus_grosse
    if not nom:
        return ""
    avant = [p for p in points if e.debut - AVANT_EPISODE <= p.quand <= e.pic.quand and p.plus_grosse == nom]
    depart = min((p.plus_grosse_octets for p in avant), default=e.pic.plus_grosse_octets)
    if e.pic.plus_grosse_octets - depart >= CROISSANCE_MIN:
        # La taille de départ s'écrit sans unité : « est passé de 3,0 à 4,0 Go ».
        nombre = f"{depart / fmt.GO:.1f}".replace(".", textes.t("MacFmtVirgule"))
        return textes.t("RecAppliCroit", nom, nombre, fmt.go(e.pic.plus_grosse_octets))
    return textes.t("RecAppliLourde", nom, fmt.go(e.pic.plus_grosse_octets))


def _dans(e: Episode, quand: datetime, maintenant: datetime) -> bool:
    fin = maintenant if e.en_cours else e.fin + INTERVALLE
    return e.debut - MARGE_JOURNAL <= quand <= fin + INTERVALLE


def _phrase_actions(e: Episode, lignes: list[LigneJournal], gains: list[GainHistorique],
                    mode_auto_actuel: bool, maintenant: datetime) -> str:
    """Ce qui a été fait pendant l'épisode, ou pourquoi rien ne l'a été."""
    pendant = [li for li in lignes if _dans(e, li.quand, maintenant)]
    # Par verbe, dans l'ordre d'apparition : {"MacRecFerme": ["Teams", "Mail"], "MacRecRedemarre": ["Chrome"]}.
    par_ramwatch: dict[str, list[str]] = {}
    a_la_main: dict[str, list[str]] = {}
    for li in pendant:
        if li.action not in VERBES_GAIN:
            continue
        cible = par_ramwatch if _decide_par_ramwatch(li, pendant) else a_la_main
        noms = cible.setdefault(VERBES_GAIN[li.action], [])
        if li.appli not in noms:
            noms.append(li.appli)
    rendus = sum(g.octets for g in gains if g.durable and _dans(e, g.quand, maintenant))
    phrases = []
    if par_ramwatch:
        phrases.append(textes.t("MacRecRamWatchAFait", _verbes(par_ramwatch)))
    if a_la_main:
        phrases.append(textes.t("RecVousAvez", _verbes(a_la_main)))
    if phrases:
        texte = textes.t("RecEtPhrase", *phrases) if len(phrases) == 2 else phrases[0]
        texte = texte[0].upper() + texte[1:]
        return textes.t("RecPhraseRendus", texte, fmt.go(rendus)) if rendus > 0 else textes.t("RecPhraseFin", texte)

    refus = _refus(pendant)
    if refus:
        return refus
    if _etat_avant(lignes, e.debut, "Partie", "jeu détecté", "terminée"):
        return textes.t("RecRienPartie")
    if not _mode_auto_pendant(lignes, e.debut, mode_auto_actuel):
        return textes.t("RecRienAutoCoupe")
    if e.en_cours:
        return ""
    return textes.t("RecRentreOrdre")


def _decide_par_ramwatch(li: LigneJournal, pendant: list[LigneJournal]) -> bool:
    """Une fermeture vient de RamWatch si elle porte sa marque, ou si RamWatch l'a annoncée juste avant."""
    # « fermeture forcée à la main » depuis le panneau, ou « Mettre de côté » cliqué dans le menu.
    if "à la main" in li.detail or li.action == "De côté":
        return False
    if li.action in DECISIONS_RAMWATCH:
        return True
    return any(a is not li and a.appli == li.appli and a.action in DECISIONS_RAMWATCH and a.quand <= li.quand
               for a in pendant)


def _verbes(par_verbe: dict[str, list[str]]) -> str:
    """« fermé Teams et Mail puis redémarré Chrome » : un groupe par verbe, sans enchaîner les « et »."""
    groupes = [textes.t(verbe, _liste(noms)) for verbe, noms in par_verbe.items()]
    return groupes[0] if len(groupes) == 1 else textes.t("RecPuis", ", ".join(groupes[:-1]), groupes[-1])


def _refus(pendant: list[LigneJournal]) -> str:
    cles = {"Annulé": "RecAnnule", "Jamais": "RecGarde", "Sans réponse": "MacRecSansReponse"}
    for li in pendant:
        if li.action in cles:
            return textes.t(cles[li.action], textes_journal.nom_appli(li.appli))
    return ""


def _etat_avant(lignes: list[LigneJournal], quand: datetime, action: str, oui: str, non: str) -> bool:
    """Vrai si la dernière ligne « action » avant ce moment commence par « oui » (et non par « non »)."""
    for li in reversed(lignes):
        if li.quand <= quand and li.action == action and li.detail.startswith((oui, non)):
            return li.detail.startswith(oui)
    return False


def _mode_auto_pendant(lignes: list[LigneJournal], quand: datetime, actuel: bool) -> bool:
    """État du mode automatique à ce moment : la dernière bascule notée avant, sinon l'état actuel."""
    for li in reversed(lignes):
        if li.quand <= quand and li.action == "Mode auto":
            return li.detail.startswith("activé")
    return actuel


def _liste(noms: list[str]) -> str:
    """« A, B et C », ou « A, B, C et 2 autres » au-delà de NB_NOMS_MAX."""
    # La colonne « appli » garde parfois un compte en français (« 4 applis ») : on le redit.
    dits = [textes_journal.nom_appli(n) for n in noms]
    if len(dits) == 1:
        return dits[0]
    if len(dits) > NB_NOMS_MAX:
        return fmt.enumeration(dits, NB_NOMS_MAX)
    return textes.t("FmtEt", ", ".join(dits[:-1]), dits[-1])


def raconter(e: Episode, points: list[PointHistorique], lignes: list[LigneJournal],
             gains: list[GainHistorique], mode_auto_actuel: bool, maintenant: datetime) -> str:
    """Le récit complet d'un épisode, en deux à trois phrases."""
    if e.cause:
        return textes.t("RecMemoireBien", _debut(e), diagnostic.phrase(e.cause, e.appli_cause, False))
    morceaux = (_phrase_moment(e), _phrase_appli(e, points),
                _phrase_actions(e, lignes, gains, mode_auto_actuel, maintenant))
    return " ".join(m for m in morceaux if m)
