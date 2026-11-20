"""
Applis pilotées (ComfyUI, Ollama, démons Java) et règle commune de GestionPilotes.

Aucun accès réseau ni processus réel : le client HTTP, psutil et le signal d'arrêt sont
remplacés par des doublures, et les fils d'arrière-plan s'exécutent sur place.
"""

import json
from datetime import timedelta

from conftest import MO, groupe

from ramwatch import historique, journal
from ramwatch.pilotes import (
    GestionPilotes,
    PiloteComfyUI,
    PiloteDemons,
    PiloteOllama,
    lancer_tout_de_suite,
)

FILE_VIDE = json.dumps({"queue_running": [], "queue_pending": []})
FILE_OCCUPEE = json.dumps({"queue_running": [["id"]], "queue_pending": []})
GRADLE = "java -Xmx512m org.gradle.launcher.daemon.bootstrap.GradleDaemon 8.5"
MINECRAFT = "java -jar minecraft-launcher.jar"


class ServeurFactice:
    """Remplace requete_locale : répond selon (port, méthode, chemin) et note les appels."""

    def __init__(self, reponses=None):
        self.reponses = reponses or {}
        self.appels = []

    def __call__(self, port, methode, chemin, corps):
        self.appels.append((port, methode, chemin, corps))
        return self.reponses.get((port, methode, chemin))

    def posts(self):
        return [a for a in self.appels if a[1] == "POST"]


def python_calme(mo=1000, minutes=30):
    g = groupe("python", mo)
    g.inactivite = timedelta(minutes=minutes)
    return g


def comfy(serveur, **kw):
    return PiloteComfyUI(requete=serveur, lanceur=lancer_tout_de_suite, **kw)


def ollama(serveur, **kw):
    return PiloteOllama(requete=serveur, lanceur=lancer_tout_de_suite, **kw)


# --- ComfyUI ------------------------------------------------------------------------


def test_comfyui_absent_si_aucun_port_ne_repond(temps):
    p = comfy(ServeurFactice())
    p.actualiser([], True)
    assert not p.est_present and not p.est_occupe and not p.peut_liberer


def test_comfyui_detecte_le_port_8000_de_la_version_desktop(temps):
    serveur = ServeurFactice({(8000, "GET", "/queue"): FILE_VIDE})
    p = comfy(serveur)
    p.actualiser([python_calme()], True)
    assert p.est_present
    assert [a[0] for a in serveur.appels] == [8188, 8000], "8188 est essayé d'abord"
    p.liberer([])
    assert serveur.posts()[0][0] == 8000, "la libération vise le port qui a répondu"


def test_comfyui_occupe_protege_son_groupe(temps):
    serveur = ServeurFactice({(8188, "GET", "/queue"): FILE_OCCUPEE})
    p = comfy(serveur)
    gestion = GestionPilotes(p)
    g, autre = python_calme(), groupe("Safari")
    gestion.suivre([g, autre], True)
    assert p.est_occupe and gestion.travailleur == "ComfyUI"
    gestion.proteger([g, autre])
    assert g.protection == "ComfyUI génère des images"
    assert autre.protection is None
    assert gestion.gere(g) and not gestion.gere(autre)


def test_comfyui_reponse_illisible_ne_conclut_rien(temps):
    p = comfy(ServeurFactice({(8188, "GET", "/queue"): "pas du json"}))
    p.actualiser([], True)
    assert p.est_present and not p.est_occupe


def test_comfyui_une_seule_liberation_par_periode_de_repos(temps):
    serveur = ServeurFactice({(8188, "GET", "/queue"): FILE_VIDE})
    p = comfy(serveur)
    gestion = GestionPilotes(p)
    g = python_calme(mo=25000)
    gestion.suivre([g], True)  # apparition : l'inactivité part de maintenant
    gestion.liberer_au_repos([g])
    assert serveur.posts() == [], "ComfyUI vient d'apparaître : pas encore au repos"

    temps.avancer_minutes(16)
    gestion.liberer_au_repos([g])
    assert len(serveur.posts()) == 1
    assert serveur.posts()[0][2] == "/free"
    assert json.loads(serveur.posts()[0][3]) == {"unload_models": True, "free_memory": True}

    temps.avancer_minutes(30)
    gestion.suivre([g], True)
    gestion.liberer_au_repos([g])
    assert len(serveur.posts()) == 1, "déjà libéré : pas de seconde libération sans activité"


def test_comfyui_relibere_apres_une_nouvelle_generation(temps):
    serveur = ServeurFactice({(8188, "GET", "/queue"): FILE_VIDE})
    p = comfy(serveur)
    gestion = GestionPilotes(p)
    g = python_calme(mo=25000)
    gestion.suivre([g], True)
    temps.avancer_minutes(16)
    gestion.liberer_au_repos([g])
    g.octets = 1000 * MO

    # Une génération passe : le pilote la voit, la période de repos recommence.
    serveur.reponses[(8188, "GET", "/queue")] = FILE_OCCUPEE
    temps.avancer_minutes(1)
    gestion.suivre([g], True)
    serveur.reponses[(8188, "GET", "/queue")] = FILE_VIDE
    temps.avancer_minutes(1)
    gestion.suivre([g], True)
    temps.avancer_minutes(10)
    gestion.liberer_au_repos([g])
    assert len(serveur.posts()) == 1, "10 min de repos seulement"
    temps.avancer_minutes(10)
    gestion.suivre([g], True)
    gestion.liberer_au_repos([g])
    assert len(serveur.posts()) == 2


def test_comfyui_note_le_gain_mesure_au_journal(temps):
    serveur = ServeurFactice({(8188, "GET", "/queue"): FILE_VIDE})
    gestion = GestionPilotes(comfy(serveur))
    g = python_calme(mo=25 * 1024)  # 25 Go
    gestion.suivre([g], True)
    temps.avancer_minutes(16)
    gestion.liberer_au_repos([g])

    g.octets = 1024 * MO  # les modèles sont partis, 24 Go rendus
    temps.avancer_secondes(10)
    gestion.suivre([g], True)
    assert journal.dernieres_lignes(5) == [] or "rendus" not in journal.dernieres_lignes(5)[0], "trop tôt pour mesurer"
    temps.avancer_secondes(15)
    gestion.suivre([g], True)

    ligne = journal.dernieres_lignes(1)[0]
    assert "Libéré" in ligne and "ComfyUI" in ligne and "24,0 Go rendus" in ligne
    gains = historique.lire(temps() - timedelta(days=1))[1]
    assert [(x.appli, x.octets) for x in gains] == [("ComfyUI", 24 * 1024 * MO)]


def test_comfyui_ne_libere_pas_sous_la_taille_minimale(temps):
    serveur = ServeurFactice({(8188, "GET", "/queue"): FILE_VIDE})
    gestion = GestionPilotes(comfy(serveur))
    g = python_calme(mo=100)
    gestion.suivre([g], True)
    temps.avancer_minutes(30)
    gestion.liberer_au_repos([g])
    assert serveur.posts() == []


def test_comfyui_pas_au_repos_si_le_processeur_travaille(temps):
    serveur = ServeurFactice({(8188, "GET", "/queue"): FILE_VIDE})
    gestion = GestionPilotes(comfy(serveur))
    g = python_calme(mo=5000, minutes=2)  # file vide mais processus actif
    gestion.suivre([g], True)
    temps.avancer_minutes(30)
    gestion.suivre([g], True)
    gestion.liberer_au_repos([g])
    assert serveur.posts() == []


# --- Ollama -------------------------------------------------------------------------


def test_ollama_decharge_les_modeles_un_par_un(temps):
    ps = json.dumps({"models": [{"name": "llama3.2:latest"}, {"name": "mistral:7b"}, {"size": 1}]})
    serveur = ServeurFactice({(11434, "GET", "/api/ps"): ps})
    p = ollama(serveur)
    gestion = GestionPilotes(p)
    g = groupe("ollama", 6000)
    g.inactivite = timedelta(minutes=30)
    gestion.suivre([g], True)
    assert p.peut_liberer
    temps.avancer_minutes(16)
    gestion.liberer_au_repos([g])

    posts = serveur.posts()
    assert [(a[0], a[2]) for a in posts] == [(11434, "/api/generate")] * 2
    assert [json.loads(a[3]) for a in posts] == [
        {"model": "llama3.2:latest", "keep_alive": 0},
        {"model": "mistral:7b", "keep_alive": 0},
    ]


def test_ollama_sans_modele_charge_n_a_rien_a_liberer(temps):
    p = ollama(ServeurFactice({(11434, "GET", "/api/ps"): json.dumps({"models": []})}))
    p.actualiser([], True)
    assert p.est_present and not p.peut_liberer


def test_ollama_occupe_si_ses_processus_ont_travaille_il_y_a_moins_d_une_minute(temps):
    p = ollama(ServeurFactice({(11434, "GET", "/api/ps"): json.dumps({"models": [{"name": "m"}]})}))
    g = groupe("ollama", 4000)
    g.inactivite = timedelta(seconds=20)
    p.actualiser([g], True)  # premier relevé : découvre la présence
    p.actualiser([g], True)
    assert p.est_occupe
    gestion = GestionPilotes(p)
    gestion.proteger([g])
    assert g.protection == "Ollama répond à une requête"
    g.inactivite = timedelta(minutes=5)
    p.actualiser([g], True)
    assert not p.est_occupe


def test_ollama_absent_donne_une_reponse_vide(temps):
    p = ollama(ServeurFactice())
    p.actualiser([], True)
    assert not p.est_present and not p.peut_liberer
    assert not p.est_concerne(groupe("ollama"))


def test_sondage_espace_dans_le_temps(temps):
    serveur = ServeurFactice({(11434, "GET", "/api/ps"): json.dumps({"models": []})})
    p = ollama(serveur)
    for _ in range(3):
        p.actualiser([], True)
    assert len(serveur.appels) == 1, "un seul sondage tant que l'intervalle n'est pas écoulé"
    # Le délai suivant est fixé avant la réponse (comme en C#) : la première fois, Ollama est
    # encore « absent », donc 60 s ; ensuite, présent, 15 s.
    temps.avancer_secondes(30)
    p.actualiser([], True)
    assert len(serveur.appels) == 1
    temps.avancer_secondes(31)
    p.actualiser([], True)
    assert len(serveur.appels) == 2
    temps.avancer_secondes(16)
    p.actualiser([], True)
    assert len(serveur.appels) == 3


# --- Démons Java --------------------------------------------------------------------


class SystemeFactice:
    """Remplace psutil et os.kill pour PiloteDemons."""

    def __init__(self, lignes, memoire_mo=800):
        self.lignes = lignes          # pid -> ligne de commande
        self.cpu = {p: 0.0 for p in lignes}
        self.memoire = {p: memoire_mo * MO for p in lignes}
        self.arretes = []

    def demons(self, **kw):
        return PiloteDemons(lire_ligne=self.lignes.get, lire_cpu=self.cpu.get, lire_octets=self.memoire.get,
                            arreter=self.arreter, **kw)

    def arreter(self, pid):
        self.arretes.append(pid)
        return True


def groupe_java(*pids):
    g = groupe("java", 1000)
    g.pids = list(pids)
    return g


def test_demon_gradle_au_repos_est_arrete_sans_question(temps):
    sys_ = SystemeFactice({101: GRADLE})
    p = sys_.demons()
    gestion = GestionPilotes(p)
    g = groupe_java(101)
    gestion.suivre([g], True)
    temps.avancer_minutes(10)
    gestion.liberer_au_repos([g])
    assert sys_.arretes == [], "au repos depuis 10 min seulement"

    temps.avancer_minutes(6)
    gestion.suivre([g], True)  # CPU inchangé : toujours au repos
    gestion.liberer_au_repos([g])
    assert sys_.arretes == [101]
    assert p.explication == "1 démon arrêté (Gradle), au repos depuis 15 min"


def test_demon_actif_n_est_pas_arrete(temps):
    sys_ = SystemeFactice({101: GRADLE})
    gestion = GestionPilotes(sys_.demons())
    g = groupe_java(101)
    gestion.suivre([g], True)
    for _ in range(4):
        temps.avancer_minutes(5)
        sys_.cpu[101] += 60.0  # 20 % d'un cœur
        gestion.suivre([g], True)
    gestion.liberer_au_repos([g])
    assert sys_.arretes == []


def test_faux_java_minecraft_est_ecarte(temps):
    sys_ = SystemeFactice({201: MINECRAFT, 101: GRADLE})
    p = sys_.demons()
    gestion = GestionPilotes(p)
    g = groupe_java(201, 101)
    gestion.suivre([g], True)
    temps.avancer_minutes(20)
    gestion.suivre([g], True)
    gestion.liberer_au_repos([g])
    assert sys_.arretes == [101], "seul le démon est arrêté, jamais Minecraft"
    assert not gestion.gere(g), "le groupe java reste dégonflable et n'est pas protégé en bloc"


def test_demon_sans_ligne_de_commande_lisible_est_laisse(temps):
    sys_ = SystemeFactice({301: None})
    gestion = GestionPilotes(sys_.demons())
    g = groupe_java(301)
    gestion.suivre([g], True)
    temps.avancer_minutes(30)
    gestion.suivre([g], True)
    gestion.liberer_au_repos([g])
    assert sys_.arretes == []


def test_demons_sous_la_taille_minimale_sont_laisses(temps):
    sys_ = SystemeFactice({101: GRADLE}, memoire_mo=100)
    gestion = GestionPilotes(sys_.demons())
    g = groupe_java(101)
    gestion.suivre([g], True)
    temps.avancer_minutes(30)
    gestion.suivre([g], True)
    gestion.liberer_au_repos([g])
    assert sys_.arretes == []


def test_demons_pluriel_et_oubli_des_processus_disparus(temps):
    sys_ = SystemeFactice({101: GRADLE, 102: "java org.jetbrains.kotlin.daemon.KotlinCompileDaemon", 103: GRADLE})
    p = sys_.demons()
    gestion = GestionPilotes(p)
    g = groupe_java(101, 102, 103)
    gestion.suivre([g], True)
    g.pids = [101, 102]  # 103 a disparu
    temps.avancer_minutes(20)
    gestion.suivre([g], True)
    gestion.liberer_au_repos([g])
    assert sorted(sys_.arretes) == [101, 102]
    assert p.explication == "2 démons arrêtés (Gradle, Kotlin), au repos depuis 15 min"


def test_demons_peuvent_etre_liberes_de_nouveau_apres_une_nouvelle_compilation(temps):
    sys_ = SystemeFactice({101: GRADLE, 102: GRADLE})
    gestion = GestionPilotes(sys_.demons())
    g = groupe_java(101)
    gestion.suivre([g], True)
    temps.avancer_minutes(16)
    gestion.liberer_au_repos([g])
    assert sys_.arretes == [101]

    g.pids = [102]  # un nouveau démon renaît à la compilation suivante
    temps.avancer_minutes(1)
    gestion.suivre([g], True)  # mesure du gain, démon neuf repéré
    temps.avancer_minutes(16)
    gestion.suivre([g], True)
    gestion.liberer_au_repos([g])
    assert sys_.arretes == [101, 102], "pas de blocage « déjà libéré » pour des démons qui renaissent"


# --- Règle commune ------------------------------------------------------------------


class PiloteFactice:
    """Pilote minimal pour tester GestionPilotes seul."""

    nom = "Factice"
    protection_si_occupe = "Factice travaille"
    une_liberation_par_repos = True
    taille_min_octets = 500 * MO
    explication = "libéré"
    est_occupe = False
    peut_liberer = True
    derniere_activite = None

    def __init__(self, temps):
        self.derniere_activite = temps()
        self.liberations = 0

    def actualiser(self, groupes, groupes_frais):
        pass

    def est_concerne(self, g):
        return g.nom == "Factice"

    def octets_geres(self, groupes):
        return sum(g.octets for g in groupes if self.est_concerne(g))

    def liberer(self, groupes):
        self.liberations += 1


def test_gestion_delai_d_inactivite_parametrable(temps):
    p = PiloteFactice(temps)
    gestion = GestionPilotes(p, inactivite_min=5)
    g = groupe("Factice", 1000)
    temps.avancer_minutes(4)
    gestion.liberer_au_repos([g])
    assert p.liberations == 0
    temps.avancer_minutes(1)
    gestion.liberer_au_repos([g])
    assert p.liberations == 1


def test_gestion_ne_libere_pas_un_pilote_occupe_ou_sans_rien_a_rendre(temps):
    p = PiloteFactice(temps)
    gestion = GestionPilotes(p)
    g = groupe("Factice", 1000)
    temps.avancer_minutes(30)
    p.est_occupe = True
    gestion.liberer_au_repos([g])
    p.est_occupe, p.peut_liberer = False, False
    gestion.liberer_au_repos([g])
    assert p.liberations == 0
    assert gestion.travailleur is None


def test_gestion_une_reprise_vue_relance_le_delai_de_repos(temps):
    p = PiloteFactice(temps)
    gestion = GestionPilotes(p)
    g = groupe("Factice", 5000)
    temps.avancer_minutes(20)
    gestion.liberer_au_repos([g])
    assert p.liberations == 1

    g.octets = 100 * MO
    temps.avancer_secondes(25)
    gestion.suivre([g], True)  # mesure : le gain est noté
    g.octets = 3000 * MO  # plus d'1 Go repris : les données ont été rechargées
    gestion.suivre([g], True)
    gestion.liberer_au_repos([g])
    assert p.liberations == 1, "l'activité vient d'être vue : on attend un nouveau repos"
    temps.avancer_minutes(16)
    gestion.liberer_au_repos([g])
    assert p.liberations == 2


def test_gestion_releve_non_frais_ne_mesure_rien(temps):
    p = PiloteFactice(temps)
    gestion = GestionPilotes(p)
    g = groupe("Factice", 5000)
    temps.avancer_minutes(20)
    gestion.liberer_au_repos([g])
    temps.avancer_minutes(5)
    gestion.suivre([g], False)
    assert journal.dernieres_lignes(5) == []
    gestion.suivre([g], True)
    assert len(journal.dernieres_lignes(5)) == 1
