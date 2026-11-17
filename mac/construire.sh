#!/bin/bash
# Construit RamWatch pour Mac : icône .icns, RamWatch.app (PyInstaller), puis RamWatch-macOS.dmg.
# À lancer depuis mac/ sur un Mac (la CI le fait sur macos-latest), après :
#   python -m pip install -r requirements-dev.txt
# Résultat : mac/dist/RamWatch.app et mac/dist/RamWatch-macOS.dmg.

set -euo pipefail
cd "$(dirname "$0")"

ASSETS=../windows/assets
mkdir -p build dist

# --- Icône : tirée du même SVG que Windows (cahier § 7) ------------------------------
# rsvg-convert rend le SVG net jusqu'à 1024 px ; sans lui, on agrandit le PNG de 256 px (moins net).
ICONSET=build/RamWatch.iconset
rm -rf "$ICONSET" && mkdir -p "$ICONSET"
for taille in 16 32 128 256 512; do
  double=$((taille * 2))
  if command -v rsvg-convert >/dev/null; then
    rsvg-convert -w "$taille" -h "$taille" "$ASSETS/ramwatch.svg" -o "$ICONSET/icon_${taille}x${taille}.png"
    rsvg-convert -w "$double" -h "$double" "$ASSETS/ramwatch.svg" -o "$ICONSET/icon_${taille}x${taille}@2x.png"
  else
    sips -z "$taille" "$taille" "$ASSETS/ramwatch-256.png" --out "$ICONSET/icon_${taille}x${taille}.png" >/dev/null
    sips -z "$double" "$double" "$ASSETS/ramwatch-256.png" --out "$ICONSET/icon_${taille}x${taille}@2x.png" >/dev/null
  fi
done
# Aux petites tailles, le hibou simplifié (sans pattes ni jauge), comme l'.ico de Windows.
if command -v rsvg-convert >/dev/null; then
  rsvg-convert -w 16 -h 16 "$ASSETS/ramwatch-petit.svg" -o "$ICONSET/icon_16x16.png"
fi
iconutil -c icns "$ICONSET" -o build/RamWatch.icns

# --- Appli ---------------------------------------------------------------------------
python -m PyInstaller --noconfirm --clean --distpath dist --workpath build/pyinstaller RamWatch.spec

# --- Image disque : l'appli et un raccourci vers Applications, à glisser ----------------
DMG=dist/RamWatch-macOS.dmg
PREPARATION=build/dmg
rm -rf "$PREPARATION" "$DMG" && mkdir -p "$PREPARATION"
cp -R dist/RamWatch.app "$PREPARATION/"
ln -s /Applications "$PREPARATION/Applications"
hdiutil create -volname "RamWatch" -srcfolder "$PREPARATION" -ov -format UDZO "$DMG"

echo "Construit : $DMG"
