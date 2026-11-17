"""
Éléments de menu reliés à des fonctions Python.

NSMenuItem appelle une méthode Objective-C sur une cible : CibleMenu fait le pont vers
une fonction Python. Les cibles sont gardées par le menu qui les crée, sinon Python les
libérerait et le clic n'aurait plus de destinataire.
"""

from collections.abc import Callable

import objc
from AppKit import NSMenu, NSMenuItem
from Foundation import NSObject


class CibleMenu(NSObject):
    def initAvecFonction_(self, fonction):
        self = objc.super(CibleMenu, self).init()
        if self is None:
            return None
        self.fonction = fonction
        return self

    def executer_(self, _element):
        self.fonction()


class Menu:
    """NSMenu qui garde ses cibles en vie."""

    def __init__(self, titre: str = "") -> None:
        self.ns = NSMenu.alloc().initWithTitle_(titre)
        self.ns.setAutoenablesItems_(False)
        self._cibles: list = []  # CibleMenu et sous-menus

    def element(self, titre: str, fonction: Callable[[], None] | None = None, coche: bool = False,
                actif: bool = True) -> NSMenuItem:
        """Ajoute un élément ; sans fonction, c'est une ligne d'information grisée."""
        el = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(titre, None, "")
        if fonction is not None:
            cible = CibleMenu.alloc().initAvecFonction_(fonction)
            self._cibles.append(cible)
            el.setTarget_(cible)
            el.setAction_("executer:")
        el.setEnabled_(actif and fonction is not None)
        el.setState_(1 if coche else 0)
        self.ns.addItem_(el)
        return el

    def sous_menu(self, titre: str) -> "Menu":
        sous = Menu(titre)
        el = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(titre, None, "")
        el.setSubmenu_(sous.ns)
        self.ns.addItem_(el)
        self._cibles.append(sous)  # garde aussi les cibles du sous-menu
        return sous

    def separateur(self) -> None:
        self.ns.addItem_(NSMenuItem.separatorItem())
