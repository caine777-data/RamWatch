"""
Ce que le mode automatique observe sur le vrai Mac avant d'agir : appli au premier plan,
plein écran, applis qui jouent du son, applis qui savent « Quitter ».

- Fenêtres : CGWindowListCopyWindowInfo (Quartz). Le numéro du propriétaire et la taille
  d'une fenêtre se lisent sans autorisation ; seul le titre en demanderait une, et on n'en a pas besoin.
- Son : objets « processus » de CoreAudio (macOS 14.2 et plus), lus par ctypes. Sur un macOS
  plus ancien, la propriété n'existe pas : aucune appli n'est vue comme sonore, et le journal
  technique le note une fois.

Chaque sonde rend une valeur prudente en cas d'échec (personne au premier plan, pas de plein
écran) : une sonde en panne ne doit jamais faire fermer une appli qu'elle aurait protégée.
Le seul cas « prudent » qui protège moins est le son ; il est signalé dans le journal technique.
"""

import ctypes
import ctypes.util
import logging

from AppKit import NSScreen, NSWorkspace
from Quartz import (
    CGWindowListCopyWindowInfo, kCGNullWindowID, kCGWindowBounds, kCGWindowLayer, kCGWindowListExcludeDesktopElements,
    kCGWindowListOptionOnScreenOnly, kCGWindowOwnerPID,
)

from . import actions
from .protections import ContexteProtections

log = logging.getLogger("ramwatch")

POLITIQUE_INTERDITE = 2   # NSApplicationActivationPolicyProhibited : démon sans interface, rien à « Quitter »
TOLERANCE_PLEIN_ECRAN_PT = 2

# CoreAudio : sélecteurs en quatre caractères (AudioHardware.h).
OBJET_SYSTEME = 1         # kAudioObjectSystemObject


def _code(quatre: str) -> int:
    return int.from_bytes(quatre.encode("ascii"), "big")


class _Adresse(ctypes.Structure):
    _fields_ = [("selecteur", ctypes.c_uint32), ("portee", ctypes.c_uint32), ("element", ctypes.c_uint32)]


LISTE_PROCESSUS = _code("prs#")     # kAudioHardwarePropertyProcessObjectList
PID_PROCESSUS = _code("ppid")       # kAudioProcessPropertyPID
SORTIE_ACTIVE = _code("piro")       # kAudioProcessPropertyIsRunningOutput
PORTEE_GLOBALE = _code("glob")      # kAudioObjectPropertyScopeGlobal


class SondeSon:
    """Pids des processus qui envoient du son en ce moment."""

    def __init__(self) -> None:
        self._lib = None
        self._absente_notee = False
        chemin = ctypes.util.find_library("CoreAudio")
        if chemin:
            self._lib = ctypes.CDLL(chemin)
            self._lib.AudioObjectGetPropertyDataSize.argtypes = [
                ctypes.c_uint32, ctypes.POINTER(_Adresse), ctypes.c_uint32, ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
            self._lib.AudioObjectGetPropertyData.argtypes = [
                ctypes.c_uint32, ctypes.POINTER(_Adresse), ctypes.c_uint32, ctypes.c_void_p,
                ctypes.POINTER(ctypes.c_uint32), ctypes.c_void_p]

    def _lire(self, objet: int, selecteur: int, taille: int) -> bytes | None:
        adresse = _Adresse(selecteur, PORTEE_GLOBALE, 0)
        n = ctypes.c_uint32(taille)
        tampon = ctypes.create_string_buffer(taille)
        if self._lib.AudioObjectGetPropertyData(objet, ctypes.byref(adresse), 0, None, ctypes.byref(n), tampon) != 0:
            return None
        return tampon.raw[: n.value]

    def pids(self) -> set[int]:
        if self._lib is None:
            return set()
        adresse = _Adresse(LISTE_PROCESSUS, PORTEE_GLOBALE, 0)
        taille = ctypes.c_uint32(0)
        if self._lib.AudioObjectGetPropertyDataSize(OBJET_SYSTEME, ctypes.byref(adresse), 0, None, ctypes.byref(taille)) != 0:
            if not self._absente_notee:
                log.warning("CoreAudio ne liste pas les processus (macOS antérieur à 14.2) : le son ne protège rien")
                self._absente_notee = True
            return set()
        brut = self._lire(OBJET_SYSTEME, LISTE_PROCESSUS, taille.value) or b""
        objets = [int.from_bytes(brut[i:i + 4], "little") for i in range(0, len(brut) - 3, 4)]
        sonores = set()
        for objet in objets:
            actif = self._lire(objet, SORTIE_ACTIVE, 4)
            if actif and int.from_bytes(actif, "little"):
                pid = self._lire(objet, PID_PROCESSUS, 4)
                if pid:
                    sonores.add(int.from_bytes(pid, "little", signed=True))
        return sonores


def plein_ecran() -> bool:
    """Vrai si l'appli au premier plan a une fenêtre qui couvre tout un écran."""
    app = NSWorkspace.sharedWorkspace().frontmostApplication()
    if app is None:
        return False
    pid = app.processIdentifier()
    ecrans = [e.frame().size for e in NSScreen.screens()]
    fenetres = CGWindowListCopyWindowInfo(kCGWindowListOptionOnScreenOnly | kCGWindowListExcludeDesktopElements,
                                          kCGNullWindowID) or []
    for f in fenetres:
        if f.get(kCGWindowOwnerPID) != pid or f.get(kCGWindowLayer, 1) != 0:
            continue
        cadre = f.get(kCGWindowBounds) or {}
        largeur, hauteur = cadre.get("Width", 0), cadre.get("Height", 0)
        if any(abs(largeur - e.width) <= TOLERANCE_PLEIN_ECRAN_PT and abs(hauteur - e.height) <= TOLERANCE_PLEIN_ECRAN_PT
               for e in ecrans):
            return True
    return False


def pids_fermables() -> set[int]:
    """Processus principaux des applis de macOS (Dock ou barre des menus) : ils savent « Quitter »."""
    return {app.processIdentifier() for app in NSWorkspace.sharedWorkspace().runningApplications()
            if app.activationPolicy() != POLITIQUE_INTERDITE}


_son = None


def lire_contexte() -> ContexteProtections:
    """Tout ce qu'il faut pour protections.analyser. Quelques millisecondes : seulement avant d'agir."""
    global _son
    if _son is None:
        _son = SondeSon()
    return ContexteProtections(
        premier_plan=actions.nom_premier_plan(),
        plein_ecran=plein_ecran(),
        pids_sonores=_son.pids(),
        pids_fermables=pids_fermables(),
    )
