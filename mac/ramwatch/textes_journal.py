"""
Redit dans la langue affichée ce que le journal garde en français.

journal.txt ne change pas avec la langue : on reconnaît le français stocké d'après la table de
référence, puis on le reforme dans la langue affichée. Ce qui n'est pas reconnu (nom d'appli,
message de macOS, ligne d'une ancienne version) reste tel quel. Les clés sont rangées par préfixe :
Act pour l'action, Prof pour le profil, Ja pour une « appli » qui est une phrase, Jd pour le détail.
"""

import re
from functools import cache

from . import textes
from .langues import fr as francais

SEPARATEUR = ", "
# Trous qui reçoivent un nom (appli, fichier, liste d'applis) : ils passent tels quels. Tout autre
# trou doit être reconnu, sinon la ligne reste en français plutôt qu'à moitié traduite.
TROUS_LIBRES: dict[str, set[int]] = {
    "JdProfilCreation": {0},         # l'appli qui travaille
    "JdDeCoteFermees": {1},          # les applis fermées
    "JdEfficaciteListe": {1},        # les applis ralenties
    "JdMacFichierOublie": {0, 1},    # le fichier et le type d'erreur
    "JdPiloteDemon": {2},            # « Gradle, Kotlin »
    "JdPiloteDemons": {2},
    "JdMacVersion": {0},             # « 0.9.0 » n'est pas un nombre
}
_NOMBRE = re.compile(r"\+?\d+([.,]\d+)?")
# Décimale facultative : sous le gigaoctet, le ménage du disque écrit « 410 Mo » sans virgule.
_TAILLE = re.compile(r"(\d+)(?:,(\d+))? (Go|Mo)")
_HEURES = re.compile(r"(\d+) h (\d\d)")
_MINUTES = re.compile(r"(\d+) min")
# Fin d'une liste abrégée par format.enumeration, à l'intérieur d'un trou libre.
_ET_AUTRES = re.compile(r"(.+) et (\d+) autres?")


@cache
def _modeles(prefixe: str) -> tuple[tuple[str, re.Pattern], ...]:
    """(clé, motif) des phrases d'un préfixe, les plus précises d'abord."""
    cles = [cle for cle in francais.TABLE if cle.startswith(prefixe)]
    # Le plus de texte fixe d'abord : « {0} libérés, fermeture forcée » avant « {0} libérés ».
    cles.sort(key=lambda c: len(re.sub(r"\{\d+\}", "", francais.TABLE[c])), reverse=True)
    motifs = []
    for cle in cles:
        morceaux = re.split(r"\{(\d+)\}", francais.TABLE[cle])
        # Un trou répété se reconnaît par une référence arrière, sinon le groupe serait défini deux fois.
        motif, vus = "", set()
        for i, morceau in enumerate(morceaux):
            if i % 2 == 0:
                motif += re.escape(morceau)
            elif morceau in vus:
                motif += f"(?P=a{morceau})"
            else:
                motif += f"(?P<a{morceau}>.+?)"
                vus.add(morceau)
        motifs.append((cle, re.compile(motif)))
    return tuple(motifs)


def _phrase(texte: str, prefixe: str) -> str | None:
    """La phrase d'un préfixe redite dans la langue affichée, ou None si un seul morceau reste inconnu."""
    for cle, motif in _modeles(prefixe):
        m = motif.fullmatch(texte)
        if m is None:
            continue
        trous = {}
        for nom, valeur in m.groupdict().items():
            numero = int(nom[1:])
            # Un trou libre n'est pas redit : une appli qui s'appellerait « Bureau » doit garder son nom.
            dit = _noms(valeur) if numero in TROUS_LIBRES.get(cle, ()) else _redire(valeur)
            if dit is None:
                break  # ce modèle ne convient pas : un autre, plus large, peut encore convenir
            trous[numero] = dit
        else:
            return textes.t(cle, *[trous[i] for i in sorted(trous)])
    return None


def _noms(valeur: str) -> str:
    """Des noms tels quels ; seul le « et 2 autres » d'une liste abrégée est redit."""
    if m := _ET_AUTRES.fullmatch(valeur):
        return textes.t("FmtEtAutres" if int(m[2]) > 1 else "FmtEtAutre", m[1], m[2])
    return valeur


def _valeur(morceau: str) -> str | None:
    """Une taille, une durée, un nombre ou une phrase connue ; None sinon."""
    if m := _TAILLE.fullmatch(morceau):
        unite = "FmtGo" if m[3] == "Go" else "FmtMo"
        nombre = m[1] if m[2] is None else m[1] + textes.t("MacFmtVirgule") + m[2]
        return textes.t(unite, nombre)
    if m := _HEURES.fullmatch(morceau):
        return textes.t("FmtHeures", m[1], m[2])
    if m := _MINUTES.fullmatch(morceau):
        return textes.t("FmtMinutes", m[1])
    if _NOMBRE.fullmatch(morceau):
        return morceau.replace(",", textes.t("MacFmtVirgule"))
    for prefixe in ("Jd", "Prof"):
        if (dit := _phrase(morceau, prefixe)) is not None:
            return dit
    return None


def _redire(texte: str) -> str | None:
    """Une valeur, ou une suite de valeurs séparées par des virgules. Tout ou rien."""
    if (dit := _valeur(texte)) is not None:
        return dit
    morceaux = texte.split(SEPARATEUR)
    # Un morceau peut contenir lui-même une virgule (« pression élevée, 12 % libre ») :
    # on essaie chaque coupure, la tête la plus longue d'abord.
    for i in range(len(morceaux) - 1, 0, -1):
        tete = _valeur(SEPARATEUR.join(morceaux[:i]))
        if tete is None:
            continue
        suite = _redire(SEPARATEUR.join(morceaux[i:]))
        if suite is not None:
            return tete + SEPARATEUR + suite
    return None


def _nom(stocke: str, prefixe: str) -> str:
    if textes.langue() == textes.REFERENCE:
        return stocke
    dit = _phrase(stocke, prefixe)
    return stocke if dit is None else dit


def nom_action(action: str) -> str:
    return _nom(action, "Act")


def nom_profil(profil: str) -> str:
    return _nom(profil, "Prof")


def nom_appli(appli: str) -> str:
    """La colonne « appli » du journal : un nom d'appli, sauf quelques phrases à elle."""
    dit = _nom(appli, "Ja")
    # Sur une ligne « Profil », cette colonne porte le nom du profil.
    return nom_profil(appli) if dit == appli else dit


def nom_detail(detail: str) -> str:
    # En français, rendre la chaîne stockée garantit le même affichage qu'avant, sans la recomposer.
    if textes.langue() == textes.REFERENCE or not detail:
        return detail
    dit = _redire(detail)
    return detail if dit is None else dit   # une ligne non reconnue reste entière en français
