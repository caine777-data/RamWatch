"""
Scènes de la grande fenêtre : Accueil, Applis, Processeur, Démarrage, Disque, Réglages, À propos.
(Bilan et Conseils : releve_scenes_bilan.py ; la page Journal : releve_scenes_journal.py.)
"""

import os
import plistlib
from datetime import datetime, timedelta

import faux_mac
from releve_outils import DEPART, GO, HAUT, LARGE, MO, scene


class Arbitre:
    """Ce que les pages demandent à l'arbitre (même forme que dans tests/test_macos.py)."""

    def __init__(self, profil="Création", ralenties=(), emballees=None):
        self.profil = profil
        self.libelles_en_efficacite = list(ralenties)
        self._emballees = emballees or {}

    def en_efficacite(self, nom):
        return nom in self.libelles_en_efficacite

    def duree_emballe(self, nom):
        return timedelta(minutes=self._emballees.get(nom, 0))

    def est_grosse_tache(self, _nom):
        return False

    def redemarrer(self, g):
        pass


class Processeur:
    def __init__(self, total=23, recents=(5, 40, 90, 12)):
        self.total, self.recents = total, list(recents)


# --- Accueil ------------------------------------------------------------------------------

def _applis_accueil(m):
    return [m.groupe("Google Chrome", 4200), m.groupe("ComfyUI", 3900, minutes=2),
            m.groupe("Microsoft Teams", 1800, minutes=47), m.groupe("Mail", 640, minutes=130)]


@scene("accueil/premier-releve")
def accueil_premier(m):
    m.photo(m.fenetre(), "Accueil")


@scene("accueil/calme-mode-coupe")
def accueil_calme(m):
    m.photo(m.fenetre(etat=m.etat(1, 60), groupes=_applis_accueil(m)), "Accueil")


@scene("accueil/veille-et-autres-causes")
def accueil_causes(m):
    """« Ce n'est pas la mémoire » : chaque cause annoncée, avec et sans appli nommée."""
    from ramwatch.diagnostic import MesureInstant, SuiviCauses
    reglages = m.reglages(ModeAuto=True)
    causes = SuiviCauses()
    f = m.fenetre(annonce=lambda: causes.annonce_en_cours, reglages=reglages, etat=m.etat(1, 60),
                  processeur=Processeur(), arbitre=Arbitre("Bureau"))
    mesures = (
        MesureInstant(disque=98, appli_disque="mds"), MesureInstant(disque=98),
        MesureInstant(processeur=97, appli_processeur="ffmpeg"), MesureInstant(processeur=97),
        MesureInstant(limite=40), MesureInstant(limite=40, sur_batterie=True),
        MesureInstant(carte=99, debordement_octets=4 * GO, appli_carte="Blender"),
    )
    for mesure in mesures:
        causes.enregistrer(mesure, 0)
        m.avancer(minutes=3)
        m.photo(f, "Accueil")


@scene("accueil/attentif-disque-plein")
def accueil_attentif(m):
    from ramwatch import veilleur_disque
    m.ligne_journal(DEPART - timedelta(hours=2), "Fermé", "Microsoft Teams", "1,8 Go libérés")
    m.ligne_journal(DEPART - timedelta(hours=1), "Résiste", "Pages", "ne s'est pas fermé, pas de relance")
    m.ecrire("historique.csv", f"G;{DEPART - timedelta(hours=2):%Y-%m-%dT%H:%M:%S};1;Fermeture;Teams;{1800 * MO}\n")
    f = m.fenetre(reglages=m.reglages(ModeAuto=True), etat=m.etat(2, 12, 2048), niveau=1,
                  groupes=_applis_accueil(m), processeur=Processeur(), arbitre=Arbitre("Jeu"),
                  alerte_disque=veilleur_disque.alerte_accueil([m.volume_de(18, 494)]))
    m.photo(f, "Accueil")


@scene("accueil/alarme")
def accueil_alarme(m):
    for pression, libre in ((4, 5), (2, 60), (1, 8), (8, 40), (1, 12)):
        f = m.fenetre(reglages=m.reglages(ModeAuto=True), etat=m.etat(pression, libre), groupes=_applis_accueil(m))
        m.photo(f, "Accueil", f"pression {pression}, libre {libre}")


# --- Applis -------------------------------------------------------------------------------

@scene("applis/vide")
def applis_vide(m):
    m.photo(m.fenetre(), "Applis")


def _fenetre_applis(m, **champs):
    from ramwatch.fermetures import SuiviFermetures
    reglages = m.reglages(ModeAuto=True)
    reglages.ajouter_jamais("Mail")
    reglages.ajouter_sacrifiable("Microsoft Teams")
    groupes = [m.groupe("Google Chrome", 4200, coeurs=0.3), m.groupe("ComfyUI", 3900, minutes=2, coeurs=1.2),
               m.groupe("Microsoft Teams", 1800, minutes=47), m.groupe("Mail", 640, minutes=130),
               m.groupe("Spotlight Helper", 300, minutes=200, coeurs=1.0), m.groupe("Notes", 210, minutes=300)]
    suivi = SuiviFermetures(lambda g: True, lambda g: None, lambda g: m.vivants, reglages)
    f = m.fenetre(reglages=reglages, etat=m.etat(2, 24), niveau=1, groupes=groupes, suivi=suivi,
                  arbitre=Arbitre(ralenties=("Mail",), emballees={"Spotlight Helper": 14, "Google Chrome": 75}),
                  fermer=suivi.demander, forcer=suivi.forcer, **champs)
    return f, suivi, groupes


@scene("applis/liste-et-tris")
def applis_tris(m):
    f, _suivi, _groupes = _fenetre_applis(m)
    m.photo(f, "Applis")
    for colonne in ("Appli", "Processeur", "Inactivité", "Mémoire"):
        for sens in ("", " inversé"):
            _cliquer_entete(m, f, colonne)
            m.photo(f, "Applis", f"tri {colonne}{sens}")


def _cliquer_entete(m, f, colonne: str) -> None:
    """La colonne active porte sa flèche. « Processeur » est aussi une rubrique du menu latéral,
    dessinée avant la page : l'en-tête de colonne est la dernière occurrence."""
    noms = (colonne, f"{colonne} ▾", f"{colonne} ▴")
    presents = [d[0] for d in m.carnet.dessins if d[0] in noms]
    if not presents:
        m.note(f"INTROUVABLE à l'écran : {colonne}")
        return
    m.cliquer(f.vue, presents[-1], sum(1 for t in presents if t == presents[-1]) - 1)


@scene("applis/listes-et-redemarrage")
def applis_listes(m):
    f, _suivi, _groupes = _fenetre_applis(m)
    m.photo(f, "Applis")
    m.cliquer(f.vue, "Notes")
    m.photo(f, "Applis", "Notes choisie")
    for bouton in ("Jamais fermer", "✓ Jamais fermer", "Sacrifiable", "✓ Sacrifiable"):
        m.cliquer(f.vue, bouton)
        m.photo(f, "Applis", f"après {bouton}")
    m.cliquer(f.vue, "Redémarrer")
    m.photo(f, "Applis", "redémarrage demandé")


@scene("applis/fermeture-refusee-forcee")
def applis_fermeture(m):
    f, suivi, groupes = _fenetre_applis(m)
    m.photo(f, "Applis")
    m.cliquer(f.vue, "Microsoft Teams")
    m.photo(f, "Applis", "Teams choisi")
    m.vivants = 1
    m.cliquer(f.vue, "Fermer")
    m.photo(f, "Applis", "compte à rebours")
    m.avancer(seconds=4)
    suivi.avancer()
    m.photo(f, "Applis", "à 6 s")
    m.avancer(seconds=7)
    suivi.avancer()
    m.photo(f, "Applis", "résiste")
    m.cliquer(f.vue, "Forcer la fermeture")
    m.photo(f, "Applis", "forcé")
    m.journal()
    m.vivants = 0
    m.cliquer(f.vue, "ComfyUI")
    m.photo(f, "Applis", "ComfyUI choisi")
    m.cliquer(f.vue, "Fermer")
    m.avancer(seconds=1)
    suivi.avancer()
    m.photo(f, "Applis", "fermé")
    groupes.remove(next(g for g in groupes if g.nom == "ComfyUI"))
    m.avancer(seconds=20)
    m.photo(f, "Applis", "appli partie")


# --- Processeur ---------------------------------------------------------------------------

@scene("processeur/vide-et-explications")
def processeur_vide(m):
    for efficacite, auto in ((False, False), (True, False), (True, True)):
        f = m.fenetre(reglages=m.reglages(ModeEfficacite=efficacite, ModeAuto=auto))
        m.photo(f, "Processeur", f"efficacité {efficacite}, mode auto {auto}")


@scene("processeur/courbe-calculs-ralenties")
def processeur_plein(m):
    noms = ("Mail", "Notes", "Pages", "Slack", "Discord", "Zoom")
    groupes = [m.groupe("ffmpeg", 800, coeurs=6.0), m.groupe("Google Chrome", 4200, coeurs=0.02)]
    groupes += [m.groupe(n, 300, minutes=20) for n in noms]
    for ralenties, profil in ((("Mail",), "Jeu"), (noms, "Création"), (("Mail", "Notes"), "")):
        f = m.fenetre(reglages=m.reglages(ModeAuto=True), groupes=groupes, processeur=Processeur(),
                      arbitre=Arbitre(profil, ralenties, {"ffmpeg": 14, "Google Chrome": 2}))
        m.photo(f, "Processeur", f"{len(ralenties)} ralenties, profil {profil}")


# --- Démarrage ----------------------------------------------------------------------------

def _suivi(m, temoin_jours=200, ouverture=None):
    from ramwatch.suivi_demarrage import SuiviDemarrage
    suivi = SuiviDemarrage(ouverture)
    suivi.donnees.temoin_depuis = DEPART - timedelta(days=temoin_jours)
    return suivi


@scene("demarrage/sans-suivi-et-premier-releve")
def demarrage_vide(m):
    m.photo(m.fenetre(), "Démarrage", "sans suivi")
    f = m.fenetre(suivi_demarrage=_suivi(m, temoin_jours=3))
    m.photo(f, "Démarrage", "lecture en cours", fils=False)
    f = m.fenetre(suivi_demarrage=_suivi(m, temoin_jours=3))
    m.photo(f, "Démarrage", "rien, observation récente")
    f = m.fenetre(suivi_demarrage=_suivi(m, temoin_jours=200))
    m.photo(f, "Démarrage", "rien, observation longue")
    f = m.fenetre(suivi_demarrage=_suivi(m, ouverture=DEPART - timedelta(seconds=30)))
    m.photo(f, "Démarrage", "mesure en cours")


@scene("demarrage/dates-et-gains")
def demarrage_dates(m):
    from ramwatch.suivi_demarrage import Desactivation, MesureDemarrage
    cas = (
        ("ce matin", DEPART.replace(hour=8, minute=12), 31), ("cet après-midi", DEPART.replace(hour=14, minute=5), 45),
        ("ce soir", DEPART.replace(hour=21, minute=40), 45), ("hier", DEPART - timedelta(hours=18), -1),
        ("plus ancien", DEPART - timedelta(days=4), 90),
    )
    for etiquette, quand, secondes in cas:
        suivi = _suivi(m)
        suivi.donnees.demarrages = [MesureDemarrage(quand, secondes)]
        m.photo(m.fenetre(suivi_demarrage=suivi), "Démarrage", etiquette)
    # Gain constaté : avec des secondes gagnées, puis sans (démarrage pas plus rapide).
    for durees in ((60, 58, 40, 38), (30, 30, 45, -1)):
        suivi = _suivi(m)
        suivi.donnees.demarrages = [MesureDemarrage(DEPART - timedelta(days=8 - 2 * i), s)
                                    for i, s in enumerate(durees)]
        suivi.donnees.desactivations = [Desactivation("x", "Logi Options+", DEPART - timedelta(days=5), 420 * MO)]
        m.photo(m.fenetre(suivi_demarrage=suivi), "Démarrage", f"gain {durees}")


def _agent(m, dossier: str, label: str, programme: str) -> None:
    chemin = m.donnees_scene / dossier
    chemin.mkdir(parents=True, exist_ok=True)
    with open(chemin / f"{label}.plist", "wb") as f:
        plistlib.dump({"Label": label, "ProgramArguments": [programme], "RunAtLoad": True}, f)


def _entrees_fabriquees(m) -> None:
    from ramwatch.suivi_demarrage import ProcessusDate
    _agent(m, "agents-session", "com.microsoft.onedrive", "/Applications/OneDrive.app/Contents/MacOS/OneDrive")
    _agent(m, "agents-session", "com.hnc.discord", "/Applications/Discord.app/Contents/MacOS/Discord")
    _agent(m, "agents-session", "com.google.keystone.agent", "/Users/essai/Library/Google/GoogleUpdater")
    _agent(m, "agents-session", "com.apple.aide", "/usr/libexec/aided")
    _agent(m, "agents-session", "com.nvidia.pilote", "/Library/Application Support/nvidia/pilote")
    _agent(m, "agents-session", "fr.icareetdedale.ramwatch", "/Applications/RamWatch.app/Contents/MacOS/RamWatch")
    _agent(m, "agents-session", "com.logi.optionsPlus", "")
    _agent(m, "agents-machine", "com.adobe.CCXProcess", "/Applications/Adobe/CCXProcess.app/Contents/MacOS/CCXProcess")
    m.processus_dates = [
        ProcessusDate("/System/Library/CoreServices/Finder.app/Contents/MacOS/Finder", DEPART - timedelta(hours=1)),
        ProcessusDate("/Applications/Slack.app/Contents/MacOS/Slack", DEPART - timedelta(minutes=59, seconds=40)),
    ]
    m.identifiants = {"/Applications/Slack.app": "com.tinyspeck.slackmacgap"}


@scene("demarrage/entrees")
def demarrage_entrees(m):
    from ramwatch.suivi_demarrage import CoutDemarrage, Desactivation, MesureDemarrage
    _entrees_fabriquees(m)
    suivi = _suivi(m)
    suivi.donnees.demarrages = [MesureDemarrage(DEPART - timedelta(days=12 - i), 30 + i) for i in range(12)]
    groupes = [m.groupe("OneDrive", 280), m.groupe("Discord", 1400), m.groupe("Slack", 600),
               m.groupe("CCXProcess", 90, bundle="/Applications/Adobe/CCXProcess.app")]
    f = m.fenetre(suivi_demarrage=suivi, groupes=groupes)
    infobulles = m.photo(f, "Démarrage", "sans coûts mesurés")
    suivi.donnees.couts = {"OneDrive": CoutDemarrage(280 * MO, 9.0), "Discord": CoutDemarrage(230 * MO, 4.0),
                           "Slack": CoutDemarrage(120 * MO, 0.5)}
    suivi.donnees.date_couts = DEPART - timedelta(days=1)
    m.photo(f, "Démarrage", "avec coûts")
    # Couper puis remettre le premier agent, et un refus de macOS : trois lignes de journal.
    etiquettes = ("Ne plus lancer à la connexion", "Lancer de nouveau à la connexion")
    for code, etiquette, sortie in ((0, etiquettes[0], "coupé"), (1, etiquettes[0], "refus")):
        m.code_commande = code
        point = infobulles.get(etiquette)
        if point is None:
            m.note(f"INTROUVABLE infobulle : {etiquette}")
            break
        f.vue.mouseDown_(__import__("faux_mac").Evenement(*point))
        m.journal()
        infobulles = m.photo(f, "Démarrage", sortie)
    suivi.donnees.desactivations.append(Desactivation(
        "AGENT_UTILISATEUR|com.hnc.discord", "Discord", DEPART - timedelta(days=3), 0))


@scene("demarrage/coupees")
def demarrage_coupees(m):
    """Agents déjà désactivés (selon launchctl), avec et sans mémoire rendue, puis remis."""
    import subprocess

    import faux_mac
    from ramwatch.suivi_demarrage import Desactivation
    _entrees_fabriquees(m)
    sortie = '"com.microsoft.onedrive" => disabled\n"com.hnc.discord" => true\n"com.adobe.CCXProcess" => disabled\n'
    avant = subprocess.run
    subprocess.run = lambda commande, **_k: subprocess.CompletedProcess(commande, 0, sortie, "")
    try:
        suivi = _suivi(m)
        suivi.donnees.desactivations = [
            Desactivation("AGENT_UTILISATEUR|com.microsoft.onedrive", "OneDrive", DEPART - timedelta(days=3), 420 * MO),
            Desactivation("AGENT_UTILISATEUR|com.hnc.discord", "Discord", DEPART - timedelta(days=9), 0),
        ]
        f = m.fenetre(suivi_demarrage=suivi)
        infobulles = m.photo(f, "Démarrage", "coupées")
        point = infobulles.get("Lancer de nouveau à la connexion")
        if point is None:
            m.note("INTROUVABLE infobulle : Lancer de nouveau à la connexion")
            return
        f.vue.mouseDown_(faux_mac.Evenement(*point))
        m.photo(f, "Démarrage", "remis")
    finally:
        subprocess.run = avant


@scene("demarrage/dormantes")
def demarrage_dormantes(m):
    from ramwatch.applis_dormantes import AppliInstallee
    ouvertures = (("Sketch", datetime.min), ("zoom.us", DEPART - timedelta(days=400)),
                  ("Blender", DEPART - timedelta(days=800)), ("GIMP", DEPART - timedelta(days=150)),
                  ("Audacity", DEPART - timedelta(days=91)))
    m.dormantes = [AppliInstallee(nom, "", f"/Applications/{nom}.app", i * 300 * MO, DEPART - timedelta(days=900), quand)
                   for i, (nom, quand) in enumerate(ouvertures)]
    m.photo(m.fenetre(suivi_demarrage=_suivi(m)), "Démarrage")


# --- Disque -------------------------------------------------------------------------------

def _date(quand) -> str:
    return f"{quand:%Y-%m-%dT%H:%M:%S}"


def _disque_csv(m, parcours=(), recuperes=0, pente_go=0.0, jours=0) -> None:
    """parcours : liste de (âge en jours, {dossier: octets}) ; pente : Go perdus par jour."""
    lignes = []
    for h in range(jours * 24, 0, -6):
        libre = m.volume.libre + int(pente_go * h / 24 * 1e9)
        lignes.append(f"E;{_date(DEPART - timedelta(hours=h))};/;{libre};{m.volume.total}")
    for age, dossiers in parcours:
        quand = _date(DEPART - timedelta(days=age))
        lignes += [f"D;{quand};{dossier};{octets}" for dossier, octets in dossiers.items()]
        lignes.append(f"F;{quand};120")
    if recuperes:
        lignes.append(f"R;{_date(DEPART - timedelta(days=2))};pip;{recuperes}")
    m.ecrire("disque.csv", "".join(ligne + "\n" for ligne in lignes))


def _maison(m, outils: bool = True) -> None:
    """Dossier personnel fabriqué : corbeille, caches de pip et npm, un vieux téléchargement."""
    maison = m.donnees_scene / "maison"
    for dossier, octets in ((".Trash", 3 * MO), ("Library/Caches/pip", 2 * MO), (".npm/_cacache", MO),
                            ("Downloads", 5 * MO)):
        (maison / dossier).mkdir(parents=True, exist_ok=True)
        with open(maison / dossier / "fichier", "wb") as f:
            f.truncate(octets)
    bin_ = m.donnees_scene / "outils"
    bin_.mkdir(exist_ok=True)
    m.racines_outils = (bin_,)
    if outils:
        for nom in ("python3", "npm"):
            (bin_ / nom).write_bytes(b"")
            (bin_ / nom).chmod(0o755)


@scene("disque/lecture-et-premier-releve")
def disque_vide(m):
    m.photo(m.fenetre(), "Disque", "lecture des disques", fils=False)
    m.volume = None
    m.photo(m.fenetre(), "Disque", "aucun disque, jamais parcouru")
    m.volume = m.volume_de(200, 500)
    _disque_csv(m, parcours=((1, {"Movies": GO}),))
    m.photo(m.fenetre(), "Disque", "premier relevé fait")
    _disque_csv(m, parcours=((8, {"Movies": GO}), (1, {"Movies": GO})))
    m.photo(m.fenetre(), "Disque", "rien n'a grossi")


@scene("disque/mesure-des-categories")
def disque_mesure(m):
    from ramwatch import menage_disque
    avant = menage_disque.mesurer

    def echouer():
        raise RuntimeError("mesure volontairement impossible")

    menage_disque.mesurer = echouer
    try:
        m.photo(m.fenetre(), "Disque")
    finally:
        menage_disque.mesurer = avant
        m.alertes.messages.clear()   # l'échec est voulu : « mesure en cours » ne se voit qu'ainsi


@scene("disque/rien-a-faire")
def disque_rien(m):
    from ramwatch import menage_disque
    avant = menage_disque.mesurer
    menage_disque.mesurer = lambda: []
    try:
        m.photo(m.fenetre(), "Disque")
    finally:
        menage_disque.mesurer = avant


@scene("disque/rempli")
def disque_plein(m):
    m.volume = m.volume_de(18, 494)
    dossiers = ("Movies/Montages", "Downloads", "Pictures", "Music/Sons", "Desktop", "Library/Caches", "Applications")
    avant = {d: GO for d in dossiers}
    for lot in (dossiers[:5], dossiers[5:]):
        apres = {d: (i + 2) * 3 * GO for i, d in enumerate(lot)}
        _disque_csv(m, parcours=((8, avant), (1, apres)), recuperes=6 * GO, pente_go=1.0, jours=20)
        m.photo(m.fenetre(), "Disque", ", ".join(lot))
    m.volume = m.volume_de(1, 494, "Données")
    _disque_csv(m, pente_go=3.0, jours=20)
    m.photo(m.fenetre(), "Disque", "plein demain")
    _maison(m, outils=False)
    m.photo(m.fenetre(), "Disque", "outils introuvables")


@scene("disque/menage")
def disque_menage(m):
    import shutil

    from ramwatch import menage_disque
    _maison(m)
    maison = m.donnees_scene / "maison"
    f = m.fenetre()
    m.photo(f, "Disque", "catégories")
    m.cliquer(f.vue, "Vider…")
    m.photo(f, "Disque", "confirmation")
    m.cliquer(f.vue, "Annuler")
    m.photo(f, "Disque", "annulé")
    m.cliquer(f.vue, "Vider…")
    m.photo(f, "Disque", "confirmation")
    m.cliquer(f.vue, "Confirmer", fils=False)
    m.photo(f, "Disque", "en cours", fils=False)

    # Chaque issue d'un ménage, sur une page neuve : rien de mesurable, place rendue, panne.
    def vider(commande):
        for dossier in (".Trash", "Library/Caches/pip", ".npm/_cacache"):
            cible = {".Trash": "osascript", "Library/Caches/pip": "pip", ".npm/_cacache": "cache"}[dossier]
            if cible == commande[0] or cible in commande[1:3]:
                shutil.rmtree(maison / dossier, ignore_errors=True)

    def panne(_commande):
        raise RuntimeError("panne fabriquée")

    for etiquette, effet in (("sans effet", None), ("interrompu", panne), ("place rendue", vider)):
        for bouton in ("Vider…", "Vider avec pip"):
            _maison(m)
            m.effet_commande = effet
            f = m.fenetre()
            m.photo(f, "Disque", "avant")
            m.cliquer(f.vue, bouton)
            if bouton == "Vider…":
                m.photo(f, "Disque", "confirmation")
                m.cliquer(f.vue, "Confirmer")
            m.photo(f, "Disque", f"{bouton} : {etiquette}")
            m.journal()
    executer = menage_disque.executer
    menage_disque.executer = lambda c, *_a: menage_disque.OUTIL_MANQUANT
    try:
        _maison(m)
        f = m.fenetre()
        m.photo(f, "Disque", "avant")
        m.cliquer(f.vue, "Vider avec npm")
        m.photo(f, "Disque", "outil qui ne répond pas")
    finally:
        menage_disque.executer = executer


# --- Réglages et À propos -----------------------------------------------------------------

@scene("reglages/vide-non-installee")
def reglages_vide(m):
    f = m.fenetre()
    m.photo(f, "Réglages")
    m.cliquer(f.vue, "+ Ajouter")


@scene("reglages/listes-et-demarrage")
def reglages_pleins(m):
    from ramwatch import demarrage
    m.executable = "/Applications/RamWatch.app/Contents/MacOS/RamWatch"
    reglages = m.reglages(ModeAuto=True, Jamais=["Mail", "Notes"], Sacrifiables=["Microsoft Teams"],
                          AvantDeJouer=["Google Chrome", "Une appli au nom vraiment très long pour la puce"])
    groupes = [m.groupe("Zoom", 500), m.groupe("Safari", 900), m.groupe("Mail", 100)]
    f = m.fenetre(reglages=reglages, groupes=groupes,
                  basculer_mode_auto=lambda: reglages.definir_mode_auto(not reglages.mode_auto))
    m.photo(f, "Réglages", "avant")
    for rang in range(3):
        m.cliquer(f.vue, "+ Ajouter", rang)
    for libelle in ("Ouvrir à la connexion", "Ouvrir à la connexion", "Mode automatique", "Mode efficacité",
                    "Clair", "Sombre", "Automatique", "+", "−", "Rétablir les valeurs conseillées", "Mail  ✕"):
        m.photo(f, "Réglages", "état")
        if libelle == "Mode automatique":
            m.cliquer(f.vue, libelle, 0)
        else:
            m.cliquer(f.vue, libelle)
        m.journal()
    m.photo(f, "Réglages", "après")
    activer = demarrage.activer

    def refuser(_executable):
        raise OSError("refusé")

    demarrage.activer = refuser
    try:
        m.cliquer(f.vue, "Ouvrir à la connexion")
        m.photo(f, "Réglages", "écriture refusée")
    finally:
        demarrage.activer = activer


@scene("a-propos")
def a_propos(m):
    f = m.fenetre()
    f.montrer("Accueil")
    m.prendre()
    m.carnet.fenetres.clear()
    m.photo(f, "Accueil")
    m.cliquer(f.vue, "À propos")


@scene("reglages/choix-de-langue")
def choix_de_langue(m):
    """Le changement immédiat, par le vrai contrôleur : Deutsch, puis Français, puis comme macOS."""
    from ramwatch import textes
    controleur = m.appli.Controleur.alloc().init()
    controleur.applicationDidFinishLaunching_(None)
    controleur.montrer_page("Réglages")
    fenetre = controleur.fenetre
    fenetre.vue.setFrame_(faux_mac.Rect(0, 0, LARGE, HAUT))
    m.prendre()
    # La langue imposée au relevé l'emporte sur le choix : on la retire le temps de la scène.
    imposee = os.environ.pop(textes.VARIABLE_ESSAI)
    try:
        bouton = m.dit("Comme macOS") + "  ▾"
        for choix, bouton_suivant in (("Deutsch", "Deutsch  ▾"), ("Français", "Français  ▾"), ("Comme macOS", None)):
            m.photo(fenetre, "Réglages", f"avant de choisir {choix}")
            m.cliquer(fenetre.vue, bouton)
            m.choisir(choix)
            bouton = bouton_suivant
        m.photo(fenetre, "Réglages", "revenu à comme macOS")
    finally:
        os.environ[textes.VARIABLE_ESSAI] = imposee
        textes.detecter()

