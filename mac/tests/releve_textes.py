"""
Relève tous les textes que RamWatch pour Mac affiche, dans des situations fabriquées et fixes.

    python tests/releve_textes.py <dossier mac> [--sortie releve.json]

<dossier mac> est celui qui contient ramwatch/ (l'original ou une copie) ; rien n'y est écrit.
Sortie : un objet JSON {scène: [textes dans l'ordre d'affichage]}. Code 1 si une scène a échoué.
L'interface est factice (faux_mac.py) : le relevé est le même sous Windows et sous macOS.
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True   # ne pas semer de __pycache__ dans le code relevé


def main() -> int:
    analyseur = argparse.ArgumentParser(description="Relevé des textes affichés par RamWatch pour Mac.")
    analyseur.add_argument("racine", type=Path, help="dossier mac/ qui contient ramwatch/")
    analyseur.add_argument("--sortie", type=Path, help="fichier JSON ; sinon la sortie standard")
    arguments = analyseur.parse_args()
    racine = arguments.racine.resolve()
    if not (racine / "ramwatch" / "__init__.py").is_file():
        analyseur.error(f"pas de dossier ramwatch dans {racine}")

    # L'ordre de parcours des ensembles varie d'un lancement à l'autre sans graine fixe.
    if os.environ.get("PYTHONHASHSEED") != "0":
        os.environ["PYTHONHASHSEED"] = "0"
        return subprocess.call([sys.executable, *sys.argv])

    import releve_outils
    releve, erreurs = releve_outils.jouer(racine)
    texte = json.dumps(releve, ensure_ascii=False, indent=1) + "\n"
    if arguments.sortie:
        arguments.sortie.write_text(texte, encoding="utf-8", newline="\n")
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stdout.write(texte)
    print(f"{len(releve)} scènes, {sum(map(len, releve.values()))} lignes relevées, {len(erreurs)} erreur(s)",
          file=sys.stderr)
    for erreur in erreurs:
        print("ERREUR " + erreur, file=sys.stderr)
    return 1 if erreurs else 0


if __name__ == "__main__":
    sys.exit(main())
