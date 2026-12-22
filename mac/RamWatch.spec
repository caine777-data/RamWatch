# Construction de RamWatch.app par PyInstaller (appelé par construire.sh, sur la CI macOS).
#
# Appli de barre des menus : LSUIElement la retire du Dock. La version vient de
# ramwatch/__init__.py, source unique, pour que « À propos » et le Finder disent la même chose.
# PyInstaller signe l'appli « ad hoc » : sans cela, macOS refuse de lancer un binaire arm64.

import re
from pathlib import Path

VERSION = re.search(r'VERSION = "([^"]+)"', Path("ramwatch/__init__.py").read_text(encoding="utf-8")).group(1)

analyse = Analysis(
    ["lancer.py"],
    pathex=["."],
    # Les modules AppKit sont chargés à la demande par PyObjC : on les nomme pour qu'ils soient emballés.
    hiddenimports=["AppKit", "Foundation", "objc"],
    excludes=["tkinter", "unittest", "pydoc"],
)
pyz = PYZ(analyse.pure)
exe = EXE(
    pyz,
    analyse.scripts,
    [],
    exclude_binaries=True,
    name="RamWatch",
    console=False,
    target_arch="arm64",  # Mac d'essai à puce Apple (cadrage § 7) ; pas de build Intel pour l'instant
)
collecte = COLLECT(exe, analyse.binaries, analyse.datas, name="RamWatch")
app = BUNDLE(
    collecte,
    name="RamWatch.app",
    icon="build/RamWatch.icns",
    bundle_identifier="fr.icareetdedale.ramwatch",
    version=VERSION,
    info_plist={
        "CFBundleName": "RamWatch",
        "CFBundleDisplayName": "RamWatch",
        "CFBundleShortVersionString": VERSION,
        "CFBundleVersion": VERSION,
        "LSUIElement": True,
        "LSMinimumSystemVersion": "12.0",
        "NSHumanReadableCopyright": "© 2026 Icare & Dédale, tous droits réservés",
        # Les langues de ramwatch/langues : macOS les liste alors pour l'appli (Réglages Système, Langue et région).
        "CFBundleLocalizations": ["fr", "en", "de", "es", "it"],
    },
)
