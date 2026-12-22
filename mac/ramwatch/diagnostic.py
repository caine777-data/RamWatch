"""
« Ce n'est pas la mémoire » (cahier § 5.12), pendant de Diagnostic.cs : quand le Mac rame alors
que la mémoire va bien, RamWatch dit ce qui sature à la place (disque, processeur bridé ou saturé)
au lieu de fermer des applis pour rien. Logique pure, sans compteur ni fenêtre : testable partout.
Les relevés eux-mêmes sont dans sondes_systeme.py.

Garde-fou : quand la mémoire est en alerte, un disque saturé en est presque toujours la
conséquence (macOS écrit sur le disque ce qui ne tient plus en mémoire). La cause n'est donc
annoncée que mémoire au vert ; elle est notée dans l'historique dans tous les cas.

La carte graphique n'existe pas sur Mac (mémoire unifiée) : carte vaut toujours -1 et la cause
« carte » n'arrive jamais. La constante et la phrase restent pour que les historiques gardent
le même format qu'à Windows.
"""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta

from . import horloge, textes

SEUIL_DISQUE = 90        # % d'occupation
SEUIL_LIMITE = 80        # sous ce % de sa vitesse, le processeur est bridé
SEUIL_PROCESSEUR = 90    # % de tous les cœurs
SEUIL_CARTE = 95         # % de la mémoire de la carte graphique
DEBORDEMENT_MIN = 1024 * 1024 * 1024  # en dessous, le système en met toujours un peu
DUREE_MIN = timedelta(minutes=2)      # un à-coup plus court ne se raconte pas

DISQUE = "disque"
BRIDE_SECTEUR = "bridé-secteur"
BRIDE_BATTERIE = "bridé-batterie"
PROCESSEUR = "processeur"
CARTE = "carte"


@dataclass
class MesureInstant:
    """Un relevé (à chaque tour de l'appli). -1 : grandeur inconnue (compteur absent ou illisible)."""

    disque: int = -1               # % d'occupation du disque le plus occupé
    appli_disque: str = ""
    limite: int = -1               # % de la vitesse permise au processeur (100 : pas de bridage)
    sur_batterie: bool = False
    processeur: int = -1           # % de tous les cœurs
    appli_processeur: str = ""
    carte: int = -1                # % de la mémoire de la carte graphique occupée
    debordement_octets: int = 0    # mémoire ordinaire prise par la carte quand la sienne est pleine
    appli_carte: str = ""


@dataclass
class MinuteDiagnostic:
    """Ce qu'une minute d'historique retient du diagnostic."""

    disque: int = -1               # moyennes (carte : maximum)
    limite: int = -1
    carte: int = -1
    cause: str = ""
    appli: str = ""


def cause(m: MesureInstant) -> str:
    """Ce qui sature à ce relevé, ou "" : la carte d'abord (un débordement ralentit tout
    d'un facteur dix), puis le disque, le bridage et le processeur."""
    if m.carte >= SEUIL_CARTE and m.debordement_octets >= DEBORDEMENT_MIN:
        return CARTE
    if m.disque >= SEUIL_DISQUE:
        return DISQUE
    if 0 <= m.limite < SEUIL_LIMITE:
        return BRIDE_BATTERIE if m.sur_batterie else BRIDE_SECTEUR
    if m.processeur >= SEUIL_PROCESSEUR:
        return PROCESSEUR
    return ""


def appli(cause_: str, m: MesureInstant) -> str:
    """L'appli en cause pour cette cause, ou "" (un bridage n'a pas d'appli)."""
    return {DISQUE: m.appli_disque, PROCESSEUR: m.appli_processeur, CARTE: m.appli_carte}.get(cause_, "") or ""


def bref(cause_: str, appli_: str) -> str:
    """Version courte pour l'Accueil, qui n'a qu'une ligne : « disque saturé (Spotlight) »."""
    # Chaque cas a sa phrase entière : la place de l'appli change d'une langue à l'autre.
    if cause_ == DISQUE:
        return textes.t("DiaBrefDisqueAppli", appli_) if appli_ else textes.t("DiaBrefDisque")
    if cause_ == PROCESSEUR:
        return textes.t("DiaBrefProcesseurAppli", appli_) if appli_ else textes.t("DiaBrefProcesseur")
    if cause_ == BRIDE_SECTEUR:
        return textes.t("DiaBrefChaleur")
    if cause_ == BRIDE_BATTERIE:
        return textes.t("DiaBrefEnergie")
    if cause_ == CARTE:
        return textes.t("DiaBrefCarteAppli", appli_) if appli_ else textes.t("DiaBrefCarte")
    return ""


# Début des clés de phrase() : suivi de Est ou Etait, puis de Par quand une appli est nommée.
_PHRASES_AVEC_APPLI = {DISQUE: "DiaDisque", PROCESSEUR: "DiaProcesseur", CARTE: "DiaCarte"}
_PHRASES_SANS_APPLI = {BRIDE_SECTEUR: "DiaChaleur", BRIDE_BATTERIE: "DiaEnergie"}


def phrase(cause_: str, appli_: str, present: bool) -> str:
    """« le disque était saturé, surtout par Spotlight » (passé, récits) ou « est saturé » (présent)."""
    temps = "Est" if present else "Etait"
    if cause_ in _PHRASES_SANS_APPLI:
        return textes.t(_PHRASES_SANS_APPLI[cause_] + temps)
    if cause_ not in _PHRASES_AVEC_APPLI:
        return ""
    cle = _PHRASES_AVEC_APPLI[cause_] + temps
    return textes.t(cle + "Par", appli_) if appli_ else textes.t(cle)


def _plus_frequent(valeurs: list[str]) -> str:
    """La valeur la plus fréquente, "" si la liste est vide ; à égalité, la première rencontrée."""
    return Counter(valeurs).most_common(1)[0][0] if valeurs else ""


def _moyenne(valeurs: list[int]) -> int:
    """Moyenne des valeurs connues (>= 0) ; -1 si aucune ne l'est."""
    connues = [v for v in valeurs if v >= 0]
    return round(sum(connues) / len(connues)) if connues else -1


class SuiviCauses:
    """Suit les relevés : cause en cours (pour l'Accueil) et résumé de chaque minute (pour l'historique)."""

    def __init__(self) -> None:
        self._cause = ""
        self._appli = ""
        self._depuis: datetime | None = None
        self._niveau_memoire = 0
        self._minute: list[MesureInstant] = []

    def enregistrer(self, m: MesureInstant, niveau_memoire: int) -> None:
        """À chaque relevé. niveau_memoire : 0 vert, 1 orange, 2 rouge."""
        self._minute.append(m)
        self._niveau_memoire = niveau_memoire
        courante = cause(m)
        if courante != self._cause:
            self._cause, self._depuis = courante, horloge.maintenant()
        if courante:
            self._appli = appli(courante, m)

    @property
    def annonce_en_cours(self) -> str | None:
        """La phrase de l'Accueil (« Ce n'est pas la mémoire : … ») si une cause dure depuis
        au moins 2 min mémoire au vert ; sinon None."""
        if not self._cause or self._niveau_memoire > 0 or self._depuis is None:
            return None
        if horloge.maintenant() - self._depuis < DUREE_MIN:
            return None
        return textes.t("DiaPasLaMemoire", bref(self._cause, self._appli))

    def resumer_minute(self) -> MinuteDiagnostic:
        """Résume les relevés depuis l'appel précédent (une fois par minute) puis repart à zéro.

        La cause de la minute est celle d'au moins la moitié des relevés : un pic de 5 s n'en fait pas une.
        """
        resume = MinuteDiagnostic()
        if not self._minute:
            return resume
        resume.disque = _moyenne([m.disque for m in self._minute])
        resume.limite = _moyenne([m.limite for m in self._minute])
        resume.carte = max(m.carte for m in self._minute)
        causes = [c for c in map(cause, self._minute) if c]
        majoritaire = _plus_frequent(causes)
        if majoritaire and causes.count(majoritaire) * 2 >= len(self._minute):
            resume.cause = majoritaire
            resume.appli = _plus_frequent(
                [a for m in self._minute if cause(m) == majoritaire and (a := appli(majoritaire, m))])
        self._minute.clear()
        return resume
