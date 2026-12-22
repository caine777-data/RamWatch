"""
Textes affichés de l'appli, à la façon de Textes.cs : une table par langue (langues/<code>.py),
le français faisant référence.

t() rend une phrase dans la langue affichée ; fr() la rend toujours en français, pour le journal
et les fichiers de l'appli, qui doivent se relire après un changement de langue. Les dates et les
heures passent aussi par ici : la locale C de Python ne connaît que les mois anglais.

Aucun module ne doit appeler t() à l'import : la langue se choisit au lancement, et les essais
en changent en cours de route.
"""

import os
import string
import sys
from datetime import datetime

from .langues import de, en, es, it
from .langues import fr as francais

LANGUES = {"fr": francais.TABLE, "en": en.TABLE, "de": de.TABLE, "es": es.TABLE, "it": it.TABLE}
REFERENCE = "fr"   # la langue du journal et des fichiers : elle ne change pas
# Langue affichée quand celle du Mac n'est pas traduite (portugais, japonais). La phrase des Réglages
# MacRglLangueSansD la nomme : la changer avec.
REPLI = "en"
# Forcer une langue sans toucher à celle du Mac (essais, images de la CI), comme sous Windows.
VARIABLE_ESSAI = "RAMWATCH_LANGUE"

_langue = REFERENCE   # tant que rien n'est choisi (essais, outils)
_douze_heures = False   # seul l'anglais (choisi ou de repli) suit le réglage d'horloge du Mac


def langue() -> str:
    """Code de la langue affichée."""
    return _langue


def code_court(code: str) -> str:
    """« pt-BR » ou « fr_CA » ramené au code d'une table : « pt », « fr »."""
    return (code or "").replace("_", "-").split("-")[0].lower()


def choisir(code: str, douze_heures: bool = False) -> None:
    """Change la langue affichée ; un code non traduit (« pt-BR », « ja ») donne le repli."""
    global _langue, _douze_heures
    court = code_court(code)
    _langue = court if court in LANGUES else REPLI
    _douze_heures = douze_heures and _langue == "en"


def langue_du_mac() -> str:
    """La première langue préférée de macOS, telle qu'il la donne. Hors du Mac : le français."""
    if sys.platform != "darwin":
        return REFERENCE
    from Foundation import NSLocale

    preferees = NSLocale.preferredLanguages()
    return str(preferees[0]) if preferees else REPLI


def douze_heures_du_mac() -> bool:
    """Vrai si le Mac affiche l'heure sur 12 heures. Hors du Mac : faux."""
    if sys.platform != "darwin":
        return False
    from Foundation import NSDateFormatter, NSLocale

    # Le gabarit « j » rend l'heure telle que le Mac l'affiche : un « a » signale l'horloge sur 12 heures.
    gabarit = NSDateFormatter.dateFormatFromTemplate_options_locale_("j", 0, NSLocale.currentLocale())
    return "a" in str(gabarit)


def detecter(choix: str = "") -> None:
    """Applique la langue choisie dans les Réglages, ou celle de macOS si le choix est vide."""
    forcee = os.environ.get(VARIABLE_ESSAI)
    if forcee:
        choisir(forcee)
        return
    choisir(choix or langue_du_mac(), douze_heures_du_mac())


def dire(code: str | None, cle: str, *args) -> str:
    """La phrase `cle` dans la langue `code` (None : la langue affichée), trous remplis.

    Une clé absente du français lève KeyError ; une clé absente d'une autre table retombe sur le français.
    """
    modele = LANGUES[code or _langue].get(cle) or francais.TABLE[cle]
    return modele.format(*args) if args else modele


def t(cle: str, *args) -> str:
    """La phrase `cle` dans la langue affichée."""
    return dire(None, cle, *args)


def fr(cle: str, *args) -> str:
    """La phrase en français, pour ce qui est écrit dans un fichier."""
    return dire(REFERENCE, cle, *args)


def _trous(modele: str) -> list[str]:
    return sorted(champ for _, champ, _, _ in string.Formatter().parse(modele) if champ is not None)


def defauts(table: dict[str, str]) -> list[str]:
    """Ce qui empêche d'accepter une table : clé absente ou en trop, trou perdu ou ajouté."""
    reference = francais.TABLE
    trouves = [f"absente : {cle}" for cle in reference if not table.get(cle)]
    trouves += [f"en trop : {cle}" for cle in table if cle not in reference]
    trouves += [f"trous différents : {cle}" for cle, texte in table.items()
                if cle in reference and _trous(texte) != _trous(reference[cle])]
    return trouves


# --- Dates et heures --------------------------------------------------------------

def heure(quand: datetime) -> str:
    """« 21:40 », ou « 9:40 PM » pour un Mac en anglais réglé sur 12 heures."""
    if _douze_heures:
        return f"{quand.hour % 12 or 12}:{quand.minute:02d} {'PM' if quand.hour >= 12 else 'AM'}"
    return f"{quand.hour:02d}:{quand.minute:02d}"


def date_courte(quand: datetime) -> str:
    """« 03/12 » en français ; ailleurs le mois en lettres, pour ne pas confondre avec le 12 mars."""
    if _langue == REFERENCE:
        return f"{quand:%d/%m}"
    return t("MacFmtJourMois", quand.day, t(f"MacMoisCourt{quand.month}"))


def date_longue(quand: datetime) -> str:
    """Comme date_courte, avec l'année."""
    if _langue == REFERENCE:
        return f"{quand:%d/%m/%Y}"
    return t("MacFmtJourMoisAnnee", quand.day, t(f"MacMoisCourt{quand.month}"), quand.year)
