"""Script d'entrée de PyInstaller : RamWatch.app lance ce fichier, qui lance l'appli."""

import sys

from ramwatch.appli import main

sys.exit(main())
