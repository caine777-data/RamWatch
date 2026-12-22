"""
Réglages persistants, au même format que Reglages.cs (reglages.json).

On garde tel quel tout ce que le fichier contient, y compris les champs propres à
Windows (ModeEfficacite, Theme, IconeEpingleePour…) : un réglage commun ne doit pas
perdre une information parce qu'il est passé par le Mac. Les noms d'applis se
comparent sans la casse.
"""

import json
import os
import shutil
from typing import Any

from . import chemins
from .seuils import ValeursSeuils

NOM_FICHIER = "reglages.json"
NOM_ILLISIBLE = "reglages.illisible.json"

# Valeurs par défaut, dans l'ordre des propriétés de Reglages.cs (que JavaScriptSerializer suit).
_DEFAUTS: dict[str, Any] = {
    "ModeAuto": False,           # désactivé à la première installation : l'utilisateur l'active en confiance
    "Jamais": [],
    "Sacrifiables": [],
    "AvantDeJouer": [],
    "FermeturesManuelles": {},
    "PropositionsRefusees": [],
    "IconeEpingleePour": None,
    "Seuils": ValeursSeuils().en_dict(),
    "ModeEfficacite": True,
    "Theme": "Automatique",
    # Propre au Mac : le lancement à l'ouverture de session n'est proposé qu'une fois.
    "LancementSessionPropose": False,
}


def _egal(a: str, b: str) -> bool:
    return a.casefold() == b.casefold()


class Reglages:
    """Réglages chargés depuis reglages.json ; chaque modification s'enregistre aussitôt."""

    def __init__(self, donnees: dict[str, Any] | None = None) -> None:
        self._donnees: dict[str, Any] = json.loads(json.dumps(_DEFAUTS))  # copie profonde
        self._donnees.update(donnees or {})
        # Un fichier d'une version antérieure ou retouché à la main peut avoir des listes absentes.
        for cle in ("Jamais", "Sacrifiables", "AvantDeJouer", "PropositionsRefusees"):
            if not isinstance(self._donnees.get(cle), list):
                self._donnees[cle] = []
        if not isinstance(self._donnees.get("FermeturesManuelles"), dict):
            self._donnees["FermeturesManuelles"] = {}
        self.seuils = ValeursSeuils.depuis_dict(self._donnees.get("Seuils"))

    # --- Fichier ---------------------------------------------------------------

    @classmethod
    def charger(cls) -> "Reglages":
        """Charge les réglages. Un fichier illisible est mis de côté et remplacé par les défauts."""
        fichier = chemins.fichier(NOM_FICHIER)
        if not fichier.exists():
            return cls()
        try:
            # utf-8-sig : un fichier passé par un éditeur Windows peut commencer par un BOM.
            donnees = json.loads(fichier.read_text(encoding="utf-8-sig"))
            if not isinstance(donnees, dict):
                raise ValueError("reglages.json ne contient pas un objet")
            return cls(donnees)
        except ValueError:  # JSONDecodeError en hérite
            shutil.copyfile(fichier, chemins.fichier(NOM_ILLISIBLE))
            return cls()

    def enregistrer(self) -> None:
        """Écrit dans un fichier temporaire puis remplace : une coupure ne laisse jamais un fichier à moitié écrit."""
        self._donnees["Seuils"] = self.seuils.en_dict()
        fichier = chemins.fichier(NOM_FICHIER)
        temporaire = fichier.with_name(NOM_FICHIER + ".tmp")
        temporaire.write_text(json.dumps(self._donnees, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(temporaire, fichier)

    # --- Valeurs simples -------------------------------------------------------

    @property
    def mode_auto(self) -> bool:
        return bool(self._donnees["ModeAuto"])

    def definir_mode_auto(self, actif: bool) -> None:
        self._donnees["ModeAuto"] = bool(actif)
        self.enregistrer()

    @property
    def mode_efficacite(self) -> bool:
        return bool(self._donnees.get("ModeEfficacite", True))

    def definir_mode_efficacite(self, actif: bool) -> None:
        self._donnees["ModeEfficacite"] = bool(actif)
        self.enregistrer()

    def definir_theme(self, theme: str) -> None:
        """« Automatique », « Clair » ou « Sombre » (mêmes valeurs que Windows)."""
        self._donnees["Theme"] = theme
        self.enregistrer()

    @property
    def langue(self) -> str:
        """Le code choisi, ou "" pour « comme macOS » (voir choix_langue.py)."""
        return str(self._donnees.get("Langue") or "")

    def definir_langue(self, code: str) -> None:
        self._donnees["Langue"] = code
        self.enregistrer()

    # --- Liste « avant de jouer » (mode jeu, cahier § 5.5) ------------------------

    @property
    def avant_de_jouer(self) -> list[str]:
        return list(self._donnees["AvantDeJouer"])

    def est_avant_de_jouer(self, nom: str) -> bool:
        return any(_egal(n, nom) for n in self._donnees["AvantDeJouer"])

    def basculer_avant_de_jouer(self, nom: str) -> None:
        if self.est_avant_de_jouer(nom):
            self._retirer_de("AvantDeJouer", nom)
        else:
            self._donnees["AvantDeJouer"].append(nom)
        self.enregistrer()

    # --- Propositions de l'apprentissage, refusées une fois pour toutes ----------

    def proposition_refusee(self, nom: str) -> bool:
        return any(_egal(n, nom) for n in self._donnees["PropositionsRefusees"])

    def refuser_proposition(self, nom: str) -> None:
        if not self.proposition_refusee(nom):
            self._donnees["PropositionsRefusees"].append(nom)
        self.enregistrer()

    @property
    def theme(self) -> str:
        """« Automatique » (suit macOS), « Clair » ou « Sombre », comme sous Windows."""
        return str(self._donnees.get("Theme") or "Automatique")

    @property
    def lancement_session_propose(self) -> bool:
        return bool(self._donnees.get("LancementSessionPropose"))

    def noter_lancement_session_propose(self) -> None:
        self._donnees["LancementSessionPropose"] = True
        self.enregistrer()

    @property
    def page_disque_vue(self) -> bool:
        """Vrai une fois la page Disque ouverte : le parcours du dossier personnel attend ce moment."""
        return bool(self._donnees.get("PageDisqueVue"))

    def noter_page_disque_vue(self) -> None:
        if not self.page_disque_vue:
            self._donnees["PageDisqueVue"] = True
            self.enregistrer()

    # --- Listes « jamais » et « sacrifiable » ------------------------------------

    @property
    def jamais(self) -> list[str]:
        return list(self._donnees["Jamais"])

    @property
    def sacrifiables(self) -> list[str]:
        return list(self._donnees["Sacrifiables"])

    def est_jamais(self, nom: str) -> bool:
        return any(_egal(n, nom) for n in self._donnees["Jamais"])

    def est_sacrifiable(self, nom: str) -> bool:
        return any(_egal(n, nom) for n in self._donnees["Sacrifiables"])

    def ajouter_jamais(self, nom: str) -> None:
        """Range l'appli dans « jamais ». Une appli n'est jamais dans les deux listes : la dernière décision l'emporte."""
        self._retirer_de("Sacrifiables", nom)
        if not self.est_jamais(nom):
            self._donnees["Jamais"].append(nom)
        self.enregistrer()

    def ajouter_sacrifiable(self, nom: str) -> None:
        self._retirer_de("Jamais", nom)
        if not self.est_sacrifiable(nom):
            self._donnees["Sacrifiables"].append(nom)
        self.enregistrer()

    def retirer_des_listes(self, nom: str) -> None:
        """Remet l'appli au cas général : ni protégée, ni sacrifiable."""
        self._retirer_de("Jamais", nom)
        self._retirer_de("Sacrifiables", nom)
        self.enregistrer()

    def _retirer_de(self, cle: str, nom: str) -> None:
        self._donnees[cle] = [n for n in self._donnees[cle] if not _egal(n, nom)]

    # --- Apprentissage (cahier § 5.6) -------------------------------------------

    def compter_fermeture_manuelle(self, nom: str) -> int:
        """Compte une fermeture faite à la main et renvoie le total pour cette appli."""
        compteurs = self._donnees["FermeturesManuelles"]
        cle = next((c for c in compteurs if _egal(c, nom)), nom)
        compteurs[cle] = int(compteurs.get(cle, 0)) + 1
        self.enregistrer()
        return compteurs[cle]
