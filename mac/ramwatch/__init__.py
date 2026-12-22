"""
RamWatch pour macOS : veilleur de mémoire dans la barre des menus.

Sur Mac, RamWatch prévient et ferme ; il ne vide pas la mémoire d'une autre appli
et ne baisse pas sa priorité, ce que macOS n'autorise pas (voir mac/CADRAGE.md).

Couches :
- règles et fichiers, sans dépendance au système (testées partout) : horloge, chemins,
  seuils, format, niveaux, groupes, detecteurs, journal, historique, reglages, demarrage,
  suivi_demarrage, entrees_demarrage, applis_dormantes, veilleur_disque, menage_disque ;
- lecture du système par ctypes (systeme) et actions par AppKit (actions) ;
- interface PyObjC : appli (barre des menus), icone, panneau, charte.
"""

# Numérotation à part de Windows (0.1, 0.2…), source unique : le workflow mac.yml vérifie
# qu'un tag mac-vX.Y.Z lui correspond, et PyInstaller la copie dans Info.plist.
VERSION = "0.10.0"
