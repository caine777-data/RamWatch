"""
Actions sur les applis : Fermer (« Quitter », comme Cmd+Q) et Forcer, plus ce qu'il faut
savoir d'une appli pour l'afficher (icône, premier plan).

Fermer passe par NSRunningApplication.terminate : l'appli peut demander d'enregistrer, et si
elle refuse de quitter, RamWatch n'insiste pas (cahier § 4). Forcer reste un geste manuel.
Une appli sans interface (exécutable nu, comme ollama) reçoit SIGTERM, l'équivalent poli.
"""

import os
import signal

from AppKit import NSRunningApplication, NSWorkspace
from Foundation import NSURL

from .groupes import Groupe, cle_appli


def _application(groupe: Groupe):
    """NSRunningApplication de l'appli, ou None pour un processus sans interface."""
    app = NSRunningApplication.runningApplicationWithProcessIdentifier_(groupe.pid_principal)
    if app is not None or not groupe.bundle:
        return app
    # Le processus principal a pu changer (appli relancée) : on cherche par l'emplacement du .app.
    for candidate in NSWorkspace.sharedWorkspace().runningApplications():
        url = candidate.bundleURL()
        if url is not None and url.path() == groupe.bundle:
            return candidate
    return None


def _signaler(pids: list[int], sig: int) -> None:
    for pid in pids:
        try:
            os.kill(pid, sig)
        except ProcessLookupError:
            pass  # déjà parti : c'est ce qu'on voulait
        except PermissionError:
            pass  # processus d'un autre utilisateur : RamWatch n'y touche pas


def fermer(groupe: Groupe) -> bool:
    """Demande à l'appli de quitter. Renvoie faux si macOS a refusé de transmettre la demande."""
    app = _application(groupe)
    if app is not None:
        return bool(app.terminate())
    _signaler([groupe.pid_principal], signal.SIGTERM)
    return True


def forcer(groupe: Groupe) -> None:
    """Fermeture forcée : un travail non enregistré est perdu. Seulement à la demande de l'utilisateur."""
    app = _application(groupe)
    if app is not None:
        app.forceTerminate()
    # Les assistants qui survivraient à leur appli (rare) partent avec elle.
    _signaler(groupe.pids, signal.SIGKILL)


def compter_vivants(groupe: Groupe) -> int:
    """Processus de l'appli encore en vie (signal 0 : on vérifie sans rien envoyer)."""
    vivants = 0
    for pid in groupe.pids:
        try:
            os.kill(pid, 0)
            vivants += 1
        except ProcessLookupError:
            pass
        except PermissionError:
            vivants += 1  # il existe, il n'est simplement pas à nous
    return vivants


def icone(groupe: Groupe):
    """Icône de l'appli (NSImage), ou None : le panneau dessine alors l'initiale."""
    app = _application(groupe)
    if app is not None and app.icon() is not None:
        return app.icon()
    if groupe.bundle:
        return NSWorkspace.sharedWorkspace().iconForFile_(groupe.bundle)
    return None


def relancer(chemin: str) -> bool:
    """Rouvre une appli (son .app, ou un exécutable) comme un double-clic dans le Finder."""
    return bool(NSWorkspace.sharedWorkspace().openURL_(NSURL.fileURLWithPath_(chemin)))


def nom_premier_plan() -> str | None:
    """Nom de l'appli au premier plan, au sens du regroupement de RamWatch."""
    app = NSWorkspace.sharedWorkspace().frontmostApplication()
    if app is None:
        return None
    url = app.bundleURL()
    return cle_appli(url.path())[0] if url is not None else app.localizedName()
