// Journal des actions de RamWatch : chaque dégonflage, fermeture ou décision,
// avec l'heure et la raison, pour savoir après coup ce qui a été fait.
// Fichier texte lisible (%APPDATA%\RamWatch\journal.txt), conservé 30 jours.

using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;

namespace RamWatch
{
    internal static class Journal
    {
        private const int JOURS_CONSERVES = 30;
        private const string FORMAT_DATE = "yyyy-MM-dd HH:mm:ss";
        public static readonly string Chemin = Path.Combine(Reglages.Dossier, "journal.txt");

        // Les pages demandent les dernières lignes chaque seconde (Accueil) ou toutes les 5 s (Journal).
        // Relire 30 jours de journal à chaque fois coûtait des lectures disque et des allocations pour
        // 5 lignes affichées : on garde la fin du fichier et on ne la relit que si sa taille ou sa date
        // a changé (une écriture de RamWatch ou une retouche à la main).
        private const int LIGNES_EN_CACHE = 300;                // ce que montre la page Journal
        private static readonly object _verrouCache = new object(); // dégonflages écrits depuis un autre thread
        private static string[] _finDuFichier;                  // plus récente en premier
        private static long _tailleLue = -1;
        private static DateTime _dateLue;

        /// <summary>Ajoute une ligne : « 2026-11-07 10:12:03  Fermeture   Claude : 10,5 Go, … ».</summary>
        public static void Ecrire(string action, string appli, string detail)
        {
            string ligne = Horloge.Maintenant().ToString(FORMAT_DATE) + "  " + action.PadRight(14) + appli
                + (string.IsNullOrEmpty(detail) ? "" : " : " + detail);
            try
            {
                Directory.CreateDirectory(Reglages.Dossier);
                File.AppendAllText(Chemin, ligne + Environment.NewLine, new UTF8Encoding(true));
            }
            // Un journal momentanément verrouillé (ouvert dans un éditeur qui le bloque)
            // ne doit pas empêcher l'action elle-même : on perd la ligne, pas l'appli.
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }

        /// <summary>Retire les lignes de plus de 30 jours. Appelé au démarrage.</summary>
        public static void Purger()
        {
            if (!File.Exists(Chemin)) return;
            string limite = Horloge.Maintenant().AddDays(-JOURS_CONSERVES).ToString(FORMAT_DATE);
            string[] lignes = File.ReadAllLines(Chemin, Encoding.UTF8);
            // Les dates au format ISO se comparent comme du texte.
            string[] gardees = lignes.Where(l => string.CompareOrdinal(l, limite) >= 0).ToArray();
            if (gardees.Length != lignes.Length) File.WriteAllLines(Chemin, gardees, new UTF8Encoding(true));
        }

        /// <summary>Les dernières lignes, la plus récente en premier, pour l'aperçu du panneau.</summary>
        public static string[] DernieresLignes(int nombre)
        {
            FileInfo fichier = new FileInfo(Chemin);
            if (!fichier.Exists) return new string[0];
            lock (_verrouCache)
            {
                if (_finDuFichier == null || fichier.Length != _tailleLue || fichier.LastWriteTimeUtc != _dateLue)
                {
                    try { _finDuFichier = File.ReadAllLines(Chemin, Encoding.UTF8).Reverse().Take(LIGNES_EN_CACHE).ToArray(); }
                    catch (IOException) { return new string[0]; } // fichier en cours d'écriture : aperçu vide ce tour-ci
                    _tailleLue = fichier.Length;
                    _dateLue = fichier.LastWriteTimeUtc;
                }
                return _finDuFichier.Take(nombre).ToArray();
            }
        }

        public static void Ouvrir()
        {
            if (!File.Exists(Chemin)) Ecrire("Journal", "RamWatch", "création du journal");
            Process.Start(Chemin);
        }
    }
}
