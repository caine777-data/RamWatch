"""
« Mettre de côté » et « Reprendre » (cahier § 5.11), pendant de DeCote.cs.

Mettre de côté ferme d'un coup les applis de la liste « avant de jouer » (une seule liste,
déjà consentie, sert au bouton et au mode jeu) ; Reprendre rouvre celles qui ont été fermées.
Le mode jeu s'en sert aussi : il met de côté au début d'une partie et reprend à la fin, sauf
si l'utilisateur avait lui-même mis de côté (il garde alors la main sur la reprise).

Les applis de côté sont écrites dans de-cote.json : on peut reprendre après avoir quitté
RamWatch ou redémarré le Mac. Fenêtres et documents reviennent par la Reprise de macOS pour
les applis qui la prévoient ; RamWatch, lui, ne rouvre que l'appli.
"""

import json
import os
from collections.abc import Callable
from dataclasses import asdict, dataclass

from . import chemins, journal, textes
from . import format as fmt
from .groupes import Groupe
from .protections import ContexteProtections, analyser, est_lanceur
from .reglages import Reglages

FICHIER = "de-cote.json"
A_LA_MAIN, AVANT_JEU = "main", "jeu"   # qui a mis de côté : l'utilisateur ou le mode jeu


@dataclass
class AppliDeCote:
    Nom: str
    Libelle: str
    Chemin: str         # .app à rouvrir
    Octets: int
    Arguments: str = ""  # ligne de commande d'origine : sert sous Windows, vide sur Mac


class MiseDeCote:
    def __init__(self, reglages: Reglages, fermer: Callable[[Groupe], bool], relancer: Callable[[str], bool],
                 lire_contexte: Callable[[], ContexteProtections]) -> None:
        self._reglages = reglages
        self._fermer, self._relancer, self._lire_contexte = fermer, relancer, lire_contexte
        self._applis: list[AppliDeCote] = []
        self._origine = A_LA_MAIN
        self._charger()

    # --- État ---------------------------------------------------------------------

    @property
    def applis(self) -> list[AppliDeCote]:
        return list(self._applis)

    @property
    def origine(self) -> str:
        return self._origine

    def candidates(self, groupes: list[Groupe]) -> list[Groupe]:
        """Applis ouvertes de la liste que « Mettre de côté » fermerait (compte affiché dans le menu).

        Lit le contexte (quelques millisecondes) : seulement à l'ouverture du menu, pas à chaque relevé.
        """
        analyser(groupes, self._reglages, self._lire_contexte())
        return [g for g in groupes if self._reglages.est_avant_de_jouer(g.nom) and not est_lanceur(g)
                and g.protection is None and g.fermable_poliment and g.bundle]

    # --- Actions ------------------------------------------------------------------

    def mettre_de_cote(self, groupes: list[Groupe], origine: str) -> list[str]:
        """Ferme poliment les applis de la liste, retient celles qu'on saura rouvrir. Renvoie leurs noms."""
        if not self._reglages.avant_de_jouer:
            return []
        analyser(groupes, self._reglages, self._lire_contexte())
        etait_vide = not self._applis
        fermees, total = [], 0
        for g in groupes:
            if not self._reglages.est_avant_de_jouer(g.nom) or est_lanceur(g):
                continue
            if g.protection is not None:
                journal.ecrire("Gardé", g.libelle, textes.fr("JdGardeProtege", g.protection))
                continue
            if not g.fermable_poliment or not self._fermer(g):
                journal.ecrire("Non fermé", g.libelle, textes.fr("JdMacDeCoteNonQuittable"))
                continue
            fermees.append(g.libelle)
            total += g.octets
            if g.bundle and not any(a.Nom.casefold() == g.nom.casefold() for a in self._applis):
                self._applis.append(AppliDeCote(g.nom, g.libelle, g.bundle, g.octets))
        if not fermees:
            return []
        # Une mise de côté à la main garde la main sur la reprise, même si une partie suit.
        if etait_vide or origine == A_LA_MAIN:
            self._origine = origine
        self._enregistrer()
        action = "Avant jeu" if origine == AVANT_JEU else "De côté"
        compte = textes.fr("JaCotComptePlusieurs" if len(fermees) > 1 else "JaCotCompteUne", len(fermees))
        journal.ecrire(action, compte,
                       textes.fr("JdDeCoteFermees", fmt.go(total, "fr"), fmt.enumeration(fermees, 3, "fr")))
        return fermees

    def reprendre(self, groupes: list[Groupe], motif: str) -> list[str]:
        """Rouvre les applis de côté qui ne l'ont pas déjà été, puis oublie la liste. Renvoie leurs noms."""
        ouvertes = {g.nom.casefold() for g in groupes}
        relancees = []
        for a in self._applis:
            # Déjà rouverte par l'utilisateur entre-temps : on ne la double pas.
            if a.Nom.casefold() in ouvertes:
                continue
            if self._relancer(a.Chemin):
                relancees.append(a.Libelle)
                journal.ecrire("Relancé", a.Libelle, motif)
            else:
                journal.ecrire("Non relancé", a.Libelle, textes.fr("JdMacNonOuvert"))
        self._applis.clear()
        self._origine = A_LA_MAIN
        self._enregistrer()
        return relancees

    # --- Fichier ------------------------------------------------------------------

    def _charger(self) -> None:
        chemin = chemins.fichier(FICHIER)
        try:
            donnees = json.loads(chemin.read_text(encoding="utf-8-sig"))
            self._applis = [AppliDeCote(**a) for a in donnees.get("Applis", [])]
            self._origine = donnees.get("Origine", A_LA_MAIN)
        except FileNotFoundError:
            return
        except (OSError, ValueError, TypeError) as ex:
            # Fichier abîmé : on repart à vide plutôt que de bloquer RamWatch, et on le dit.
            self._applis, self._origine = [], A_LA_MAIN
            journal.ecrire("Échec", textes.fr("JaMacMiseDeCote"),
                           textes.fr("JdMacFichierOublie", FICHIER, type(ex).__name__))

    def _enregistrer(self) -> None:
        chemin = chemins.fichier(FICHIER)
        if not self._applis:
            chemin.unlink(missing_ok=True)
            return
        texte = json.dumps({"Origine": self._origine, "Applis": [asdict(a) for a in self._applis]},
                           ensure_ascii=False, indent=1)
        # Fichier temporaire puis remplacement : une coupure en pleine écriture ne laisse pas un fichier tronqué.
        temporaire = chemin.with_suffix(".tmp")
        temporaire.write_text(texte, encoding="utf-8")
        os.replace(temporaire, chemin)
