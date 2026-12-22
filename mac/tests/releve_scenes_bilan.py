"""
Scènes du Bilan (courbe et récits des ralentissements) et de la page Conseils, à partir d'un
historique, d'un journal et d'un résumé fabriqués.
"""

from datetime import timedelta

from releve_outils import DEPART, GO, MO, scene


class Histoire:
    """Historique des 24 dernières heures : des tranches d'une mesure par minute."""

    def __init__(self, m) -> None:
        self.m = m
        self.lignes: list[tuple] = []

    def quand(self, il_y_a: int):
        return DEPART - timedelta(minutes=il_y_a)

    def tranche(self, il_y_a: int, duree: int, libre: int = 60, appli: str = "Google Chrome", go: float = 2.0,
                cause: str = "", appli_cause: str = "", swap_go: float = 1.0, processeur: int = 20) -> None:
        for i in range(duree):
            quand = self.quand(il_y_a - i)
            # La grosse appli grossit au fil de la tranche : le récit dit « est passé de … à … ».
            octets = int((go + (i / max(1, duree - 1) if libre < 15 else 0)) * GO)
            self.lignes.append((quand, f"M;{quand:%Y-%m-%dT%H:%M:%S};{100 - libre};{libre};{int(swap_go * GO)};"
                                       f"{16 * GO};{appli};{octets};{processeur};10;100;-1;{cause};{appli_cause}"))

    def gain(self, il_y_a: int, appli: str, mo: int) -> None:
        quand = self.quand(il_y_a)
        self.lignes.append((quand, f"G;{quand:%Y-%m-%dT%H:%M:%S};1;Fermeture;{appli};{mo * MO}"))

    def journal(self, il_y_a: int, action: str, appli: str, detail: str = "") -> None:
        self.m.ligne_journal(self.quand(il_y_a), action, appli, detail)

    def bilan(self, etiquette: str = "", mode_auto: bool = True) -> None:
        self.m.ecrire("historique.csv", "".join(ligne + "\n" for _q, ligne in sorted(self.lignes, key=lambda x: x[0])))
        f = self.m.fenetre(reglages=self.m.reglages(ModeAuto=mode_auto))
        self.m.photo(f, "Bilan", etiquette)


@scene("bilan/vide")
def bilan_vide(m):
    m.photo(m.fenetre(), "Bilan")


@scene("bilan/une-fermeture")
def bilan_une(m):
    h = Histoire(m)
    h.tranche(600, 400, libre=55)
    h.tranche(200, 10, libre=8)
    h.tranche(150, 100, libre=55, processeur=-1)
    h.journal(195, "Fermeture", "Microsoft Teams", "1,8 Go, pression mémoire élevée (92 %), après préavis")
    h.journal(194, "Fermé", "Microsoft Teams", "1,8 Go libérés")
    h.gain(194, "Microsoft Teams", 1800)
    h.bilan()


@scene("bilan/en-cours")
def bilan_en_cours(m):
    h = Histoire(m)
    h.tranche(300, 280, libre=60)
    h.tranche(12, 13, libre=12)
    h.bilan("orange en cours")
    h.tranche(12, 13, libre=5, appli="", go=0)
    h.bilan("rouge sans appli nommée")


@scene("bilan/actions-mêlées")
def bilan_melees(m):
    h = Histoire(m)
    h.tranche(900, 800, libre=50)
    h.tranche(700, 8, libre=7)
    h.tranche(750, 3, libre=7)
    h.journal(699, "Fermeture", "Teams", "1,0 Go")
    h.journal(698, "Fermé", "Teams", "1,0 Go libérés")
    h.journal(698, "Forcé", "Steam", "1,0 Go, lanceur sans interface")
    h.journal(697, "Redémarrage", "Chrome", "2,0 Go, fermeture demandée")
    h.journal(697, "Redémarré", "Chrome", "2,0 Go rendus")
    h.journal(696, "Libéré", "Ollama", "3,0 Go rendus")
    h.journal(696, "Avant jeu", "4 applis", "1,0 Go, fermeture demandée : A, B, C et 1 autre")
    h.journal(695, "Fermé", "Pages", "1,0 Go libérés")
    h.journal(695, "Forcé", "Zoom", "1,0 Go libérés, fermeture forcée à la main")
    h.gain(698, "Teams", 1024)
    h.bilan("tous les verbes, avec gain")
    h.tranche(400, 4, libre=8)
    for nom in ("A", "B", "C", "D"):
        h.journal(399, "Fermé", nom, "1,0 Go libérés")
    h.tranche(300, 4, libre=8)
    for nom in ("A", "B", "C", "D", "E"):
        h.journal(299, "Fermé", nom, "1,0 Go libérés")
    h.tranche(200, 4, libre=8)
    for nom in ("A", "B", "C"):
        h.journal(199, "Fermeture", nom, "1,0 Go")
        h.journal(198, "Fermé", nom, "1,0 Go libérés")
    h.bilan("listes de quatre, cinq et trois noms")


@scene("bilan/refus")
def bilan_refus(m):
    h = Histoire(m)
    h.tranche(900, 800, libre=50)
    for il_y_a, action, detail in ((700, "Annulé", "fermeture annulée"), (500, "Jamais", "ajouté"),
                                   (300, "Sans réponse", "rien n'est fermé")):
        h.tranche(il_y_a, 5, libre=12)
        h.journal(il_y_a - 1, action, "Pages", detail)
    h.bilan()


@scene("bilan/sans-intervention")
def bilan_sans(m):
    h = Histoire(m)
    h.tranche(900, 800, libre=50)
    h.tranche(700, 5, libre=12)
    h.tranche(500, 5, libre=12)
    h.journal(505, "Partie", "Hades", "jeu détecté")
    h.journal(480, "Partie", "jeu", "terminée")
    h.tranche(300, 5, libre=12)
    h.journal(310, "Mode auto", "RamWatch", "désactivé")
    h.journal(280, "Mode auto", "RamWatch", "activé")
    h.bilan("intervention absente, partie, mode coupé")
    h.tranche(100, 5, libre=12)
    h.journal(99, "De côté", "4 applis", "1,0 Go, fermeture demandée : A, B")
    h.bilan("mise de côté à la main")
    h.bilan("mode automatique coupé à présent", mode_auto=False)


@scene("bilan/autres-causes")
def bilan_autres(m):
    lots = (
        (("disque", "mds"), ("processeur", ""), ("bridé-secteur", "")),
        (("bridé-batterie", ""), ("carte", "Blender"), ("carte", "")),
        (("disque", ""), ("processeur", "ffmpeg"), ("disque", "Spotlight")),
    )
    for lot in lots:
        h = Histoire(m)
        h.tranche(900, 800, libre=60)
        for i, (cause, appli) in enumerate(lot):
            h.tranche(90 * (3 - i), 5, libre=60, cause=cause, appli_cause=appli)
        h.bilan(", ".join(c for c, _a in lot))
    h = Histoire(m)
    h.tranche(8, 9, libre=60, cause="disque", appli_cause="mds")
    h.bilan("cause en cours")


@scene("bilan/appli-qui-grossit")
def bilan_croissance(m):
    h = Histoire(m)
    h.tranche(300, 280, libre=60)
    h.tranche(12, 13, libre=12, go=5.0)
    h.bilan()


@scene("bilan/causes-en-cours")
def bilan_causes_presentes(m):
    """Cause encore là : un récit ouvert, en « Depuis … », pour chaque cause."""
    for cause, appli in (("carte", "Blender"), ("carte", ""), ("processeur", "ffmpeg"), ("processeur", ""),
                         ("disque", ""), ("bridé-secteur", ""), ("bridé-batterie", "")):
        h = Histoire(m)
        h.tranche(8, 9, libre=60, cause=cause, appli_cause=appli)
        h.bilan(f"{cause} {appli}")


# --- Conseils -----------------------------------------------------------------------------

def _resume(m, rouges: int, besoin_go: int, jours: int = 10) -> None:
    m.ecrire("resume.csv", "".join(
        f"J;{(DEPART - timedelta(days=j)).date().isoformat()};900;{rouges};{besoin_go * GO};{16 * GO}\n"
        for j in range(jours, 0, -1)))


@scene("conseils/rien")
def conseils_rien(m):
    f = m.fenetre()
    m.photo(f, "Conseils")


@scene("conseils/swap-videur-et-memoire")
def conseils_tout(m):
    h = Histoire(m)
    h.tranche(100, 30, libre=40, swap_go=11.0)
    m.ecrire("historique.csv", "".join(ligne + "\n" for _q, ligne in h.lignes))
    groupes = [m.groupe("CleanMyMac X", 200)]
    for rouges, besoin in ((130, 21), (130, 12), (0, 12), (3, 12)):
        _resume(m, rouges, besoin)
        m.photo(m.fenetre(groupes=groupes), "Conseils", f"rouge {rouges} min, besoin {besoin} Go")
    f = m.fenetre(groupes=groupes)
    f.pages["Conseils"].actualiser()
    m.photo(f, "Accueil", "pastille du nombre de conseils")
