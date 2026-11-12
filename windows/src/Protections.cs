// Protections absolues du mode automatique (cahier § 5.2) : ce qui n'est jamais
// fermé ni dégonflé. Les processus système sont déjà écartés par SuiviProcessus.
//
// Un jeu est reconnu par trois indices complémentaires :
// - une appli en plein écran au premier plan (SHQueryUserNotificationState) ;
// - un exe installé dans un dossier de jeux connu (couvre le jeu mis en arrière-plan par Alt+Tab) ;
// - l'appli au premier plan, protégée de toute façon.
// La charge de la carte graphique par processus n'est pas lue ici : ses compteurs
// portent des noms traduits selon la langue de Windows. À ajouter si un jeu échappe aux trois indices.

using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;

namespace RamWatch
{
    internal static class Protections
    {
        // Lanceurs et assistants : premiers sacrifiés (bonus de score), mais intouchables
        // pendant une partie, car certains jeux s'arrêtent si leur lanceur disparaît.
        private static readonly HashSet<string> Lanceurs = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
        {
            "steam", "steamwebhelper", "EpicGamesLauncher", "EpicWebHelper", "GalaxyClient",
            "GalaxyClient Helper", "Battle.net", "upc", "UbisoftConnect", "EADesktop",
            "EABackgroundService", "RiotClientServices", "RazerAppEngine", "Razer Synapse 3",
            "Razer Synapse Service Process", "RzSDKServer"
        };

        private static readonly string[] DossiersDeJeux =
        {
            @"\steamapps\common\", @"\Epic Games\", @"\GOG Galaxy\Games\", @"\XboxGames\"
        };

        private static readonly Dictionary<string, bool> _estUnJeuParChemin = new Dictionary<string, bool>(StringComparer.OrdinalIgnoreCase);

        public static bool EstLanceur(GroupeProcessus g)
        {
            return Lanceurs.Contains(g.Nom) || g.Nom.IndexOf("update", StringComparison.OrdinalIgnoreCase) >= 0;
        }

        public static bool EstUnJeu(GroupeProcessus g)
        {
            if (string.IsNullOrEmpty(g.Chemin)) return false;
            bool estJeu;
            if (_estUnJeuParChemin.TryGetValue(g.Chemin, out estJeu)) return estJeu;

            estJeu = DossiersDeJeux.Any(d => g.Chemin.IndexOf(d, StringComparison.OrdinalIgnoreCase) >= 0);
            // Jeux du Microsoft Store : rangés dans WindowsApps comme les autres applis,
            // seul le fichier MicrosoftGame.config à côté de l'exe les distingue.
            if (!estJeu && g.Chemin.IndexOf(@"\WindowsApps\", StringComparison.OrdinalIgnoreCase) >= 0)
                estJeu = File.Exists(Path.Combine(Path.GetDirectoryName(g.Chemin), "MicrosoftGame.config"));
            _estUnJeuParChemin[g.Chemin] = estJeu;
            return estJeu;
        }

        /// <summary>Vrai si une appli occupe tout l'écran (jeu, vidéo) : aucun avis ne doit s'afficher.</summary>
        public static bool PleinEcran()
        {
            int etatEcran;
            return Natif.SHQueryUserNotificationState(out etatEcran) == 0
                && (etatEcran == Natif.QUNS_BUSY || etatEcran == Natif.QUNS_RUNNING_D3D_FULL_SCREEN);
        }

        /// <summary>Vrai si un jeu, ou une appli en plein écran, est en cours : pas d'avis à l'écran.
        /// Peu coûteux (chemins en cache), contrairement à Analyser : appelable à chaque relevé.</summary>
        public static bool JeuEnCours(List<GroupeProcessus> groupes)
        {
            return PleinEcran() || groupes.Any(EstUnJeu);
        }

        /// <summary>Remplit la raison de protection de chaque groupe (null = candidat possible)
        /// et renvoie JeuEnCours. Coûteux (sessions audio, parcours des fenêtres, environ 150 ms) :
        /// à n'appeler que juste avant une action.</summary>
        public static bool Analyser(List<GroupeProcessus> groupes, Reglages reglages)
        {
            bool pleinEcran = PleinEcran();
            // Deux notions distinctes : un plein écran quelconque (vidéo, navigateur) suffit à
            // suspendre les avis, mais seul un vrai jeu reconnu protège les lanceurs.
            bool jeuReconnu = groupes.Any(EstUnJeu);
            bool jeuEnCours = pleinEcran || jeuReconnu;

            string premierPlan = SuiviProcessus.NomPremierPlan();
            HashSet<int> pidsSonores = Audio.PidsQuiJouent();
            HashSet<int> pidsAvecFenetre, pidsNonEnregistres;
            ParcourirFenetres(out pidsAvecFenetre, out pidsNonEnregistres);

            foreach (GroupeProcessus g in groupes)
            {
                g.AUneFenetre = g.Ids.Any(pidsAvecFenetre.Contains);
                if (EstUnJeu(g)) g.Protection = "jeu";
                else if (string.Equals(g.Nom, premierPlan, StringComparison.OrdinalIgnoreCase))
                    g.Protection = pleinEcran ? "plein écran" : "au premier plan";
                else if (g.Ids.Any(pidsSonores.Contains)) g.Protection = "joue du son";
                else if (g.Ids.Any(pidsNonEnregistres.Contains)) g.Protection = "document non enregistré";
                else if (reglages.EstJamais(g.Nom)) g.Protection = "liste « jamais »";
                else if (jeuReconnu && EstLanceur(g)) g.Protection = "lanceur d'un jeu en cours";
                else g.Protection = null;
            }
            return jeuEnCours;
        }

        // Un seul parcours des fenêtres visibles et titrées pour deux réponses : quels processus
        // ont une fenêtre (fermable poliment), et lesquels signalent un document non enregistré.
        private static void ParcourirFenetres(out HashSet<int> avecFenetre, out HashSet<int> nonEnregistres)
        {
            HashSet<int> fenetres = new HashSet<int>();
            HashSet<int> modifies = new HashSet<int>();
            StringBuilder tampon = new StringBuilder(512);
            Natif.RappelFenetre rappel = delegate(IntPtr fenetre, IntPtr parametre)
            {
                if (!Natif.IsWindowVisible(fenetre)) return true;
                tampon.Length = 0;
                if (Natif.GetWindowText(fenetre, tampon, tampon.Capacity) == 0) return true; // fenêtres techniques sans titre
                uint pid;
                Natif.GetWindowThreadProcessId(fenetre, out pid);
                fenetres.Add((int)pid);
                if (TitreSignaleNonEnregistre(tampon.ToString())) modifies.Add((int)pid);
                return true;
            };
            Natif.EnumWindows(rappel, IntPtr.Zero);
            GC.KeepAlive(rappel); // le rappel ne doit pas être collecté pendant l'énumération
            avecFenetre = fenetres;
            nonEnregistres = modifies;
        }

        /// <summary>Exe livré avec Windows (dossier Windows) : composant du système, jamais candidat.</summary>
        public static bool EstComposantWindows(GroupeProcessus g)
        {
            string dossierWindows = Environment.GetFolderPath(Environment.SpecialFolder.Windows);
            return !string.IsNullOrEmpty(g.Chemin) && g.Chemin.StartsWith(dossierWindows + "\\", StringComparison.OrdinalIgnoreCase);
        }

        // Conventions courantes : « *Sans titre – Bloc-notes », « ● fichier.py – VS Code »,
        // « rapport.docx* - Word ». Heuristique : une appli qui ne marque rien n'est pas reconnue.
        public static bool TitreSignaleNonEnregistre(string titre)
        {
            string t = titre.TrimStart();
            return t.StartsWith("*") || t.StartsWith("●") || t.StartsWith("•")
                || titre.Contains("* -") || titre.Contains("* –") || titre.Contains("* —");
        }
    }
}
