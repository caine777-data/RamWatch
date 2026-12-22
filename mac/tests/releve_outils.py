"""
Monde fabriqué du relevé des textes : faux Mac, horloge arrêtée, données temporaires, et les gestes
(photographier une page, survoler, cliquer, répondre à un avis) dont les scènes ont besoin.

Règle : on ne passe que par les points d'entrée publics (ceux des essais existants) et par les
événements Cocoa. La traduction peut réorganiser l'intérieur des modules sans casser le relevé.
Aucune commande n'est lancée, aucun réseau ni processus réel n'est touché : les garde-fous
ci-dessous font échouer le relevé plutôt que de laisser passer.
"""

import contextlib
import json
import logging
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import faux_mac

MO = 1024 * 1024
GO = 1024 * MO
DEPART = datetime(2026, 11, 16, 12, 0, 0)   # un lundi à midi, comme HorlogeTest.Depart
NB_COEURS = 8                               # fixe : le relevé ne doit pas dépendre de la machine
LARGE, HAUT = 1000, 3000                    # fenêtre très haute : rien ne reste hors de la zone qui défile

SCENES: list[tuple[str, object]] = []


def scene(nom: str):
    """Déclare une scène : une situation jouée sur un monde neuf, dont on garde les textes."""
    def enregistrer(fonction):
        SCENES.append((nom, fonction))
        return fonction
    return enregistrer


class _Fil:
    """Remplace threading.Thread : exécuté sur place ou jamais, donc toujours au même moment."""

    immediat = False

    def __init__(self, group=None, target=None, name=None, args=(), kwargs=None, daemon=None):
        self._cible, self._args, self._kwargs = target, args, kwargs or {}

    def start(self):
        if _Fil.immediat:
            self._cible(*self._args, **self._kwargs)


class _Alertes(logging.Handler):
    """Une erreur avalée par l'appli (log.exception) fausserait le relevé : on la remonte."""

    def __init__(self):
        super().__init__(logging.WARNING)
        self.messages: list[str] = []

    def emit(self, record):
        detail = f" ({record.exc_info[1]!r})" if record.exc_info else ""
        self.messages.append(record.getMessage() + detail)


def _interdit(quoi: str):
    def refuser(*args, **_options):
        raise AssertionError(f"le relevé ne doit rien toucher du vrai système : {quoi} {args}")
    return refuser


class Monde:
    """L'état que les scènes fabriquent, et les textes relevés pour la scène en cours."""

    def __init__(self, racine: Path) -> None:
        self.racine = racine
        self.temporaire = Path(tempfile.mkdtemp(prefix="ramwatch-releve-")).resolve()
        self.carnet = faux_mac.installer()
        self.alertes = _Alertes()
        self.instant = DEPART
        self._poser_les_garde_fous()
        self._importer()

    # --- Mise en place ------------------------------------------------------------------

    def _poser_les_garde_fous(self) -> None:
        # Français pour la référence ; une autre langue se demande avant de lancer le relevé.
        os.environ.setdefault("RAMWATCH_LANGUE", "fr")
        os.environ["HOME"] = os.environ["USERPROFILE"] = str(self.temporaire / "maison")
        os.cpu_count = lambda: NB_COEURS
        os.kill = _interdit("os.kill")   # sous Windows, os.kill(pid, 0) enverrait un vrai Ctrl+C
        if not hasattr(os, "getuid"):
            os.getuid = lambda: 501
        subprocess.Popen = lambda *_a, **_k: None
        subprocess.run = self._commande
        socket.socket.connect = _interdit("réseau")
        threading.Thread = _Fil
        time.monotonic = lambda: (self.instant - DEPART).total_seconds() + 1000.0
        logging.getLogger("ramwatch").addHandler(self.alertes)
        logging.getLogger("ramwatch").propagate = False

    def _commande(self, commande, **_options):
        if self.effet_commande is not None:
            self.effet_commande(commande)
        code = 1 if commande[0] == "xcode-select" else self.code_commande
        return subprocess.CompletedProcess(commande, code, "", "")

    def _importer(self) -> None:
        sys.path.insert(0, str(self.racine))
        import ramwatch
        attendu = (self.racine / "ramwatch").resolve()
        if Path(ramwatch.__file__).resolve().parent != attendu:
            raise AssertionError(f"ramwatch importé d'ailleurs que de {attendu} : {ramwatch.__file__}")
        self.version = ramwatch.VERSION
        if (self.racine / "ramwatch" / "textes.py").is_file():   # absent du code d'avant les tables
            from ramwatch import textes
            textes.detecter()
        self._brancher_le_faux_systeme()
        from ramwatch import appli, horloge
        self.appli = appli
        horloge.remplacer(lambda: self.instant)

    def _brancher_le_faux_systeme(self) -> None:
        """Avant d'importer appli : il recopie certains noms de systeme et sondes_systeme."""
        from ramwatch import (
            actions, applis_dormantes, demarrage, entrees_demarrage, menage_disque, pilotes, sondes,
            sondes_systeme, suivi_demarrage, systeme, veilleur_disque,
        )
        from ramwatch.diagnostic import MesureInstant
        monde = self

        class Lecteur:
            def lire(self):
                return list(monde.processus)

        class Processeur:
            total, recents = 23, [10, 40, 25]

            def relever(self):
                return self.total

            def moyenne_depuis_dernier_appel(self):
                return 20

        class Sondes:
            def relever(self, processeur, _groupes):
                return MesureInstant(processeur=processeur)

        systeme.lire_etat = lambda: self.memoire
        systeme.LecteurProcessus, systeme.ProcesseurTotal = Lecteur, Processeur
        systeme.mettre_en_arriere_plan = lambda pid: True
        systeme.rendre_vitesse = lambda pid: None
        systeme.date_creation = lambda pid: 1
        sondes_systeme.SondesSysteme = Sondes
        actions.fermer = lambda g: self.fermer_ok
        actions.forcer = lambda g: None
        actions.compter_vivants = lambda g: self.vivants
        actions.relancer = lambda chemin: self.relance_ok
        actions.icone = lambda g: None
        actions.nom_premier_plan = lambda: self.premier_plan
        sondes.lire_contexte = self._contexte
        sondes.plein_ecran = lambda: self.plein_ecran
        suivi_demarrage.lire_processus_utilisateur = lambda: list(self.processus_dates)
        veilleur_disque.lire_volume = lambda *_a: self.volume
        applis_dormantes.trouver = lambda *_a, **_k: list(self.dormantes)
        pilotes.GestionPilotes.par_defaut = classmethod(
            lambda cls, inactivite_min=15: cls(*self.pilotes, inactivite_min=inactivite_min))
        self.executable = None
        demarrage.executable_appli = lambda: self.executable
        demarrage.est_installee = lambda executable: True

        lire_entrees = entrees_demarrage.lire
        entrees_demarrage.lire = lambda: lire_entrees(
            dossier_utilisateur=self.donnees_scene / "agents-session",
            dossier_machine=self.donnees_scene / "agents-machine",
            dossiers_applis=(Path("/Applications"),), processus=list(self.processus_dates),
            lire_identifiant=lambda paquet: self.identifiants.get(paquet, ""))

        mesurer = menage_disque.mesurer
        menage_disque.mesurer = lambda: mesurer(
            accueil=self.donnees_scene / "maison", racines_outils=self.racines_outils,
            lire_stat=self._stat_ancien)

    def _stat_ancien(self, chemin):
        """Les fichiers fabriqués viennent d'être écrits : on les date d'il y a un an."""
        reel = os.lstat(chemin)
        ancien = (DEPART - timedelta(days=365)).timestamp()
        return type("Stat", (), {"st_size": reel.st_size, "st_mtime": ancien, "st_birthtime": ancien, "st_flags": 0})()

    def _contexte(self):
        from ramwatch.protections import ContexteProtections
        return ContexteProtections(premier_plan=self.premier_plan, plein_ecran=self.plein_ecran,
                                   pids_sonores=set(self.sonores), pids_fermables=set(range(900000, 900500)))

    def neuf(self) -> None:
        """Remet le monde à zéro avant une scène : chacune se lit seule."""
        from ramwatch import historique
        self.lignes: list[str] = []
        self.instant = DEPART
        self.donnees_scene = Path(tempfile.mkdtemp(prefix="s-", dir=self.temporaire))
        os.environ["RAMWATCH_DOSSIER"] = str(self.donnees_scene / "donnees")
        os.environ["RAMWATCH_AGENTS"] = str(self.donnees_scene / "agents-ramwatch")
        if hasattr(historique, "_prochaine_mesure"):
            historique._prochaine_mesure = None   # même remise à zéro que tests/conftest.py
        self.carnet.vider()
        self.alertes.messages.clear()
        _Fil.immediat = False
        self.memoire = self.etat()
        self.processus, self.processus_dates, self.dormantes, self.pilotes = [], [], [], []
        self.identifiants: dict[str, str] = {}
        self.sonores: set[int] = set()
        self.premier_plan = None
        self.plein_ecran, self.fermer_ok, self.relance_ok = False, True, True
        self.vivants, self.code_commande, self.effet_commande = 0, 0, None
        self.executable = None
        self.volume = self.volume_de(200, 500)
        self.racines_outils = ()
        self._pid = 900000
        self._journal_lu = 0

    def fermer_le_monde(self) -> None:
        shutil.rmtree(self.temporaire, ignore_errors=True)

    # --- Fabrique -------------------------------------------------------------------------

    def avancer(self, **duree) -> None:
        self.instant += timedelta(**duree)

    def etat(self, pression: int = 1, libre: int = 60, swap_mo: int = 512, ram_go: int = 16):
        from ramwatch.niveaux import EtatMemoire
        return EtatMemoire(pression, libre, swap_mo * MO, 4 * GO, ram_go * GO)

    def volume_de(self, libre_go: int, total_go: int, nom: str = "Macintosh HD"):
        from ramwatch.veilleur_disque import Volume
        return Volume("/", nom, libre_go * GO, total_go * GO)

    def pid(self) -> int:
        self._pid += 1
        return self._pid

    def groupe(self, nom: str, mo: int = 100, minutes: float = 0, coeurs: float = 0.0, chemin: str = "",
               bundle: str | None = "defaut"):
        from ramwatch.groupes import Groupe
        pid = self.pid()
        bundle = f"/Applications/{nom}.app" if bundle == "defaut" else bundle
        chemin = chemin or (f"{bundle}/Contents/MacOS/{nom}" if bundle else "")
        g = Groupe(nom=nom, bundle=bundle, octets=mo * MO, pids=[pid], pid_principal=pid, chemin=chemin, coeurs=coeurs)
        g.inactivite = timedelta(minutes=minutes)
        return g

    def jeu(self, nom: str = "Hades", mo: int = 3000):
        chemin = f"/Users/essai/Library/Application Support/Steam/steamapps/common/{nom}/{nom}"
        return self.groupe(nom, mo, chemin=chemin, bundle=None)

    def reglages(self, **donnees):
        from ramwatch.reglages import Reglages
        if not donnees:
            return Reglages.charger()
        r = Reglages(donnees)
        r.enregistrer()
        return r

    def ecrire(self, nom: str, contenu: str) -> None:
        from ramwatch import chemins
        chemins.fichier(nom).write_text(contenu, encoding="utf-8", newline="\n")

    def ligne_journal(self, quand: datetime, action: str, appli: str, detail: str = "") -> None:
        from ramwatch import journal
        ligne = f"{quand:%Y-%m-%d %H:%M:%S}  {action:<14}{appli}" + (f" : {detail}" if detail else "")
        with open(journal.chemin(), "a", encoding="utf-8-sig", newline="\n") as f:
            f.write(ligne + "\n")

    # --- Relevé ---------------------------------------------------------------------------

    def note(self, texte: str) -> None:
        self.lignes.append(texte)

    def prendre(self) -> None:
        """Verse dans la scène ce que l'interface a montré depuis la dernière prise."""
        self.lignes.extend(self.carnet.textes)
        self.carnet.textes.clear()

    def journal(self) -> None:
        """Les lignes que l'appli vient d'écrire dans journal.txt."""
        from ramwatch import journal
        if not journal.chemin().exists():
            return
        toutes = journal.chemin().read_text(encoding="utf-8-sig").splitlines()
        self.lignes.extend("journal | " + ligne for ligne in toutes[self._journal_lu:])
        self._journal_lu = len(toutes)

    @contextlib.contextmanager
    def fils(self, immediat: bool = True):
        avant, _Fil.immediat = _Fil.immediat, immediat
        try:
            yield
        finally:
            _Fil.immediat = avant

    # --- Gestes sur une vue ------------------------------------------------------------------

    def survoler_tout(self, vue) -> dict[str, tuple[float, float]]:
        """Passe la souris au centre de chaque chose dessinée ; rend les infobulles et où les trouver."""
        trouvees: dict[str, tuple[float, float]] = {}
        for _texte, x, y, largeur, hauteur in list(self.carnet.dessins):
            centre = (x + largeur / 2, y + hauteur / 2)
            vue.mouseMoved_(faux_mac.Evenement(*centre))
            if vue.infobulle_posee and vue.infobulle_posee not in trouvees:
                trouvees[vue.infobulle_posee] = centre
        vue.mouseMoved_(faux_mac.Evenement(-5, -5))
        return trouvees

    def dit(self, texte: str) -> str:
        """Les scènes désignent boutons et menus par leur libellé français : le redire dans la
        langue du relevé, sinon les clics ne trouvent rien hors du français."""
        if not (self.racine / "ramwatch" / "textes.py").is_file():
            return texte
        from ramwatch import textes
        from ramwatch.langues import fr
        cle = next((c for c, v in fr.TABLE.items() if v == texte), None)
        return texte if cle is None else textes.t(cle)

    def ou(self, texte: str, rang: int = 0) -> tuple[float, float] | None:
        """Centre du rang-ième texte dessiné égal à celui-ci ; son absence est notée dans la scène."""
        cherche = self.dit(texte)
        trouves = [d for d in self.carnet.dessins if d[0] == cherche]
        if len(trouves) <= rang:
            self.note(f"INTROUVABLE à l'écran : {texte}")
            return None
        _t, x, y, largeur, hauteur = trouves[rang]
        return x + largeur / 2, y + hauteur / 2

    def cliquer(self, vue, texte: str, rang: int = 0, fils: bool = True) -> None:
        point = self.ou(texte, rang)
        if point is None:
            return
        self.note(f"--- clic sur « {texte} »")
        with self.fils(fils):
            vue.mouseDown_(faux_mac.Evenement(*point))
        self.prendre()

    # --- Grande fenêtre --------------------------------------------------------------------

    def fenetre(self, donnees=None, annonce=lambda: None, **champs):
        from ramwatch.pages import Donnees
        if donnees is None:
            champs.setdefault("reglages", self.reglages())
            donnees = Donnees(**champs)
        f = self.appli.creer_fenetre(donnees, annonce)
        f.vue.setFrame_(faux_mac.Rect(0, 0, LARGE, HAUT))
        self.prendre()
        return f

    def photo(self, fenetre, page: str, etiquette: str = "", fils: bool = True) -> dict:
        """Dessine une page et survole tout ; rend les infobulles et leur position."""
        self.note(f"--- page {page} {etiquette}".rstrip())
        self.carnet.dessins.clear()
        with self.fils(fils):
            fenetre.capturer(str(self.donnees_scene / "page.png"), page)
        self.prendre()
        dessins = list(self.carnet.dessins)
        infobulles = self.survoler_tout(fenetre.vue)
        self.carnet.dessins = dessins
        self.lignes.extend(f"infobulle : {t}" for t in infobulles)
        return infobulles

    # --- Panneau et avis -------------------------------------------------------------------

    def photo_panneau(self, panneau, etiquette: str = "") -> dict:
        self.note(f"--- panneau {etiquette}".rstrip())
        self.carnet.dessins.clear()
        panneau.capturer(str(self.donnees_scene / "panneau.png"))
        self.prendre()
        dessins = list(self.carnet.dessins)
        infobulles = self.survoler_tout(panneau.vue)
        self.carnet.dessins = dessins
        self.lignes.extend(f"infobulle : {t}" for t in infobulles)
        return infobulles

    def avis_montres(self) -> list:
        """Dessine les fenêtres apparues depuis le dernier appel (avis, panneau, grande fenêtre)."""
        montrees, self.carnet.fenetres = self.carnet.fenetres, []
        for f in montrees:
            self.prendre()
            self.note("--- fenêtre montrée")
            self.redessiner(f)
        return montrees

    def redessiner(self, fenetre) -> None:
        self.carnet.dessins.clear()
        vue = fenetre.contentView()
        vue.drawRect_(vue.bounds())
        self.prendre()

    def declencher_minuteurs(self, fois: int = 1) -> None:
        for _ in range(fois):
            self.avancer(seconds=1)
            for minuteur in list(self.carnet.minuteurs):
                minuteur.declencher()

    # --- Menus -----------------------------------------------------------------------------

    def choisir(self, titre: str, fils: bool = False) -> None:
        """Clique un élément du dernier menu ouvert (sous-menus compris)."""
        def chercher(menu):
            for el in menu.elements:
                if el.titre == self.dit(titre) and el.cible is not None:
                    return el
                if el.sous_menu is not None and (trouve := chercher(el.sous_menu)) is not None:
                    return trouve
            return None

        element = chercher(self.carnet.dernier_menu)
        if element is None:
            self.note(f"INTROUVABLE dans le menu : {titre}")
            return
        self.note(f"--- clic sur l'élément « {titre} »")
        with self.fils(fils):
            element.cible.executer_(element)
        self.prendre()


def jouer(racine: Path) -> tuple[dict[str, list[str]], list[str]]:
    """Joue toutes les scènes sur le code de `racine`. Rend (textes par scène, erreurs)."""
    monde = Monde(racine)
    import releve_scenes_barre     # noqa: F401  ces imports déclarent les scènes
    import releve_scenes_bilan     # noqa: F401
    import releve_scenes_fenetre   # noqa: F401
    import releve_scenes_journal   # noqa: F401

    releve: dict[str, list[str]] = {}
    erreurs: list[str] = []
    try:
        for nom, fonction in SCENES:
            monde.neuf()
            try:
                fonction(monde)
                monde.prendre()
                monde.journal()
            except Exception as ex:   # une scène cassée ne doit pas masquer les autres
                erreurs.append(f"{nom} : {type(ex).__name__} : {ex}")
            erreurs.extend(f"{nom} : erreur notée par l'appli : {m}" for m in monde.alertes.messages)
            releve[nom] = [_normaliser(monde, ligne) for ligne in monde.lignes]
    finally:
        monde.fermer_le_monde()
    return releve, erreurs


def _normaliser(monde: Monde, ligne: str) -> str:
    """Ce qui change d'un poste ou d'une version à l'autre sans être un texte traduit."""
    for chemin in (str(monde.temporaire), monde.temporaire.as_posix(), json.dumps(str(monde.temporaire))[1:-1]):
        ligne = ligne.replace(chemin, "<tmp>")
    return ligne.replace(monde.version, "<version>")
