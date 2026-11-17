"""
Déroulé d'une fermeture depuis le panneau : Fermé, Résiste puis Forcer, retrait de la ligne.
Les actions sur le système sont simulées.
"""

from conftest import MO, groupe

from ramwatch import historique, journal
from ramwatch.fermetures import FERME, FERMETURE, RESISTE, SuiviFermetures
from ramwatch.reglages import Reglages


class FauxSysteme:
    def __init__(self) -> None:
        self.vivants = 3
        self.fermes, self.forces = [], []

    def fermer(self, g):
        self.fermes.append(g.nom)
        return True

    def forcer(self, g):
        self.forces.append(g.nom)
        self.vivants = 0


def suivi(faux):
    return SuiviFermetures(faux.fermer, faux.forcer, lambda g: faux.vivants, Reglages())


def test_une_appli_qui_quitte_est_notee_fermee_puis_retiree(temps):
    faux = FauxSysteme()
    s, safari = suivi(faux), groupe("Safari", 3400)
    s.demander(safari)
    assert faux.fermes == ["Safari"] and s.etat(safari).mode == FERMETURE
    temps.avancer_secondes(2)
    faux.vivants = 0
    s.avancer()
    assert s.etat(safari).mode == FERME
    assert s.etat(safari).texte == "Fermé · 3,3 Go libérés"
    assert "Fermé         Safari : 3,3 Go libérés" in journal.dernieres_lignes(1)[0]
    _, gains = historique.lire(temps.instant.replace(hour=0))
    assert gains[0].durable and gains[0].octets == 3400 * MO
    temps.avancer_secondes(2)
    s.avancer()
    assert s.etat(safari) is None, "la ligne s'efface"


def test_au_bout_de_10_s_l_appli_qui_refuse_propose_forcer(temps):
    faux = FauxSysteme()
    s, pages = suivi(faux), groupe("Pages", 800)
    s.demander(pages)
    for _ in range(19):
        temps.avancer_secondes(0.5)
        s.avancer()
    assert s.etat(pages).mode == FERMETURE, "9,5 s : on attend encore"
    temps.avancer_secondes(0.5)
    s.avancer()
    assert s.etat(pages).mode == RESISTE
    assert faux.forces == [], "jamais forcé sans clic"
    s.forcer(pages)
    assert faux.forces == ["Pages"] and s.etat(pages).mode == FERME
    assert journal.dernieres_lignes(1)[0].endswith("Pages : 0,8 Go libérés, fermeture forcée à la main")


def test_une_appli_en_cours_de_fermeture_garde_sa_ligne():
    faux = FauxSysteme()
    s = suivi(faux)
    mail, safari, chrome, notes = groupe("Mail", 300), groupe("Safari", 900), groupe("Chrome", 800), groupe("Notes", 200)
    s.demander(mail)
    noms = [g.nom for g in s.lignes([safari, chrome, notes])]
    assert noms == ["Safari", "Chrome", "Mail"], "Mail reste visible, Notes laisse sa place"


def test_chaque_fermeture_manuelle_est_comptee(temps):
    faux = FauxSysteme()
    reglages = Reglages()
    s = SuiviFermetures(faux.fermer, faux.forcer, lambda g: 0, reglages)
    for _ in range(2):
        s.demander(groupe("Teams"))
        s.avancer()
    assert reglages.compter_fermeture_manuelle("Teams") == 3
