"""
Le français affiché n'a pas changé d'un caractère : relève la copie de travail (releve_textes.py)
et la compare à reference_fr.json, le relevé du code d'avant les tables de traduction.

Le relevé part dans son propre processus : ses faux modules AppKit ne touchent pas les autres essais.
Un changement de texte voulu se valide en refaisant la référence :
    python tests/releve_textes.py . --sortie tests/reference_fr.json
"""

import difflib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
REFERENCE = TESTS / "reference_fr.json"
ECARTS_MONTRES = 15     # au-delà, le message devient illisible ; le nombre total est donné
DELAI_MAX_S = 600


def _relever(tmp_path: Path) -> dict[str, list[str]]:
    sortie = tmp_path / "releve.json"
    environnement = dict(os.environ, PYTHONHASHSEED="0", PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8",
                         RAMWATCH_LANGUE="fr")
    fait = subprocess.run(
        [sys.executable, str(TESTS / "releve_textes.py"), str(TESTS.parent), "--sortie", str(sortie)],
        env=environnement, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=DELAI_MAX_S)
    if fait.returncode != 0:
        pytest.fail("le relevé des textes a échoué :\n" + fait.stderr[-4000:], pytrace=False)
    return json.loads(sortie.read_text(encoding="utf-8"))


def _ecarts(attendu: dict[str, list[str]], obtenu: dict[str, list[str]]) -> list[str]:
    """Un bloc par passage qui diffère. repr() rend visibles les espaces insécables et autres invisibles."""
    ecarts = [f"scène disparue : {nom}" for nom in attendu if nom not in obtenu]
    ecarts += [f"scène sans référence : {nom}" for nom in obtenu if nom not in attendu]
    for nom, avant in attendu.items():
        apres = obtenu.get(nom)
        if apres is None or apres == avant:
            continue
        for genre, i1, i2, j1, j2 in difflib.SequenceMatcher(a=avant, b=apres, autojunk=False).get_opcodes():
            if genre == "equal":
                continue
            attendus = "".join(f"\n      {ligne!r}" for ligne in avant[i1:i2]) or " (rien)"
            obtenus = "".join(f"\n      {ligne!r}" for ligne in apres[j1:j2]) or " (rien)"
            ecarts.append(f"scène {nom}, ligne {i1 + 1}\n    attendu :{attendus}\n    obtenu :{obtenus}")
    return ecarts


def test_francais_inchange(tmp_path):
    attendu = json.loads(REFERENCE.read_text(encoding="utf-8"))
    ecarts = _ecarts(attendu, _relever(tmp_path))
    if ecarts:
        pytest.fail(f"{len(ecarts)} écart(s) avec le français d'origine\n\n"
                    + "\n\n".join(ecarts[:ECARTS_MONTRES]), pytrace=False)
