"""
Tests de la page Démarrage (cahier § 5.14) : état « désactivé » de launchctl, entrées de la session,
éléments d'ouverture, protections, mesure du démarrage (calme, abandon, coûts), gain « depuis que »,
applis dormantes. Portent TestsDemarrage.cs, plus ce qui est propre à macOS.

Aucun appel réel à launchctl ni à mdls : un faux exécuteur note les commandes. Tout tourne sous Windows.
"""

import plistlib
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import DEPART, MO, groupe

from ramwatch import applis_dormantes, demarrage, entrees_demarrage, horloge, journal, suivi_demarrage
from ramwatch.applis_dormantes import AppliInstallee
from ramwatch.entrees_demarrage import EntreeDemarrage, Source
from ramwatch.suivi_demarrage import (
    DonneesDemarrage,
    Desactivation,
    MesureDemarrage,
    ProcessusDate,
    SuiviDemarrage,
)

UID = 501


class FauxExecuteur:
    """Remplace subprocess.run : note chaque commande et rend la réponse prévue pour son premier mot et son verbe."""

    def __init__(self, reponses: dict[tuple[str, str], tuple[int, str]] | None = None, code: int = 0) -> None:
        self.appels: list[list[str]] = []
        self.options: list[dict] = []
        self._reponses, self._code = reponses or {}, code

    def __call__(self, commande, **options):
        self.appels.append(list(commande))
        self.options.append(options)
        code, sortie = self._reponses.get((commande[0], commande[1] if len(commande) > 1 else ""), (self._code, ""))
        return SimpleNamespace(returncode=code, stdout=sortie, stderr="")


# --- État « désactivé » de launchctl ------------------------------------------------------------

def test_print_disabled_formes_recentes():
    texte = '''disabled services = {
\t"com.dropbox.client" => disabled
\t"com.exemple.agent" => enabled
}'''
    assert entrees_demarrage.analyser_print_disabled(texte) == {"com.dropbox.client": True, "com.exemple.agent": False}


def test_print_disabled_anciennes_formes_true_et_false():
    texte = '\t"com.a" => true\n\t"com.b" => false\n\tligne sans rapport\n\t"com.c" => inconnu\n'
    assert entrees_demarrage.analyser_print_disabled(texte) == {"com.a": True, "com.b": False}


def test_print_disabled_vide():
    assert entrees_demarrage.analyser_print_disabled("") == {}


# --- Protections ----------------------------------------------------------------------------------

def test_apple_ramwatch_securite_et_pilotes_sont_proteges():
    p = entrees_demarrage.protection
    assert p("com.apple.Maps.mapssyncd") == entrees_demarrage.PROTECTION_MACOS
    assert p("x", "", "com.apple.Safari") == entrees_demarrage.PROTECTION_MACOS
    assert p("com.exemple.helper", "/System/Library/CoreServices/x") == entrees_demarrage.PROTECTION_MACOS
    assert p(demarrage.LABEL) == entrees_demarrage.PROTECTION_RAMWATCH
    assert p("autre", "/Applications/RamWatch.app/Contents/MacOS/RamWatch") == entrees_demarrage.PROTECTION_RAMWATCH
    assert p("com.kaspersky.agent") == entrees_demarrage.PROTECTION_SECURITE
    assert p("com.objective-see.lulu.app") == entrees_demarrage.PROTECTION_SECURITE
    assert p("com.NVIDIA.driver") == entrees_demarrage.PROTECTION_SECURITE
    assert p("com.dropbox.client") is None
    assert p("com.microsoft.OneDrive") is None


def test_seul_un_agent_de_la_session_non_protege_est_modifiable():
    def entree(source, protection=None):
        return EntreeDemarrage("c", "n", "l", "", "", source, protection=protection)

    assert entree(Source.AGENT_UTILISATEUR).modifiable
    assert not entree(Source.AGENT_MACHINE).modifiable
    assert not entree(Source.ELEMENT_OUVERTURE).modifiable
    assert not entree(Source.AGENT_UTILISATEUR, "composant de macOS").modifiable
    assert entree(Source.AGENT_MACHINE).ouvre_reglages
    assert not entree(Source.AGENT_MACHINE, "composant de macOS").ouvre_reglages
    assert not entree(Source.AGENT_UTILISATEUR).ouvre_reglages


# --- Lecture des agents et commandes launchctl ---------------------------------------------------------

def ecrire_agent(dossier: Path, label: str, programme: str | None = "/Applications/X.app/Contents/MacOS/X",
                 run_at_load: bool = True, nom_fichier: str | None = None) -> Path:
    dossier.mkdir(parents=True, exist_ok=True)
    contenu: dict = {"Label": label, "RunAtLoad": run_at_load}
    if programme:
        contenu["ProgramArguments"] = [programme, "--tray"]
    fichier = dossier / (nom_fichier or f"{label}.plist")
    fichier.write_bytes(plistlib.dumps(contenu))
    return fichier


def test_lecture_des_agents_etats_sources_et_protections(tmp_path):
    utilisateur, machine = tmp_path / "ua", tmp_path / "ma"
    ecrire_agent(utilisateur, "com.dropbox.client", "/Applications/Dropbox.app/Contents/MacOS/Dropbox")
    ecrire_agent(utilisateur, "com.exemple.coupe", "/usr/local/bin/outil")
    ecrire_agent(utilisateur, "com.exemple.pas-au-demarrage", run_at_load=False)
    ecrire_agent(utilisateur, "com.apple.truc")
    (utilisateur / "abime.plist").write_bytes(b"pas un plist")
    ecrire_agent(machine, "com.logitech.manager", "/Library/Logi/agent")
    executeur = FauxExecuteur({("launchctl", "print-disabled"): (0, '\t"com.exemple.coupe" => disabled\n')})

    entrees = entrees_demarrage.lire(utilisateur, machine, (), [], None, executeur, UID)

    assert executeur.appels == [["launchctl", "print-disabled", "gui/501"]]
    par_label = {e.nom: e for e in entrees}
    assert set(par_label) == {"com.dropbox.client", "com.exemple.coupe", "com.apple.truc", "com.logitech.manager"}
    assert par_label["com.dropbox.client"].libelle == "Dropbox" and par_label["com.dropbox.client"].editeur == "Dropbox"
    assert par_label["com.dropbox.client"].actif and par_label["com.dropbox.client"].modifiable
    assert not par_label["com.exemple.coupe"].actif
    assert par_label["com.exemple.coupe"].libelle == "outil"
    assert par_label["com.apple.truc"].protection is not None and not par_label["com.apple.truc"].modifiable
    assert par_label["com.logitech.manager"].source is Source.AGENT_MACHINE
    assert par_label["com.logitech.manager"].ouvre_reglages and not par_label["com.logitech.manager"].modifiable


def test_launchctl_en_panne_laisse_tout_actif(tmp_path):
    ecrire_agent(tmp_path / "ua", "com.exemple.a")
    entrees = entrees_demarrage.lire(tmp_path / "ua", tmp_path / "ma", (), [], None, FauxExecuteur(code=1), UID)
    assert [e.actif for e in entrees] == [True]


def test_couper_et_remettre_passent_par_launchctl_sans_toucher_au_plist(tmp_path):
    fichier = ecrire_agent(tmp_path / "ua", "com.dropbox.client")
    avant = fichier.read_bytes()
    entree = entrees_demarrage.lire(tmp_path / "ua", tmp_path / "ma", (), [], None, FauxExecuteur(), UID)[0]
    executeur = FauxExecuteur()

    assert entrees_demarrage.basculer(entree, False, executeur, UID)
    assert not entree.actif
    assert entrees_demarrage.basculer(entree, True, executeur, UID)
    assert entree.actif

    assert executeur.appels == [["launchctl", "disable", "gui/501/com.dropbox.client"],
                                ["launchctl", "enable", "gui/501/com.dropbox.client"]]
    assert fichier.read_bytes() == avant  # jamais déplacé ni modifié
    assert "ne démarre plus avec la session" in journal.chemin().read_text(encoding="utf-8-sig")


def test_basculer_refuse_les_agents_de_la_machine_et_les_refus_de_launchctl(tmp_path, temps):
    ecrire_agent(tmp_path / "ma", "com.logitech.manager")
    ecrire_agent(tmp_path / "ua", "com.dropbox.client")
    entrees = entrees_demarrage.lire(tmp_path / "ua", tmp_path / "ma", (), [], None, FauxExecuteur(), UID)
    machine = next(e for e in entrees if e.source is Source.AGENT_MACHINE)
    session = next(e for e in entrees if e.source is Source.AGENT_UTILISATEUR)
    executeur = FauxExecuteur()
    assert not entrees_demarrage.basculer(machine, False, executeur, UID)
    assert executeur.appels == []  # aucune commande pour une entrée sans interrupteur

    refus = FauxExecuteur(code=1)
    assert not entrees_demarrage.basculer(session, False, refus, UID)
    assert session.actif  # l'interrupteur reste où il était
    assert "refusée" in journal.chemin().read_text(encoding="utf-8-sig")


def test_lancer_commande_rend_none_si_la_commande_ne_part_pas():
    def echec(commande, **options):
        raise FileNotFoundError(commande[0])

    def trop_long(commande, **options):
        raise subprocess.TimeoutExpired(commande, 1)

    assert entrees_demarrage.lancer_commande(echec, ["launchctl"]) is None
    assert entrees_demarrage.lancer_commande(trop_long, ["launchctl"]) is None


# --- Éléments d'ouverture ------------------------------------------------------------------------------

SESSION = datetime(2026, 11, 16, 8, 0, 0)
APPS = (Path("/Applications"), Path("/Users/cedric/Applications"))
SLACK = "/Applications/Slack.app/Contents/MacOS/Slack"


def processus(chemin: str, secondes: float) -> ProcessusDate:
    return ProcessusDate(chemin, SESSION + timedelta(seconds=secondes))


def elements(procs, agents=(), ouverture=SESSION, identifiants=None):
    def lecteur(paquet: str) -> str:
        return (identifiants or {}).get(paquet, "")

    return entrees_demarrage.elements_ouverture(procs, ouverture, list(agents), APPS, lecteur)


def test_element_ne_a_30_s_est_retenu_et_a_5_min_ecarte():
    retenus = elements([processus(SLACK, 30), processus("/Applications/Notes2.app/Contents/MacOS/Notes2", 300)])
    assert [e.nom for e in retenus] == ["Slack"]
    assert retenus[0].source is Source.ELEMENT_OUVERTURE and retenus[0].chemin == "/Applications/Slack.app"
    assert retenus[0].ouvre_reglages and not retenus[0].modifiable


def test_element_ne_juste_avant_la_session_ou_a_60_s_pile():
    assert elements([processus(SLACK, -5)]) == []
    assert len(elements([processus(SLACK, 60)])) == 1
    assert elements([processus(SLACK, 61)]) == []


def test_les_processus_d_un_meme_paquet_ne_donnent_qu_un_element():
    assistant = "/Applications/Slack.app/Contents/Frameworks/Helper.app/Contents/MacOS/Helper"
    retenus = elements([processus(SLACK, 20), processus(assistant, 22)])
    assert len(retenus) == 1


def test_une_appli_lancee_par_un_agent_n_est_pas_un_element():
    agent = EntreeDemarrage("k", "com.slack.agent", "Slack", "", SLACK, Source.AGENT_UTILISATEUR)
    assert elements([processus(SLACK, 30)], [agent]) == []
    # L'agent peut aussi viser l'exécutable d'un assistant du même paquet.
    aide = "/Applications/Slack.app/Contents/Library/LoginItems/Aide"
    agent2 = EntreeDemarrage("k", "com.slack.agent", "Slack", "", aide, Source.AGENT_MACHINE)
    assert elements([processus(SLACK, 30)], [agent2]) == []


def test_seules_les_applis_des_dossiers_d_applications_comptent():
    assert elements([processus("/System/Applications/Notes.app/Contents/MacOS/Notes", 10)]) == []
    assert elements([processus("/usr/sbin/cfprefsd", 10)]) == []
    assert len(elements([processus("/Users/cedric/Applications/Mon.app/Contents/MacOS/Mon", 10)])) == 1
    assert len(elements([processus("/Applications/Utilitaires/Outil.app/Contents/MacOS/Outil", 10)])) == 1
    assert elements([processus("/Applications/Trop/Profond/Outil.app/Contents/MacOS/Outil", 10)]) == []


def test_element_dont_l_identifiant_est_apple_est_protege():
    retenus = elements([processus(SLACK, 30)], identifiants={"/Applications/Slack.app": "com.apple.fake"})
    assert retenus[0].protection is not None and not retenus[0].ouvre_reglages
    libre = elements([processus(SLACK, 30)], identifiants={"/Applications/Slack.app": "com.tinyspeck.slackmacgap"})
    assert libre[0].protection is None and libre[0].editeur == "Tinyspeck"


def test_sans_heure_de_session_aucun_element():
    assert elements([processus(SLACK, 30)], ouverture=None) == []


def test_l_ouverture_de_session_est_la_creation_du_plus_ancien_finder():
    finder = suivi_demarrage.FINDER
    procs = [ProcessusDate(finder, SESSION + timedelta(minutes=40)), ProcessusDate("/bin/zsh", SESSION - timedelta(hours=1)),
             ProcessusDate(finder, SESSION)]
    assert suivi_demarrage.ouverture_de_session(procs) == SESSION
    assert suivi_demarrage.ouverture_de_session([ProcessusDate("/bin/zsh", SESSION)]) is None


def test_un_processus_se_rattache_par_son_chemin_ou_son_paquet():
    c = suivi_demarrage.chemin_correspond
    assert c("/usr/local/bin/outil", "/usr/local/bin/outil")
    assert c("/Applications/Slack.app/Contents/Frameworks/Aide", SLACK)
    assert c("/Applications/Slack.app/Contents/MacOS/Slack", "/Applications/Slack.app")
    assert c("/applications/slack.app/contents/macos/slack", SLACK)  # volume insensible à la casse
    assert not c("/Applications/Slack2.app/Contents/MacOS/Slack2", "/Applications/Slack.app")
    assert not c("/usr/local/bin/autre", "/usr/local/bin/outil")
    assert not c("", SLACK) and not c(SLACK, "")


# --- Mesure du démarrage (portée de TestsDemarrage.cs) ---------------------------------------------------------

def suivi(temps) -> tuple[SuiviDemarrage, datetime]:
    ouverture = temps()
    return SuiviDemarrage(ouverture, ouverture + timedelta(seconds=20), nb_coeurs=8), ouverture


def releves(temps, s: SuiviDemarrage, nombre: int, processeur: int, disque: float, groupes) -> None:
    for _ in range(nombre):
        temps.avancer_secondes(5)
        s.relever(processeur, disque, groupes, True)


def test_le_demarrage_dure_jusqu_au_premier_calme_tenu_dix_secondes(temps):
    s, _ = suivi(temps)
    groupes = [groupe("Razer", 600)]
    releves(temps, s, 8, 70, 60, groupes)    # 40 s de Mac occupé
    releves(temps, s, 1, 30, 10, groupes)    # processeur encore trop haut
    releves(temps, s, 3, 5, 10, groupes)     # calme dès 50 s, tenu 10 s
    releves(temps, s, 15, 5, 10, groupes)    # on dépasse les 2 minutes de coûts
    assert not s.mesure_en_cours
    assert len(s.donnees.demarrages) == 1
    assert s.donnees.demarrages[0].secondes == 50
    assert s.donnees.couts["Razer"].octets == 600 * MO


def test_un_disque_inconnu_ne_retient_pas_la_mesure(temps):
    s, _ = suivi(temps)
    releves(temps, s, 30, 5, -1, [])
    assert s.donnees.demarrages[0].secondes == 5


def test_pas_calme_en_dix_minutes_donne_moins_un(temps):
    s, _ = suivi(temps)
    releves(temps, s, 125, 80, 50, [])
    assert s.donnees.demarrages[0].secondes == -1


def test_le_calme_exige_moins_de_15_pourcent_de_processeur_et_moins_de_20_de_disque(temps):
    s, _ = suivi(temps)
    releves(temps, s, 15, 15, 5, [])   # processeur pile à 15 % : pas calme
    releves(temps, s, 15, 5, 20, [])   # disque pile à 20 % : pas calme non plus
    assert s.donnees.demarrages == [] and s.mesure_en_cours
    releves(temps, s, 3, 14, 19, [])   # juste sous les deux seuils, tenu 10 s
    releves(temps, s, 20, 5, 5, [])
    assert s.donnees.demarrages[0].secondes == 155  # 30 relevés de 5 s plus le premier calme à 155 s


def test_ramwatch_lance_longtemps_apres_la_session_ne_mesure_rien(temps):
    maintenant = temps()
    assert not SuiviDemarrage(maintenant - timedelta(minutes=30), maintenant).mesure_en_cours
    assert not SuiviDemarrage(None, maintenant).mesure_en_cours
    assert SuiviDemarrage(maintenant - timedelta(seconds=180), maintenant).mesure_en_cours
    assert not SuiviDemarrage(maintenant - timedelta(seconds=181), maintenant).mesure_en_cours


def test_la_mesure_est_relue_au_lancement_suivant(temps):
    s, ouverture = suivi(temps)
    releves(temps, s, 30, 5, 5, [groupe("Razer", 600, 0.8)])
    relu = SuiviDemarrage(None, horloge.maintenant())
    assert len(relu.donnees.demarrages) == 1
    assert relu.donnees.demarrages[0].date == ouverture
    assert relu.donnees.couts["Razer"].octets == 600 * MO
    assert relu.donnees.temoin_depuis == ouverture + timedelta(seconds=20)


def test_le_processeur_moyen_se_calcule_sur_tout_le_processeur(temps):
    s, _ = suivi(temps)
    releves(temps, s, 30, 5, 5, [groupe("Razer", 600, 0.8)])
    assert s.donnees.couts["Razer"].processeur == pytest.approx(10.0)  # 0,8 cœur sur 8


def test_le_fichier_garde_les_champs_de_windows(temps):
    import json
    s, _ = suivi(temps)
    s.noter_desactivation("k", "Razer", 5 * MO)
    brut = json.loads(suivi_demarrage.chemin().read_text(encoding="utf-8"))
    assert set(brut) == {"Demarrages", "Couts", "DateCouts", "Desactivations", "Vues", "TemoinDepuis"}
    assert set(brut["Desactivations"][0]) == {"Cle", "Libelle", "Date", "Octets"}


def test_un_fichier_abime_repart_de_zero(temps):
    suivi_demarrage.chemin().write_text("{pas du json", encoding="utf-8")
    assert SuiviDemarrage(None, temps()).donnees.demarrages == []


def test_on_ne_garde_que_les_30_derniers_demarrages(temps):
    for _ in range(32):
        s = SuiviDemarrage(temps(), temps(), nb_coeurs=8)
        releves(temps, s, 30, 5, 5, [])
        temps.avancer_minutes(10)
    assert len(SuiviDemarrage(None, temps()).donnees.demarrages) == 30


def test_le_gain_compare_les_demarrages_d_avant_et_d_apres_la_coupure():
    t = datetime(2026, 12, 1, 8, 0, 0)
    d = DonneesDemarrage()
    for secondes in (60, 58, 62):
        d.demarrages.append(MesureDemarrage(t, secondes))
        t += timedelta(days=1)
    d.desactivations.append(Desactivation("k", "Razer Synapse", t, 610 * MO))
    assert suivi_demarrage.gain(d) is None  # pas encore redémarré : rien de constaté
    t += timedelta(hours=12)
    d.demarrages.append(MesureDemarrage(t, 46))
    g = suivi_demarrage.gain(d)
    assert g.secondes == 14 and g.octets == 610 * MO and g.libelle == "Razer Synapse"
    d.demarrages.append(MesureDemarrage(t + timedelta(days=1), 90))
    assert suivi_demarrage.gain(d).secondes == 0  # plus lent après : jamais de gain négatif


def test_le_gain_ne_regarde_que_les_dix_demarrages_d_avant():
    t = datetime(2026, 12, 1, 8, 0, 0)
    d = DonneesDemarrage()
    for secondes in [200] * 5 + [60] * 10:
        d.demarrages.append(MesureDemarrage(t, secondes))
        t += timedelta(days=1)
    d.desactivations.append(Desactivation("k", "X", t, 1))
    d.demarrages.append(MesureDemarrage(t + timedelta(hours=1), 50))
    assert suivi_demarrage.gain(d).secondes == 10  # 60 de moyenne sur 10, pas 200 dilués


def test_une_desactivation_remplace_la_precedente_et_une_reactivation_l_efface(temps):
    s, _ = suivi(temps)
    s.noter_desactivation("k", "A", 1 * MO)
    s.noter_desactivation("k", "A", 2 * MO)
    assert [d.octets for d in s.donnees.desactivations] == [2 * MO]
    s.noter_reactivation("k")
    assert s.donnees.desactivations == []


def test_le_niveau_de_processeur_a_trois_paliers():
    assert suivi_demarrage.niveau_processeur(1) == "faible"
    assert suivi_demarrage.niveau_processeur(4) == "moyen"
    assert suivi_demarrage.niveau_processeur(12) == "élevé"


# --- Applis vues par RamWatch ---------------------------------------------------------------------------

def test_ramwatch_note_les_applis_vues_une_fois_par_jour(temps):
    s, _ = suivi(temps)
    g = groupe("Slack", 100)
    g.bundle = "/Applications/Slack.app"
    s.relever(5, 5, [g], True)
    premiere = s.donnees.vues["/Applications/Slack.app"]
    temps.avancer_minutes(10)
    s.relever(5, 5, [g], True)
    assert s.donnees.vues["/Applications/Slack.app"] == premiere  # même jour : pas de réécriture
    temps.avancer_minutes(24 * 60)
    s.relever(5, 5, [g], True)
    assert s.donnees.vues["/Applications/Slack.app"] > premiere
    assert suivi_demarrage.chemin().exists()


def test_derniere_vue_cherche_dans_le_paquet_et_pas_dans_le_voisin(temps):
    s, _ = suivi(temps)
    quand = temps()
    s.donnees.vues["/Applications/Slack.app"] = quand
    s.donnees.vues["/Applications/Slack2.app"] = quand + timedelta(days=5)
    assert s.derniere_vue("/Applications/Slack.app") == quand
    assert s.derniere_vue("/Applications/Inconnue.app") == suivi_demarrage.INCONNUE


def test_les_vues_de_plus_de_180_jours_sont_oubliees(temps):
    s, _ = suivi(temps)
    s.donnees.vues["/Applications/Vieille.app"] = temps() - timedelta(days=200)
    g = groupe("Slack")
    g.bundle = "/Applications/Slack.app"
    s.relever(5, 5, [g], True)
    assert "/Applications/Vieille.app" not in s.donnees.vues


# --- Applis dormantes ---------------------------------------------------------------------------------------

def test_une_appli_est_dormante_apres_quatre_vingt_dix_jours_sans_ouverture():
    maintenant = DEPART
    un_an, observe = maintenant - timedelta(days=365), maintenant - timedelta(days=120)
    dormante = applis_dormantes.est_dormante
    assert dormante(AppliInstallee(installation=un_an, derniere_ouverture=maintenant - timedelta(days=200)), maintenant, observe)
    recente = AppliInstallee(installation=un_an, derniere_ouverture=maintenant - timedelta(days=10))
    assert not dormante(recente, maintenant, observe)
    neuve = AppliInstallee(installation=maintenant - timedelta(days=20), derniere_ouverture=maintenant - timedelta(days=15))
    assert not dormante(neuve, maintenant, observe)
    assert dormante(AppliInstallee(), maintenant, un_an)  # un an d'observation sans la voir : dormante


def test_sans_ouverture_connue_il_faut_quatre_vingt_dix_jours_d_observation_par_ramwatch():
    maintenant = DEPART
    un_an = maintenant - timedelta(days=365)
    jamais_vue = AppliInstallee(installation=un_an)
    assert not applis_dormantes.est_dormante(jamais_vue, maintenant, maintenant - timedelta(days=1))
    vieille = AppliInstallee(installation=un_an, derniere_ouverture=maintenant - timedelta(days=200))
    assert not applis_dormantes.est_dormante(vieille, maintenant, maintenant - timedelta(days=1))
    assert applis_dormantes.est_dormante(jamais_vue, maintenant, maintenant - timedelta(days=120))
    assert not applis_dormantes.est_dormante(jamais_vue, maintenant, datetime.min)  # observation inconnue


def test_les_jeux_ne_sont_jamais_proposes():
    jeu = applis_dormantes.est_un_jeu
    assert jeu("/Users/c/Library/Application Support/Steam/steamapps/common/Metaphor/Metaphor.app")
    assert jeu("/Applications/Epic Games/Fortnite.app")
    assert jeu("/Applications/Truc.app", "public.app-category.action-games")
    assert jeu("/Applications/Truc.app", "public.app-category.games")
    assert not jeu("/Applications/Zoom.app", "public.app-category.business")
    assert not jeu("/Applications/Zoom.app")


def test_systeme_apple_et_securite_ne_sont_pas_candidats():
    c = applis_dormantes.est_candidate
    assert c("/Applications/Zoom.app", "us.zoom.xos")
    assert not c("/System/Applications/Chess.app", "x")
    assert not c("/Applications/Safari.app", "com.apple.Safari")
    assert not c("/Applications/Malwarebytes.app", "com.malwarebytes.mbam")
    assert not c("/Applications/Truc.pkg", "x")


MDLS = "kMDItemDateAdded    = 2026-05-03 14:02:11 +0000\nkMDItemLastUsedDate = 2026-08-01 09:30:00 +0000\n"


def utc_en_local(*args) -> datetime:
    return datetime(*args, tzinfo=timezone.utc).astimezone().replace(tzinfo=None)


def test_analyse_de_mdls_avec_dates_et_null():
    dates = applis_dormantes.analyser_mdls(MDLS)
    assert dates.ajout == utc_en_local(2026, 5, 3, 14, 2, 11)
    assert dates.derniere_ouverture == utc_en_local(2026, 8, 1, 9, 30, 0)
    nulle = applis_dormantes.analyser_mdls("kMDItemDateAdded    = 2026-05-03 14:02:11 +0000\nkMDItemLastUsedDate = (null)\n")
    assert nulle.derniere_ouverture == applis_dormantes.INCONNUE and nulle.ajout == utc_en_local(2026, 5, 3, 14, 2, 11)
    rien = applis_dormantes.analyser_mdls("(null)\nn'importe quoi")
    assert rien == (applis_dormantes.INCONNUE, applis_dormantes.INCONNUE)


def test_la_derniere_ouverture_se_dit_en_mois():
    maintenant = DEPART
    def dit(jours: int | None) -> str:
        a = AppliInstallee() if jours is None else AppliInstallee(derniere_ouverture=maintenant - timedelta(days=jours))
        return applis_dormantes.depuis_quand(a, maintenant)

    assert dit(215) == "il y a 7 mois"
    assert dit(400) == "il y a plus d'un an"
    assert dit(800) == "il y a 2 ans"
    assert dit(None) == "aucune ouverture relevée"


def fabriquer_app(dossier: Path, nom: str, identifiant: str, categorie: str | None = None, octets: int = 1000) -> Path:
    paquet = dossier / f"{nom}.app"
    (paquet / "Contents" / "MacOS").mkdir(parents=True)
    infos = {"CFBundleIdentifier": identifiant}
    if categorie:
        infos["LSApplicationCategoryType"] = categorie
    (paquet / "Contents" / "Info.plist").write_bytes(plistlib.dumps(infos))
    (paquet / "Contents" / "MacOS" / nom).write_bytes(b"x" * octets)
    return paquet


def test_trouver_les_dormantes_de_la_plus_lourde_a_la_plus_legere(tmp_path):
    apps = tmp_path / "Applications"
    fabriquer_app(apps, "Lourde", "com.exemple.lourde", octets=5000)
    fabriquer_app(apps, "Legere", "com.exemple.legere", octets=100)
    fabriquer_app(apps, "Recente", "com.exemple.recente")
    fabriquer_app(apps, "VueParRamWatch", "com.exemple.vue")
    fabriquer_app(apps, "Jeu", "com.exemple.jeu", categorie="public.app-category.action-games")
    fabriquer_app(apps, "Safari", "com.apple.Safari")
    fabriquer_app(apps / "Outils", "SousDossier", "com.exemple.sous", octets=300)
    reponses = {
        "Recente": "kMDItemDateAdded = 2026-11-01 08:00:00 +0000\nkMDItemLastUsedDate = 2026-11-10 08:00:00 +0000",
    }

    def mdls(commande, **options):
        paquet = Path(commande[-1]).stem
        ancienne = "kMDItemDateAdded = 2025-01-01 00:00:00 +0000\nkMDItemLastUsedDate = (null)"
        return SimpleNamespace(returncode=0, stdout=reponses.get(paquet, ancienne), stderr="")

    vues = {str(apps / "VueParRamWatch.app"): DEPART - timedelta(days=3)}
    trouvees = applis_dormantes.trouver(lambda d: vues.get(d, datetime.min), DEPART - timedelta(days=200), (apps,), mdls, DEPART)

    assert [a.nom for a in trouvees] == ["Lourde", "SousDossier", "Legere"]
    assert trouvees[0].octets >= 5000 and trouvees[0].editeur == "Exemple"


def test_aucune_recherche_avant_quatre_vingt_dix_jours_d_observation(tmp_path):
    apps = tmp_path / "Applications"
    fabriquer_app(apps, "Lourde", "com.exemple.lourde")
    appels = []

    def mdls(commande, **options):
        appels.append(commande)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    assert applis_dormantes.trouver(lambda d: datetime.min, DEPART - timedelta(days=10), (apps,), mdls, DEPART) == []
    assert appels == []  # Spotlight n'est même pas interrogé


def test_mdls_est_appele_avec_les_deux_attributs(tmp_path):
    executeur = FauxExecuteur({("mdls", "-name"): (0, MDLS)})
    paquet = tmp_path / "X.app"
    dates = applis_dormantes.dates_spotlight(paquet, executeur)
    assert executeur.appels == [["mdls", "-name", "kMDItemLastUsedDate", "-name", "kMDItemDateAdded", str(paquet)]]
    assert dates.ajout == utc_en_local(2026, 5, 3, 14, 2, 11)
    inconnues = (applis_dormantes.INCONNUE, applis_dormantes.INCONNUE)
    assert applis_dormantes.dates_spotlight(paquet, FauxExecuteur(code=1)) == inconnues


def test_la_taille_d_un_paquet_additionne_ses_fichiers(tmp_path):
    paquet = fabriquer_app(tmp_path, "Z", "com.exemple.z", octets=1234)
    assert applis_dormantes.taille_paquet(paquet) >= 1234
