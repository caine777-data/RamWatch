"""
Règles propres au Mac : regroupement par appli, inactivité, réglages communs avec Windows,
LaunchAgent. Logique pure, testée partout.
"""

import json
import plistlib

from conftest import MO

from ramwatch import chemins, demarrage
from ramwatch.groupes import Processus, SuiviActivite, cle_appli, plus_grosses, regrouper
from ramwatch.reglages import Reglages

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
AIDE_CHROME = ("/Applications/Google Chrome.app/Contents/Frameworks/Google Chrome Framework.framework"
               "/Versions/1/Helpers/Google Chrome Helper (Renderer).app/Contents/MacOS/Google Chrome Helper (Renderer)")
SAFARI = "/Applications/Safari.app/Contents/MacOS/Safari"
WEB_SAFARI = ("/System/Library/Frameworks/WebKit.framework/Versions/A/XPCServices/com.apple.WebKit.WebContent.xpc"
              "/Contents/MacOS/com.apple.WebKit.WebContent")


def p(pid, chemin, mo, responsable="", cpu=0.0):
    return Processus(pid, chemin, responsable or chemin, mo * MO, cpu)

# --- Regroupement -----------------------------------------------------------------


def test_le_premier_app_du_chemin_donne_l_appli():
    assert cle_appli(AIDE_CHROME) == ("Google Chrome", "/Applications/Google Chrome.app")
    assert cle_appli("/opt/homebrew/bin/ollama") == ("ollama", None)


def test_chrome_et_ses_assistants_font_une_seule_appli():
    groupes = regrouper([p(500, CHROME, 300), p(501, AIDE_CHROME, 700), p(502, AIDE_CHROME, 200)])
    assert len(groupes) == 1
    assert groupes[0].octets == 1200 * MO
    assert groupes[0].pid_principal == 500, "c'est Chrome lui-même qu'on demande de quitter"


def test_les_processus_web_comptent_pour_safari_qui_en_est_responsable():
    groupes = regrouper([p(600, SAFARI, 400), p(601, WEB_SAFARI, 900, responsable=SAFARI)])
    assert [(g.nom, g.octets, g.est_systeme) for g in groupes] == [("Safari", 1300 * MO, False)]


def test_un_programme_lance_depuis_le_terminal_garde_son_nom():
    terminal = "/System/Applications/Utilities/Terminal.app/Contents/MacOS/Terminal"
    python = "/opt/homebrew/Cellar/python@3.12/3.12.7/Frameworks/Python.framework/Versions/3.12/bin/python3.12"
    groupes = regrouper([p(10, terminal, 100), p(11, python, 25000, responsable=terminal)])
    assert [g.nom for g in groupes] == ["python3.12", "Terminal"], "ComfyUI ne compte pas pour le Terminal"


def test_le_systeme_et_ramwatch_ne_sont_jamais_proposes():
    groupes = regrouper([
        p(1, "/System/Library/CoreServices/Finder.app/Contents/MacOS/Finder", 2000),
        p(2, "/Applications/RamWatch.app/Contents/MacOS/RamWatch", 1500),
        p(3, "", 1000),  # chemin illisible : processus d'un autre utilisateur
        p(4, SAFARI, 300), p(5, CHROME, 200), p(6, "/Applications/Mail.app/Contents/MacOS/Mail", 100),
        p(7, "/Applications/Notes.app/Contents/MacOS/Notes", 50),
    ])
    assert [g.nom for g in plus_grosses(groupes)] == ["Safari", "Google Chrome", "Mail"]


def test_processeur_et_inactivite_par_appli(temps):
    suivi = SuiviActivite()
    def releve(cpu_chrome, cpu_aide):
        return [p(500, CHROME, 300, cpu=cpu_chrome), p(501, AIDE_CHROME, 300, cpu=cpu_aide), p(600, SAFARI, 100, cpu=1.0)]

    suivi.relever(releve(10.0, 5.0), "Finder")
    temps.avancer_minutes(20)
    # 20 min plus tard : Chrome a calculé 120 s (0,1 cœur), Safari rien.
    groupes = suivi.relever(releve(70.0, 65.0), "Finder")
    chrome, safari = groupes
    assert round(chrome.coeurs, 2) == 0.1
    assert chrome.inactivite.total_seconds() == 0
    assert safari.inactivite.total_seconds() == 20 * 60, "inactive depuis le premier relevé"


def test_l_appli_au_premier_plan_est_toujours_active(temps):
    suivi = SuiviActivite()
    suivi.relever([p(600, SAFARI, 100, cpu=1.0)], None)
    temps.avancer_minutes(30)
    (safari,) = suivi.relever([p(600, SAFARI, 100, cpu=1.0)], "safari")
    assert safari.inactivite.total_seconds() == 0

# --- Réglages communs avec Windows -------------------------------------------------

REGLAGES_WINDOWS = (
    '\ufeff{"ModeAuto":true,"Jamais":["Claude","Steam"],"Sacrifiables":["Teams"],"AvantDeJouer":["Edge"],'
    '"FermeturesManuelles":{"Teams":2},"PropositionsRefusees":[],"IconeEpingleePour":"C:\\\\RamWatch.exe",'
    '"Seuils":{"CommitOrange":72,"CommitRouge":86,"CommitCritique":95,"RamOrange":20,"RamRouge":10,"InactiviteMin":30},'
    '"ModeEfficacite":false,"Theme":"Clair"}'
)


def test_un_fichier_de_windows_se_relit_et_garde_ses_champs():
    chemins.fichier("reglages.json").write_text(REGLAGES_WINDOWS, encoding="utf-8")
    r = Reglages.charger()
    assert r.mode_auto and r.est_jamais("claude") and r.est_sacrifiable("TEAMS")
    assert r.seuils.RamOrange == 20 and r.seuils.InactiviteMin == 30
    r.ajouter_jamais("Safari")
    relu = json.loads(chemins.fichier("reglages.json").read_text(encoding="utf-8"))
    assert relu["Theme"] == "Clair" and relu["ModeEfficacite"] is False, "les champs de Windows restent"
    assert relu["Jamais"] == ["Claude", "Steam", "Safari"]
    assert relu["Seuils"]["CommitOrange"] == 72


def test_une_appli_n_est_jamais_dans_les_deux_listes():
    r = Reglages()
    r.ajouter_sacrifiable("Safari")
    r.ajouter_jamais("safari")
    assert r.jamais == ["safari"] and r.sacrifiables == []
    r.retirer_des_listes("SAFARI")
    assert r.jamais == [] and r.sacrifiables == []


def test_un_fichier_illisible_est_mis_de_cote():
    chemins.fichier("reglages.json").write_text("{pas du json", encoding="utf-8")
    r = Reglages.charger()
    assert not r.mode_auto
    assert chemins.fichier("reglages.illisible.json").read_text(encoding="utf-8") == "{pas du json"


def test_les_fermetures_manuelles_se_comptent_sans_la_casse():
    r = Reglages()
    assert r.compter_fermeture_manuelle("Teams") == 1
    assert r.compter_fermeture_manuelle("teams") == 2

# --- Lancement à l'ouverture de session ------------------------------------------


def test_le_launchagent_lance_l_appli_une_fois_a_la_connexion():
    exe = "/Applications/RamWatch.app/Contents/MacOS/RamWatch"
    assert not demarrage.est_actif()
    demarrage.activer(exe)
    with open(demarrage.chemin_agent(), "rb") as f:
        plist = plistlib.load(f)
    assert plist["Label"] == "fr.icareetdedale.ramwatch"
    assert plist["ProgramArguments"] == [exe]
    assert plist["RunAtLoad"] is True and plist["KeepAlive"] is False
    demarrage.desactiver()
    assert not demarrage.est_actif()


def test_une_appli_lancee_depuis_le_dmg_n_est_pas_installee():
    assert demarrage.est_installee("/Applications/RamWatch.app/Contents/MacOS/RamWatch")
    assert not demarrage.est_installee("/Volumes/RamWatch/RamWatch.app/Contents/MacOS/RamWatch")
    assert not demarrage.est_installee("/private/var/folders/x/AppTranslocation/ABC/d/RamWatch.app/Contents/MacOS/RamWatch")
