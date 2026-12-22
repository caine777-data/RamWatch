"""Les tables de traduction : complètes, mêmes trous, et aucune phrase composée trop tôt."""

import ast
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from ramwatch import textes

MAC = Path(__file__).resolve().parent.parent
TRADUITES = [code for code in textes.LANGUES if code != textes.REFERENCE]


@pytest.mark.parametrize("code", TRADUITES)
def test_la_table_est_complete_et_garde_ses_trous(code):
    assert textes.defauts(textes.LANGUES[code]) == []


def _appels_au_chargement(noeud):
    """Les appels exécutés à l'import : tout ce qui n'est pas dans le corps d'une fonction."""
    if isinstance(noeud, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
        enfants = [*noeud.args.defaults, *(d for d in noeud.args.kw_defaults if d is not None)]
    else:
        enfants = ast.iter_child_nodes(noeud)
        if isinstance(noeud, ast.Call):
            yield noeud
    for enfant in enfants:
        yield from _appels_au_chargement(enfant)


def test_aucune_phrase_n_est_figee_a_l_import():
    # La langue change en cours de route : une phrase lue au chargement resterait dans l'ancienne.
    fautes = []
    for fichier in sorted((MAC / "ramwatch").glob("*.py")):
        for appel in _appels_au_chargement(ast.parse(fichier.read_text(encoding="utf-8"))):
            cible = appel.func
            if (isinstance(cible, ast.Attribute) and cible.attr in ("t", "dire")
                    and isinstance(cible.value, ast.Name) and cible.value.id == "textes"):
                fautes.append(f"{fichier.name}:{appel.lineno}")
    assert fautes == []


@pytest.mark.parametrize("code", TRADUITES)
def test_toutes_les_scenes_se_jouent_dans_la_langue(code, tmp_path):
    """Un trou mal nommé ou une clé mal écrite ne se voit qu'en affichant : on rejoue le relevé."""
    sortie = tmp_path / "releve.json"
    environnement = dict(os.environ, PYTHONHASHSEED="0", PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8",
                         RAMWATCH_LANGUE=code)
    fait = subprocess.run(
        [sys.executable, str(MAC / "tests" / "releve_textes.py"), str(MAC), "--sortie", str(sortie)],
        env=environnement, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600,
        check=False)
    assert fait.returncode == 0, fait.stderr[-4000:]
    releve = json.loads(sortie.read_text(encoding="utf-8"))
    reference = json.loads((MAC / "tests" / "reference_fr.json").read_text(encoding="utf-8"))
    assert releve != reference, "la langue demandée n'a pas été prise en compte"
