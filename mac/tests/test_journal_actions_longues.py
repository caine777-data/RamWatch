"""Les actions plus larges que leur colonne se découpent entières.

Les pages qui affichent le résultat demandent AppKit : le relevé des textes les couvre.
"""

from ramwatch import journal, textes


def test_une_action_longue_reste_entiere():
    journal.ecrire("Ménage du disque", "Corbeille", "3 Mo récupérés")
    journal.ecrire("Veilleur du disque", "", textes.fr("JdMacParcoursLong"))
    journal.ecrire("Fermé", "Notes", "1,0 Go libérés")
    lignes = journal.chemin().read_text(encoding="utf-8-sig").splitlines()
    decoupes = [journal.couper(ligne[21:]) for ligne in lignes[-3:]]
    assert [action for action, _ in decoupes] == ["Ménage du disque", "Veilleur du disque", "Fermé"]
    assert [reste.strip() for _, reste in decoupes] == [
        "Corbeille : 3 Mo récupérés", ": " + textes.fr("JdMacParcoursLong"), "Notes : 1,0 Go libérés"]
